import pytest
from rotated_canvas import RotatedCanvas
from screen_layout import (ScreenLayout, fmt_temp, fmt_percent, fmt_hm,
                           time_text, fan_glyph, bed_glyph, scroll_window)
from helpers import load_font

FONT = load_font()
DATA = {'ext': 205.4, 'bed': 60.0, 'bed_target': 60.0, 'fan': 1.0,
        'flow': .95, 'progress': .6, 'message': 'Hi',
        'print_state': 'printing', 'total_duration': 3600.,
        'estimate': 7200., 'now': 0.}


def row_pixels(c, row):
    n = 0
    for y in range(row * 16, (row + 1) * 16):
        for x in range(c.width):
            px, py = c.to_physical(x, y)
            n += c.phys[py][px]
    return n


def snapshot(c):
    return [bytes(r) for r in c.phys]


def test_fmt():
    assert fmt_temp(205.4) == '205'
    assert fmt_temp(60.0) == ' 60'
    assert fmt_temp(None) == '---'
    assert fmt_percent(1.0) == '100%'
    assert fmt_percent(.5) == ' 50%'
    assert fmt_percent(0.) == '  0%'
    assert fmt_percent(None) == ' --%'


def test_scroll_window():
    assert scroll_window('Hi', 8, 5) == 'Hi'
    m = 'ABCDEFGHIJ'
    assert scroll_window(m, 8, 0) == 'ABCDEFGH'
    assert scroll_window(m, 8, 1) == 'BCDEFGHI'
    assert scroll_window(m, 8, 5) == 'FGHIJ   '
    assert scroll_window(m, 8, 13) == 'ABCDEFGH'


def test_fmt_hm():
    assert fmt_hm(None) == '--h--m'
    assert fmt_hm(0) == '00h00m'
    assert fmt_hm(7932) == '02h12m'
    assert fmt_hm(8000) == '02h13m'
    assert fmt_hm(-5) == '00h00m'
    assert fmt_hm(360000) == '99h59m'


def test_time_text():
    assert time_text({}) == '--h --m'
    assert time_text({'print_state': 'standby'}) == '--h --m'
    d = {'print_state': 'printing', 'total_duration': 3600.,
         'estimate': 7200., 'now': 0.}
    assert time_text(d) == 'P 01h00m'
    assert time_text(dict(d, now=4.9)) == 'P 01h00m'
    assert time_text(dict(d, now=5.)) == 'E 01h00m'
    assert time_text(dict(d, now=10.)) == 'P 01h00m'
    assert time_text(dict(d, now=5., estimate=None)) == 'E --h--m'
    assert time_text(dict(d, now=5., estimate=100.)) == 'E 00h00m'
    assert time_text(dict(d, now=5., print_state='paused')) == 'E 01h00m'
    assert all(len(time_text(dict(d, now=t))) == 8 for t in (0., 5.))


def test_fan_glyph():
    assert fan_glyph(None, 0) == 'fan1'
    assert fan_glyph(None, 1) == 'fan1'
    assert fan_glyph(0., 1) == 'fan1'
    assert fan_glyph(.004, 1) == 'fan1'
    assert fan_glyph(.5, 0) == 'fan1'
    assert fan_glyph(.5, 1) == 'fan2'


def test_bed_glyph():
    assert bed_glyph(25., 0., 0) == 'bed'
    assert bed_glyph(25., 60., 0) == 'bed_heat1'
    assert bed_glyph(25., 60., 1) == 'bed_heat2'
    assert bed_glyph(55., 0., 0) == 'bed_heat1'
    assert bed_glyph(50., 0., 0) == 'bed'
    assert bed_glyph(None, None, 0) == 'bed'
    assert bed_glyph(None, 60., 0) == 'bed_heat1'


@pytest.mark.parametrize("rot", (90, 270))
def test_rows_8x8(rot):
    c = RotatedCanvas(FONT, rot)
    ScreenLayout().render(c, DATA)
    for r in (0, 1, 2, 3, 5, 6, 7):
        assert row_pixels(c, r) > 0
    assert row_pixels(c, 4) == 0


@pytest.mark.parametrize("rot", (0, 180))
def test_rows_16x4(rot):
    c = RotatedCanvas(FONT, rot)
    ScreenLayout().render(c, DATA)
    for r in range(4):
        assert row_pixels(c, r) > 0


def test_animation_changes_frames():
    c = RotatedCanvas(FONT, 270)
    lay = ScreenLayout()
    lay.render(c, dict(DATA, fan=1.0))
    a = snapshot(c)
    lay.render(c, dict(DATA, fan=1.0))
    assert snapshot(c) != a


def test_static_when_idle():
    c = RotatedCanvas(FONT, 270)
    lay = ScreenLayout()
    d = dict(DATA, fan=0., bed=30., bed_target=0.)
    lay.render(c, d)
    a = snapshot(c)
    lay.render(c, d)
    assert snapshot(c) == a


def test_message_resets_tick():
    c = RotatedCanvas(FONT, 90)
    lay = ScreenLayout()
    d = dict(DATA, message='ABCDEFGHIJKL')
    lay.render(c, d)
    lay.render(c, d)
    assert lay.tick == 2
    d['message'] = 'NEW MESSAGE LONG'
    lay.render(c, d)
    assert lay.tick == 1
    assert lay.frame == 3


@pytest.mark.parametrize("rot", (0, 90))
def test_none_data(rot):
    c = RotatedCanvas(FONT, rot)
    ScreenLayout().render(c, {})
    assert sum(sum(r) for r in c.phys) > 0