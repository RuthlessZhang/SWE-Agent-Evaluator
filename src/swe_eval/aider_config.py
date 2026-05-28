from __future__ import annotations

import os
import shutil
from dataclasses import dataclass

from swe_eval.models import AgentConfig
from swe_eval.runners.base import render_command
from swe_eval.utils.env_utils import get_env_value


@dataclass(frozen=True)
class AiderDoctorResult:
    executable_path: str | None
    model: str | None
    required_env_vars: list[str]
    missing_env_vars: list[str]
    command: list[str]

    @property
    def ok(self) -> bool:
        return self.executable_path is not None and not self.missing_env_vars


def infer_model_from_command(command: list[str]) -> str | None:
    for index, part in enumerate(command):
        if part == "--model" and index + 1 < len(command):
            return command[index + 1]
    return None


def required_env_vars_for_model(model: str | None) -> list[str]:
    if not model:
        return []
    normalized = model.lower()
    if normalized.startswith("openai/") or normalized.startswith("gpt-"):
        return ["OPENAI_API_KEY"]
    if normalized.startswith("anthropic/") or "claude" in normalized:
        return ["ANTHROPIC_API_KEY"]
    if normalized.startswith("deepseek/"):
        return ["DEEPSEEK_API_KEY"]
    if normalized.startswith("gemini/") or normalized.startswith("google/"):
        return ["GEMINI_API_KEY"]
    return []


def doctor_aider(agent_config: AgentConfig) -> AiderDoctorResult:
    command = render_command(
        agent_config.command,
        _DummyTask(),
        workspace=_DummyPath(),
    )
    executable = command[0] if command else "aider"
    executable_path = shutil.which(executable)
    model = infer_model_from_command(command)
    required = required_env_vars_for_model(model)
    missing = [name for name in required if not get_env_value(name)]
    return AiderDoctorResult(
        executable_path=executable_path,
        model=model,
        required_env_vars=required,
        missing_env_vars=missing,
        command=command,
    )


class _DummyTask:
    id = "doctor_task"
    repo = "repo"
    base_commit = "HEAD"
    instruction = "Fix the failing test."
    test_command = "python -m pytest"
    allowed_paths: list[str] = []


class _DummyPath:
    def __str__(self) -> str:
        return "workspace"
