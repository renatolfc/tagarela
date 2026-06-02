from __future__ import annotations

from unittest.mock import patch

from tagarela.client.doctor import Check, collect_checks, render, run_doctor


def test_python_version_check_ok_on_current_interpreter():
    checks = collect_checks()
    py_check = next(c for c in checks if c.name == "Python version")
    assert py_check.ok is True


def test_server_deps_fail_and_run_doctor_nonzero(tmp_settings):
    with patch("tagarela.client.doctor.importlib.util.find_spec", return_value=None):
        checks = collect_checks(tmp_settings)
        server_check = next(c for c in checks if c.name == "server deps")
        assert server_check.ok is False

        result = run_doctor(tmp_settings)
        assert result != 0


def test_render_includes_fail_and_hint_text():
    hint = "sudo apt install espeak-ng"
    failing = Check(name="espeak-ng", ok=False, detail="not found", hint=hint)
    passing = Check(name="Python version", ok=True, detail="3.11.0")
    output = render([failing, passing])
    assert "FAIL" in output
    assert hint in output


def test_gpu_check_never_fails(tmp_settings):
    checks = collect_checks(tmp_settings)
    gpu_check = next(c for c in checks if c.name == "GPU")
    assert gpu_check.ok is True


def test_run_doctor_returns_zero_when_all_pass():
    all_pass = [
        Check(name="a", ok=True, detail="ok", hard=True),
        Check(name="b", ok=True, detail="ok", hard=False),
    ]
    with patch("tagarela.client.doctor.collect_checks", return_value=all_pass):
        assert run_doctor() == 0


def test_run_doctor_returns_nonzero_on_any_failure():
    with_failure = [
        Check(name="a", ok=True, detail="ok"),
        Check(name="b", ok=False, detail="bad", hard=False),
    ]
    with patch("tagarela.client.doctor.collect_checks", return_value=with_failure):
        assert run_doctor() == 1
