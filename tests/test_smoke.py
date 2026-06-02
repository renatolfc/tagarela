"""Smoke tests: verify all conftest fixtures behave correctly.

The client import surface must stay torch/kokoro-free; this is asserted in a
fresh subprocess so it holds even when the server extra is installed alongside.
Fixture audio is stdlib array.array('f', ...), never numpy.
"""

from __future__ import annotations

import array
import pathlib
import subprocess
import sys
import wave

from tagarela.protocol import SAMPLE_RATE
from tests.conftest import (
    FakeDetector,
    FakeKModel,
    FakeLanguageSpan,
    FakeMpv,
    FakePipeline,
    sine_wav,
)

_CLIENT_SURFACE = (
    "import tagarela.cli, tagarela.config, tagarela.protocol, "
    "tagarela.client.speak, tagarela.client.read_epub, "
    "tagarela.client.http_client, tagarela.client.doctor, "
    "tagarela.client.player, tagarela.client.capture, tagarela.client.epub"
)


def _assert_client_surface_excludes(module: str) -> None:
    code = f"import sys; {_CLIENT_SURFACE}; sys.exit(1 if {module!r} in sys.modules else 0)"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, (
        f"importing the client surface pulled in {module!r}:\n{result.stderr}"
    )


def test_no_torch_imported() -> None:
    _assert_client_surface_excludes("torch")


def test_no_kokoro_imported() -> None:
    _assert_client_surface_excludes("kokoro")


def test_fake_kmodel(fake_kmodel: FakeKModel) -> None:
    assert fake_kmodel.loaded is True


def test_fake_pipeline_yields_tuple(fake_pipeline: FakePipeline) -> None:
    results = list(fake_pipeline("Hello world", voice="af_heart", speed=1.0))
    assert len(results) == 1
    graphemes, phonemes, audio = results[0]
    assert isinstance(graphemes, str)
    assert isinstance(phonemes, str)
    assert isinstance(audio, array.array)
    assert audio.typecode == "f"
    assert len(audio) == SAMPLE_RATE // 10


def test_fake_pipeline_audio_range(fake_pipeline: FakePipeline) -> None:
    _, _, audio = next(iter(fake_pipeline("test", voice="af_heart")))
    assert all(-1.0 <= s <= 1.0 for s in audio)


def test_fake_pipeline_different_voices_differ(fake_pipeline: FakePipeline) -> None:
    _, _, audio_en = next(iter(fake_pipeline("hello", voice="af_heart")))
    _, _, audio_pt = next(iter(fake_pipeline("olá", voice="pf_dora")))
    assert list(audio_en) != list(audio_pt), "Different voices must produce different audio"


def test_fake_pipeline_all_voices_distinct(fake_pipeline: FakePipeline) -> None:
    voices = ["pf_dora", "af_heart", "ff_siwis", "ef_dora", "if_sara"]
    audios = [
        tuple(next(iter(fake_pipeline("x", voice=v)))[2])
        for v in voices
    ]
    assert len(set(audios)) == len(voices), "Each voice must produce unique audio"


def test_fake_detector_default(fake_detector: FakeDetector) -> None:
    spans = fake_detector.detect_multiple_languages_of("Hello world")
    assert len(spans) == 1
    span = spans[0]
    assert span.language == "ENGLISH"
    assert span.start_index == 0
    assert span.end_index == len("Hello world")


def test_fake_detector_scripted(fake_detector: FakeDetector) -> None:
    text = "Bonjour le monde"
    fake_detector.script_spans([
        FakeLanguageSpan("FRENCH", 0, 7),
        FakeLanguageSpan("FRENCH", 7, len(text)),
    ])
    spans = fake_detector.detect_multiple_languages_of(text)
    assert len(spans) == 2
    assert spans[0].language == "FRENCH"
    assert spans[0].start_index == 0
    assert spans[0].end_index == 7
    assert spans[1].start_index == 7
    assert spans[1].end_index == len(text)


def test_fake_detector_scripts_reset(fake_detector: FakeDetector) -> None:
    fake_detector.script_spans([FakeLanguageSpan("PORTUGUESE", 0, 4)])
    _ = fake_detector.detect_multiple_languages_of("test")
    spans2 = fake_detector.detect_multiple_languages_of("next call")
    assert spans2[0].language == "ENGLISH", "Script must be consumed after one call"


def test_fake_mpv_captures_commands(fake_mpv: FakeMpv) -> None:
    import time
    cmd = {"command": ["set_property", "pause", True], "request_id": 1}
    fake_mpv.send_command(cmd)
    time.sleep(0.05)
    assert len(fake_mpv.commands) >= 1
    assert fake_mpv.commands[0]["command"][0] == "set_property"


def test_fake_mpv_popen_mock(fake_mpv: FakeMpv) -> None:
    import subprocess
    assert subprocess.Popen is fake_mpv.popen_mock


def test_tmp_settings_voices(tmp_settings: object) -> None:
    from tagarela.config import Settings
    assert isinstance(tmp_settings, Settings)
    assert set(tmp_settings.voices.keys()) == {
        "portuguese", "english", "french", "spanish", "italian"
    }
    assert tmp_settings.server.port == 5111
    assert tmp_settings.voices["portuguese"].voice == "pf_dora"
    assert tmp_settings.voices["english"].voice == "af_heart"


def test_sine_wav_writes_riff(tmp_path: pathlib.Path) -> None:
    p = sine_wav(tmp_path / "test.wav")
    data = p.read_bytes()
    assert data[:4] == b"RIFF", "Must start with RIFF"
    assert data[8:12] == b"WAVE", "Must contain WAVE marker"
    assert p.stat().st_size > 44, "File must have data beyond the header"


def test_sine_wav_valid_wave_module(tmp_path: pathlib.Path) -> None:
    p = sine_wav(tmp_path / "check.wav", freq_hz=220.0, duration_s=0.05)
    with wave.open(str(p), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getsampwidth() == 2
        assert wf.getframerate() == SAMPLE_RATE
        assert wf.getnframes() > 0
