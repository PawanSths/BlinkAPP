"""Application bootstrap: logging, single instance, controller, UI, tray and Windows events."""

from __future__ import annotations

import argparse
import logging
import sys
from logging.handlers import RotatingFileHandler

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from . import APP_ID, APP_NAME, __version__
from .config import Settings, data_dir, log_dir, model_path
from .monitoring.controller import MonitorController
from .system import startup
from .system.power_events import SystemEventFilter
from .system.single_instance import SingleInstance
from .ui import theme
from .ui.consent import ConsentDialog
from .ui.debug_window import DebugWindow
from .ui.icons import app_icon, write_check_image
from .ui.main_window import MainWindow
from .ui.tray import Tray

log = logging.getLogger("blink_monitor")


def _setup_logging() -> None:
    handler = RotatingFileHandler(log_dir() / "blink_monitor.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    if sys.stderr is not None:
        root.addHandler(logging.StreamHandler())


def _set_app_user_model_id() -> None:
    # Gives the app its own taskbar identity/icon and notification source name.
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"{APP_ID}.App")
    except Exception:
        pass


class BlinkMonitorApp:
    def __init__(self, argv: list[str]):
        parser = argparse.ArgumentParser(prog=APP_ID)
        parser.add_argument("--startup", action="store_true", help="launched by Windows at sign-in")
        parser.add_argument("--minimized", action="store_true")
        self.args, _ = parser.parse_known_args(argv[1:])

        _set_app_user_model_id()
        self.qapp = QApplication(argv)
        self.qapp.setApplicationName(APP_NAME)
        self.qapp.setApplicationVersion(__version__)
        self.qapp.setWindowIcon(app_icon())
        self.qapp.setStyle("Fusion")
        self.qapp.setPalette(theme.light_palette())
        try:
            check = write_check_image(data_dir() / "check.png")
        except OSError:
            check = ""
        self.qapp.setStyleSheet(theme.stylesheet(check))
        self.qapp.setQuitOnLastWindowClosed(False)

        self.instance = SingleInstance()
        self.already_running = self.instance.notify_existing()
        if self.already_running:
            return
        self.instance.listen()

        self.settings = Settings.load()
        self._sync_startup_setting()
        if not model_path().is_file():
            QMessageBox.critical(None, APP_NAME, f"The face model is missing:\n{model_path()}\n\n"
                                                 "Run scripts\\setup_dev.ps1 (or reinstall) to download it.")
        self.controller = MonitorController(self.settings)
        self.window = MainWindow(self.controller, self.request_consent)
        self.debug_window: DebugWindow | None = None
        self.tray = Tray(self.controller, self.window, self.window.start_monitoring, self.quit, self.open_debug)
        self.tray.show()
        self.window.settings_page.open_debug.connect(self.open_debug)
        self.window.close_requested.connect(self._on_window_closed)
        self.instance.activate_requested.connect(self.window.bring_to_front)

        self.events = SystemEventFilter(
            on_suspend=self.controller.on_system_suspend,
            on_resume=self.controller.on_system_resume,
            on_lock=self.controller.on_session_lock,
            on_unlock=self.controller.on_session_unlock,
        )
        self.qapp.installNativeEventFilter(self.events)
        # The window handle must exist (even while hidden) to receive broadcasts and session events.
        self.events.register_session_notifications(int(self.window.winId()))
        self.qapp.aboutToQuit.connect(self._shutdown)

        minimized = (self.args.startup or self.args.minimized) and self.settings.start_minimized
        if not minimized:
            self.window.show()
        if not self.settings.camera_consent and not minimized:
            QTimer.singleShot(400, self._first_run)
        elif self.settings.auto_monitor and self.settings.camera_consent:
            QTimer.singleShot(1500, self.controller.start_monitoring)

    def _sync_startup_setting(self) -> None:
        """Keep the registry entry pointing at the current executable location."""
        try:
            registered = startup.get_registered_command()
            if self.settings.start_with_windows and registered != startup.launch_command():
                startup.set_enabled(True)
            self.settings.start_with_windows = registered is not None or self.settings.start_with_windows
        except OSError:
            log.warning("startup registry sync failed", exc_info=True)

    def _first_run(self) -> None:
        if self.request_consent() and not self.controller.calibrated:
            self.window.show_calibration()

    def request_consent(self) -> bool:
        if self.settings.camera_consent:
            return True
        dlg = ConsentDialog(self.window if self.window.isVisible() else None)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.settings.camera_consent = True
            self.settings.save()
            self.window.settings_page.load()
            return True
        return False

    def open_debug(self) -> None:
        if self.debug_window is None:
            self.debug_window = DebugWindow(self.controller)
        self.debug_window.show()
        self.debug_window.raise_()

    def _on_window_closed(self) -> None:
        if not self.settings.close_to_tray:
            self.quit()
            return
        if not self.settings.first_close_hint_shown:
            self.settings.first_close_hint_shown = True
            self.settings.save()
            self.tray.notify(APP_NAME, "Blink Monitor is still running in the system tray. "
                                       "Right-click the tray icon to pause monitoring or quit.")

    def quit(self) -> None:
        self.qapp.quit()

    def _shutdown(self) -> None:
        log.info("Shutting down")
        try:
            self.events.unregister()
            self.controller.shutdown()
            self.settings.save()
        finally:
            self.tray.hide()

    def run(self) -> int:
        if self.already_running:
            return 0
        log.info("%s %s started (startup=%s)", APP_NAME, __version__, self.args.startup)
        return self.qapp.exec()


def main(argv: list[str] | None = None) -> int:
    _setup_logging()
    app = BlinkMonitorApp(argv if argv is not None else sys.argv)
    return app.run()
