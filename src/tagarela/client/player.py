"""mpv-based audio player for tagarela.

BASE-safe module: only stdlib imports. No torch/kokoro/fastapi/server deps.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import threading
import time
from collections.abc import Iterable
from typing import IO, Any

__all__ = [
    "MpvNotFoundError",
    "MpvPlayer",
]


class MpvNotFoundError(RuntimeError):
    """Raised when the mpv binary is not found on PATH.

    Install mpv and make sure it is on your PATH.
    On Debian/Ubuntu: sudo apt install mpv
    On macOS (Homebrew): brew install mpv
    """


_CONNECT_RETRIES = 40
_CONNECT_DELAY = 0.05
_RECV_BUF = 4096


def _require_mpv() -> str:
    path = shutil.which("mpv")
    if path is None:
        raise MpvNotFoundError(
            "mpv binary not found on PATH. "
            "Install mpv first: "
            "Debian/Ubuntu → sudo apt install mpv | "
            "macOS (Homebrew) → brew install mpv | "
            "Windows → https://mpv.io/installation/"
        )
    return path


class _IpcClient:
    def __init__(self, socket_path: str) -> None:
        self._path = socket_path
        self._sock: socket.socket | None = None
        self._lock = threading.Lock()
        self._buf = b""
        self._req_id = 0

    def connect(self) -> None:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.connect(self._path)
        self._sock = sock

    def close(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None

    def _send_command(self, command: list[Any], request_id: int) -> None:
        payload = json.dumps({"command": command, "request_id": request_id})
        assert self._sock is not None
        self._sock.sendall((payload + "\n").encode())

    def _read_reply(self, request_id: int) -> dict[str, Any]:
        assert self._sock is not None
        while True:
            while b"\n" not in self._buf:
                chunk = self._sock.recv(_RECV_BUF)
                if not chunk:
                    raise ConnectionError("mpv IPC socket closed unexpectedly")
                self._buf += chunk
            line, self._buf = self._buf.split(b"\n", 1)
            try:
                obj: dict[str, Any] = json.loads(line.decode())
            except json.JSONDecodeError:
                continue
            if "event" in obj:
                continue
            if obj.get("request_id") == request_id:
                return obj

    def send(self, command: list[Any]) -> dict[str, Any]:
        with self._lock:
            self._req_id += 1
            req_id = self._req_id
            self._send_command(command, req_id)
            return self._read_reply(req_id)


class MpvPlayer:
    """Control an mpv process via JSON IPC over a unix socket.

    Parameters
    ----------
    socket_path:
        Path to the unix socket file mpv will create/listen on.
        A stale file at this path is removed before spawning mpv.

    Example
    -------
    ::

        player = MpvPlayer("/tmp/tagarela-mpv.sock")
        with open("audio.wav", "rb") as f:
            player.feed_stream(f)
        player.stop()
    """

    def __init__(self, socket_path: str) -> None:
        self._socket_path = socket_path
        self._proc: subprocess.Popen[bytes] | None = None
        self._ipc: _IpcClient | None = None

    def feed_stream(
        self,
        byte_iter: IO[bytes] | Iterable[bytes],
    ) -> None:
        """Spawn mpv and pipe *byte_iter* to its stdin for streaming playback.

        *byte_iter* may be a file-like object with ``.read()`` or any iterable
        that yields ``bytes`` chunks.  Blocks until all bytes are written;
        mpv continues playing from its buffer after stdin closes.
        Call :meth:`stop` to terminate early.
        """
        _require_mpv()

        if os.path.exists(self._socket_path):
            try:
                os.unlink(self._socket_path)
            except OSError:
                pass

        cmd = [
            "mpv",
            "--no-terminal",
            "--idle=once",
            f"--input-ipc-server={self._socket_path}",
            "-",
        ]
        self._proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        ipc = _IpcClient(self._socket_path)
        connected = False
        for _ in range(_CONNECT_RETRIES):
            try:
                ipc.connect()
                connected = True
                break
            except (FileNotFoundError, ConnectionRefusedError):
                time.sleep(_CONNECT_DELAY)
        if not connected:
            ipc.close()
            self._teardown_process()
            raise RuntimeError(
                f"Could not connect to mpv IPC socket at {self._socket_path!r} "
                f"after {_CONNECT_RETRIES} retries."
            )
        self._ipc = ipc

        assert self._proc.stdin is not None
        try:
            if hasattr(byte_iter, "read"):
                file_obj: IO[bytes] = byte_iter  # type: ignore[assignment]
                while True:
                    chunk: bytes = file_obj.read(65536)
                    if not chunk:
                        break
                    self._proc.stdin.write(chunk)
            else:
                for chunk in byte_iter:
                    self._proc.stdin.write(chunk)
        except BaseException:
            self._teardown_process()
            raise
        finally:
            if self._proc is not None and self._proc.stdin is not None:
                try:
                    self._proc.stdin.close()
                except OSError:
                    pass

    def _teardown_process(self) -> None:
        """Reap the mpv process and unlink its IPC socket after a failure.

        Used only on error paths (failed IPC connect, mid-stream write
        error).  Successful streaming intentionally leaves mpv running so it
        can keep playing from its buffer after stdin closes.
        """
        if self._ipc is not None:
            self._ipc.close()
            self._ipc = None
        if self._proc is not None:
            self._proc.kill()
            try:
                self._proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                pass
            self._proc = None
        self._unlink_socket()

    def _unlink_socket(self) -> None:
        if os.path.exists(self._socket_path):
            try:
                os.unlink(self._socket_path)
            except OSError:
                pass

    def _ipc_send(self, command: list[Any]) -> dict[str, Any]:
        if self._ipc is None:
            raise RuntimeError("No active mpv session. Call feed_stream() first.")
        return self._ipc.send(command)

    def pause(self) -> dict[str, Any]:
        """Pause playback. Returns the IPC ack dict."""
        return self._ipc_send(["set_property", "pause", True])

    def resume(self) -> dict[str, Any]:
        """Resume playback. Returns the IPC ack dict."""
        return self._ipc_send(["set_property", "pause", False])

    def toggle_pause(self) -> dict[str, Any]:
        """Toggle pause state. Returns the IPC ack dict."""
        return self._ipc_send(["cycle", "pause"])

    def set_speed(self, x: float) -> dict[str, Any]:
        """Set playback speed multiplier. Returns the IPC ack dict."""
        return self._ipc_send(["set_property", "speed", x])

    def stop(self) -> dict[str, Any]:
        """Send quit to mpv, close IPC, and clean up resources.

        Returns the IPC ack dict from the quit command.
        """
        reply: dict[str, Any] = {}
        if self._ipc is not None:
            try:
                reply = self._ipc.send(["quit"])
            except (OSError, ConnectionError):
                pass
            self._ipc.close()
            self._ipc = None

        if self._proc is not None:
            try:
                self._proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self._proc.kill()
                self._proc.wait()
            self._proc = None

        if os.path.exists(self._socket_path):
            try:
                os.unlink(self._socket_path)
            except OSError:
                pass

        return reply

    def is_running(self) -> bool:
        if self._proc is None:
            return False
        return self._proc.poll() is None

    def __repr__(self) -> str:
        status = "running" if self.is_running() else "stopped"
        return f"MpvPlayer(socket_path={self._socket_path!r}, status={status!r})"
