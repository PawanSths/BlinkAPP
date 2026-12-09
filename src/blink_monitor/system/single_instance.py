"""Ensure only one copy runs; a second launch asks the first one to show its window."""

from __future__ import annotations

import getpass

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from .. import APP_ID


def _server_name() -> str:
    try:
        user = getpass.getuser()
    except Exception:
        user = "user"
    return f"{APP_ID}-{user}"


class SingleInstance(QObject):
    activate_requested = Signal()

    def __init__(self):
        super().__init__()
        self._server = None

    def notify_existing(self) -> bool:
        """Return True if another instance is running (and was asked to show itself)."""
        sock = QLocalSocket()
        sock.connectToServer(_server_name())
        if sock.waitForConnected(500):
            sock.write(b"show")
            sock.flush()
            sock.waitForBytesWritten(500)
            sock.disconnectFromServer()
            return True
        return False

    def listen(self) -> None:
        QLocalServer.removeServer(_server_name())  # clean up after a crash
        self._server = QLocalServer(self)
        self._server.newConnection.connect(self._on_connection)
        self._server.listen(_server_name())

    def _on_connection(self) -> None:
        while self._server.hasPendingConnections():
            conn = self._server.nextPendingConnection()
            conn.readyRead.connect(conn.readAll)
            conn.disconnected.connect(conn.deleteLater)
            self.activate_requested.emit()
