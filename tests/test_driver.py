import sys
import types
import importlib
import pytest
import json
from helpers import ROOT, load_font

_NODEF = object()


@pytest.fixture(scope='module')
def drvmod():
    pkg = types.ModuleType('kextras')
    pkg.__path__ = [str(ROOT / 'src')]
    sys.modules['kextras'] = pkg
    disp = types.ModuleType('kextras.display')
    disp.__path__ = []
    fm = types.ModuleType('kextras.display.font8x14')
    fm.VGA_FONT = load_font()
    disp.font8x14 = fm
    sys.modules['kextras.display'] = disp
    sys.modules['kextras.display.font8x14'] = fm
    return importlib.import_module('kextras.st7920_rotated')


class Err(Exception):
    pass


class FakeCmd:
    def __init__(self, log, name):
        self.log, self.name = log, name

    def send(self, params, reqclock=0):
        self.log.append((self.name, list(params[1])))


class FakeMCU:
    def __init__(self):
        self.cfg_cbs, self.cmds, self.log = [], [], []

    def create_oid(self):
        return 0

    def register_config_callback(self, cb):
        self.cfg_cbs.append(cb)

    def add_config_cmd(self, c):
        self.cmds.append(c)

    def alloc_command_queue(self):
        return None

    def lookup_command(self, fmt, cq=None):
        return FakeCmd(self.log, fmt.split()[0])

    def seconds_to_clock(self, s):
        return int(s * 1e6)


class FakePins:
    error = Err

    def __init__(self, mcu):
        self.mcu = mcu

    def lookup_pin(self, desc):
        return {'chip': self.mcu, 'pin': desc}


class FakeReactor:
    NOW = 0.

    def __init__(self):
        self.updated = []

    def register_timer(self, cb):
        return 'timer'

    def update_timer(self, timer, t):
        self.updated.append((timer, t))


class FakePrinter:
    def __init__(self, mcu, objs=None):
        self.objs = {'pins': FakePins(mcu)}
        self.objs.update(objs or {})
        self.handlers = {}
        self.reactor = FakeReactor()

    def lookup_object(self, name, default=None):
        return self.objs.get(name, default)

    def load_object(self, config, name):
        return self.objs.get(name)

    def get_reactor(self):
        return self.reactor

    def register_event_handler(self, ev, cb):
        self.handlers[ev] = cb


class FakeConfig:
    error = Err

    def __init__(self, printer, opts):
        self.printer, self.opts = printer, opts

    def get_printer(self):
        return self.printer

    def get(self, name, default=_NODEF):
        if name in self.opts:
            return self.opts[name]
        if default is _NODEF:
            raise KeyError(name)
        return default

    def getint(self, name, default=None):
        return int(self.opts.get(name, default))


class Obj:
    def __init__(self, st):
        self.st = st

    def get_status(self, eventtime):
        return self.st


def make_objs():
    ext = Obj({'temperature': 205.0})
    return {
        'toolhead': types.SimpleNamespace(get_extruder=lambda: ext),
        'heater_bed': Obj({'temperature': 60.0}),
        'fan': Obj({'speed': 1.0}),
        'fan_generic box': Obj({'speed': .5}),
        'gcode_move': Obj({'extrude_factor': 1.0}),
        'display_status': Obj({'progress': .6, 'message': 'Hello'}),
    }


class Chip:
    """Minimal ST7920 model: DDRAM (text) and GDRAM (graphics)."""
    def __init__(self):
        self.ext = False
        self.wait_x = False
        self.target = None
        self.ptr = 0
        self.gy = 0
        self.dd = bytearray(64)
        self.gd = [bytearray(32) for _ in range(32)]

    def cmds(self, data):
        for b in data:
            if b in (0x26, 0x24):
                self.ext = True
            elif b == 0x22:
                self.ext = False
            elif self.ext:
                if self.wait_x:
                    self.ptr = (b & 0x0f) * 2
                    self.target = 'gd'
                    self.wait_x = False
                elif 0x80 <= b <= 0x9f:
                    self.gy = b & 0x1f
                    self.wait_x = True
            elif 0x80 <= b <= 0xbf:
                self.ptr = (b & 0x3f) * 2
                self.target = 'dd'

    def data(self, data):
        for b in data:
            if self.target == 'dd':
                self.dd[self.ptr] = b
            else:
                self.gd[self.gy][self.ptr] = b
            self.ptr += 1


def replay(log):
    chip = Chip()
    for name, data in log:
        if name == 'st7920_send_cmds':
            chip.cmds(data)
        else:
            chip.data(data)
    return chip


def make(drvmod, rot, objs=None, extra=None):
    mcu = FakeMCU()
    pr = FakePrinter(mcu, objs)
    opts = {'cs_pin': 'PC6', 'sclk_pin': 'PE14', 'sid_pin': 'PD13',
            'rotation': str(rot)}
    opts.update(extra or {})
    return mcu, pr, drvmod.ST7920Rotated(FakeConfig(pr, opts))


@pytest.mark.parametrize("rot", (0, 90, 180, 270))
def test_flush_matches_canvas(drvmod, rot):
    mcu, pr, drv = make(drvmod, rot)
    for cb in mcu.cfg_cbs:
        cb()
    assert mcu.cmds[0].startswith(
        'config_st7920 oid=0 cs_pin=PC6 sclk_pin=PE14 sid_pin=PD13')
    drv.lcd_init()
    drv.draw_test()
    drv.show()
    chip = replay(mcu.log)
    assert chip.dd == bytearray(b' ' * 64)
    expected = [bytes(f) for f in drv.canvas.framebuffers()]
    assert [bytes(r) for r in chip.gd] == expected
    assert sum(sum(r) for r in drv.canvas.phys) > 100
    n = len(mcu.log)
    drv.canvas.clear()
    drv.canvas.draw_text(0, 0, 'Z')
    drv.show()
    assert len(mcu.log) > n
    chip = replay(mcu.log)
    expected = [bytes(f) for f in drv.canvas.framebuffers()]
    assert [bytes(r) for r in chip.gd] == expected


def test_bad_rotation(drvmod):
    with pytest.raises(Err):
        make(drvmod, 45)


def test_screen_update(drvmod):
    mcu, pr, drv = make(drvmod, 270, make_objs())
    for cb in mcu.cfg_cbs:
        cb()
    pr.handlers['klippy:ready']()
    assert pr.reactor.updated == [('timer', 0.)]
    assert drv.screen_update_event(10.) == 10.5
    chip = replay(mcu.log)
    expected = [bytes(f) for f in drv.canvas.framebuffers()]
    assert [bytes(r) for r in chip.gd] == expected
    assert sum(sum(r) for r in drv.canvas.phys) > 300


def test_fan_selection(drvmod):
    _, _, d1 = make(drvmod, 270, make_objs())
    _, _, d2 = make(drvmod, 270, make_objs(), {'fan': 'box'})
    d1.screen_update_event(0.)
    d2.screen_update_event(0.)
    assert d1.canvas.phys != d2.canvas.phys


def test_missing_objects(drvmod):
    mcu, pr, drv = make(drvmod, 270, {})
    for cb in mcu.cfg_cbs:
        cb()
    assert drv.screen_update_event(3.) == 3.5
    assert sum(sum(r) for r in drv.canvas.phys) > 100

    import json


class FakeResp:
    def __init__(self, doc):
        self.raw = json.dumps(doc).encode()

    def read(self):
        return self.raw

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def make_print_objs(state='printing', filename='a.gcode', total=3600.):
    o = make_objs()
    o['print_stats'] = Obj({'state': state, 'filename': filename,
                            'total_duration': total})
    o['heater_bed'] = Obj({'temperature': 25.0, 'target': 60.0})
    return o


def sync_drv(drvmod, objs, calls, est=7932.):
    mcu, pr, drv = make(drvmod, 270, objs)
    pr.reactor.monotonic = lambda: 1000.

    def http(fn):
        calls.append(fn)
        if isinstance(est, Exception):
            raise est
        return est
    drv._http_estimate = http
    drv._start_fetch = drv._fetch_worker
    return drv


def test_estimate_fetch_and_cache(drvmod):
    calls = []
    drv = sync_drv(drvmod, make_print_objs(), calls)
    d = drv.get_data(1.)
    assert d['estimate'] == 7932.
    assert d['print_state'] == 'printing'
    assert d['total_duration'] == 3600.
    assert d['bed_target'] == 60.
    assert d['now'] == 1.
    drv.get_data(2.)
    assert calls == ['a.gcode']


def test_estimate_failure_retry(drvmod):
    calls = []
    drv = sync_drv(drvmod, make_print_objs(), calls, est=OSError('x'))
    assert drv.get_data(1.)['estimate'] is None
    assert len(calls) == 1
    assert drv.get_data(2.)['estimate'] is None
    assert len(calls) == 1          # retry is not due yet
    drv.estimates['a.gcode'] = (None, 0.)
    drv.get_data(3.)
    assert len(calls) == 2          # retry time has passed


def test_estimate_not_active(drvmod):
    calls = []
    drv = sync_drv(drvmod, make_print_objs(state='standby'), calls)
    d = drv.get_data(1.)
    assert d['estimate'] is None
    assert d['print_state'] == 'standby'
    assert calls == []


def test_new_print_drops_cache(drvmod):
    calls = []
    drv = sync_drv(drvmod, make_print_objs(), calls)
    drv.estimates['a.gcode'] = (1000., 0.)
    assert drv.get_data(1.)['estimate'] == 7932.
    assert calls == ['a.gcode']


def test_no_print_stats(drvmod):
    calls = []
    objs = make_print_objs()
    del objs['print_stats']
    drv = sync_drv(drvmod, objs, calls)
    d = drv.get_data(1.)
    assert d['estimate'] is None and d['print_state'] is None
    assert calls == []
    drv.screen_update_event(1.)


@pytest.mark.parametrize("doc,expected", [
    ({'result': {'estimated_time': 7932}}, 7932.),
    ({'estimated_time': 100.5}, 100.5),
    ({'result': {'estimated_time': 0}}, None),
    ({'result': {}}, None)])
def test_http_estimate_parse(drvmod, monkeypatch, doc, expected):
    urls = []

    def fake(url, timeout=None):
        urls.append((url, timeout))
        return FakeResp(doc)
    monkeypatch.setattr(drvmod.urllib.request, 'urlopen', fake)
    mcu, pr, drv = make(drvmod, 270)
    assert drv._http_estimate('my dir/a b.gcode') == expected
    assert urls[0][0] == ('http://localhost:7125/server/files/metadata'
                          '?filename=my%20dir/a%20b.gcode')
    assert urls[0][1] == 2
    