from __future__ import annotations

from pathlib import Path

from swe_eval.models import AgentConfig, Task
from swe_eval.utils.file_utils import write_json, write_text
from swe_eval.utils.git_utils import collect_changed_files, collect_diff, count_patch_lines


def save_run_inputs(run_dir: Path, task: Task, agent_config: AgentConfig) -> None:
    write_json(run_dir / "task.json", task)
    write_json(run_dir / "agent_config.json", agent_config)


def collect_patch_artifacts(workspace: Path, run_dir: Path) -> tuple[Path, list[str], int]:
    patch_text = collect_diff(workspace)
    patch_path = write_text(run_dir / "artifacts" / "patch.diff", patch_text)
    changed_files = collect_changed_files(workspace)
    write_json(run_dir / "artifacts" / "changed_files.json", changed_files)
    return patch_path, changed_files, count_patch_lines(patch_text)

