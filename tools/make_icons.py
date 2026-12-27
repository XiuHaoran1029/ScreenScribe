from PIL import Image, ImageDraw
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"; ASSETS.mkdir(exist_ok=True)
S = 4  # supersample

def save_icon_img():
    size = 256 * S
    bg = (201, 84, 54, 255)       # 朱砂
    cream = (247, 238, 220, 255)
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    r = int(size * 0.215)
    d.rounded_rectangle([0, 0, size - 1, size - 1], radius=r, fill=bg)
    # 轻微内描边，增加质感
    inset = int(size * 0.018)
    d.rounded_rectangle([inset, inset, size - inset - 1, size - inset - 1], radius=r - inset, outline=(255, 236, 214, 48), width=int(size * 0.012))
    bars = [0.24, 0.40, 0.58, 0.36, 0.26]
    bw = size * 0.092
    gap = size * 0.062
    total = len(bars) * bw + (len(bars) - 1) * gap
    x = (size - total) / 2
    cy = size * 0.5
    for hfrac in bars:
        h = size * hfrac
        y0 = cy - h / 2; y1 = cy + h / 2
        d.rounded_rectangle([x, y0, x + bw, y1], radius=bw / 2, fill=cream)
        x += bw + gap
    out256 = img.resize((256, 256), Image.LANCZOS)
    out256.save(ASSETS / "app.png")
    img.resize((512, 512), Image.LANCZOS).save(ASSETS / "app_512.png")
    out256.save(ASSETS / "app.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])

def draw_polyline_icon(name, size, points, color, width, bg=None, arc=False):
    big = 24 * S
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    pts = [(x * S, y * S) for x, y in points]
    d.line(pts, fill=color, width=int(width * S), joint="curve")
    for x, y in (pts[0], pts[-1]):
        rr = width * S / 2
        d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=color)
    img = img.resize((size, size), Image.LANCZOS)
    img.save(ASSETS / name)

save_icon_img()
CREAM = (242, 236, 221, 255)
DARK = (96, 99, 90, 255)
draw_polyline_icon("chevron_down_light.png", 24, [(6.5, 9.2), (12, 14.8), (17.5, 9.2)], CREAM, 2.0)
draw_polyline_icon("chevron_down_dark.png", 24, [(6.5, 9.2), (12, 14.8), (17.5, 9.2)], DARK, 2.0)
draw_polyline_icon("check_light.png", 24, [(5.2, 12.4), (9.8, 17.0), (18.8, 7.4)], (247, 238, 220, 255), 2.6)

# refresh icon
big = 24 * S
img = Image.new("RGBA", (big, big), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
bb = [4.5 * S, 4.5 * S, 19.5 * S, 19.5 * S]
d.arc(bb, start=35, end=315, fill=CREAM, width=int(2.0 * S))
# arrowhead at end angle 315 deg (clockwise from 3 o'clock in PIL)
import math
cx = cy = 12 * S; rad = 7.5 * S; ang = math.radians(315)
ex = cx + rad * math.cos(ang); ey = cy + rad * math.sin(ang)
for dx, dy in [(-3.3 * S, -0.6 * S), (0.8 * S, 3.4 * S)]:
    pass
d.line([(ex - 3.4 * S, ey - 1.2 * S), (ex, ey), (ex + 0.6 * S, ey - 3.8 * S)], fill=CREAM, width=int(2.0 * S), joint="curve")
img.resize((24, 24), Image.LANCZOS).save(ASSETS / "refresh_light.png")
print("assets:", sorted(p.name for p in ASSETS.iterdir()))
