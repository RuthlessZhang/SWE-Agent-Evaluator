from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from swe_eval.models import CommandResult
from swe_eval.utils.subprocess_utils import run_command


class PatchApplyResult(BaseModel):
    patch_path: str
    repo_path: str
    mode: Literal["check", "apply"]
    status: Literal[
        "check_passed",
        "check_failed",
        "applied",
        "apply_failed",
        "dirty_worktree",
    ]
    applied: bool
    check_result: CommandResult
    apply_result: CommandResult | None = None
    dirty_files: list[str] = []

    @property
    def succeeded(self) -> bool:
        return self.status in {"check_passed", "applied"}


def resolve_patch_path(*, run_dir: str | Path | None = None, patch_path: str | Path | None = None) -> Path:
    if bool(run_dir) == bool(patch_path):
        raise ValueError("provide exactly one of run_dir or patch_path")

    resolved = Path(patch_path) if patch_path else Path(run_dir) / "artifacts" / "patch.diff"
    resolved = resolved.resolve()
    if not resolved.exists():
        raise FileNotFoundError(f"patch file not found: {resolved}")
    if not resolved.is_file():
        raise ValueError(f"patch path is not a file: {resolved}")
    if resolved.stat().st_size == 0:
        raise ValueError(f"patch file is empty: {resolved}")
    return resolved


def check_or_apply_patch(
    *,
    repo: str | Path,
    run_dir: str | Path | None = None,
    patch_path: str | Path | None = None,
    apply: bool = False,
    yes: bool = False,
    allow_dirty: bool = False,
    timeout_sec: int = 300,
) -> PatchApplyResult:
    repo_path = Path(repo).resolve()
    patch = resolve_patch_path(run_dir=run_dir, patch_path=patch_path)

    if not repo_path.exists():
        raise FileNotFoundError(f"repo path not found: {repo_path}")
    if not repo_path.is_dir():
        raise ValueError(f"repo path is not a directory: {repo_path}")
    if apply and not yes:
        raise ValueError("applying a patch requires --yes")

    git_root_result = run_command(["git", "rev-parse", "--show-toplevel"], cwd=repo_path, timeout_sec=timeout_sec)
    if not git_root_result.succeeded:
        raise ValueError(f"repo path is not inside a Git repository: {repo_path}")
    repo_path = Path(git_root_result.stdout.strip()).resolve()

    check_result = run_command(["git", "apply", "--check", str(patch)], cwd=repo_path, timeout_sec=timeout_sec)
    if not check_result.succeeded:
        return PatchApplyResult(
            patch_path=str(patch),
            repo_path=str(repo_path),
            mode="apply" if apply else "check",
            status="check_failed",
            applied=False,
            check_result=check_result,
        )

    if not apply:
        return PatchApplyResult(
            patch_path=str(patch),
            repo_path=str(repo_path),
            mode="check",
            status="check_passed",
            applied=False,
            check_result=check_result,
        )

    dirty_files: list[str] = []
    if not allow_dirty:
        status_result = run_command(["git", "status", "--porcelain"], cwd=repo_path, timeout_sec=timeout_sec)
        dirty_files = [line.strip() for line in status_result.stdout.splitlines() if line.strip()]
        if dirty_files:
            return PatchApplyResult(
                patch_path=str(patch),
                repo_path=str(repo_path),
                mode="apply",
                status="dirty_worktree",
                applied=False,
                check_result=check_result,
                dirty_files=dirty_files,
            )

    apply_result = run_command(["git", "apply", str(patch)], cwd=repo_path, timeout_sec=timeout_sec)
    return PatchApplyResult(
        patch_path=str(patch),
        repo_path=str(repo_path),
        mode="apply",
        status="applied" if apply_result.succeeded else "apply_failed",
        applied=apply_result.succeeded,
        check_result=check_result,
        apply_result=apply_result,
        dirty_files=dirty_files,
    )
