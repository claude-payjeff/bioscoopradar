"""Draw the home-screen icons (the same film strip as the favicon in index.html).

  assets/icons/icon-192.png, icon-512.png   rounded amber square, for browsers and Android
  assets/icons/maskable-512.png             full amber square, strip within the centre 80 %
                                            (Android cuts its own shape out of it)
  assets/icons/apple-touch-icon.png         180 px full square for iPhone and iPad (iOS rounds it)

Only needed when the logo changes: python tools/make_icons.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "icons"
AMBER = (245, 158, 11, 255)      # #f59e0b
INK = (9, 9, 11, 255)            # #09090b
SUPER = 4                        # draw large, then shrink: smooth edges

# The favicon's strokes on its 32 x 32 grid, centred on (16, 16).
STROKES = [((10, 7), (10, 25)), ((22, 7), (22, 25)), ((6, 11), (10, 11)), ((22, 11), (26, 11)),
           ((6, 16), (26, 16)), ((6, 21), (10, 21)), ((22, 21), (26, 21))]
STROKE = 2.4


def icon(size: int, rounded: bool, glyph_scale: float) -> Image.Image:
    big = size * SUPER
    unit = big / 32
    im = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if rounded:
        d.rounded_rectangle((0, 0, big - 1, big - 1), radius=round(8 * unit), fill=AMBER)
    else:
        d.rectangle((0, 0, big - 1, big - 1), fill=AMBER)
    width = STROKE * unit * glyph_scale

    def at(x, y):
        return (big / 2 + (x - 16) * unit * glyph_scale, big / 2 + (y - 16) * unit * glyph_scale)

    h = width / 2
    for a, b in STROKES:                             # all straight across or down
        (x1, y1), (x2, y2) = at(*a), at(*b)
        d.rectangle((min(x1, x2) - (h if x1 == x2 else 0), min(y1, y2) - (h if y1 == y2 else 0),
                     max(x1, x2) + (h if x1 == x2 else 0), max(y1, y2) + (h if y1 == y2 else 0)), fill=INK)
        for x, y in ((x1, y1), (x2, y2)):           # round line ends, as in the SVG
            d.ellipse((x - h, y - h, x + h, y + h), fill=INK)
    return im.resize((size, size), Image.LANCZOS)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    icon(192, True, 1.0).save(OUT / "icon-192.png", optimize=True)
    icon(512, True, 1.0).save(OUT / "icon-512.png", optimize=True)
    icon(512, False, 0.8).save(OUT / "maskable-512.png", optimize=True)
    icon(180, False, 1.0).convert("RGB").save(OUT / "apple-touch-icon.png", optimize=True)
    print("Icons written to", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
