# pyright: reportMissingImports=false

from __future__ import annotations

import struct
from collections.abc import Iterator
from typing import Any

import pytest

from tagarela.config import Settings
from tagarela.server.engine import Engine, GpuOomError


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
