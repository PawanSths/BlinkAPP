# PyInstaller spec — build with:  pyinstaller --noconfirm blink_monitor.spec
# Produces a one-folder app in dist/BlinkMonitor (faster start-up than one-file, fewer AV false positives).

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

datas = [("models/face_landmarker.task", "models")]
datas += collect_data_files("mediapipe", excludes=["**/test/**", "**/testdata/**"])
binaries = collect_dynamic_libs("mediapipe")

a = Analysis(
    ["src/main.py"],
    pathex=["src"],
    binaries=binaries,
    datas=datas,
    hiddenimports=[],
    excludes=[
        # never used; MediaPipe's audio helpers are blocked at runtime (no microphone code is loaded)
        "sounddevice", "_sounddevice",
        "tkinter", "IPython", "pytest", "jax", "torch", "tensorflow",
        "PySide6.QtWebEngineCore", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.Qt3DCore",
        "matplotlib.backends.backend_qtagg", "matplotlib.backends.backend_qt5agg", "matplotlib.backends.backend_tkagg",
    ],
    noarchive=False,
)
# OpenCV's FFmpeg plugin (~40 MB) is only for video files; webcam capture uses DirectShow / Media Foundation.
a.binaries = [b for b in a.binaries if "opencv_videoio_ffmpeg" not in b[0]]
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="BlinkMonitor",
    icon="assets/icon.ico",
    console=False,
    upx=False,
    version=None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="BlinkMonitor")
