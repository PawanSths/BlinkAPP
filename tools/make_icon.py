"""Render assets/icon.png and assets/icon.ico from the same drawing code the app uses."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from PIL import Image  # noqa: E402  (Pillow is installed as a MediaPipe/matplotlib dependency)
from PySide6.QtGui import QGuiApplication  # noqa: E402

from blink_monitor.ui.icons import eye_pixmap  # noqa: E402


def main() -> None:
    app = QGuiApplication([])  # noqa: F841 - required for QPixmap
    assets = ROOT / "assets"
    assets.mkdir(exist_ok=True)
    png = assets / "icon.png"
    eye_pixmap(256).save(str(png), "PNG")
    Image.open(png).save(assets / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print(f"Wrote {png} and {assets / 'icon.ico'}")


if __name__ == "__main__":
    main()
