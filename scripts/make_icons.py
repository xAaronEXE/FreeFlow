"""Generate the FreeFlow app and tray icons (PNG + ICO) with Pillow."""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "desktop" / "assets"


def rounded_rect(draw, box, radius, fill):
    draw.rounded_rectangle(box, radius=radius, fill=fill)


def make_icon(size: int = 512) -> Image.Image:
    s = 4  # supersample
    n = size * s
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # Background: rounded square with a soft diagonal blue gradient.
    bg = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    grad = Image.new("RGBA", (n, n))
    top = (96, 148, 255)
    bottom = (67, 96, 255)
    gp = grad.load()
    for y in range(n):
        t = y / max(1, n - 1)
        r = int(top[0] + (bottom[0] - top[0]) * t)
        g = int(top[1] + (bottom[1] - top[1]) * t)
        b = int(top[2] + (bottom[2] - top[2]) * t)
        for x in range(n):
            gp[x, y] = (r, g, b, 255)
    mask = Image.new("L", (n, n), 0)
    md = ImageDraw.Draw(mask)
    pad = int(n * 0.055)
    md.rounded_rectangle((pad, pad, n - pad, n - pad), radius=int(n * 0.235), fill=255)
    bg.paste(grad, (0, 0), mask)
    img = bg
    d = ImageDraw.Draw(img)

    # Five white voice bars, like a small waveform.
    cx, cy = n / 2, n / 2
    heights = [0.17, 0.30, 0.44, 0.27, 0.15]
    bar_w = n * 0.070
    gap = n * 0.047
    total = len(heights) * bar_w + (len(heights) - 1) * gap
    x0 = cx - total / 2
    for i, hfrac in enumerate(heights):
        h = n * hfrac
        left = x0 + i * (bar_w + gap)
        top_y = cy - h / 2
        d.rounded_rectangle((left, top_y, left + bar_w, top_y + h), radius=bar_w / 2, fill=(255, 255, 255, 255))

    # Soft inner highlight ring.
    d.rounded_rectangle((pad, pad, n - pad, n - pad), radius=int(n * 0.235),
                        outline=(255, 255, 255, 46), width=max(1, int(n * 0.012)))
    return img.resize((size, size), Image.LANCZOS)


def make_tray() -> Image.Image:
    """A small monochrome-friendly tray icon: white bars on transparent."""
    n = 64 * 4
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    heights = [0.34, 0.62, 0.86, 0.58, 0.32]
    bar_w = n * 0.105
    gap = n * 0.072
    total = len(heights) * bar_w + (len(heights) - 1) * gap
    x0 = n / 2 - total / 2
    cy = n / 2
    for i, hfrac in enumerate(heights):
        h = n * hfrac
        left = x0 + i * (bar_w + gap)
        d.rounded_rectangle((left, cy - h / 2, left + bar_w, cy + h / 2), radius=bar_w / 2,
                            fill=(235, 242, 255, 255))
    return img.resize((64, 64), Image.LANCZOS).resize((32, 32), Image.LANCZOS)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    icon = make_icon(512)
    icon.save(OUT / "icon.png")
    icon.save(OUT / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    tray = make_tray()
    tray.save(OUT / "tray.png")
    # A larger tray variant for high-DPI displays.
    tray.resize((64, 64), Image.LANCZOS).save(OUT / "tray@2x.png")
    print("Wrote icons to", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
