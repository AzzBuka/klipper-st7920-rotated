import random
import pytest
from rotated_canvas import (RotatedCanvas, GLYPHS, ROTATIONS, pack_physical,
                            CELL_W, CELL_H)
from helpers import load_font, unpack_framebuffers

FONT = load_font()


def expect(rot, x, y):
    # independent formulas, logical -> physical
    if rot == 0:
        return x, y
    if rot == 90:
        return 127 - y, x
    if rot == 180:
        return 127 - x, 63 - y
    return y, 63 - x


@pytest.mark.parametrize("rot", ROTATIONS)
def test_mapping_is_bijection(rot):
    c = RotatedCanvas(FONT, rot)
    seen = set()
    for x in range(c.width):
        for y in range(c.height):
            px, py = c.to_physical(x, y)
            assert 0 <= px < 128 and 0 <= py < 64
            seen.add((px, py))
    assert len(seen) == c.width * c.height == 8192


def test_dimensions():
    assert (RotatedCanvas(FONT, 0).cols, RotatedCanvas(FONT, 0).rows) == (16, 4)
    assert (RotatedCanvas(FONT, 180).cols, RotatedCanvas(FONT, 180).rows) == (16, 4)
    assert (RotatedCanvas(FONT, 90).cols, RotatedCanvas(FONT, 90).rows) == (8, 8)
    assert (RotatedCanvas(FONT, 270).cols, RotatedCanvas(FONT, 270).rows) == (8, 8)


CORNERS = {
    0: {(0, 0): (0, 0), (127, 63): (127, 63)},
    90: {(0, 0): (127, 0), (63, 0): (127, 63),
         (0, 127): (0, 0), (63, 127): (0, 63)},
    180: {(0, 0): (127, 63), (127, 63): (0, 0)},
    270: {(0, 0): (0, 63), (63, 0): (0, 0),
          (0, 127): (127, 63), (63, 127): (127, 0)},
}


@pytest.mark.parametrize("rot", ROTATIONS)
def test_corners(rot):
    c = RotatedCanvas(FONT, rot)
    for src, dst in CORNERS[rot].items():
        assert c.to_physical(*src) == dst


def test_pack_positions():
    def one(px, py):
        phys = [bytearray(128) for _ in range(64)]
        phys[py][px] = 1
        return pack_physical(phys)
    assert one(0, 0)[0][0] == 0x80
    assert one(127, 0)[0][15] == 0x01
    assert one(0, 32)[0][16] == 0x80
    assert one(127, 63)[31][31] == 0x01
    assert one(8, 5)[5][1] == 0x80


def test_pack_roundtrip():
    rnd = random.Random(1)
    phys = [bytearray(rnd.randint(0, 1) for _ in range(128))
            for _ in range(64)]
    assert unpack_framebuffers(pack_physical(phys)) == phys


def test_text_rot0_matches_font():
    c = RotatedCanvas(FONT, 0)
    c.draw_text(2, 1, 'A')
    for dy in range(16):
        for dx in range(8):
            bit = 1 if FONT[ord('A')][dy] & (0x80 >> dx) else 0
            assert c.phys[CELL_H + dy][2 * CELL_W + dx] == bit


@pytest.mark.parametrize("rot", (90, 180, 270))
def test_text_rotated(rot):
    c = RotatedCanvas(FONT, rot)
    c.draw_text(1, 2, 'A')
    total = 0
    for dy in range(16):
        for dx in range(8):
            bit = 1 if FONT[ord('A')][dy] & (0x80 >> dx) else 0
            px, py = expect(rot, 8 + dx, 32 + dy)
            assert c.phys[py][px] == bit
            total += bit
    assert sum(sum(r) for r in c.phys) == total


@pytest.mark.parametrize("value", (0., .5, 1., 2., -1.))
def test_progress_bar(value):
    c = RotatedCanvas(FONT, 0)
    c.draw_progress_bar(0, 0, 8, value)
    w = 64
    v = min(1., max(0., value))
    fill = int((w - 2) * v + .5)
    assert sum(sum(r) for r in c.phys) == 2 * w + 14 * (2 + fill)


def test_glyphs():
    assert all(len(l) == 16 and len(r) == 16 for l, r in GLYPHS.values())
    assert GLYPHS['extruder'][0][2] == 0x3f
    assert GLYPHS['extruder'][1][2] == 0xfc


def test_clipping_and_clear():
    c = RotatedCanvas(FONT, 90)
    c.set_pixel(-1, 0)
    c.set_pixel(64, 0)
    c.draw_text(6, 7, 'ABCDEFGH')
    c.draw_glyph(7, 7, 'fan1')
    c.clear()
    assert sum(sum(r) for r in c.phys) == 0

def test_progress_label_xor():
    text_px = sum(bin(b).count('1') for ch in '50%' for b in FONT[ord(ch)])
    for ch in '50%':
        assert FONT[ord(ch)][0] == 0 and FONT[ord(ch)][15] == 0
    c = RotatedCanvas(FONT, 0)
    c.draw_progress_bar(0, 0, 8, 0., '50%')
    assert sum(sum(r) for r in c.phys) == 128 + 14 * 2 + text_px
    c = RotatedCanvas(FONT, 0)
    c.draw_progress_bar(0, 0, 8, 1., '50%')
    assert sum(sum(r) for r in c.phys) == 128 + 14 * 64 - text_px