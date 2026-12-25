"""Assemble the FreeFlow app, installer and tray icons from the brand exports.

The master artwork lives in ``brand/logo/freeflow-mark.svg``. The crisp PNG
exports in ``brand/icons/`` (16-1024 px) are rendered from it; this script packs
them into the Windows assets used by Electron and electron-builder:

    desktop/assets/icon.png    512 px app/window icon
    desktop/assets/icon.ico    multi-size Windows icon (16-256 px)
    desktop/assets/tray.png    tray fallback (non-Windows)
    desktop/assets/tray@2x.png
    desktop/assets/brand-mark.svg   Hub sidebar mark, copied from the master SVG
    desktop/assets/fonts/      Sora display font + OFL license for the Hub
"""

from __future__ import annotations

import io
import shutil
import struct
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
BRAND_ICONS = ROOT / "brand" / "icons"
BRAND_FONTS = ROOT / "brand" / "fonts"
BRAND_MARK = ROOT / "brand" / "logo" / "freeflow-mark.svg"
OUT = ROOT / "desktop" / "assets"

ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def load_icon(size: int) -> Image.Image:
    path = BRAND_ICONS / f"icon-{size}.png"
    if not path.exists():
        raise SystemExit(f"Missing brand icon export: {path}")
    image = Image.open(path).convert("RGBA")
    if image.size != (size, size):
        image = image.resize((size, size), Image.LANCZOS)
    return image


def write_ico(path: Path, images: list[Image.Image]) -> None:
    """Write a PNG-compressed ICO (Windows Vista+) with one crisp image per size."""
    header = struct.pack("<HHH", 0, 1, len(images))
    entries: list[bytes] = []
    blobs: list[bytes] = []
    offset = 6 + 16 * len(images)
    for image in images:
        buffer = io.BytesIO()
        image.save(buffer, format="PNG", optimize=True)
        data = buffer.getvalue()
        width, height = image.size
        entries.append(struct.pack(
            "<BBBBHHII",
            0 if width >= 256 else width,
            0 if height >= 256 else height,
            0, 0, 1, 32, len(data), offset,
        ))
        blobs.append(data)
        offset += len(data)
    path.write_bytes(header + b"".join(entries) + b"".join(blobs))


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    load_icon(512).save(OUT / "icon.png")
    write_ico(OUT / "icon.ico", [load_icon(size) for size in ICO_SIZES])
    load_icon(32).save(OUT / "tray.png")
    load_icon(64).save(OUT / "tray@2x.png")

    if not BRAND_MARK.exists():
        raise SystemExit(f"Missing brand mark: {BRAND_MARK}")
    shutil.copyfile(BRAND_MARK, OUT / "brand-mark.svg")

    fonts_out = OUT / "fonts"
    fonts_out.mkdir(parents=True, exist_ok=True)
    for name in ("Sora-Variable.ttf", "OFL.txt"):
        source = BRAND_FONTS / name
        if not source.exists():
            raise SystemExit(f"Missing brand font file: {source}")
        shutil.copyfile(source, fonts_out / name)
    print("Wrote brand icons to", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
