from __future__ import annotations

from pathlib import Path
from typing import Any

from swe_eval.models import Task
from swe_eval.utils.file_utils import ensure_dir, write_json
from swe_eval.utils.subprocess_utils import run_command


class TaskCreationError(ValueError):
    pass


def create_task_from_repo(
    *,
    repo: str | Path,
    task_id: str,
    instruction: str,
    test_command: str,
    output_path: str | Path,
    base_commit: str | None = None,
    setup_command: str | None = None,
    full_test_command: str | None = None,
    timeout_sec: int = 1800,
    allowed_paths: list[str] | None = None,
    language: str = "python",
    metadata: dict[str, Any] | None = None,
    wrap_tasks: bool = False,
) -> Task:
    repo_path = Path(repo).expanduser().resolve()
    if not repo_path.exists():
        raise TaskCreationError(f"repo path does not exist: {repo_path}")
    if not repo_path.is_dir():
        raise TaskCreationError(f"repo path must be a directory: {repo_path}")

    repo_root = _git_repo_root(repo_path)
    commit = base_commit or _git_stdout(["git", "rev-parse", "HEAD"], cwd=repo_root)
    task = Task(
        id=task_id,
        repo=str(repo_root),
        base_commit=commit,
        instruction=instruction,
        test_command=test_command,
        setup_command=setup_command,
        full_test_command=full_test_command,
        timeout_sec=timeout_sec,
        allowed_paths=allowed_paths or [],
        language=language,
        metadata=metadata or {},
    )

    output_path = Path(output_path)
    ensure_dir(output_path.parent)
    if wrap_tasks:
        write_json(output_path, {"tasks": [task.model_dump(mode="json")]})
    else:
        write_json(output_path, task)
    return task


def _git_repo_root(path: Path) -> Path:
    result = run_command(["git", "rev-parse", "--show-toplevel"], cwd=path, timeout_sec=120)
    if not result.succeeded:
        raise TaskCreationError(f"path is not inside a Git repository: {path}\n{result.stderr.strip()}")
    return Path(result.stdout.strip()).resolve()


def _git_stdout(command: list[str], *, cwd: Path) -> str:
    result = run_command(command, cwd=cwd, timeout_sec=120)
    if not result.succeeded:
        raise TaskCreationError(f"git command failed in {cwd}: {' '.join(command)}\n{result.stderr.strip()}")
    return result.stdout.strip()

