"""Uma só instância do Alflor Studio por utilizador.

A primeira cópia abre um canal local (named pipe no Windows). Uma segunda cópia liga-se a esse
canal, pede à primeira para vir para a frente e sai sem abrir janela nem tocar na câmara.
"""
from __future__ import annotations

import getpass
import re
import sys
import time

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

SHOW = b"show\n"


def server_name() -> str:
    user = re.sub(r"[^A-Za-z0-9_.-]", "_", getpass.getuser() or "user")
    return f"AlflorStudio-{user}"


def _allow_foreground() -> None:
    """A cópia lançada pelo utilizador tem direito ao primeiro plano; cede-o à que já está aberta."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.AllowSetForegroundWindow(-1)  # ASFW_ANY
        except Exception:
            pass


class SingleInstance(QObject):
    activated = Signal()  # outra cópia pediu para mostrar a janela

    def __init__(self, name: str | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.name = name or server_name()
        self.server: QLocalServer | None = None

    # ---------------------------------------------------------- lado da 2.ª cópia
    def ping(self, message: bytes = SHOW, timeout_ms: int = 500) -> bool:
        """True se já há uma cópia a correr (e entrega-lhe `message`)."""
        sock = QLocalSocket()
        sock.connectToServer(self.name)
        if not sock.waitForConnected(timeout_ms):
            return False
        if message:
            _allow_foreground()
            sock.write(message)
            sock.flush()
            sock.waitForBytesWritten(timeout_ms)
        sock.disconnectFromServer()
        if sock.state() != QLocalSocket.LocalSocketState.UnconnectedState:
            sock.waitForDisconnected(timeout_ms)
        return True

    def wait_for_exit(self, timeout_s: float) -> bool:
        """Depois de uma atualização: espera que a cópia antiga feche. True se fechou."""
        end = time.monotonic() + timeout_s
        while self.ping(b"", 300):
            if time.monotonic() >= end:
                return False
            time.sleep(0.3)
        return True

    # ---------------------------------------------------------- lado da 1.ª cópia
    def listen(self) -> bool:
        srv = QLocalServer(self)
        srv.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        if not srv.listen(self.name):
            QLocalServer.removeServer(self.name)  # restos de um fecho brusco (Unix)
            if not srv.listen(self.name):
                return False
        srv.newConnection.connect(self._on_connection)
        self.server = srv
        return True

    def _on_connection(self) -> None:
        while self.server and self.server.hasPendingConnections():
            sock = self.server.nextPendingConnection()
            buf = bytearray()

            def on_read(s=sock, b=buf) -> None:
                b.extend(bytes(s.readAll()))
                if SHOW.strip() in b:
                    b.clear()
                    self.activated.emit()

            sock.readyRead.connect(on_read)
            sock.disconnected.connect(sock.deleteLater)
            if sock.bytesAvailable():
                on_read()

    def close(self) -> None:
        if self.server:
            self.server.close()
            self.server = None
