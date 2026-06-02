"""Kokoro synthesis engine.

The module is safe to import without the optional ``[server]`` dependencies.
Kokoro, torch, and numpy are imported lazily only when the engine needs them.
"""

# pyright: reportMissingImports=false

from __future__ import annotations

import array
import threading
from collections.abc import Callable, Iterator
from typing import TYPE_CHECKING, Any, Protocol

from tagarela.config import Settings

_np: Any = None
try:
    import numpy as _numpy

    _np = _numpy
except Exception:  # pragma: no cover - numpy is in the [server] extra
    pass

if TYPE_CHECKING:
    from kokoro import KModel as KokoroKModel
else:
    KokoroKModel = Any


class GpuOomError(RuntimeError):
    """Raised when synthesis fails because GPU memory is exhausted."""


class ModelNotReadyError(RuntimeError):
    """Raised when the Kokoro model cannot be loaded."""


class Pipeline(Protocol):
    """Callable Kokoro pipeline shape used by the engine."""

    def __call__(
        self,
        text: str,
        *,
        voice: str = "af_heart",
        speed: float = 1.0,
    ) -> Iterator[tuple[str, str, Any]]: ...


ModelFactory = Callable[[], KokoroKModel]
PipelineFactory = Callable[[str, KokoroKModel], Pipeline]


class Engine:
    """Shared-model Kokoro text-to-speech engine."""

    def __init__(
        self,
        settings: Settings,
        *,
        model_factory: ModelFactory | None = None,
        pipeline_factory: PipelineFactory | None = None,
        device: str | None = None,
    ) -> None:
        self._settings = settings
        self._model_factory = model_factory or self._default_model_factory
        self._pipeline_factory = pipeline_factory or self._default_pipeline_factory
        self._device = device
        self._model: KokoroKModel | None = None
        self._pipelines: dict[str, Pipeline] = {}
        self._init_lock = threading.RLock()

    @property
    def device(self) -> str:
        """Return the synthesis device, preferring CUDA when torch is available."""

        if self._device is None:
            self._device = _detect_device()
        return self._device

    @property
    def ready(self) -> bool:
        """Return whether the shared model has been loaded successfully."""

        return self._model is not None

    def synthesize_span(
        self,
        text: str,
        lang_code: str,
        voice: str,
        speed: float = 1.0,
    ) -> Iterator[bytes]:
        """Yield int16 little-endian PCM chunks for one language span."""

        try:
            pipeline = self._pipeline_for(lang_code)
            for _graphemes, _phonemes, audio in pipeline(text, voice=voice, speed=speed):
                yield _audio_to_pcm16le(audio)
        except Exception as exc:
            if _is_cuda_oom(exc):
                raise GpuOomError("CUDA out of memory during synthesis") from exc
            raise

    def _pipeline_for(self, lang_code: str) -> Pipeline:
        pipeline = self._pipelines.get(lang_code)
        if pipeline is None:
            with self._init_lock:
                pipeline = self._pipelines.get(lang_code)
                if pipeline is None:
                    pipeline = self._pipeline_factory(lang_code, self._shared_model())
                    self._pipelines[lang_code] = pipeline
        return pipeline

    def _shared_model(self) -> KokoroKModel:
        if self._model is None:
            with self._init_lock:
                if self._model is None:
                    try:
                        self._model = self._model_factory()
                    except Exception as exc:
                        if _is_cuda_oom(exc):
                            raise GpuOomError("CUDA out of memory while loading model") from exc
                        raise ModelNotReadyError("Kokoro model is not ready") from exc
        return self._model

    def _default_model_factory(self) -> KokoroKModel:
        try:
            from kokoro import KModel
        except Exception as exc:  # pragma: no cover - depends on optional extra
            raise ModelNotReadyError("kokoro is not installed") from exc
        return KModel()

    def _default_pipeline_factory(self, lang_code: str, model: KokoroKModel) -> Pipeline:
        try:
            from kokoro import KPipeline
        except Exception as exc:  # pragma: no cover - depends on optional extra
            raise ModelNotReadyError("kokoro is not installed") from exc
        return KPipeline(  # pyright: ignore[reportReturnType]
            lang_code=lang_code, model=model, device=self.device
        )


def _detect_device() -> str:
    try:
        import torch
    except Exception:  # pragma: no cover - environment dependent
        return "cpu"
    return "cuda" if torch.cuda.is_available() else "cpu"


def _audio_to_pcm16le(audio: Any) -> bytes:
    if _np is not None:
        try:
            return _audio_to_pcm16le_numpy(audio)
        except (TypeError, ValueError):
            pass
    return _audio_to_pcm16le_fallback(audio)


def _audio_to_pcm16le_numpy(audio: Any) -> bytes:
    if hasattr(audio, "detach"):
        audio = audio.detach()
    if hasattr(audio, "cpu"):
        audio = audio.cpu()
    if hasattr(audio, "numpy"):
        audio = audio.numpy()
    arr = _np.asarray(audio, dtype=_np.float32).ravel()
    if arr.dtype != _np.float32:
        raise TypeError("audio samples must be numeric")
    _np.clip(arr, -1.0, 1.0, out=arr)
    arr *= 32767.0
    return arr.astype("<i2").tobytes()


def _audio_to_pcm16le_fallback(audio: Any) -> bytes:
    samples = _float_samples(audio)
    pcm = array.array("h")
    for sample in samples:
        value = max(-1.0, min(1.0, float(sample)))
        pcm.append(int(value * 32767))
    if pcm.itemsize != 2:
        return b"".join(int(sample).to_bytes(2, "little", signed=True) for sample in pcm)
    if not _is_little_endian():
        pcm.byteswap()
    return pcm.tobytes()


def _float_samples(audio: Any) -> Iterator[float]:
    if hasattr(audio, "detach"):
        audio = audio.detach()
    if hasattr(audio, "cpu"):
        audio = audio.cpu()
    if hasattr(audio, "numpy"):
        audio = audio.numpy()
    if hasattr(audio, "tolist"):
        values = audio.tolist()
        yield from _flatten_floats(values)
        return
    yield from _flatten_floats(audio)


def _flatten_floats(values: Any) -> Iterator[float]:
    if isinstance(values, (str, bytes, bytearray)):
        raise TypeError("audio samples must be numeric")
    try:
        iterator = iter(values)
    except TypeError:
        yield float(values)
        return
    for value in iterator:
        if isinstance(value, (str, bytes, bytearray)):
            raise TypeError("audio samples must be numeric")
        try:
            yield float(value)
        except TypeError:
            yield from _flatten_floats(value)


def _is_little_endian() -> bool:
    return array.array("h", [1]).tobytes() == b"\x01\x00"


def _is_cuda_oom(exc: BaseException) -> bool:
    message = str(exc).lower()
    return "cuda" in message and "out of memory" in message


__all__ = ["Engine", "GpuOomError", "ModelNotReadyError"]
