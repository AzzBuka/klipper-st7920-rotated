# Standalone ST7920 128x64 display with software rotation
#
# Based on klippy/extras/display/st7920.py
# (C) Kevin O'Connor, GNU GPLv3
import json, logging, threading, urllib.parse, urllib.request
from . import rotated_canvas, screen_layout
from .display import font8x14

BACKGROUND_PRIORITY_CLOCK = 0x7fffffff00000000

# Spec says 72us, but faster is possible in practice
ST7920_CMD_DELAY = .000020
ST7920_SYNC_DELAY = .000045

# Time between screen redraws (also the M117 scroll step)
REDRAW_TIME = 0.500
# Moonraker request: timeout and retry interval after a failure
HTTP_TIMEOUT = 2
ESTIMATE_RETRY_TIME = 30.


class ST7920Rotated:
    def __init__(self, config):
        self.printer = config.get_printer()
        ppins = self.printer.lookup_object('pins')
        pins = [ppins.lookup_pin(config.get(name + '_pin'))
                for name in ('cs', 'sclk', 'sid')]
        mcu = None
        for pin_params in pins:
            if mcu is not None and pin_params['chip'] != mcu:
                raise ppins.error("st7920_rotated: all pins must be on "
                                  "the same mcu")
            mcu = pin_params['chip']
        self.pins = [pin_params['pin'] for pin_params in pins]
        rotation = config.getint('rotation', 90)
        if rotation not in rotated_canvas.ROTATIONS:
            raise config.error("st7920_rotated: rotation must be one of "
                               "0, 90, 180, 270")
        # fan to show: empty = [fan] (part cooling), else [fan_generic NAME]
        fan_name = (config.get('fan', None) or '').strip()
        self.fan_obj = 'fan_generic ' + fan_name if fan_name else 'fan'
        # moonraker (print time estimate from file metadata)
        url = config.get('moonraker_url', None) or 'http://localhost:7125'
        self.moonraker_url = url.strip().rstrip('/')
        self.estimates = {}   # filename -> (estimate or None, retry_at)
        self.pending = set()
        self.was_active = False
        # mcu commands
        self.mcu = mcu
        self.oid = mcu.create_oid()
        mcu.register_config_callback(self.build_config)
        self.send_data_cmd = self.send_cmds_cmd = None
        self.is_extended = False
        # drawing
        self.canvas = rotated_canvas.RotatedCanvas(font8x14.VGA_FONT,
                                                   rotation)
        self.layout = screen_layout.ScreenLayout()
        self.failed = set()
        self.text_fb = bytearray(b' ' * 64)
        self.gfx_fbs = [bytearray(32) for i in range(32)]
        self.all_fbs = [(self.text_fb, bytearray(b'~' * 64), 0x80)] + [
            (self.gfx_fbs[i], bytearray(b'~' * 32), i) for i in range(32)]
        # M117 / M73 support
        self.printer.load_object(config, 'display_status')
        # screen updating
        self.reactor = self.printer.get_reactor()
        self.timer = self.reactor.register_timer(self.screen_update_event)
        self.printer.register_event_handler("klippy:ready",
                                            self.handle_ready)

    def build_config(self):
        self.mcu.add_config_cmd(
            "config_st7920 oid=%u cs_pin=%s sclk_pin=%s sid_pin=%s"
            " sync_delay_ticks=%d cmd_delay_ticks=%d" % (
                self.oid, self.pins[0], self.pins[1], self.pins[2],
                self.mcu.seconds_to_clock(ST7920_SYNC_DELAY),
                self.mcu.seconds_to_clock(ST7920_CMD_DELAY)))
        cmd_queue = self.mcu.alloc_command_queue()
        self.send_cmds_cmd = self.mcu.lookup_command(
            "st7920_send_cmds oid=%c cmds=%*s", cq=cmd_queue)
        self.send_data_cmd = self.mcu.lookup_command(
            "st7920_send_data oid=%c data=%*s", cq=cmd_queue)

    def send(self, cmds, is_data=False, is_extended=False):
        cmd_type = self.send_cmds_cmd
        if is_data:
            cmd_type = self.send_data_cmd
        elif self.is_extended != is_extended:
            add_cmd = 0x22
            if is_extended:
                add_cmd = 0x26
            cmds = [add_cmd] + cmds
            self.is_extended = is_extended
        cmd_type.send([self.oid, cmds], reqclock=BACKGROUND_PRIORITY_CLOCK)

    def flush(self):
        # Send only changed bytes of the framebuffers to the chip
        for new_data, old_data, fb_id in self.all_fbs:
            if new_data == old_data:
                continue
            diffs = [[i, 1] for i, (n, o) in enumerate(zip(new_data, old_data))
                     if n != o]
            for i in range(len(diffs) - 2, -1, -1):
                pos, count = diffs[i]
                nextpos, nextcount = diffs[i + 1]
                if pos + 5 >= nextpos and nextcount < 16:
                    diffs[i][1] = nextcount + (nextpos - pos)
                    del diffs[i + 1]
            for pos, count in diffs:
                count += pos & 0x01
                count += count & 0x01
                pos = pos & ~0x01
                chip_pos = pos >> 1
                if fb_id < 0x40:
                    self.send([0x80 + fb_id, 0x80 + chip_pos],
                              is_extended=True)
                else:
                    self.send([fb_id + chip_pos])
                self.send(new_data[pos:pos + count], is_data=True)
            old_data[:] = new_data

    def lcd_init(self):
        cmds = [0x24,  # Enter extended mode
                0x40,  # Clear vertical scroll address
                0x02,  # Enable CGRAM access
                0x26,  # Enable graphics
                0x22,  # Leave extended mode
                0x02,  # Home the display
                0x06,  # Set positive update direction
                0x0c]  # Enable display and hide cursor
        self.send(cmds)
        self.flush()

    def show(self):
        for i, fb in enumerate(self.canvas.framebuffers()):
            self.gfx_fbs[i][:] = fb
        self.flush()

    def draw_test(self):
        # Static test picture (used by tests)
        c = self.canvas
        c.clear()
        w, h = c.width, c.height
        for x in range(w):
            c.set_pixel(x, 0)
            c.set_pixel(x, h - 1)
        for y in range(h):
            c.set_pixel(0, y)
            c.set_pixel(w - 1, y)
        c.draw_text(1, 1, 'ROT%d' % (c.rotation,))
        c.draw_glyph(1, 2, 'extruder')

    # Print time estimate (Moonraker file metadata)
    def _http_estimate(self, filename):
        # Blocking; runs in a background thread
        url = (self.moonraker_url + '/server/files/metadata?filename='
               + urllib.parse.quote(filename))
        with urllib.request.urlopen(url, timeout=HTTP_TIMEOUT) as resp:
            doc = json.loads(resp.read().decode('utf-8'))
        res = doc.get('result', doc)
        est = res.get('estimated_time')
        if not est:
            return None
        return float(est)

    def _fetch_worker(self, filename):
        est = None
        try:
            est = self._http_estimate(filename)
        except Exception:
            key = 'estimate ' + filename
            if key not in self.failed:
                self.failed.add(key)
                logging.exception("st7920_rotated: cannot get print time "
                                  "estimate for '%s'", filename)
        finally:
            self.estimates[filename] = (est, self._monotonic()
                                        + ESTIMATE_RETRY_TIME)
            self.pending.discard(filename)

    def _monotonic(self):
        return self.reactor.monotonic()

    def _start_fetch(self, filename):
        t = threading.Thread(target=self._fetch_worker, args=(filename,))
        t.daemon = True
        t.start()

    def _estimate(self, filename, eventtime):
        entry = self.estimates.get(filename)
        if entry is not None:
            est, retry_at = entry
            if est is not None or eventtime < retry_at:
                return est
        if filename not in self.pending:
            self.pending.add(filename)
            self._start_fetch(filename)
            entry = self.estimates.get(filename)
            if entry is not None:
                return entry[0]
        return None

    # Data collection
    def _safe(self, key, func):
        try:
            return func()
        except Exception:
            if key not in self.failed:
                self.failed.add(key)
                logging.exception("st7920_rotated: cannot read %s", key)
            return None

    def get_data(self, eventtime):
        lookup = self.printer.lookup_object

        def status(name):
            obj = lookup(name, None)
            if obj is None:
                return {}
            return obj.get_status(eventtime)

        def ext_temp():
            ext = lookup('toolhead').get_extruder()
            return ext.get_status(eventtime).get('temperature')

        ds = self._safe('display_status',
                        lambda: status('display_status')) or {}
        bed = self._safe('heater_bed', lambda: status('heater_bed')) or {}
        ps = self._safe('print_stats', lambda: status('print_stats')) or {}
        state = ps.get('state')
        filename = ps.get('filename')
        active = state in screen_layout.ACTIVE_STATES
        if active and not self.was_active:
            # new print: forget the cached estimate (file may have changed)
            self.estimates.pop(filename, None)
        self.was_active = active
        estimate = None
        if active and filename:
            estimate = self._safe('estimate',
                                  lambda: self._estimate(filename, eventtime))
        return {
            'ext': self._safe('extruder', ext_temp),
            'bed': bed.get('temperature'),
            'bed_target': bed.get('target'),
            'fan': self._safe('fan', lambda: status(
                self.fan_obj).get('speed')),
            'flow': self._safe('flow', lambda: status(
                'gcode_move').get('extrude_factor')),
            'progress': ds.get('progress'),
            'message': ds.get('message'),
            'print_state': state,
            'total_duration': ps.get('total_duration'),
            'estimate': estimate,
            'now': eventtime,
        }

    def screen_update_event(self, eventtime):
        try:
            self.layout.render(self.canvas, self.get_data(eventtime))
            self.show()
        except Exception:
            logging.exception("st7920_rotated: screen update error")
        return eventtime + REDRAW_TIME

    def handle_ready(self):
        self.lcd_init()
        self.reactor.update_timer(self.timer, self.reactor.NOW)


def load_config(config):
    return ST7920Rotated(config)