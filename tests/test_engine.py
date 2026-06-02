# pyright: reportMissingImports=false

from __future__ import annotations

import struct
from collections.abc import Iterator
from typing import Any

import pytest

from tagarela.config import Settings
from tagarela.server.engine import (
    Engine,
    GpuOomError,
    _audio_to_pcm16le,
    _audio_to_pcm16le_fallback,
)


def _expect_pcm(values: list[float]) -> bytes:
    clipped = [max(-1.0, min(1.0, v)) for v in values]
    return struct.pack(f"<{len(clipped)}h", *[int(v * 32767) for v in clipped])


def test_audio_to_pcm16le_clips_and_truncates() -> None:
    values = [2.0, -2.0, 0.5, -0.5, 0.0, 1.0, -1.0]
    expected = _expect_pcm(values)
    assert _audio_to_pcm16le(values) == expected


def test_audio_to_pcm16le_numpy_matches_fallback() -> None:
    np = pytest.importorskip("numpy")

    values = [0.0, 0.25, -0.25, 0.999, -0.999, 1.5, -1.5, 1e-5]
    fast = _audio_to_pcm16le(np.asarray(values, dtype=np.float32))
    slow = _audio_to_pcm16le_fallback(values)
    assert fast == slow == _expect_pcm(values)


def test_audio_to_pcm16le_fallback_used_when_numpy_absent(monkeypatch) -> None:
    import tagarela.server.engine as engine_mod

    monkeypatch.setattr(engine_mod, "_np", None)
    values = [0.5, -0.5, 1.2, -1.2]
    assert _audio_to_pcm16le(values) == _expect_pcm(values)


def test_audio_to_pcm16le_handles_torch_like_tensor() -> None:
    np = pytest.importorskip("numpy")

    class FakeTensor:
        def __init__(self, data: list[float]) -> None:
            self._data = data
            self.detached = False
            self.moved = False

        def detach(self) -> FakeTensor:
            self.detached = True
            return self

        def cpu(self) -> FakeTensor:
            self.moved = True
            return self

        def numpy(self) -> Any:
            return np.asarray(self._data, dtype=np.float32)

    values = [0.1, -0.1, 0.75, -0.75]
    tensor = FakeTensor(values)
    assert _audio_to_pcm16le(tensor) == _expect_pcm(values)
    assert tensor.detached and tensor.moved


def test_single_model_shared(
    tmp_settings: Settings,
    fake_kmodel: Any,
    fake_pipeline: Any,
) -> None:
    calls = 0
    seen_models: list[Any] = []

    def model_factory() -> Any:
        nonlocal calls
        calls += 1
        return fake_kmodel

    def pipeline_factory(lang_code: str, model: Any) -> Any:
        seen_models.append(model)
        return fake_pipeline

    engine = Engine(
        tmp_settings,
        model_factory=model_factory,
        pipeline_factory=pipeline_factory,
        device="cpu",
    )

    for voice in tmp_settings.voices.values():
        next(engine.synthesize_span("Olá mundo", voice.lang_code, voice.voice, voice.speed))

    assert calls == 1
    assert seen_models == [fake_kmodel] * len(tmp_settings.voices)


def test_concurrent_synthesis_loads_model_once(
    tmp_settings: Settings,
    fake_kmodel: Any,
    fake_pipeline: Any,
) -> None:
    import threading
    import time

    calls = 0
    count_lock = threading.Lock()

    def model_factory() -> Any:
        nonlocal calls
        with count_lock:
            calls += 1
        time.sleep(0.05)
        return fake_kmodel

    engine = Engine(
        tmp_settings,
        model_factory=model_factory,
        pipeline_factory=lambda _lang_code, _model: fake_pipeline,
        device="cpu",
    )

    voice = next(iter(tmp_settings.voices.values()))
    start = threading.Event()

    def run() -> None:
        start.wait(1)
        next(engine.synthesize_span("hi", voice.lang_code, voice.voice, voice.speed))

    threads = [threading.Thread(target=run) for _ in range(8)]
    for t in threads:
        t.start()
    start.set()
    for t in threads:
        t.join(timeout=2)

    assert all(not t.is_alive() for t in threads)
    assert calls == 1


def test_synthesize_span_yields_int16_pcm_bytes(
    tmp_settings: Settings,
    fake_kmodel: Any,
    fake_pipeline: Any,
) -> None:
    engine = Engine(
        tmp_settings,
        model_factory=lambda: fake_kmodel,
        pipeline_factory=lambda _lang_code, _model: fake_pipeline,
        device="cpu",
    )
    voice = tmp_settings.voices["english"]

    chunks = list(engine.synthesize_span("hello world", voice.lang_code, voice.voice, voice.speed))

    assert chunks
    pcm = b"".join(chunks)
    assert isinstance(pcm, bytes)
    assert len(pcm) % 2 == 0
    samples = struct.unpack(f"<{len(pcm) // 2}h", pcm)
    assert samples
    assert min(samples) >= -32767
    assert max(samples) <= 32767
    assert any(sample != 0 for sample in samples)


def test_synthesize_span_maps_cuda_oom_to_gpu_oom_error(
    tmp_settings: Settings,
    fake_kmodel: Any,
) -> None:
    class OomPipeline:
        def __call__(
            self,
            _text: str,
            *,
            voice: str = "af_heart",
            speed: float = 1.0,
        ) -> Iterator[tuple[str, str, Any]]:
            _ = (voice, speed)
            raise RuntimeError("CUDA out of memory. Tried to allocate 1.00 GiB")
            yield "", "", []

    oom_pipeline = OomPipeline()

    def pipeline_factory(_lang_code: str, _model: Any) -> Any:
        return oom_pipeline

    engine = Engine(
        tmp_settings,
        model_factory=lambda: fake_kmodel,
        pipeline_factory=pipeline_factory,
        device="cpu",
    )
    voice = tmp_settings.voices["english"]

    with pytest.raises(GpuOomError):
        list(engine.synthesize_span("hello world", voice.lang_code, voice.voice, voice.speed))
