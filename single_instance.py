"""Single instance enforcement & inter-process messaging for Auto Audio Ducker.

Ensures only ONE instance of the engine runs at any time.
If the user clicks the shortcut while the app is already running,
the new process signals the existing instance to bring its window to the front,
then terminates immediately.
"""
from __future__ import annotations

import socket
import threading
import time
from typing import Callable, Optional

IPC_PORT = 52984


def notify_existing_instance() -> bool:
    """Tries to connect to an existing instance and ask it to show its window.

    Returns:
        True if an existing instance was found and notified, False otherwise.
    """
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as client:
            client.settimeout(0.8)
            client.connect(("127.0.0.1", IPC_PORT))
            client.sendall(b"SHOW\n")
            return True
    except (ConnectionRefusedError, OSError, socket.timeout):
        return False


class SingleInstanceServer:
    """Listens for signals from duplicate processes to restore/focus the existing window."""

    def __init__(self, on_show_callback: Callable[[], None], port: int = IPC_PORT):
        self.port = port
        self.on_show_callback = on_show_callback
        self.sock: Optional[socket.socket] = None
        self._running = False
        self._thread: Optional[threading.Thread] = None

    def start(self) -> bool:
        """Starts listening for IPC messages on localhost."""
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.sock.bind(("127.0.0.1", self.port))
            self.sock.listen(5)
            self._running = True
            self._thread = threading.Thread(
                target=self._listen_loop, daemon=True, name="SingleInstanceIPCListener"
            )
            self._thread.start()
            return True
        except Exception:
            return False

    def _listen_loop(self):
        while self._running and self.sock:
            try:
                conn, _ = self.sock.accept()
                with conn:
                    data = conn.recv(1024)
                    if b"SHOW" in data:
                        try:
                            self.on_show_callback()
                        except Exception:
                            pass
            except Exception:
                if self._running:
                    time.sleep(0.1)

    def stop(self):
        """Stops the IPC listener and releases the socket."""
        self._running = False
        if self.sock:
            try:
                self.sock.close()
            except Exception:
                pass
            self.sock = None
