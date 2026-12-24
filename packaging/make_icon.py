"""Draws backend/textcut/assets/fillers.ico: the logo on a black tile, so it shows on light and dark. Needs Pillow."""
from pathlib import Path

from PIL import Image, ImageDraw

TOP = [(413.6, 262), (1017.1, 262), (977.8, 446), (637.4, 446), (614.5, 558), (754, 558), (324.2, 682.7)]
BOTTOM = [(320.5, 714.5), (912.2, 544), (870.3, 741), (572.4, 741), (514.2, 1009), (254.2, 1009)]
OUT = Path(__file__).resolve().parents[1] / "backend" / "textcut" / "assets" / "fillers.ico"


def tile(size: int) -> Image.Image:
    n = size * 8
    im = Image.new("RGBA", (n, n))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, n - 1, n - 1), radius=n * 0.215, fill="#000")
    k = n / 1254 * (0.92 if size <= 32 else 0.8)  # a little larger where pixels are few
    for points, colour in ((TOP, "#FCF8F1"), (BOTTOM, "#FE3A0A")):
        d.polygon([(n / 2 + (x - 635.6) * k, n / 2 + (y - 635.5) * k) for x, y in points], fill=colour)
    return im.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    sizes = [256, 128, 64, 48, 40, 32, 24, 20, 16]
    images = [tile(s) for s in sizes]
    images[0].save(OUT, format="ICO", sizes=[(s, s) for s in sizes], append_images=images[1:])
    print(OUT)
