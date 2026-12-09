"""Download the MediaPipe Face Landmarker model from Google's official model storage.

Usage: python scripts/download_model.py
"""

from __future__ import annotations

import hashlib
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from blink_monitor.config import MODEL_FILENAME, MODEL_URL  # noqa: E402

# SHA-256 of float16/1/face_landmarker.task as downloaded on 2026-12-09.
EXPECTED_SHA256 = "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    target = ROOT / "models" / MODEL_FILENAME
    target.parent.mkdir(exist_ok=True)
    if target.is_file() and sha256(target) == EXPECTED_SHA256:
        print(f"Model already present: {target}")
        return 0
    print(f"Downloading {MODEL_URL}")
    tmp = target.with_suffix(".part")
    urllib.request.urlretrieve(MODEL_URL, tmp)
    digest = sha256(tmp)
    if digest != EXPECTED_SHA256:
        print(f"WARNING: checksum differs from the tested model ({digest}).\n"
              "Google may have published an update. The file was kept, but please re-run the tests.")
    tmp.replace(target)
    print(f"Saved {target} ({target.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
