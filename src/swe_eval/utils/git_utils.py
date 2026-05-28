from __future__ import annotations

from pathlib import Path

from swe_eval.models import CommandResult
from swe_eval.utils.subprocess_utils import run_command

AIDER_ARTIFACT_PATTERNS = [
    ".aider.chat.history.md",
    ".aider.input.history",
    ".aider.tags.cache.v4",
]
GENERATED_ARTIFACT_PATTERNS = [
    "__pycache__",
    ".pytest_cache",
]
IGNORED_ARTIFACT_PATTERNS = AIDER_ARTIFACT_PATTERNS + GENERATED_ARTIFACT_PATTERNS


def clone_repo(repo: str, destination: Path, timeout_sec: int = 600) -> CommandResult:
    return run_command(["git", "clone", repo, str(destination)], timeout_sec=timeout_sec)


def checkout_commit(workspace: Path, commit: str, timeout_sec: int = 300) -> CommandResult:
    return run_command(["git", "checkout", commit], cwd=workspace, timeout_sec=timeout_sec)


def collect_diff(workspace: Path) -> str:
    result = run_command(
        ["git", "diff", "--", ".", *[f":(exclude){pattern}" for pattern in IGNORED_ARTIFACT_PATTERNS]],
        cwd=workspace,
        timeout_sec=300,
    )
    return result.stdout


def collect_changed_files(workspace: Path) -> list[str]:
    result = run_command(["git", "status", "--porcelain"], cwd=workspace, timeout_sec=300)
    files: list[str] = []
    for raw_line in result.stdout.splitlines():
        if not raw_line.strip():
            continue
        path = raw_line[3:].strip()
        if " -> " in path:
            path = path.split(" -> ", 1)[1].strip()
        if path and not is_ignored_agent_artifact(path):
            files.append(path)
    return sorted(set(files))


def count_patch_lines(patch_text: str) -> int:
    count = 0
    for line in patch_text.splitlines():
        if line.startswith("+++") or line.startswith("---"):
            continue
        if line.startswith("+") or line.startswith("-"):
            count += 1
    return count


def is_ignored_agent_artifact(path: str) -> bool:
    normalized = path.replace("\\", "/")
    if normalized.endswith(".pyc") or normalized.endswith(".pyo"):
        return True
    return any(normalized == pattern or normalized.startswith(pattern + "/") for pattern in IGNORED_ARTIFACT_PATTERNS)
