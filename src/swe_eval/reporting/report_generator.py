from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from swe_eval.models import RunSummary
from swe_eval.utils.file_utils import ensure_dir, read_json, read_text_if_exists, write_text
from swe_eval.utils.git_utils import count_patch_lines, is_ignored_agent_artifact


@dataclass
class RunReportMetrics:
    trajectory_events: int = 0
    trajectory_event_types: Counter[str] = field(default_factory=Counter)
    trajectory_phases: Counter[str] = field(default_factory=Counter)
    changed_files: list[str] = field(default_factory=list)
    patch_lines: int = 0
    token_sent: int = 0
    token_cache_hit: int = 0
    token_received: int = 0

    @property
    def file_edit_events(self) -> int:
        return self.trajectory_event_types.get("file_edit", 0)

    @property
    def test_run_events(self) -> int:
        return self.trajectory_event_types.get("test_run", 0)

    @property
    def error_events(self) -> int:
        return self.trajectory_event_types.get("error", 0)


class ReportGenerator:
    def load_summaries(self, runs_dir: Path) -> list[RunSummary]:
        summaries: list[RunSummary] = []
        for summary_path in sorted(runs_dir.glob("*/summary.json")):
            summaries.append(RunSummary.model_validate(read_json(summary_path)))
        return summaries

    def generate(self, runs_dir: Path, output_dir: Path) -> tuple[Path, Path]:
        summaries = self.load_summaries(runs_dir)
        return self.generate_from_summaries(summaries, output_dir)

    def generate_from_summaries(self, summaries: list[RunSummary], output_dir: Path) -> tuple[Path, Path]:
        ensure_dir(output_dir)
        metrics = self.load_run_metrics(summaries)
        csv_path = self.write_results_csv(summaries, output_dir / "results.csv", metrics=metrics)
        report_path = self.write_markdown_report(summaries, output_dir / "report.md", metrics=metrics)
        return csv_path, report_path

    def load_run_metrics(self, summaries: list[RunSummary]) -> dict[str, RunReportMetrics]:
        metrics: dict[str, RunReportMetrics] = {}
        for summary in summaries:
            metrics[summary.run_id] = self._load_one_run_metrics(Path(summary.output_dir))
        return metrics

    def write_results_csv(
        self,
        summaries: list[RunSummary],
        output_path: Path,
        *,
        metrics: dict[str, RunReportMetrics] | None = None,
    ) -> Path:
        ensure_dir(output_path.parent)
        fields = [
            "run_id",
            "task_id",
            "agent_name",
            "success",
            "reward",
            "failure_type",
            "runtime_sec",
            "changed_files_count",
            "patch_lines",
            "target_tests_passed",
            "full_tests_passed",
            "trajectory_events",
            "file_edit_events",
            "test_run_events",
            "error_events",
            "token_sent",
            "token_cache_hit",
            "token_received",
            "changed_files",
            "output_dir",
        ]
        with output_path.open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=fields)
            writer.writeheader()
            for summary in summaries:
                row = summary.model_dump(mode="json")
                run_metrics = (metrics or {}).get(summary.run_id) or RunReportMetrics()
                row.update(
                    {
                        "trajectory_events": run_metrics.trajectory_events,
                        "file_edit_events": run_metrics.file_edit_events,
                        "test_run_events": run_metrics.test_run_events,
                        "error_events": run_metrics.error_events,
                        "token_sent": run_metrics.token_sent,
                        "token_cache_hit": run_metrics.token_cache_hit,
                        "token_received": run_metrics.token_received,
                        "changed_files": ";".join(run_metrics.changed_files),
                    }
                )
                writer.writerow(row)
        return output_path

    def write_markdown_report(
        self,
        summaries: list[RunSummary],
        output_path: Path,
        *,
        metrics: dict[str, RunReportMetrics] | None = None,
    ) -> Path:
        lines = self._build_markdown(summaries, metrics=metrics)
        return write_text(output_path, "\n".join(lines) + "\n")

    def _build_markdown(
        self,
        summaries: list[RunSummary],
        *,
        metrics: dict[str, RunReportMetrics] | None = None,
    ) -> list[str]:
        if not summaries:
            return ["# SWE Agent Benchmark Report", "", "No runs found."]

        metrics = metrics or self.load_run_metrics(summaries)
        total = len(summaries)
        success_count = sum(1 for item in summaries if item.success)
        success_rate = success_count / total
        target_pass_count = sum(1 for item in summaries if item.target_tests_passed)
        full_test_values = [item.full_tests_passed for item in summaries if item.full_tests_passed is not None]
        full_pass_count = sum(1 for item in full_test_values if item)
        avg_reward = sum(item.reward for item in summaries) / total
        avg_runtime = sum(item.runtime_sec for item in summaries) / total
        patch_line_values = [_metric_for(metrics, item).patch_lines or item.patch_lines for item in summaries]
        changed_file_values = [
            len(_metric_for(metrics, item).changed_files) or item.changed_files_count for item in summaries
        ]
        avg_patch_lines = sum(patch_line_values) / total
        avg_changed_files = sum(changed_file_values) / total
        total_events = sum(_metric_for(metrics, item).trajectory_events for item in summaries)
        avg_events = total_events / total

        lines = [
            "# SWE Agent Benchmark Report",
            "",
            "## Overview",
            "",
            f"- Total runs: {total}",
            f"- Total tasks: {len({item.task_id for item in summaries})}",
            f"- Agents: {', '.join(sorted({item.agent_name for item in summaries}))}",
            f"- Success rate: {success_rate:.1%}",
            f"- Target test pass rate: {target_pass_count / total:.1%}",
            f"- Full test pass rate: {_format_optional_rate(full_pass_count, len(full_test_values))}",
            f"- Average reward: {avg_reward:.3f}",
            f"- Average runtime: {avg_runtime:.2f}s",
            f"- Average patch lines: {avg_patch_lines:.1f}",
            f"- Average changed files: {avg_changed_files:.1f}",
            f"- Average trajectory events: {avg_events:.1f}",
            "",
            "## Agent Comparison",
            "",
            "| Agent | Runs | Success Rate | Target Pass | Full Pass | Avg Reward | Avg Runtime | Avg Files | Avg Patch Lines |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]

        by_agent: dict[str, list[RunSummary]] = defaultdict(list)
        for item in summaries:
            by_agent[item.agent_name].append(item)
        for agent_name in sorted(by_agent):
            rows = by_agent[agent_name]
            runs = len(rows)
            agent_success_rate = sum(1 for item in rows if item.success) / runs
            agent_target_rate = sum(1 for item in rows if item.target_tests_passed) / runs
            agent_full_values = [item.full_tests_passed for item in rows if item.full_tests_passed is not None]
            agent_full_count = sum(1 for item in agent_full_values if item)
            agent_avg_reward = sum(item.reward for item in rows) / runs
            agent_avg_runtime = sum(item.runtime_sec for item in rows) / runs
            agent_avg_files = sum(
                len(_metric_for(metrics, item).changed_files) or item.changed_files_count for item in rows
            ) / runs
            agent_avg_patch_lines = sum(_metric_for(metrics, item).patch_lines or item.patch_lines for item in rows) / runs
            lines.append(
                f"| {agent_name} | {runs} | {agent_success_rate:.1%} | "
                f"{agent_target_rate:.1%} | {_format_optional_rate(agent_full_count, len(agent_full_values))} | "
                f"{agent_avg_reward:.3f} | {agent_avg_runtime:.2f}s | {agent_avg_files:.1f} | "
                f"{agent_avg_patch_lines:.1f} |"
            )

        failure_counts = Counter(item.failure_type for item in summaries)
        lines.extend(
            [
                "",
                "## Failure Distribution",
                "",
                "| Failure Type | Count | Ratio |",
                "|---|---:|---:|",
            ]
        )
        for failure_type, count in sorted(failure_counts.items()):
            lines.append(f"| {failure_type} | {count} | {count / total:.1%} |")

        event_counts: Counter[str] = Counter()
        phase_counts: Counter[str] = Counter()
        token_sent = 0
        token_cache_hit = 0
        token_received = 0
        for item in summaries:
            run_metrics = _metric_for(metrics, item)
            event_counts.update(run_metrics.trajectory_event_types)
            phase_counts.update(run_metrics.trajectory_phases)
            token_sent += run_metrics.token_sent
            token_cache_hit += run_metrics.token_cache_hit
            token_received += run_metrics.token_received

        lines.extend(
            [
                "",
                "## Patch And Trajectory Analysis",
                "",
                f"- Total trajectory events: {total_events}",
                f"- Total token usage: {token_sent} sent, {token_cache_hit} cache hit, {token_received} received",
                f"- Largest patch: {max(patch_line_values)} lines",
                f"- Largest changed-file count: {max(changed_file_values)}",
                "",
                "| Event Type | Count | Ratio |",
                "|---|---:|---:|",
            ]
        )
        if event_counts:
            for event_type, count in sorted(event_counts.items()):
                lines.append(f"| {event_type} | {count} | {count / total_events:.1%} |")
        else:
            lines.append("| none | 0 | n/a |")

        if phase_counts:
            lines.extend(["", "| Trajectory Phase | Count | Ratio |", "|---|---:|---:|"])
            phase_total = sum(phase_counts.values())
            for phase, count in sorted(phase_counts.items()):
                lines.append(f"| {phase} | {count} | {count / phase_total:.1%} |")

        largest_patches = sorted(
            summaries,
            key=lambda item: (_metric_for(metrics, item).patch_lines or item.patch_lines),
            reverse=True,
        )[:5]
        lines.extend(
            [
                "",
                "## Largest Patch Cases",
                "",
                "| Task | Agent | Success | Changed Files | Patch Lines | Output |",
                "|---|---|---:|---:|---:|---|",
            ]
        )
        for item in largest_patches:
            run_metrics = _metric_for(metrics, item)
            changed_files_count = len(run_metrics.changed_files) or item.changed_files_count
            patch_lines = run_metrics.patch_lines or item.patch_lines
            lines.append(
                f"| {item.task_id} | {item.agent_name} | {item.success} | {changed_files_count} | "
                f"{patch_lines} | {item.output_dir} |"
            )

        lines.extend(
            [
                "",
                "## Task Results",
                "",
                "| Task | Agent | Success | Reward | Runtime | Failure Type | Changed Files | Patch Lines | Trajectory Events |",
                "|---|---|---:|---:|---:|---|---:|---:|---:|",
            ]
        )
        for item in summaries:
            run_metrics = _metric_for(metrics, item)
            changed_files_count = len(run_metrics.changed_files) or item.changed_files_count
            patch_lines = run_metrics.patch_lines or item.patch_lines
            lines.append(
                f"| {item.task_id} | {item.agent_name} | {item.success} | {item.reward:.3f} | "
                f"{item.runtime_sec:.2f}s | {item.failure_type} | {changed_files_count} | {patch_lines} | "
                f"{run_metrics.trajectory_events} |"
            )

        failures = [item for item in summaries if not item.success][:5]
        if failures:
            lines.extend(["", "## Representative Failure Cases", ""])
            for item in failures:
                lines.append(f"- `{item.task_id}` / `{item.agent_name}`: {item.failure_type} ({item.output_dir})")

        successes = [item for item in summaries if item.success][:5]
        if successes:
            lines.extend(["", "## Representative Success Cases", ""])
            for item in successes:
                lines.append(f"- `{item.task_id}` / `{item.agent_name}`: reward {item.reward:.3f} ({item.output_dir})")

        runs_dir = _infer_runs_dir(summaries)
        if runs_dir:
            lines.extend(
                [
                    "",
                    "## Dataset Export",
                    "",
                    "Export these runs as trajectory JSONL:",
                    "",
                    "```bash",
                    f"swe-eval export-trajectories --runs {runs_dir} --output outputs/datasets/trajectories.jsonl",
                    "```",
                ]
            )

        return lines

    def _load_one_run_metrics(self, run_dir: Path) -> RunReportMetrics:
        metrics = RunReportMetrics()

        changed_files_path = run_dir / "artifacts" / "changed_files.json"
        if changed_files_path.exists():
            raw_changed_files = read_json(changed_files_path)
            if isinstance(raw_changed_files, list):
                metrics.changed_files = sorted(
                    {
                        str(item)
                        for item in raw_changed_files
                        if str(item) and not is_ignored_agent_artifact(str(item))
                    }
                )

        patch_text = read_text_if_exists(run_dir / "artifacts" / "patch.diff")
        metrics.patch_lines = count_patch_lines(patch_text)

        trajectory_path = run_dir / "trajectory.jsonl"
        if not trajectory_path.exists():
            return metrics

        for line in trajectory_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            event = json.loads(line)
            metrics.trajectory_events += 1
            event_type = str(event.get("event_type") or "unknown")
            metrics.trajectory_event_types[event_type] += 1
            metadata = event.get("metadata")
            if isinstance(metadata, dict):
                phase = metadata.get("phase")
                if phase:
                    metrics.trajectory_phases[str(phase)] += 1
            sent, cache_hit, received = _parse_token_usage(str(event.get("content") or ""))
            metrics.token_sent += sent
            metrics.token_cache_hit += cache_hit
            metrics.token_received += received

        return metrics


def _metric_for(metrics: dict[str, RunReportMetrics], summary: RunSummary) -> RunReportMetrics:
    return metrics.get(summary.run_id) or RunReportMetrics()


def _format_optional_rate(success_count: int, total: int) -> str:
    if total == 0:
        return "n/a"
    return f"{success_count / total:.1%}"


def _parse_token_usage(content: str) -> tuple[int, int, int]:
    match = re.search(
        r"Tokens:\s*([\d,]+)\s+sent(?:,\s*([\d,]+)\s+cache hit)?,\s*([\d,]+)\s+received",
        content,
        flags=re.IGNORECASE,
    )
    if not match:
        return 0, 0, 0
    sent = _parse_int(match.group(1))
    cache_hit = _parse_int(match.group(2))
    received = _parse_int(match.group(3))
    return sent, cache_hit, received


def _parse_int(value: str | None) -> int:
    if not value:
        return 0
    return int(value.replace(",", ""))


def _infer_runs_dir(summaries: list[RunSummary]) -> str | None:
    output_dirs = [Path(item.output_dir) for item in summaries if item.output_dir]
    if not output_dirs:
        return None
    parents = {str(path.parent) for path in output_dirs}
    if len(parents) == 1:
        return next(iter(parents))
    return None
