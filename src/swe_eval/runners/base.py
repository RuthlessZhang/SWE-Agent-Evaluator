from __future__ import annotations

import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Mapping

from swe_eval.models import AgentConfig, AgentRunResult, Task
from swe_eval.utils.file_utils import ensure_dir, write_text
from swe_eval.utils.subprocess_utils import run_command
from swe_eval.utils.time_utils import utc_now_iso


class AgentRunner(ABC):
    @abstractmethod
    def run(self, task: Task, agent_config: AgentConfig, workspace: Path, run_dir: Path) -> AgentRunResult:
        raise NotImplementedError


class SafeFormatDict(dict[str, str]):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def render_command(command: list[str], task: Task, workspace: Path) -> list[str]:
    context: Mapping[str, str] = SafeFormatDict(
        {
            "instruction": task.instruction,
            "task_id": task.id,
            "workspace": str(workspace),
            "test_command": task.test_command,
            "repo": task.repo,
            "base_commit": task.base_commit,
            "allowed_files": " ".join(task.allowed_paths),
        }
    )
    return [part.format_map(context) for part in command]


class CommandAgentRunner(AgentRunner):
    def run(self, task: Task, agent_config: AgentConfig, workspace: Path, run_dir: Path) -> AgentRunResult:
        if not agent_config.command:
            raise ValueError(f"agent '{agent_config.name}' requires a command")

        logs_dir = ensure_dir(run_dir / "logs")
        command = render_command(agent_config.command, task, workspace)
        start_time = utc_now_iso()
        timeout = agent_config.timeout_sec or task.timeout_sec
        result = run_command(command, cwd=workspace, timeout_sec=timeout, env=agent_config.env)
        end_time = utc_now_iso()

        stdout_path = write_text(logs_dir / "agent_stdout.log", result.stdout)
        stderr_path = write_text(logs_dir / "agent_stderr.log", result.stderr)
        raw_log = result.stdout
        if result.stderr:
            raw_log = raw_log + "\n[stderr]\n" + result.stderr
        raw_log_path = write_text(logs_dir / "raw_agent.log", raw_log)

        if result.timeout:
            status = "timeout"
        elif result.exit_code == 0:
            status = "completed"
        else:
            status = "failed"

        return AgentRunResult(
            task_id=task.id,
            agent_name=agent_config.name,
            status=status,
            start_time=start_time,
            end_time=end_time,
            runtime_sec=result.runtime_sec,
            exit_code=result.exit_code,
            raw_log_path=str(raw_log_path),
            stdout_path=str(stdout_path),
            stderr_path=str(stderr_path),
            error_message=None if result.exit_code == 0 else result.stderr.strip() or None,
            metadata={"command": command},
        )


class DummyRunner(AgentRunner):
    def run(self, task: Task, agent_config: AgentConfig, workspace: Path, run_dir: Path) -> AgentRunResult:
        logs_dir = ensure_dir(run_dir / "logs")
        start_time = utc_now_iso()
        start = time.perf_counter()
        messages: list[str] = [f"Dummy runner started for task {task.id}."]

        try:
            edits = task.metadata.get("dummy_edits", {})
            if not isinstance(edits, dict):
                raise ValueError("metadata.dummy_edits must be an object mapping file paths to content")
            for relative_path, content in edits.items():
                target = (workspace / str(relative_path)).resolve()
                workspace_root = workspace.resolve()
                if workspace_root not in target.parents and target != workspace_root:
                    raise ValueError(f"dummy edit path escapes workspace: {relative_path}")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(str(content), encoding="utf-8")
                messages.append(f"Edited {relative_path}.")

            command = task.metadata.get("dummy_command")
            if command:
                if not isinstance(command, str):
                    raise ValueError("metadata.dummy_command must be a string")
                command_result = run_command(command, cwd=workspace, timeout_sec=agent_config.timeout_sec or task.timeout_sec)
                messages.append(f"Ran command: {command}")
                messages.append(command_result.stdout)
                if command_result.stderr:
                    messages.append("[stderr]")
                    messages.append(command_result.stderr)
                if not command_result.succeeded:
                    status = "timeout" if command_result.timeout else "failed"
                    error_message = command_result.stderr.strip() or "dummy command failed"
                    exit_code = command_result.exit_code
                else:
                    status = "completed"
                    error_message = None
                    exit_code = 0
            else:
                status = "completed"
                error_message = None
                exit_code = 0
        except Exception as exc:
            status = "error"
            error_message = str(exc)
            exit_code = -1
            messages.append(f"Error: {exc}")

        runtime = time.perf_counter() - start
        end_time = utc_now_iso()
        raw_log_path = write_text(logs_dir / "raw_agent.log", "\n".join(messages))
        stdout_path = write_text(logs_dir / "agent_stdout.log", "\n".join(messages))
        stderr_path = write_text(logs_dir / "agent_stderr.log", error_message or "")

        return AgentRunResult(
            task_id=task.id,
            agent_name=agent_config.name,
            status=status,  # type: ignore[arg-type]
            start_time=start_time,
            end_time=end_time,
            runtime_sec=runtime,
            exit_code=exit_code,
            raw_log_path=str(raw_log_path),
            stdout_path=str(stdout_path),
            stderr_path=str(stderr_path),
            error_message=error_message,
            metadata={"runner": "dummy"},
        )


def build_runner(agent_config: AgentConfig) -> AgentRunner:
    if agent_config.type == "dummy":
        return DummyRunner()
    if agent_config.type == "openhands":
        from swe_eval.runners.openhands_runner import OpenHandsRunner

        return OpenHandsRunner()
    if agent_config.type == "aider":
        from swe_eval.runners.aider_runner import AiderRunner

        return AiderRunner()
    raise ValueError(f"unsupported agent type: {agent_config.type}")
