"""Local Unix Domain Socket RPC server for Agent Mode & Global Hotkeys.

Strictly local (current user only, chmod 0600, no TCP port exposed).
Allows live control of the running desktop app without Bluetooth RFCOMM conflicts.
"""

from __future__ import annotations

import json
import os
import socket
import threading
import time
from typing import Any, Callable, Dict, Optional


def default_socket_path() -> str:
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR")
    if runtime_dir and os.path.isdir(runtime_dir):
        return os.path.join(runtime_dir, "sony-sound-connect.sock")
    return f"/tmp/sony-sound-connect-{os.getuid()}.sock"


class AgentControlServer:
    """Thread-based JSON-line Unix Domain Socket server."""

    def __init__(
        self,
        handler: Callable[[Dict[str, Any]], Dict[str, Any]],
        socket_path: Optional[str] = None,
    ) -> None:
        self.socket_path = socket_path or default_socket_path()
        self._handler = handler
        self._sock: Optional[socket.socket] = None
        self._running = False
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        self.stop()
        try:
            if os.path.exists(self.socket_path):
                os.unlink(self.socket_path)
        except OSError:
            pass

        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.bind(self.socket_path)
        os.chmod(self.socket_path, 0o600)
        sock.listen(8)
        sock.settimeout(0.5)
        self._sock = sock
        self._running = True
        self._thread = threading.Thread(target=self._accept_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        sock = self._sock
        self._sock = None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        self._thread = None
        try:
            if os.path.exists(self.socket_path):
                os.unlink(self.socket_path)
        except OSError:
            pass

    def _accept_loop(self) -> None:
        while self._running and self._sock:
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._handle_client, args=(conn,), daemon=True).start()

    def _handle_client(self, conn: socket.socket) -> None:
        try:
            conn.settimeout(15.0)
            chunks = []
            while True:
                data = conn.recv(65536)
                if not data:
                    break
                chunks.append(data)
                if b"\n" in data:
                    break
            raw = b"".join(chunks).decode("utf-8", errors="replace").strip()
            if not raw:
                return
            try:
                req = json.loads(raw.splitlines()[0])
            except json.JSONDecodeError as exc:
                resp = {"ok": False, "error": f"Ungültiges JSON: {exc}"}
            else:
                try:
                    resp = self._handler(req)
                except Exception as exc:
                    resp = {"ok": False, "error": str(exc)}
            out = (json.dumps(resp, ensure_ascii=False) + "\n").encode("utf-8")
            conn.sendall(out)
        except OSError:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass


def send_rpc(
    request: Dict[str, Any],
    socket_path: Optional[str] = None,
    timeout: float = 15.0,
) -> Dict[str, Any]:
    """Client helper to call the running desktop app over the Unix socket."""
    path = socket_path or default_socket_path()
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect(path)
        sock.sendall((json.dumps(request, ensure_ascii=False) + "\n").encode("utf-8"))
        chunks = []
        while True:
            data = sock.recv(65536)
            if not data:
                break
            chunks.append(data)
            if b"\n" in data:
                break
        raw = b"".join(chunks).decode("utf-8", errors="replace").strip()
        if not raw:
            return {"ok": False, "error": "Leere Antwort von der Desktop-App"}
        return json.loads(raw.splitlines()[0])
    except FileNotFoundError:
        return {"ok": False, "error": f"Desktop-App läuft nicht (Socket {path} nicht gefunden)."}
    except ConnectionRefusedError:
        return {"ok": False, "error": "Desktop-App antwortet nicht auf dem Control-Socket."}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    finally:
        try:
            sock.close()
        except OSError:
            pass
