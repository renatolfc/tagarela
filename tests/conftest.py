"""Shared pytest fixtures for tagarela tests.

No GPU, no model download, no [server] extra required.

numpy is in the [server] extra and NOT available in [dev] installs.
Audio is represented as a stdlib ``array.array('f', ...)`` of float32 samples
at 24 000 Hz, range [-1, 1].  The real engine uses torch.FloatTensor; the
shape and sample-rate semantics are identical.
"""

from __future__ import annotations

import array
import json
import math
import pathlib
import socket
import socketserver
import struct
import threading
import wave
from collections.abc import Generator, Iterator
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from tagarela.config import Settings, load_settings
from tagarela.protocol import SAMPLE_RATE

# ---------------------------------------------------------------------------
# Audio helpers
# ---------------------------------------------------------------------------

_CHUNK_SAMPLES = SAMPLE_RATE // 10  # 0.1 s of audio per chunk


def _sine_samples(freq_hz: float, n_samples: int = _CHUNK_SAMPLES) -> array.array:
    """Return a float32 array of a pure sine at *freq_hz* (deterministic)."""
    buf: array.array[float] = array.array("f")
    for i in range(n_samples):
        buf.append(math.sin(2 * math.pi * freq_hz * i / SAMPLE_RATE))
    return buf


# Map voice name → deterministic frequency so different voices are
# distinguishable in routing assertions.
_VOICE_FREQ: dict[str, float] = {
    "pf_dora": 220.0,   # Portuguese
    "af_heart": 330.0,  # English
    "ff_siwis": 440.0,  # French
    "ef_dora": 550.0,   # Spanish
    "if_sara": 660.0,   # Italian
}
_DEFAULT_FREQ = 110.0


# ---------------------------------------------------------------------------
# fake_kmodel / fake_pipeline
# ---------------------------------------------------------------------------


class FakeKModel:
    """Stand-in for the single shared KModel instance (never loads weights)."""

    def __init__(self) -> None:
        self.loaded = True


@pytest.fixture
def fake_kmodel() -> FakeKModel:
    """Return a lightweight stub for the shared KModel."""
    return FakeKModel()


class FakePipeline:
    """Mimics ``kokoro.KPipeline``.

    ``pipeline(text, voice=..., speed=...)`` is a generator yielding
    ``(graphemes: str, phonemes: str, audio)`` tuples where *audio* is a
    stdlib ``array.array('f', ...)`` of float32 samples at 24 000 Hz.

    Different voices produce audio at different sine frequencies, making
    routing assertions straightforward.
    """

    def __call__(
        self,
        text: str,
        voice: str = "af_heart",
        speed: float = 1.0,
        lang_code: str | None = None,
    ) -> Generator[tuple[str, str, array.array[float]], None, None]:
        freq = _VOICE_FREQ.get(voice, _DEFAULT_FREQ)
        audio = _sine_samples(freq)
        graphemes = text[:20] if text else ""
        phonemes = f"/{graphemes}/"
        yield (graphemes, phonemes, audio)


@pytest.fixture
def fake_pipeline() -> FakePipeline:
    """Return a callable pipeline stub (no GPU, no model weights)."""
    return FakePipeline()


# ---------------------------------------------------------------------------
# fake_detector
# ---------------------------------------------------------------------------


class FakeLanguage:
    """Mimics a lingua ``Language`` enum member; only ``.name`` is read."""

    def __init__(self, name: str) -> None:
        self.name = name

    def __repr__(self) -> str:
        return f"FakeLanguage({self.name!r})"


class FakeConfidence:
    """Mimics a lingua ``ConfidenceValue``; only ``.language`` and ``.value`` are read."""

    def __init__(self, language: str, value: float) -> None:
        self.language = FakeLanguage(language)
        self.value = value


class FakeDetector:
    """Mimics ``lingua.LanguageDetector.detect_language_of`` for one sentence.

    Sentences are matched against substring keyword rules (first match wins,
    case-insensitive). Unmatched text yields the configured default, or
    ``None`` when ``default`` is ``None`` — mirroring lingua returning no
    confident match. Rules persist across calls, since the segmenter detects
    one sentence at a time.
    """

    def __init__(self) -> None:
        self._rules: list[tuple[str, str]] = []
        self._default: str | None = "ENGLISH"
        self._confidences: list[tuple[str, float]] = []

    def script_languages(
        self,
        rules: dict[str, str] | list[tuple[str, str]],
        *,
        default: str | None = "ENGLISH",
    ) -> None:
        self._rules = list(rules.items()) if isinstance(rules, dict) else list(rules)
        self._default = default

    def script_confidences(
        self,
        distribution: dict[str, float] | list[tuple[str, float]],
    ) -> None:
        self._confidences = (
            list(distribution.items())
            if isinstance(distribution, dict)
            else list(distribution)
        )

    def detect_language_of(self, text: str) -> FakeLanguage | None:
        lowered = text.lower()
        for keyword, language in self._rules:
            if keyword.lower() in lowered:
                return FakeLanguage(language)
        return FakeLanguage(self._default) if self._default is not None else None

    def compute_language_confidence_values(self, text: str) -> list[FakeConfidence]:
        ordered = sorted(self._confidences, key=lambda kv: kv[1], reverse=True)
        return [FakeConfidence(language, value) for language, value in ordered]


@pytest.fixture
def fake_detector() -> FakeDetector:
    """Return a keyword-scripted language-detection stub."""
    return FakeDetector()


# ---------------------------------------------------------------------------
# fake_mpv  — patches subprocess.Popen and provides a fake IPC socket server
# ---------------------------------------------------------------------------


class _FakeIpcServer(socketserver.ThreadingTCPServer):
    """A threaded TCP server that captures JSON-RPC commands sent by the client."""

    allow_reuse_address = True

    def __init__(self, host: str = "127.0.0.1", port: int = 0) -> None:
        self.captured: list[dict[str, Any]] = []
        self._lock = threading.Lock()
        super().__init__((host, port), self._make_handler())

    def _make_handler(self) -> type[socketserver.BaseRequestHandler]:
        server_ref = self

        class _Handler(socketserver.BaseRequestHandler):
            def handle(self) -> None:
                buf = b""
                while True:
                    chunk = self.request.recv(4096)
                    if not chunk:
                        break
                    buf += chunk
                    while b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            cmd = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        with server_ref._lock:
                            server_ref.captured.append(cmd)

        return _Handler

    @property
    def bound_path(self) -> str:
        """Return 'host:port' string (acts like a unix socket path for tests)."""
        host, port = self.server_address  # type: ignore[misc]
        return f"{host!s}:{port}"


class FakeMpv:
    """Collects JSON commands written to the fake IPC socket.

    Patches ``subprocess.Popen`` so that when tagarela spawns mpv it gets a
    ``MagicMock`` process.  The IPC endpoint is a real TCP server (avoids
    filesystem unix-socket complexity in CI).

    Attributes
    ----------
    commands:
        List of JSON dicts captured from the IPC socket.
    popen_mock:
        The ``MagicMock`` replacing ``subprocess.Popen``.
    socket_path:
        The 'host:port' string clients should connect to.
    """

    def __init__(self) -> None:
        self._server = _FakeIpcServer()
        self._thread = threading.Thread(
            target=self._server.serve_forever, daemon=True
        )
        self._thread.start()
        self.socket_path: str = self._server.bound_path
        self.popen_mock = MagicMock()
        self.popen_mock.return_value = MagicMock()
        self.popen_mock.return_value.poll.return_value = None  # still running
        self.popen_mock.return_value.wait.return_value = 0

    @property
    def commands(self) -> list[dict[str, Any]]:
        return list(self._server.captured)

    def send_command(self, cmd: dict[str, Any]) -> None:
        """Helper: connect to the IPC socket and send a JSON-RPC command."""
        host, port_str = self.socket_path.split(":")
        with socket.create_connection((host, int(port_str))) as sock:
            sock.sendall((json.dumps(cmd) + "\n").encode())

    def shutdown(self) -> None:
        self._server.shutdown()
        self._server.server_close()


@pytest.fixture
def fake_mpv() -> Iterator[FakeMpv]:
    """Patch subprocess.Popen and expose a fake IPC socket for mpv commands."""
    mpv = FakeMpv()
    with patch("subprocess.Popen", mpv.popen_mock):
        yield mpv
    mpv.shutdown()


# ---------------------------------------------------------------------------
# tmp_settings
# ---------------------------------------------------------------------------


@pytest.fixture
def tmp_settings(tmp_path: pathlib.Path) -> Settings:
    """Return a default Settings instance (5-language voice map, port 5111).

    Points ``audio.cache_dir`` at a temp directory so no real paths are
    created during tests.
    """
    settings = load_settings(str(tmp_path / "absent.toml"))
    settings.audio.cache_dir = str(tmp_path / "audio_cache")
    return settings


# ---------------------------------------------------------------------------
# sine_wav helper
# ---------------------------------------------------------------------------


def sine_wav(path: pathlib.Path, freq_hz: float = 440.0, duration_s: float = 0.1) -> pathlib.Path:
    """Write a tiny valid 24 kHz mono 16-bit WAV file at *path*.

    Uses only the stdlib ``wave`` module — no numpy required.
    Returns *path* for convenience.
    """
    n_samples = int(SAMPLE_RATE * duration_s)
    # Pack as signed 16-bit little-endian PCM.
    raw = struct.pack(
        f"<{n_samples}h",
        *[
            int(math.sin(2 * math.pi * freq_hz * i / SAMPLE_RATE) * 32767)
            for i in range(n_samples)
        ],
    )
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(raw)
    return path
