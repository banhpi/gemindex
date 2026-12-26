#!/usr/bin/env python3
"""Regenerate build/icon.ico (Windows/Electron app icon) from static/favicon.ico."""
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "static" / "favicon.ico"
TARGET = ROOT / "build" / "icon.ico"
SIZES = [16, 24, 32, 48, 64, 128, 256]


def main():
    with Image.open(SOURCE) as ico:
        ico.size = max(ico.info.get("sizes", []))
        base = ico.convert("RGBA")

    frames = {}
    for size in SIZES:
        if size == base.width:
            frames[size] = base.copy()
        else:
            frames[size] = base.resize((size, size), Image.LANCZOS)

    TARGET.parent.mkdir(parents=True, exist_ok=True)
    frames[256].save(
        TARGET,
        format="ICO",
        sizes=[(size, size) for size in SIZES],
        append_images=[frames[size] for size in SIZES if size != 256],
    )
    print(f"wrote {TARGET} from {SOURCE}")


if __name__ == "__main__":
    main()
