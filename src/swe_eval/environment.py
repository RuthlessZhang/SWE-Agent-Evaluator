from __future__ import annotations

from pathlib import Path

from swe_eval.models import PreparedEnvironment, Task
from swe_eval.utils.file_utils import ensure_dir, write_json, write_text
from swe_eval.utils.git_utils import checkout_commit, clone_repo
from swe_eval.utils.subprocess_utils import run_command


class EnvironmentError(RuntimeError):
    pass


class EnvironmentManager:
    def __init__(self, command_timeout_sec: int = 600) -> None:
        self.command_timeout_sec = command_timeout_sec

    def prepare(self, task: Task, run_dir: Path) -> PreparedEnvironment:
        ensure_dir(run_dir)
        workspace = run_dir / "workspace"
        if workspace.exists():
            raise EnvironmentError(f"workspace already exists: {workspace}")

        clone_result = clone_repo(task.repo, workspace, timeout_sec=self.command_timeout_sec)
        write_text(run_dir / "logs" / "clone_stdout.log", clone_result.stdout)
        write_text(run_dir / "logs" / "clone_stderr.log", clone_result.stderr)
        write_json(run_dir / "clone_result.json", clone_result)
        if not clone_result.succeeded:
            raise EnvironmentError(f"git clone failed: {clone_result.stderr.strip()}")

        checkout_result = checkout_commit(workspace, task.base_commit, timeout_sec=self.command_timeout_sec)
        write_text(run_dir / "logs" / "checkout_stdout.log", checkout_result.stdout)
        write_text(run_dir / "logs" / "checkout_stderr.log", checkout_result.stderr)
        write_json(run_dir / "checkout_result.json", checkout_result)
        if not checkout_result.succeeded:
            raise EnvironmentError(f"git checkout failed: {checkout_result.stderr.strip()}")

        setup_result = None
        if task.setup_command:
            setup_result = run_command(
                task.setup_command,
                cwd=workspace,
                timeout_sec=min(task.timeout_sec, self.command_timeout_sec),
            )
            write_text(run_dir / "logs" / "setup_stdout.log", setup_result.stdout)
            write_text(run_dir / "logs" / "setup_stderr.log", setup_result.stderr)
            write_json(run_dir / "setup_result.json", setup_result)

        prepared = PreparedEnvironment(workspace_path=str(workspace), setup_result=setup_result)
        write_json(run_dir / "environment.json", prepared)
        return prepared

