from __future__ import annotations

import csv
import html
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean
from typing import Any

from swe_eval.models import RunSummary
from swe_eval.reporting.report_generator import ReportGenerator
from swe_eval.utils.file_utils import ensure_dir, read_json, write_json, write_text


def generate_dashboard(
    *,
    output_dir: Path,
    runs_dir: Path | None = None,
    results_csv: Path | None = None,
    agents: list[str] | None = None,
    successful_only: bool = False,
    latest_per_task_agent: bool = True,
) -> tuple[Path, Path, Path]:
    records = _load_records(runs_dir=runs_dir, results_csv=results_csv)
    records = _filter_records(records, agents=agents, successful_only=successful_only)
    if latest_per_task_agent:
        records = _latest_records(records)

    ensure_dir(output_dir)
    data = _build_dashboard_data(records)
    data_path = write_json(output_dir / "dashboard_data.json", data)
    analysis_path = write_text(output_dir / "analysis.md", _build_analysis(data))
    html_path = write_text(output_dir / "dashboard.html", _build_html(data))
    return html_path, analysis_path, data_path


def _load_records(*, runs_dir: Path | None, results_csv: Path | None) -> list[dict[str, Any]]:
    if results_csv:
        return _read_results_csv(results_csv)
    if not runs_dir:
        runs_dir = Path("outputs/runs")
    generator = ReportGenerator()
    summaries = generator.load_summaries(runs_dir)
    metrics = generator.load_run_metrics(summaries)
    records: list[dict[str, Any]] = []
    for summary in summaries:
        run_metrics = metrics.get(summary.run_id)
        row = summary.model_dump(mode="json")
        if run_metrics:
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
                    "patch_lines": run_metrics.patch_lines or summary.patch_lines,
                    "changed_files_count": len(run_metrics.changed_files) or summary.changed_files_count,
                }
            )
        records.append(row)
    return records


def _read_results_csv(path: Path) -> list[dict[str, Any]]:
    with path.open(newline="", encoding="utf-8") as file:
        return [_coerce_record(row) for row in csv.DictReader(file)]


def _coerce_record(row: dict[str, str]) -> dict[str, Any]:
    bool_fields = ["success", "target_tests_passed", "full_tests_passed"]
    int_fields = [
        "changed_files_count",
        "patch_lines",
        "trajectory_events",
        "file_edit_events",
        "test_run_events",
        "error_events",
        "token_sent",
        "token_cache_hit",
        "token_received",
    ]
    float_fields = ["reward", "runtime_sec"]
    coerced: dict[str, Any] = dict(row)
    for field in bool_fields:
        if field in coerced:
            coerced[field] = _parse_bool(coerced[field])
    for field in int_fields:
        coerced[field] = _parse_int(coerced.get(field))
    for field in float_fields:
        coerced[field] = _parse_float(coerced.get(field))
    return coerced


def _filter_records(
    records: list[dict[str, Any]],
    *,
    agents: list[str] | None,
    successful_only: bool,
) -> list[dict[str, Any]]:
    filtered = []
    allowed_agents = set(agents or [])
    for record in records:
        if allowed_agents and record.get("agent_name") not in allowed_agents:
            continue
        if successful_only and not record.get("success"):
            continue
        filtered.append(record)
    return filtered


def _latest_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    for record in records:
        key = (str(record.get("task_id", "")), str(record.get("agent_name", "")))
        current = latest.get(key)
        if current is None or str(record.get("run_id", "")) > str(current.get("run_id", "")):
            latest[key] = record
    return sorted(latest.values(), key=lambda item: (str(item.get("agent_name", "")), str(item.get("task_id", ""))))


def _build_dashboard_data(records: list[dict[str, Any]]) -> dict[str, Any]:
    agents = sorted({str(item.get("agent_name", "")) for item in records if item.get("agent_name")})
    tasks = sorted({str(item.get("task_id", "")) for item in records if item.get("task_id")})
    by_agent: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_task: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in records:
        by_agent[str(item.get("agent_name", ""))].append(item)
        by_task[str(item.get("task_id", ""))].append(item)

    agent_stats = [_agent_stats(agent, rows) for agent, rows in sorted(by_agent.items())]
    task_matrix = _task_matrix(tasks, agents, by_task)
    failure_counts = Counter(str(item.get("failure_type", "unknown")) for item in records)
    insights = _build_insights(records, agent_stats, task_matrix)

    return {
        "schema_version": "swe-eval-dashboard-v1",
        "overview": {
            "runs": len(records),
            "tasks": len(tasks),
            "agents": agents,
            "success_rate": _rate(sum(1 for item in records if item.get("success")), len(records)),
            "avg_reward": _avg(records, "reward"),
            "avg_runtime_sec": _avg(records, "runtime_sec"),
            "avg_patch_lines": _avg(records, "patch_lines"),
            "avg_trajectory_events": _avg(records, "trajectory_events"),
        },
        "agent_stats": agent_stats,
        "task_matrix": task_matrix,
        "failure_distribution": [
            {"failure_type": failure_type, "count": count, "ratio": _rate(count, len(records))}
            for failure_type, count in sorted(failure_counts.items())
        ],
        "records": records,
        "insights": insights,
    }


def _agent_stats(agent: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "agent_name": agent,
        "runs": len(rows),
        "success_rate": _rate(sum(1 for item in rows if item.get("success")), len(rows)),
        "target_pass_rate": _rate(sum(1 for item in rows if item.get("target_tests_passed")), len(rows)),
        "full_pass_rate": _optional_bool_rate(rows, "full_tests_passed"),
        "avg_reward": _avg(rows, "reward"),
        "avg_runtime_sec": _avg(rows, "runtime_sec"),
        "avg_patch_lines": _avg(rows, "patch_lines"),
        "avg_changed_files": _avg(rows, "changed_files_count"),
        "avg_trajectory_events": _avg(rows, "trajectory_events"),
        "token_sent": sum(_parse_int(item.get("token_sent")) for item in rows),
        "token_received": sum(_parse_int(item.get("token_received")) for item in rows),
    }


def _task_matrix(
    tasks: list[str],
    agents: list[str],
    by_task: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    rows = []
    for task in tasks:
        values = {str(item.get("agent_name")): item for item in by_task.get(task, [])}
        row: dict[str, Any] = {"task_id": task, "agents": {}}
        for agent in agents:
            item = values.get(agent)
            if not item:
                row["agents"][agent] = None
                continue
            row["agents"][agent] = {
                "success": bool(item.get("success")),
                "reward": _parse_float(item.get("reward")),
                "runtime_sec": _parse_float(item.get("runtime_sec")),
                "patch_lines": _parse_int(item.get("patch_lines")),
                "trajectory_events": _parse_int(item.get("trajectory_events")),
                "failure_type": item.get("failure_type"),
                "run_id": item.get("run_id"),
            }
        rows.append(row)
    return rows


def _build_insights(
    records: list[dict[str, Any]],
    agent_stats: list[dict[str, Any]],
    task_matrix: list[dict[str, Any]],
) -> list[str]:
    if not records:
        return ["No run records were available for analysis."]

    insights: list[str] = []
    best_success = max(agent_stats, key=lambda item: (item["success_rate"], item["avg_reward"]))
    insights.append(
        f"Best success profile: {best_success['agent_name']} reached {_pct(best_success['success_rate'])} success "
        f"with average reward {best_success['avg_reward']:.3f}."
    )

    fastest = min(agent_stats, key=lambda item: item["avg_runtime_sec"])
    slowest = max(agent_stats, key=lambda item: item["avg_runtime_sec"])
    if fastest["agent_name"] != slowest["agent_name"]:
        delta = slowest["avg_runtime_sec"] - fastest["avg_runtime_sec"]
        insights.append(
            f"Runtime leader: {fastest['agent_name']} was fastest on average "
            f"({fastest['avg_runtime_sec']:.2f}s), {delta:.2f}s quicker than {slowest['agent_name']}."
        )

    smallest_patch = min(agent_stats, key=lambda item: item["avg_patch_lines"])
    largest_patch = max(agent_stats, key=lambda item: item["avg_patch_lines"])
    if smallest_patch["agent_name"] != largest_patch["agent_name"]:
        insights.append(
            f"Patch efficiency: {smallest_patch['agent_name']} produced smaller patches on average "
            f"({smallest_patch['avg_patch_lines']:.1f} lines vs {largest_patch['avg_patch_lines']:.1f})."
        )

    failures = [item for item in records if not item.get("success")]
    if failures:
        counts = Counter(str(item.get("failure_type", "unknown")) for item in failures)
        failure_type, count = counts.most_common(1)[0]
        insights.append(f"Primary failure mode: {failure_type} appeared in {count} failed run(s).")
    else:
        insights.append("All selected runs passed their target tests; compare runtime and patch size for differentiation.")

    head_to_head = _head_to_head_runtime(task_matrix)
    if head_to_head:
        insights.append(head_to_head)

    if any(item["token_sent"] == 0 and "openhands" in item["agent_name"].lower() for item in agent_stats):
        insights.append("Token caveat: OpenHands logs do not expose Aider-style token lines, so token totals may be zero.")
    return insights


def _head_to_head_runtime(task_matrix: list[dict[str, Any]]) -> str | None:
    wins: Counter[str] = Counter()
    comparisons = 0
    for row in task_matrix:
        agents = {
            agent: value
            for agent, value in row["agents"].items()
            if value and value.get("success") and value.get("runtime_sec") is not None
        }
        if len(agents) < 2:
            continue
        fastest = min(agents.items(), key=lambda item: item[1]["runtime_sec"])[0]
        wins[fastest] += 1
        comparisons += 1
    if not comparisons:
        return None
    winner, count = wins.most_common(1)[0]
    return f"Head-to-head runtime: {winner} was fastest on {count}/{comparisons} comparable task(s)."


def _build_analysis(data: dict[str, Any]) -> str:
    lines = [
        "# SWE Agent Dashboard Analysis",
        "",
        "## Overview",
        "",
        f"- Runs analyzed: {data['overview']['runs']}",
        f"- Tasks: {data['overview']['tasks']}",
        f"- Agents: {', '.join(data['overview']['agents'])}",
        f"- Success rate: {_pct(data['overview']['success_rate'])}",
        f"- Average reward: {data['overview']['avg_reward']:.3f}",
        f"- Average runtime: {data['overview']['avg_runtime_sec']:.2f}s",
        "",
        "## Agent Comparison",
        "",
        "| Agent | Runs | Success | Avg Reward | Avg Runtime | Avg Patch Lines | Avg Trajectory Events |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for item in data["agent_stats"]:
        lines.append(
            f"| {item['agent_name']} | {item['runs']} | {_pct(item['success_rate'])} | "
            f"{item['avg_reward']:.3f} | {item['avg_runtime_sec']:.2f}s | "
            f"{item['avg_patch_lines']:.1f} | {item['avg_trajectory_events']:.1f} |"
        )
    lines.extend(["", "## Key Insights", ""])
    lines.extend(f"- {item}" for item in data["insights"])
    lines.extend(["", "## Dashboard", "", "Open `dashboard.html` in this directory for the visual view.", ""])
    return "\n".join(lines)


def _build_html(data: dict[str, Any]) -> str:
    agent_stats = data["agent_stats"]
    max_runtime = max((item["avg_runtime_sec"] for item in agent_stats), default=1) or 1
    max_patch = max((item["avg_patch_lines"] for item in agent_stats), default=1) or 1
    max_events = max((item["avg_trajectory_events"] for item in agent_stats), default=1) or 1
    rows = "\n".join(_agent_row(item, max_runtime, max_patch, max_events) for item in agent_stats)
    task_rows = "\n".join(_task_row(row, data["overview"]["agents"]) for row in data["task_matrix"])
    insight_items = "\n".join(f"<li>{html.escape(item)}</li>" for item in data["insights"])
    failure_rows = "\n".join(
        f"<tr><td>{html.escape(item['failure_type'])}</td><td>{item['count']}</td><td>{_pct(item['ratio'])}</td></tr>"
        for item in data["failure_distribution"]
    )

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>SWE Agent Benchmark Dashboard</title>
  <style>
    :root {{
      --bg: #f6f7f9;
      --panel: #ffffff;
      --ink: #20242a;
      --muted: #657181;
      --line: #d9dee7;
      --green: #277a46;
      --red: #b23b3b;
      --blue: #2f63b7;
      --amber: #a66a1f;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      background: var(--bg);
      color: var(--ink);
      font-family: Arial, Helvetica, sans-serif;
      letter-spacing: 0;
    }}
    header {{
      background: #20242a;
      color: white;
      padding: 28px 32px;
    }}
    header h1 {{ margin: 0 0 8px; font-size: 28px; }}
    header p {{ margin: 0; color: #c9d1dc; }}
    main {{ max-width: 1180px; margin: 0 auto; padding: 24px; }}
    section {{ margin: 0 0 28px; }}
    h2 {{ font-size: 19px; margin: 0 0 12px; }}
    .metrics {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
      gap: 12px;
    }}
    .metric {{
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 14px;
    }}
    .metric .label {{ color: var(--muted); font-size: 12px; text-transform: uppercase; }}
    .metric .value {{ font-size: 24px; font-weight: 700; margin-top: 6px; }}
    table {{
      width: 100%;
      border-collapse: collapse;
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      overflow: hidden;
    }}
    th, td {{ padding: 10px 12px; border-bottom: 1px solid var(--line); text-align: left; font-size: 14px; }}
    th {{ background: #eef1f5; color: #303741; font-weight: 700; }}
    tr:last-child td {{ border-bottom: 0; }}
    .bar-track {{ width: 100%; min-width: 110px; height: 10px; background: #e8edf3; border-radius: 999px; overflow: hidden; }}
    .bar {{ height: 100%; background: var(--blue); }}
    .bar.patch {{ background: var(--amber); }}
    .bar.events {{ background: #5f6f89; }}
    .ok {{ color: var(--green); font-weight: 700; }}
    .bad {{ color: var(--red); font-weight: 700; }}
    .insights {{
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 16px 18px;
    }}
    .insights li {{ margin: 8px 0; }}
    .task-grid {{ overflow-x: auto; }}
    .footer {{ color: var(--muted); font-size: 12px; margin-top: 24px; }}
  </style>
</head>
<body>
  <header>
    <h1>SWE Agent Benchmark Dashboard</h1>
    <p>Comparative analysis for agent runs, patches, rewards, failures, and trajectory signals.</p>
  </header>
  <main>
    <section>
      <div class="metrics">
        <div class="metric"><div class="label">Runs</div><div class="value">{data['overview']['runs']}</div></div>
        <div class="metric"><div class="label">Tasks</div><div class="value">{data['overview']['tasks']}</div></div>
        <div class="metric"><div class="label">Success</div><div class="value">{_pct(data['overview']['success_rate'])}</div></div>
        <div class="metric"><div class="label">Avg Runtime</div><div class="value">{data['overview']['avg_runtime_sec']:.1f}s</div></div>
        <div class="metric"><div class="label">Avg Patch</div><div class="value">{data['overview']['avg_patch_lines']:.1f}</div></div>
      </div>
    </section>
    <section>
      <h2>Agent Comparison</h2>
      <table>
        <thead><tr><th>Agent</th><th>Runs</th><th>Success</th><th>Reward</th><th>Runtime</th><th>Patch Lines</th><th>Trajectory Events</th></tr></thead>
        <tbody>{rows}</tbody>
      </table>
    </section>
    <section>
      <h2>Task Matrix</h2>
      <div class="task-grid">
        <table>
          <thead><tr><th>Task</th>{''.join(f'<th>{html.escape(agent)}</th>' for agent in data['overview']['agents'])}</tr></thead>
          <tbody>{task_rows}</tbody>
        </table>
      </div>
    </section>
    <section>
      <h2>Failure Distribution</h2>
      <table>
        <thead><tr><th>Failure Type</th><th>Count</th><th>Ratio</th></tr></thead>
        <tbody>{failure_rows}</tbody>
      </table>
    </section>
    <section>
      <h2>Automated Analysis</h2>
      <ul class="insights">{insight_items}</ul>
    </section>
    <div class="footer">Generated by swe-eval dashboard. Data source is saved in dashboard_data.json.</div>
  </main>
</body>
</html>
"""


def _agent_row(item: dict[str, Any], max_runtime: float, max_patch: float, max_events: float) -> str:
    runtime_width = _bar_width(item["avg_runtime_sec"], max_runtime)
    patch_width = _bar_width(item["avg_patch_lines"], max_patch)
    event_width = _bar_width(item["avg_trajectory_events"], max_events)
    return f"""
<tr>
  <td>{html.escape(item['agent_name'])}</td>
  <td>{item['runs']}</td>
  <td>{_pct(item['success_rate'])}</td>
  <td>{item['avg_reward']:.3f}</td>
  <td>{item['avg_runtime_sec']:.2f}s<div class="bar-track"><div class="bar" style="width:{runtime_width}%"></div></div></td>
  <td>{item['avg_patch_lines']:.1f}<div class="bar-track"><div class="bar patch" style="width:{patch_width}%"></div></div></td>
  <td>{item['avg_trajectory_events']:.1f}<div class="bar-track"><div class="bar events" style="width:{event_width}%"></div></div></td>
</tr>"""


def _task_row(row: dict[str, Any], agents: list[str]) -> str:
    cells = [f"<td>{html.escape(row['task_id'])}</td>"]
    for agent in agents:
        value = row["agents"].get(agent)
        if not value:
            cells.append("<td>n/a</td>")
            continue
        status = "ok" if value["success"] else "bad"
        cells.append(
            "<td>"
            f"<span class=\"{status}\">{'pass' if value['success'] else 'fail'}</span><br>"
            f"{value['runtime_sec']:.1f}s, {value['patch_lines']} patch lines<br>"
            f"{html.escape(str(value['failure_type']))}"
            "</td>"
        )
    return "<tr>" + "".join(cells) + "</tr>"


def _avg(rows: list[dict[str, Any]], field: str) -> float:
    values = [_parse_float(item.get(field)) for item in rows if item.get(field) not in (None, "")]
    return mean(values) if values else 0.0


def _optional_bool_rate(rows: list[dict[str, Any]], field: str) -> float | None:
    values = [item.get(field) for item in rows if item.get(field) is not None and item.get(field) != ""]
    if not values:
        return None
    return _rate(sum(1 for item in values if _parse_bool(item)), len(values))


def _rate(count: int, total: int) -> float:
    return count / total if total else 0.0


def _pct(value: float | None) -> str:
    if value is None:
        return "n/a"
    return f"{value:.1%}"


def _bar_width(value: float, max_value: float) -> int:
    if max_value <= 0:
        return 0
    return max(3, min(100, round((value / max_value) * 100)))


def _parse_bool(value: Any) -> bool | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"true", "1", "yes"}


def _parse_int(value: Any) -> int:
    if value is None or value == "":
        return 0
    return int(float(str(value)))


def _parse_float(value: Any) -> float:
    if value is None or value == "":
        return 0.0
    return float(value)
