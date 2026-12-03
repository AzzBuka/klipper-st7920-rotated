import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FONT_PATH = ROOT / 'ref' / 'klippy' / 'extras' / 'display' / 'font8x14.py'


def load_font():
    spec = importlib.util.spec_from_file_location('font8x14', str(FONT_PATH))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.VGA_FONT


def unpack_framebuffers(fbs):
    phys = []
    for py in range(64):
        fb = fbs[py % 32]
        base = 16 if py >= 32 else 0
        row = bytearray()
        for bx in range(16):
            b = fb[base + bx]
            row.extend((b >> (7 - i)) & 1 for i in range(8))
        phys.append(row)
    return phys