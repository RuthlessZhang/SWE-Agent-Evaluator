from __future__ import annotations

import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from swe_eval.aider_config import required_env_vars_for_model
from swe_eval.models import AgentConfig
from swe_eval.runners.base import render_command
from swe_eval.runners.openhands_runner import _augment_openhands_command
from swe_eval.utils.subprocess_utils import run_command


@dataclass(frozen=True)
class OpenHandsDoctorResult:
    executable_path: str | None
    version: str | None
    model: str | None
    api_key_available: bool
    missing_env_vars: list[str]
    command: list[str]
    runs_through_wsl: bool
    error_message: str | None = None

    @property
    def ok(self) -> bool:
        return self.executable_path is not None and self.api_key_available and not self.error_message


def doctor_openhands(agent_config: AgentConfig) -> OpenHandsDoctorResult:
    command = _augment_openhands_command(
        render_command(agent_config.command, _DummyTask(), workspace=_DummyPath()),
        _DummyTask(),
    )
    if _should_check_wsl(command):
        return _doctor_openhands_wsl(command)
    return _doctor_openhands_native(command)


def _doctor_openhands_native(command: list[str]) -> OpenHandsDoctorResult:
    executable = command[0] if command else "openhands"
    executable_path = shutil.which(executable)
    version = None
    error_message = None
    if executable_path:
        version_result = run_command([executable, "--version"], timeout_sec=60)
        if version_result.succeeded:
            version = version_result.stdout.strip().splitlines()[0] if version_result.stdout.strip() else None
        else:
            error_message = version_result.stderr.strip() or "failed to run openhands --version"

    model = os.environ.get("LLM_MODEL")
    api_key_available = bool(os.environ.get("LLM_API_KEY"))
    provider_vars = required_env_vars_for_model(model)
    missing = []
    if not model:
        missing.append("LLM_MODEL")
    if not api_key_available and not any(os.environ.get(name) for name in provider_vars):
        missing.append("LLM_API_KEY")

    return OpenHandsDoctorResult(
        executable_path=executable_path,
        version=version,
        model=model,
        api_key_available=api_key_available or any(os.environ.get(name) for name in provider_vars),
        missing_env_vars=missing,
        command=command,
        runs_through_wsl=False,
        error_message=error_message,
    )


def _doctor_openhands_wsl(command: list[str]) -> OpenHandsDoctorResult:
    if not shutil.which("wsl"):
        return OpenHandsDoctorResult(
            executable_path=None,
            version=None,
            model=None,
            api_key_available=False,
            missing_env_vars=["wsl"],
            command=["wsl", *command],
            runs_through_wsl=True,
            error_message="wsl executable not found",
        )

    script = """
export PATH="$HOME/.local/bin:$PATH"
if [ -f "$HOME/.bashrc" ]; then
  source "$HOME/.bashrc" >/dev/null 2>&1 || true
fi
if [ -z "${LLM_API_KEY:-}" ] && [ -n "${DEEPSEEK_API_KEY:-}" ]; then
  export LLM_API_KEY="$DEEPSEEK_API_KEY"
fi
printf 'OPENHANDS_PATH=%s\n' "$(command -v openhands || true)"
printf 'LLM_MODEL=%s\n' "${LLM_MODEL:-}"
if [ -n "${LLM_API_KEY:-}" ]; then printf 'LLM_API_KEY_SET=1\n'; else printf 'LLM_API_KEY_SET=0\n'; fi
openhands --version 2>/dev/null | head -1 || true
"""
    result = _run_wsl_script(script)
    values = _parse_key_values(result.stdout)
    executable_path = values.get("OPENHANDS_PATH") or None
    model = values.get("LLM_MODEL") or None
    api_key_available = values.get("LLM_API_KEY_SET") == "1"
    version = _first_non_key_value_line(result.stdout)
    missing: list[str] = []
    if not executable_path:
        missing.append("openhands")
    if not model:
        missing.append("LLM_MODEL")
    if not api_key_available:
        provider_vars = required_env_vars_for_model(model)
        missing.append(provider_vars[0] if provider_vars else "LLM_API_KEY")

    return OpenHandsDoctorResult(
        executable_path=executable_path,
        version=version,
        model=model,
        api_key_available=api_key_available,
        missing_env_vars=missing,
        command=["wsl", "bash", "<runner-script>", "<workspace>", *command],
        runs_through_wsl=True,
        error_message=None if result.succeeded else result.stderr.strip() or None,
    )


def _should_check_wsl(command: list[str]) -> bool:
    if os.name != "nt":
        return False
    if command and command[0].lower() == "wsl":
        return False
    return True


def _run_wsl_script(script: str):
    with tempfile.TemporaryDirectory(prefix="swe-eval-openhands-") as temp_dir:
        script_path = Path(temp_dir) / "doctor_openhands.sh"
        script_path.write_text(script.lstrip().replace("\r\n", "\n").replace("\r", "\n"), encoding="utf-8", newline="\n")
        path_result = run_command(["wsl", "wslpath", "-a", str(script_path).replace("\\", "/")], timeout_sec=30)
        if not path_result.succeeded:
            return path_result
        return run_command(["wsl", "bash", path_result.stdout.strip()], timeout_sec=90)


def _parse_key_values(output: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in output.splitlines():
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def _first_non_key_value_line(output: str) -> str | None:
    for line in output.splitlines():
        stripped = line.strip()
        if stripped and "=" not in stripped:
            return stripped
    return None


class _DummyTask:
    id = "doctor_task"
    repo = "repo"
    base_commit = "HEAD"
    instruction = "Fix the failing test."
    test_command = "python -m pytest"
    full_test_command = None
    allowed_paths: list[str] = []


class _DummyPath:
    def __str__(self) -> str:
        return "workspace"
