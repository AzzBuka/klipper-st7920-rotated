# Screen layout for st7920_rotated (no Klipper imports)
DEG = b'\xf8'          # degree sign in font8x14
SCROLL_GAP = 3         # spaces between the end and the start of scrolled text
TIME_PERIOD = 5.       # seconds between "P" and "E" time display
ACTIVE_STATES = ('printing', 'paused')
BED_HOT = 50.          # bed animation stays on above this temperature


def fmt_temp(value):
    if value is None:
        return '---'
    return '%3d' % (int(round(value)),)


def fmt_percent(value):
    """value is a fraction (1.0 = 100%). Always 4 characters."""
    if value is None:
        return ' --%'
    return '%3d%%' % (int(round(value * 100.)),)


def fmt_hm(seconds):
    """'01h23m'; None -> '--h--m'; more than 99h is clamped to 99h59m."""
    if seconds is None:
        return '--h--m'
    s = max(0, int(seconds))
    h, m = s // 3600, (s % 3600) // 60
    if h > 99:
        h, m = 99, 59
    return '%02dh%02dm' % (h, m)


def time_text(data):
    if data.get('print_state') not in ACTIVE_STATES:
        return '--h --m'
    total = data.get('total_duration')
    phase = int((data.get('now') or 0.) // TIME_PERIOD) % 2
    if phase == 0:
        return 'P ' + fmt_hm(total)
    est = data.get('estimate')
    if est is None or total is None:
        return 'E ' + fmt_hm(None)
    return 'E ' + fmt_hm(est - total)


def fan_glyph(fan, frame):
    """Rotates only while the displayed fan speed is above 0%."""
    if fan is None or int(round(fan * 100.)) <= 0:
        return 'fan1'
    return ('fan1', 'fan2')[frame % 2]


def bed_glyph(temp, target, frame):
    """Animated while the heater is on or the bed is hotter than BED_HOT."""
    heating = (target or 0.) > 0. or (temp is not None and temp > BED_HOT)
    if not heating:
        return 'bed'
    return ('bed_heat1', 'bed_heat2')[frame % 2]


def scroll_window(msg, width, tick):
    if len(msg) <= width:
        return msg
    padded = msg + ' ' * SCROLL_GAP
    pos = tick % len(padded)
    return (padded + padded)[pos:pos + width]


class ScreenLayout:
    def __init__(self):
        self.tick = 0      # M117 scroll position
        self.frame = 0     # glyph animation frame
        self.last_msg = None

    def _cell(self, canvas, col, row, glyph, text, deg=False):
        canvas.draw_glyph(col, row, glyph)
        canvas.draw_text(col + 4, row, text)
        if deg:
            canvas.draw_text(col + 7, row, DEG)

    def render(self, canvas, data):
        canvas.clear()
        msg = (data.get('message') or '').replace('\n', ' ').strip()
        if msg != self.last_msg:
            self.last_msg = msg
            self.tick = 0
        ext, bed, fan = data.get('ext'), data.get('bed'), data.get('fan')
        cells = [
            ('extruder', fmt_temp(ext), ext is not None),
            (bed_glyph(bed, data.get('bed_target'), self.frame),
             fmt_temp(bed), bed is not None),
            (fan_glyph(fan, self.frame), fmt_percent(fan), False),
            ('feedrate', fmt_percent(data.get('flow')), False),
        ]
        if canvas.cols == 8:
            places = [(0, 0), (0, 1), (0, 2), (0, 3)]
            time_row, bar_row, msg_row = 5, 6, 7
        else:
            places = [(0, 0), (8, 0), (0, 1), (8, 1)]
            time_row, bar_row, msg_row = None, 2, 3
        for (col, row), (glyph, text, deg) in zip(places, cells):
            self._cell(canvas, col, row, glyph, text, deg)
        if time_row is not None:
            canvas.draw_text(0, time_row, time_text(data))
        progress = min(1., max(0., data.get('progress') or 0.))
        canvas.draw_progress_bar(0, bar_row, canvas.cols, progress,
                                 '%d%%' % int(progress * 100))
        canvas.draw_text(0, msg_row, scroll_window(msg, canvas.cols,
                                                   self.tick))
        self.tick += 1
        self.frame += 1