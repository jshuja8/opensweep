"""Generate the OpenSweep app icon (PNG for the window, ICO for the .exe).

    pip install pillow
    python packaging/make_icon.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
S = 1024  # draw large, then downsample for smooth edges


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def sparkle(draw, cx, cy, R, n=2.6, fill=(255, 255, 255, 255)):
    """Four-point 'sparkle' star: sharp tips, concave sides (a fattened astroid)."""
    import math
    pts = []
    for i in range(360):
        a = i / 360 * 2 * math.pi
        c, s = math.cos(a), math.sin(a)
        pts.append((cx + R * math.copysign(abs(c) ** n, c), cy + R * math.copysign(abs(s) ** n, s)))
    draw.polygon(pts, fill=fill)


def make() -> Image.Image:
    top, bottom = (52, 211, 153), (4, 120, 87)
    grad = Image.new("RGB", (S, S))
    gd = ImageDraw.Draw(grad)
    for y in range(S):
        gd.line([(0, y), (S, y)], fill=lerp(top, bottom, y / S))
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([40, 40, S - 40, S - 40], radius=220, fill=255)
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    img.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(img)
    sparkle(d, 440, 560, 300)
    sparkle(d, 730, 300, 130)
    d.ellipse([700, 640, 780, 720], fill=(255, 255, 255, 230))
    return img


def main():
    big = make()
    assets = ROOT / "opensweep" / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    big.resize((256, 256), Image.LANCZOS).save(assets / "icon-256.png")
    big.resize((32, 32), Image.LANCZOS).save(assets / "icon-32.png")
    big.resize((256, 256), Image.LANCZOS).save(
        ROOT / "packaging" / "opensweep.ico",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("icons written")


if __name__ == "__main__":
    main()
