"""Shared configuration loading for tagarela."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

try:
    import tomllib  # pyright: ignore[reportMissingImports]
except ModuleNotFoundError:  # pragma: no cover - py3.10 fallback
    import tomli as tomllib  # pyright: ignore[reportMissingImports]

from pydantic import BaseModel, ConfigDict, Field

SUPPORTED_LANGUAGES: tuple[str, ...] = (
    "portuguese",
    "english",
    "french",
    "spanish",
    "italian",
)

_SUPPORTED_LANGUAGE_SET = set(SUPPORTED_LANGUAGES)

_DEFAULT_VOICES: dict[str, dict[str, Any]] = {
    "portuguese": {"lang_code": "p", "voice": "pf_dora", "speed": 1.0},
    "english": {"lang_code": "a", "voice": "af_heart", "speed": 1.0},
    "french": {"lang_code": "f", "voice": "ff_siwis", "speed": 1.0},
    "spanish": {"lang_code": "e", "voice": "ef_dora", "speed": 1.0},
    "italian": {"lang_code": "i", "voice": "if_sara", "speed": 1.0},
}


def _expand_path(value: str) -> str:
    return os.path.expanduser(os.path.expandvars(value))


def _default_cache_dir() -> str:
    cache_root = os.environ.get("XDG_CACHE_HOME", "~/.cache")
    return _expand_path(str(Path(cache_root) / "tagarela"))


def _default_config_path() -> Path:
    config_root = os.environ.get("XDG_CONFIG_HOME", "~/.config")
    return Path(_expand_path(str(Path(config_root) / "tagarela" / "config.toml")))


def _default_settings_data() -> dict[str, Any]:
    return {
        "server": {"host": "127.0.0.1", "port": 5111, "max_text_length": 100_000},
        "detection": {
            "min_relative_distance": 0.0,
            "low_accuracy": False,
            "min_span_words": 3,
            "bias_language": None,
            "bias_weight": 0.0,
        },
        "audio": {"cache_dir": _default_cache_dir()},
        "mpv": {"extra_args": []},
        "default_language": "portuguese",
        "voices": {name: data.copy() for name, data in _DEFAULT_VOICES.items()},
    }


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in override.items():
        if (
            key in merged
            and isinstance(merged[key], dict)
            and isinstance(value, dict)
        ):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


class VoiceConfig(BaseModel):
    """Voice selection for one language."""

    model_config = ConfigDict(extra="forbid")

    lang_code: str
    voice: str
    speed: float = 1.0


class ServerConfig(BaseModel):
    """HTTP server configuration."""

    model_config = ConfigDict(extra="forbid")

    host: str = "127.0.0.1"
    port: int = 5111
    max_text_length: int = 100_000


class DetectionConfig(BaseModel):
    """Text detection heuristics."""

    model_config = ConfigDict(extra="forbid")

    min_relative_distance: float = 0.0
    low_accuracy: bool = False
    min_span_words: int = 3
    bias_language: str | None = None
    bias_weight: float = Field(default=0.0, ge=0.0)


class AudioConfig(BaseModel):
    """Audio cache configuration."""

    model_config = ConfigDict(extra="forbid")

    cache_dir: str = Field(default_factory=_default_cache_dir)


class MpvConfig(BaseModel):
    """mpv playback configuration."""

    model_config = ConfigDict(extra="forbid")

    extra_args: list[str] = Field(default_factory=list)


class Settings(BaseModel):
    """Top-level application settings."""

    model_config = ConfigDict(extra="ignore")

    server: ServerConfig = Field(default_factory=ServerConfig)
    detection: DetectionConfig = Field(default_factory=DetectionConfig)
    audio: AudioConfig = Field(default_factory=AudioConfig)
    mpv: MpvConfig = Field(default_factory=MpvConfig)
    default_language: str = "portuguese"
    voices: dict[str, VoiceConfig] = Field(default_factory=dict)


def _normalize_audio_cache_dir(settings_data: dict[str, Any]) -> None:
    audio = settings_data.get("audio")
    if isinstance(audio, dict) and "cache_dir" in audio:
        audio["cache_dir"] = _expand_path(str(audio["cache_dir"]))


def _validate_language_names(settings_data: dict[str, Any]) -> None:
    default_language = settings_data.get("default_language", "portuguese")
    voices = settings_data.get("voices", {})
    detection = settings_data.get("detection", {})
    bias_language = detection.get("bias_language") if isinstance(detection, dict) else None
    unsupported = [name for name in voices if name not in _SUPPORTED_LANGUAGE_SET]
    bias_invalid = bias_language is not None and bias_language not in _SUPPORTED_LANGUAGE_SET
    if default_language not in _SUPPORTED_LANGUAGE_SET or unsupported or bias_invalid:
        supported = ", ".join(SUPPORTED_LANGUAGES)
        raise ValueError(f"supported languages: {supported}")
    if default_language not in voices:
        raise ValueError(f"default_language {default_language!r} has no configured voice")


def load_settings(path: str | None = None) -> Settings:
    """Load settings from TOML, merging with built-in defaults."""

    config_path: Path | None
    if path is not None:
        config_path = Path(_expand_path(path))
    else:
        env_path = os.environ.get("TAGARELA_CONFIG")
        if env_path:
            config_path = Path(_expand_path(env_path))
        else:
            config_path = _default_config_path()

    data = _default_settings_data()
    if config_path.exists():
        with config_path.open("rb") as fh:
            loaded = tomllib.load(fh)
        if not isinstance(loaded, dict):
            raise ValueError("configuration root must be a TOML table")
        data = _deep_merge(data, loaded)

    _normalize_audio_cache_dir(data)
    _validate_language_names(data)
    return Settings.model_validate(data)


__all__ = [
    "AudioConfig",
    "DetectionConfig",
    "MpvConfig",
    "ServerConfig",
    "Settings",
    "SUPPORTED_LANGUAGES",
    "VoiceConfig",
    "load_settings",
]
