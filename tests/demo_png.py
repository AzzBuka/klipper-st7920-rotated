import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from PIL import Image
from rotated_canvas import RotatedCanvas, ROTATIONS
from helpers import load_font

out = Path(__file__).resolve().parent / 'out'
out.mkdir(exist_ok=True)
font = load_font()
DEG = b'\xf8'
for rot in ROTATIONS:
    c = RotatedCanvas(font, rot)
    if rot in (90, 270):
        c.draw_glyph(0, 0, 'extruder'); c.draw_text(4, 0, '%3d' % 205); c.draw_text(7, 0, DEG)
        c.draw_glyph(0, 1, 'bed'); c.draw_text(4, 1, '%3d' % 60); c.draw_text(7, 1, DEG)
        c.draw_glyph(0, 2, 'fan1'); c.draw_text(4, 2, '%3d%%' % 100)
        c.draw_glyph(0, 3, 'feedrate'); c.draw_text(4, 3, '%3d%%' % 100)
        c.draw_progress_bar(0, 5, 8, .6, '%d%%' % 60)
        c.draw_text(0, 7, 'Hello')
    else:
        c.draw_glyph(0, 0, 'extruder'); c.draw_text(4, 0, '%3d' % 205); c.draw_text(7, 0, DEG)
        c.draw_progress_bar(0, 2, 16, .6, '%d%%' % 60)
        c.draw_text(0, 3, 'Hello')
    img = Image.new('L', (128, 64))
    img.putdata([255 if v else 0 for row in c.phys for v in row])
    img.resize((512, 256), Image.NEAREST).save(str(out / ('rot%d.png' % rot)))
    print('saved', out / ('rot%d.png' % rot))