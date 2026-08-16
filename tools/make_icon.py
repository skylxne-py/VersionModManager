"""Generate the application icon from the same glyph the UI uses.

Produces ``assets/icon.ico`` (multi-size, for the Windows exe and title bar) and
``assets/icon.png`` (256px, for Linux desktop entries and macOS).

Run: python tools/make_icon.py
"""

from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt  # noqa: E402
from PyQt6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPainterPath  # noqa: E402
from PyQt6.QtSvg import QSvgRenderer  # noqa: E402

from vmm.ui import icons, theme  # noqa: E402

SIZES = [16, 24, 32, 48, 64, 128, 256]
BACKGROUND = theme.C["accent"]
GLYPH = "#0b1020"


def render(size: int) -> QImage:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)

    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    path = QPainterPath()
    path.addRoundedRect(0, 0, size, size, size * 0.22, size * 0.22)
    painter.fillPath(path, QColor(BACKGROUND))

    inset = size * 0.19
    renderer = QSvgRenderer(
        QByteArray(icons.svg_markup("layers", GLYPH, stroke=1.9).encode("utf-8")))
    renderer.render(painter, QRectF(inset, inset, size - inset * 2, size - inset * 2))
    painter.end()
    return image


def png_bytes(image: QImage) -> bytes:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data())


def pack_ico(images: dict[int, bytes]) -> bytes:
    """Build an .ico whose entries are PNG payloads (supported since Vista)."""
    count = len(images)
    header = struct.pack("<HHH", 0, 1, count)          # reserved, type=icon, count
    offset = 6 + 16 * count

    entries, payloads = b"", b""
    for size in sorted(images):
        data = images[size]
        entries += struct.pack(
            "<BBBBHHII",
            size if size < 256 else 0,                  # width  (0 means 256)
            size if size < 256 else 0,                  # height
            0,                                          # palette size
            0,                                          # reserved
            1,                                          # colour planes
            32,                                         # bits per pixel
            len(data),
            offset,
        )
        payloads += data
        offset += len(data)
    return header + entries + payloads


_app = None    # QPainter/QImage need a live application object


def main() -> int:
    global _app
    _app = QGuiApplication(sys.argv)

    assets = ROOT / "assets"
    assets.mkdir(exist_ok=True)

    rendered = {size: png_bytes(render(size)) for size in SIZES}

    ico = assets / "icon.ico"
    ico.write_bytes(pack_ico(rendered))
    print(f"wrote {ico}  ({ico.stat().st_size:,} bytes, {len(SIZES)} sizes)")

    png = assets / "icon.png"
    png.write_bytes(rendered[256])
    print(f"wrote {png}  ({png.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
