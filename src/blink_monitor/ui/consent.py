"""One-time camera consent dialog. The camera is never opened before the user agrees."""

from __future__ import annotations

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QVBoxLayout

from .icons import app_icon

CONSENT_TEXT = """
<h3>Allow Blink Monitor to use your webcam?</h3>
<p>To estimate your blinks, Blink Monitor analyses your webcam image <b>on this computer only</b>.</p>
<ul>
<li>No video or photos are recorded, saved or uploaded.</li>
<li>The microphone is never used.</li>
<li>Only numbers (blink counts, timings, calibration values) are stored locally, and you can delete them at any time in Settings.</li>
<li>While the camera is in use, the tray icon shows a red dot and Windows shows its own camera indicator.</li>
<li>You can pause or stop monitoring at any time from the window or the tray menu.</li>
</ul>
<p style="color:#667085">Blink counts are estimates and are not a medical measurement.</p>
"""


class ConsentDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Camera permission")
        self.setWindowIcon(app_icon())
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)
        text = QLabel(CONSENT_TEXT)
        text.setWordWrap(True)
        lay.addWidget(text)
        buttons = QDialogButtonBox()
        allow = buttons.addButton("Allow camera", QDialogButtonBox.ButtonRole.AcceptRole)
        allow.setObjectName("Primary")
        buttons.addButton("Not now", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
