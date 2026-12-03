import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from PIL import Image
from rotated_canvas import RotatedCanvas
from screen_layout import ScreenLayout
from helpers import load_font

out = Path(__file__).resolve().parent / 'out'
out.mkdir(exist_ok=True)
font = load_font()
data = {'ext': 205.4, 'bed': 60.2, 'bed_target': 60., 'fan': 1.0,
        'flow': .95, 'progress': .6, 'message': 'Printing benchy hull',
        'print_state': 'printing', 'total_duration': 3725.,
        'estimate': 7932.}
for rot in (270, 0, 180, 90):
    c = RotatedCanvas(font, rot)
    lay = ScreenLayout()
    frames = []
    for i in range(4):
        data['now'] = i * 5.
        lay.render(c, data)
        img = Image.new('L', (128, 64))
        img.putdata([255 if v else 0 for row in c.phys for v in row])
        frames.append(img.resize((256, 128), Image.NEAREST))
    sheet = Image.new('L', (266 * 4, 128), 128)
    for i, f in enumerate(frames):
        sheet.paste(f, (i * 266, 0))
    p = out / ('layout_rot%d.png' % rot)
    sheet.save(str(p))
    print('saved', p)