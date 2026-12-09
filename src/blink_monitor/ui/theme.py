"""Colours and the application stylesheet (calm, light productivity look)."""

BG = "#F4F6F9"
SURFACE = "#FFFFFF"
BORDER = "#E2E7EE"
TEXT = "#18212F"
MUTED = "#667085"
ACCENT = "#2563EB"  # complete blinks / primary actions
ACCENT_SOFT = "#E8F0FE"
INCOMPLETE = "#D97706"  # incomplete blinks (blue/orange pair is colour-blind friendly)
UNCERTAIN = "#98A2B3"
OK = "#15803D"
WARN = "#B45309"
DANGER = "#C2410C"
CAMERA_ON = "#DC2626"

_STYLESHEET = f"""
QWidget {{
    font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif;
    font-size: 10pt;
    color: {TEXT};
}}
QMainWindow, QWidget#Page, QStackedWidget, QScrollArea, QWidget#ScrollBody {{ background: {BG}; }}
QWidget#Sidebar {{ background: {SURFACE}; border-right: 1px solid {BORDER}; }}
QLabel#AppTitle {{ font-size: 13pt; font-weight: 600; }}
QLabel#PageTitle {{ font-size: 17pt; font-weight: 600; }}
QLabel#Muted, QLabel.muted {{ color: {MUTED}; }}
QLabel#SectionTitle {{ font-size: 11pt; font-weight: 600; }}
QPushButton#Nav {{
    text-align: left; padding: 9px 14px; border: none; border-radius: 8px;
    background: transparent; color: {TEXT}; font-size: 10.5pt;
}}
QPushButton#Nav:hover {{ background: {BG}; }}
QPushButton#Nav:checked {{ background: {ACCENT_SOFT}; color: {ACCENT}; font-weight: 600; }}
QFrame#Card {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 12px; }}
QPushButton {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 8px; padding: 7px 14px;
}}
QPushButton:hover {{ border-color: #C5CED9; background: #FAFBFC; }}
QPushButton:disabled {{ color: #A0A8B5; }}
QPushButton#Primary {{ background: {ACCENT}; color: white; border: 1px solid {ACCENT}; font-weight: 600; }}
QPushButton#Primary:hover {{ background: #1D4ED8; }}
QPushButton#Primary:disabled {{ background: #A9C0F5; border-color: #A9C0F5; }}
QPushButton#Danger {{ color: {DANGER}; }}
QFrame#Banner {{ border-radius: 10px; }}
QProgressBar {{ border: none; background: {BORDER}; border-radius: 4px; height: 8px; text-align: center; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 4px; }}
QTableWidget {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 10px; gridline-color: {BORDER}; }}
QHeaderView::section {{ background: {BG}; border: none; border-bottom: 1px solid {BORDER}; padding: 6px; color: {MUTED}; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid #B8C2CF; border-radius: 4px; background: {SURFACE}; }}
QCheckBox::indicator:hover {{ border-color: {ACCENT}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; image: url("@CHECK@"); }}
"""


def stylesheet(check_image: str = "") -> str:
    """Return the stylesheet; ``check_image`` is a PNG path for the checkbox tick."""
    return _STYLESHEET.replace("@CHECK@", check_image.replace("\\", "/"))


def light_palette():
    """Fixed light palette so Windows dark mode doesn't produce dark inputs on light cards."""
    from PySide6.QtGui import QColor, QPalette

    pal = QPalette()
    R = QPalette.ColorRole
    for role, color in ((R.Window, BG), (R.Base, SURFACE), (R.AlternateBase, BG), (R.Button, SURFACE),
                        (R.Text, TEXT), (R.WindowText, TEXT), (R.ButtonText, TEXT), (R.ToolTipBase, SURFACE),
                        (R.ToolTipText, TEXT), (R.PlaceholderText, MUTED), (R.Highlight, ACCENT),
                        (R.HighlightedText, "#FFFFFF"), (R.Link, ACCENT)):
        pal.setColor(role, QColor(color))
    pal.setColor(QPalette.ColorGroup.Disabled, R.Text, QColor("#A0A8B5"))
    pal.setColor(QPalette.ColorGroup.Disabled, R.ButtonText, QColor("#A0A8B5"))
    return pal
