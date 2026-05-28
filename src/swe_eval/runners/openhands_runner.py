from __future__ import annotations

import os
from pathlib import Path

from swe_eval.models import AgentConfig, AgentRunResult, Task
from swe_eval.runners.base import CommandAgentRunner, render_command
from swe_eval.utils.file_utils import ensure_dir, write_text
from swe_eval.utils.subprocess_utils import run_command
from swe_eval.utils.time_utils import utc_now_iso


class OpenHandsRunner(CommandAgentRunner):
    def run(self, task: Task, agent_config: AgentConfig, workspace: Path, run_dir: Path) -> AgentRunResult:
        if not agent_config.command:
            raise ValueError(f"agent '{agent_config.name}' requires a command")

        logs_dir = ensure_dir(run_dir / "logs")
        openhands_command = _augment_openhands_command(render_command(agent_config.command, task, workspace), task)
        command = _wrap_command_for_runtime(openhands_command, workspace=workspace, run_dir=run_dir)

        env = dict(agent_config.env)
        env.setdefault("PYTHONIOENCODING", "utf-8")
        env.setdefault("PYTHONUTF8", "1")
        env.setdefault("OPENHANDS_SUPPRESS_BANNER", "1")

        start_time = utc_now_iso()
        timeout = agent_config.timeout_sec or task.timeout_sec
        result_command = run_command(command, cwd=workspace, timeout_sec=timeout, env=env)
        end_time = utc_now_iso()

        stdout_path = write_text(logs_dir / "agent_stdout.log", result_command.stdout)
        stderr_path = write_text(logs_dir / "agent_stderr.log", result_command.stderr)
        raw_log = result_command.stdout
        if result_command.stderr:
            raw_log = raw_log + "\n[stderr]\n" + result_command.stderr
        raw_log_path = write_text(logs_dir / "raw_agent.log", raw_log)

        if result_command.timeout:
            status = "timeout"
        elif result_command.exit_code == 0:
            status = "completed"
        else:
            status = "failed"

        result = AgentRunResult(
            task_id=task.id,
            agent_name=agent_config.name,
            status=status,
            start_time=start_time,
            end_time=end_time,
            runtime_sec=result_command.runtime_sec,
            exit_code=result_command.exit_code,
            raw_log_path=str(raw_log_path),
            stdout_path=str(stdout_path),
            stderr_path=str(stderr_path),
            error_message=None if result_command.exit_code == 0 else result_command.stderr.strip() or None,
            metadata={
                "command": command,
                "openhands_command": openhands_command,
                "runner": "openhands",
                "openhands_json_log_path": str(stdout_path),
            },
        )
        write_text(
            run_dir / "logs" / "openhands_runner_notes.txt",
            "\n".join(
                [
                    "OpenHands runner executed in headless JSON mode.",
                    "On Windows, the evaluator invokes the OpenHands CLI through WSL.",
                    "The runner passes --override-with-envs so OpenHands reads LLM_MODEL and LLM_API_KEY.",
                    "The evaluator collects patch.diff after OpenHands exits.",
                ]
            )
            + "\n",
        )
        return result


def _augment_openhands_command(command: list[str], task: Task) -> list[str]:
    augmented = list(command)
    if not augmented:
        augmented = ["openhands"]

    _ensure_flag(augmented, "--headless")
    _ensure_flag(augmented, "--json")
    _ensure_flag(augmented, "--always-approve")
    _ensure_flag(augmented, "--exit-without-confirmation")
    _ensure_flag(augmented, "--override-with-envs")

    prompt = _build_openhands_instruction(task)
    task_index = _task_arg_index(augmented)
    if task_index is None:
        augmented.extend(["--task", prompt])
    elif task_index + 1 < len(augmented):
        augmented[task_index + 1] = prompt
    else:
        augmented.append(prompt)
    return augmented


def _ensure_flag(command: list[str], flag: str) -> None:
    if flag not in command:
        command.append(flag)


def _task_arg_index(command: list[str]) -> int | None:
    for index, part in enumerate(command):
        if part in {"--task", "-t"}:
            return index
    return None


def _build_openhands_instruction(task: Task) -> str:
    lines = [
        task.instruction.strip(),
        "",
        "Repository task context:",
        "- You are already running inside an isolated workspace for this task.",
        "- Do not modify tests unless the instruction explicitly asks you to.",
        f"- Target test command: {task.test_command}",
    ]
    if task.full_test_command:
        lines.append(f"- Full test command: {task.full_test_command}")
    if task.allowed_paths:
        lines.append(f"- Prefer editing only these paths: {', '.join(task.allowed_paths)}")
    lines.extend(
        [
            "",
            "After making the fix, run the target test command and leave the workspace with the code changes applied.",
        ]
    )
    return "\n".join(lines)


def _wrap_command_for_runtime(command: list[str], *, workspace: Path, run_dir: Path) -> list[str]:
    if not _should_use_wsl(command):
        return command

    logs_dir = ensure_dir(run_dir / "logs")
    script_path = logs_dir / "openhands_wsl_runner.sh"
    script_path.write_text(_wsl_runner_script(), encoding="utf-8", newline="\n")
    script_wsl = _to_wsl_path(script_path)
    workspace_wsl = _to_wsl_path(workspace)
    return ["wsl", "bash", script_wsl, workspace_wsl, *command]


def _should_use_wsl(command: list[str]) -> bool:
    if os.name != "nt":
        return False
    if command and command[0].lower() == "wsl":
        return False
    return True


def _to_wsl_path(path: Path) -> str:
    result = run_command(["wsl", "wslpath", "-a", str(path.resolve()).replace("\\", "/")], timeout_sec=30)
    if not result.succeeded:
        raise RuntimeError(f"failed to convert path for WSL: {path}\n{result.stderr}")
    return result.stdout.strip()


def _wsl_runner_script() -> str:
    return """#!/usr/bin/env bash
set -euo pipefail

WORKSPACE="$1"
shift

export PATH="$HOME/.local/bin:$PATH"
export OPENHANDS_SUPPRESS_BANNER="${OPENHANDS_SUPPRESS_BANNER:-1}"
if [ -f "$HOME/.bashrc" ]; then
  source "$HOME/.bashrc" >/dev/null 2>&1 || true
fi
if [ -z "${LLM_API_KEY:-}" ] && [ -n "${DEEPSEEK_API_KEY:-}" ]; then
  export LLM_API_KEY="$DEEPSEEK_API_KEY"
fi

cd "$WORKSPACE"
exec "$@"
"""
