from __future__ import annotations

import pytest

from tagarela.config import _validate_language_names, load_settings


def test_default_language_without_a_voice_is_rejected():
    data = {
        "default_language": "italian",
        "voices": {"portuguese": {"lang_code": "p", "voice": "pf_dora", "speed": 1.0}},
        "detection": {"bias_language": None, "bias_weight": 0.0},
    }
    with pytest.raises(ValueError, match="default_language"):
        _validate_language_names(data)


def test_shipped_defaults_satisfy_the_voice_invariant(tmp_path):
    settings = load_settings(str(tmp_path / "absent.toml"))
    assert settings.default_language in settings.voices
