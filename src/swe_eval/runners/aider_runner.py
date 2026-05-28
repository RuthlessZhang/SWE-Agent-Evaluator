from __future__ import annotations

from pathlib import Path
import shutil

from swe_eval.aider_config import infer_model_from_command, required_env_vars_for_model
from swe_eval.models import AgentConfig, AgentRunResult, Task
from swe_eval.runners.base import CommandAgentRunner, render_command
from swe_eval.utils.file_utils import ensure_dir, write_text
from swe_eval.utils.env_utils import get_env_value
from swe_eval.utils.subprocess_utils import run_command
from swe_eval.utils.time_utils import utc_now_iso


class AiderRunner(CommandAgentRunner):
    def run(self, task: Task, agent_config: AgentConfig, workspace: Path, run_dir: Path) -> AgentRunResult:
        if not agent_config.command:
            raise ValueError(f"agent '{agent_config.name}' requires a command")

        logs_dir = ensure_dir(run_dir / "logs")
        command = render_command(agent_config.command, task, workspace)
        command = _augment_aider_command(command, task)
        env = dict(agent_config.env)
        env.setdefault("PYTHONIOENCODING", "utf-8")
        env.setdefault("PYTHONUTF8", "1")
        _populate_provider_env(env, command)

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
        chat_history_path = _copy_aider_chat_history(workspace, logs_dir)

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
                "runner": "aider",
                "aider_chat_history_path": str(chat_history_path) if chat_history_path else None,
            },
        )
        write_text(
            run_dir / "logs" / "aider_runner_notes.txt",
            "\n".join(
                [
                    "Aider runner executed as a non-interactive CLI command.",
                    "Recommended benchmark flags include --yes-always, --no-auto-commits,",
                    "--no-dirty-commits, --test-cmd, --no-stream and --no-pretty.",
                    "The evaluator collects patch.diff after Aider exits.",
                ]
            )
            + "\n",
        )
        return result


def _populate_provider_env(env: dict[str, str], command: list[str]) -> None:
    model = infer_model_from_command(command)
    for name in required_env_vars_for_model(model):
        if env.get(name):
            continue
        value = get_env_value(name)
        if value:
            env[name] = value


def _augment_aider_command(command: list[str], task: Task) -> list[str]:
    augmented = list(command)
    if "--no-show-model-warnings" not in augmented:
        insert_at = 1 if augmented else 0
        augmented[insert_at:insert_at] = ["--no-show-model-warnings"]

    has_file_arg = "--file" in augmented or any(part.startswith("--file=") for part in augmented)
    if not has_file_arg:
        insert_at = _message_index(augmented)
        file_args: list[str] = []
        for allowed_path in task.allowed_paths:
            if allowed_path:
                file_args.extend(["--file", allowed_path])
        if file_args:
            augmented[insert_at:insert_at] = file_args
    return augmented


def _message_index(command: list[str]) -> int:
    try:
        return command.index("--message")
    except ValueError:
        return len(command)


def _copy_aider_chat_history(workspace: Path, logs_dir: Path) -> Path | None:
    source = workspace / ".aider.chat.history.md"
    if not source.exists():
        return None
    target = logs_dir / "aider_chat_history.md"
    shutil.copyfile(source, target)
    return target
