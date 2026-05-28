from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from swe_eval.utils.file_utils import ensure_dir, read_json, read_text_if_exists, write_jsonl
from swe_eval.utils.git_utils import count_patch_lines, is_ignored_agent_artifact


def export_trajectories(
    *,
    runs_dir: Path,
    output_path: Path,
    agent: str | None = None,
    successful_only: bool = False,
    include_logs: bool = False,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for run_dir in sorted(path for path in runs_dir.iterdir() if path.is_dir()):
        record = build_export_record(run_dir, include_logs=include_logs)
        if record is None:
            continue
        summary = record.get("summary", {})
        if agent and summary.get("agent_name") != agent:
            continue
        if successful_only and not summary.get("success"):
            continue
        records.append(record)
    write_jsonl(output_path, records)
    return records


def build_export_record(run_dir: Path, *, include_logs: bool = False) -> dict[str, Any] | None:
    summary_path = run_dir / "summary.json"
    trajectory_path = run_dir / "trajectory.jsonl"
    if not summary_path.exists() or not trajectory_path.exists():
        return None

    patch = read_text_if_exists(run_dir / "artifacts" / "patch.diff")
    changed_files = _clean_changed_files(_read_json_if_exists(run_dir / "artifacts" / "changed_files.json") or [])
    trajectory = _clean_trajectory(_read_jsonl(trajectory_path))
    summary = _read_json_if_exists(summary_path)
    reward = _read_json_if_exists(run_dir / "reward.json")
    agent_result = _read_json_if_exists(run_dir / "agent_result.json")
    patch_lines = count_patch_lines(patch)
    _normalize_changed_file_metrics(summary, changed_files, patch_lines)
    _normalize_changed_file_metrics(reward, changed_files, patch_lines)
    if isinstance(agent_result, dict):
        agent_result["changed_files"] = changed_files

    record: dict[str, Any] = {
        "schema_version": "swe-eval-export-v1",
        "run_id": run_dir.name,
        "run_dir": str(run_dir),
        "task": _read_json_if_exists(run_dir / "task.json"),
        "agent_config": _read_json_if_exists(run_dir / "agent_config.json"),
        "agent_result": agent_result,
        "summary": summary,
        "reward": reward,
        "failure": _read_json_if_exists(run_dir / "failure.json"),
        "target_test_result": _read_json_if_exists(run_dir / "target_test_result.json")
        or _read_json_if_exists(run_dir / "test_result.json"),
        "full_test_result": _read_json_if_exists(run_dir / "full_test_result.json"),
        "trajectory": trajectory,
        "patch": patch,
        "changed_files": changed_files,
        "normalized_metrics": {
            "changed_files_count": len(changed_files),
            "patch_lines": patch_lines,
        },
    }

    if include_logs:
        record["logs"] = {
            "raw_agent_log": read_text_if_exists(run_dir / "logs" / "raw_agent.log"),
            "aider_chat_history": read_text_if_exists(run_dir / "logs" / "aider_chat_history.md"),
            "target_test_stdout": read_text_if_exists(run_dir / "logs" / "target_test_stdout.log"),
            "target_test_stderr": read_text_if_exists(run_dir / "logs" / "target_test_stderr.log"),
        }

    return record


def _read_json_if_exists(path: Path) -> Any | None:
    if not path.exists():
        return None
    return read_json(path)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not path.exists():
        return rows
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid JSONL in {path} at line {line_number}: {exc}") from exc
    return rows


def _clean_changed_files(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    cleaned: list[str] = []
    for item in value:
        path = str(item)
        if path and not is_ignored_agent_artifact(path):
            cleaned.append(path)
    return sorted(set(cleaned))


def _clean_trajectory(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cleaned: list[dict[str, Any]] = []
    for event in events:
        if event.get("event_type") == "file_edit":
            file_path = event.get("file_path")
            if file_path and is_ignored_agent_artifact(str(file_path)):
                continue
        cleaned.append(event)
    return cleaned


def _normalize_changed_file_metrics(value: Any, changed_files: list[str], patch_lines: int) -> None:
    if not isinstance(value, dict):
        return
    if "changed_files_count" in value:
        value["changed_files_count"] = len(changed_files)
    if "patch_lines" in value:
        value["patch_lines"] = patch_lines
