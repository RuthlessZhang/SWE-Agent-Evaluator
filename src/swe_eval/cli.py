from __future__ import annotations

import argparse
from pathlib import Path

from swe_eval.aider_config import doctor_aider
from swe_eval.dashboard import generate_dashboard
from swe_eval.demo import create_demo_tasks
from swe_eval.exporter import export_trajectories
from swe_eval.openhands_config import doctor_openhands
from swe_eval.patch_applier import check_or_apply_patch
from swe_eval.pipeline import run_benchmark, run_task
from swe_eval.reporting.report_generator import ReportGenerator
from swe_eval.task_factory import create_task_from_repo
from swe_eval.task_loader import (
    load_agent_config,
    load_agent_configs,
    load_reward_config,
    load_runtime_config,
    load_task,
    load_tasks,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="swe-eval", description="Evaluate SWE agents on bug-fix tasks.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_task_parser = subparsers.add_parser("run-task", help="Run one task with one agent.")
    run_task_parser.add_argument("--task", required=True, help="Path to a single task JSON file.")
    run_task_parser.add_argument("--agent", required=True, help="Agent name from the agent config.")
    run_task_parser.add_argument("--agent-config", default="configs/agents.example.json")
    run_task_parser.add_argument("--runtime-config")
    run_task_parser.add_argument("--reward-config")

    benchmark_parser = subparsers.add_parser("run-benchmark", help="Run a task set with one or more agents.")
    benchmark_parser.add_argument("--tasks", required=True, help="Path to task list JSON file.")
    benchmark_parser.add_argument("--agents", nargs="+", required=True, help="Agent names from the agent config.")
    benchmark_parser.add_argument("--agent-config", default="configs/agents.example.json")
    benchmark_parser.add_argument("--runtime-config")
    benchmark_parser.add_argument("--reward-config")
    benchmark_parser.add_argument("--report-output", help="Directory for report.md and results.csv.")
    benchmark_parser.add_argument("--no-report", action="store_true", help="Skip report generation after the benchmark.")

    report_parser = subparsers.add_parser("report", help="Generate report from run summaries.")
    report_parser.add_argument("--runs", default="outputs/runs")
    report_parser.add_argument("--output", default="outputs/reports/latest")

    validate_parser = subparsers.add_parser("validate-task", help="Validate a task or task list file.")
    validate_parser.add_argument("--task", required=True)

    demo_parser = subparsers.add_parser("init-demo", help="Create local demo bug repositories and a demo task file.")
    demo_parser.add_argument("--demo-root", default="demo_repos", help="Directory where demo repos are created.")
    demo_parser.add_argument("--tasks-output", default="tasks/demo_tasks.json", help="Path to write demo tasks JSON.")
    demo_parser.add_argument("--force", action="store_true", help="Recreate existing demo repositories.")

    create_task_parser = subparsers.add_parser("create-task", help="Create a task JSON from a local Git repository.")
    create_task_parser.add_argument("--repo", default=".", help="Local Git repository path.")
    create_task_parser.add_argument("--id", required=True, help="Task id.")
    create_task_parser.add_argument("--instruction", required=True, help="Instruction passed to the agent.")
    create_task_parser.add_argument("--test-command", required=True, help="Target test command.")
    create_task_parser.add_argument("--output", required=True, help="Output task JSON path.")
    create_task_parser.add_argument("--base-commit", help="Base commit. Defaults to current HEAD.")
    create_task_parser.add_argument("--setup-command", help="Optional setup command.")
    create_task_parser.add_argument("--full-test-command", help="Optional full test command.")
    create_task_parser.add_argument("--timeout-sec", type=int, default=1800)
    create_task_parser.add_argument("--allowed-path", action="append", default=[], help="Allowed path. Can be repeated.")
    create_task_parser.add_argument("--language", default="python")
    create_task_parser.add_argument("--wrap-tasks", action="store_true", help="Write {'tasks': [...]} instead of one task object.")

    doctor_aider_parser = subparsers.add_parser("doctor-aider", help="Check Aider executable, model and API key configuration.")
    doctor_aider_parser.add_argument("--agent", default="aider_deepseek_v4_pro", help="Aider agent name from the agent config.")
    doctor_aider_parser.add_argument("--agent-config", default="configs/agents.example.json")

    doctor_openhands_parser = subparsers.add_parser(
        "doctor-openhands",
        help="Check OpenHands executable, model and API key configuration.",
    )
    doctor_openhands_parser.add_argument(
        "--agent",
        default="openhands_deepseek_v4_pro",
        help="OpenHands agent name from the agent config.",
    )
    doctor_openhands_parser.add_argument("--agent-config", default="configs/agents.example.json")

    export_parser = subparsers.add_parser("export-trajectories", help="Export runs as a JSONL trajectory dataset.")
    export_parser.add_argument("--runs", default="outputs/runs", help="Runs directory.")
    export_parser.add_argument("--output", default="outputs/datasets/trajectories.jsonl", help="Output JSONL path.")
    export_parser.add_argument("--agent", help="Only export runs from this agent.")
    export_parser.add_argument("--successful-only", action="store_true", help="Only export successful runs.")
    export_parser.add_argument("--include-logs", action="store_true", help="Include raw logs in each JSONL record.")

    apply_patch_parser = subparsers.add_parser("apply-patch", help="Check or apply a run patch to a target Git repo.")
    patch_source = apply_patch_parser.add_mutually_exclusive_group(required=True)
    patch_source.add_argument("--run", help="Run directory containing artifacts/patch.diff.")
    patch_source.add_argument("--patch", help="Patch diff path.")
    apply_patch_parser.add_argument("--repo", required=True, help="Target Git repository path.")
    apply_patch_parser.add_argument("--apply", action="store_true", help="Actually apply the patch. Default only checks.")
    apply_patch_parser.add_argument("--yes", action="store_true", help="Required together with --apply.")
    apply_patch_parser.add_argument("--allow-dirty", action="store_true", help="Allow applying into a dirty Git worktree.")
    apply_patch_parser.add_argument("--timeout-sec", type=int, default=300)

    dashboard_parser = subparsers.add_parser("dashboard", help="Generate a static dashboard and automated analysis.")
    dashboard_parser.add_argument("--runs", default="outputs/runs", help="Runs directory used when --results-csv is omitted.")
    dashboard_parser.add_argument("--results-csv", help="Use an existing report results.csv as the exact data source.")
    dashboard_parser.add_argument("--output", default="outputs/dashboard/latest", help="Output directory.")
    dashboard_parser.add_argument("--agent", action="append", default=[], help="Only include this agent. Can be repeated.")
    dashboard_parser.add_argument("--successful-only", action="store_true", help="Only include successful runs.")
    dashboard_parser.add_argument(
        "--all-runs",
        action="store_true",
        help="Include every matching run instead of the latest run per task and agent.",
    )

    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "run-task":
        task = load_task(args.task)
        agent = load_agent_config(args.agent_config, args.agent)
        runtime = load_runtime_config(args.runtime_config)
        reward = load_reward_config(args.reward_config)
        summary = run_task(task=task, agent_config=agent, runtime_config=runtime, reward_config=reward)
        print(f"Run complete: {summary.output_dir}")
        print(f"Success: {summary.success}, reward: {summary.reward}, failure: {summary.failure_type}")
        return

    if args.command == "run-benchmark":
        tasks = load_tasks(args.tasks)
        all_agents = load_agent_configs(args.agent_config)
        selected = []
        for name in args.agents:
            for agent in all_agents:
                if agent.name == name:
                    selected.append(agent)
                    break
            else:
                available = ", ".join(agent.name for agent in all_agents)
                raise SystemExit(f"agent '{name}' not found. Available agents: {available}")
        runtime = load_runtime_config(args.runtime_config)
        reward = load_reward_config(args.reward_config)
        summaries = run_benchmark(tasks=tasks, agent_configs=selected, runtime_config=runtime, reward_config=reward)
        print(f"Benchmark complete: {len(summaries)} runs")
        if not args.no_report:
            report_output = Path(args.report_output) if args.report_output else Path(runtime.output_root) / "reports" / "latest"
            csv_path, report_path = ReportGenerator().generate_from_summaries(summaries, report_output)
            print(f"Wrote {csv_path}")
            print(f"Wrote {report_path}")
        return

    if args.command == "report":
        csv_path, report_path = ReportGenerator().generate(Path(args.runs), Path(args.output))
        print(f"Wrote {csv_path}")
        print(f"Wrote {report_path}")
        return

    if args.command == "validate-task":
        tasks = load_tasks(args.task)
        print(f"Valid task file: {len(tasks)} task(s)")
        return

    if args.command == "init-demo":
        tasks = create_demo_tasks(
            demo_root=Path(args.demo_root),
            tasks_path=Path(args.tasks_output),
            force=args.force,
        )
        print(f"Created {len(tasks)} demo task(s)")
        print(f"Demo repos: {Path(args.demo_root).resolve()}")
        print(f"Task file: {Path(args.tasks_output).resolve()}")
        return

    if args.command == "create-task":
        task = create_task_from_repo(
            repo=args.repo,
            task_id=args.id,
            instruction=args.instruction,
            test_command=args.test_command,
            output_path=args.output,
            base_commit=args.base_commit,
            setup_command=args.setup_command,
            full_test_command=args.full_test_command,
            timeout_sec=args.timeout_sec,
            allowed_paths=args.allowed_path,
            language=args.language,
            wrap_tasks=args.wrap_tasks,
        )
        print(f"Created task: {task.id}")
        print(f"Repo: {task.repo}")
        print(f"Base commit: {task.base_commit}")
        print(f"Task file: {Path(args.output).resolve()}")
        return

    if args.command == "doctor-aider":
        agent = load_agent_config(args.agent_config, args.agent)
        if agent.type != "aider":
            raise SystemExit(f"agent '{agent.name}' is type '{agent.type}', expected 'aider'")
        result = doctor_aider(agent)
        print(f"Aider executable: {result.executable_path or 'NOT FOUND'}")
        print(f"Agent: {agent.name}")
        print(f"Model: {result.model or 'Aider default model'}")
        if result.required_env_vars:
            print(f"Required API key env vars: {', '.join(result.required_env_vars)}")
        else:
            print("Required API key env vars: unknown, depends on Aider default/model config")
        if result.missing_env_vars:
            print(f"Missing env vars: {', '.join(result.missing_env_vars)}")
        else:
            print("Missing env vars: none detected")
        print("Rendered command:")
        print(" ".join(result.command))
        if not result.ok:
            raise SystemExit(1)
        return

    if args.command == "doctor-openhands":
        agent = load_agent_config(args.agent_config, args.agent)
        if agent.type != "openhands":
            raise SystemExit(f"agent '{agent.name}' is type '{agent.type}', expected 'openhands'")
        result = doctor_openhands(agent)
        print(f"OpenHands executable: {result.executable_path or 'NOT FOUND'}")
        print(f"Agent: {agent.name}")
        print(f"Version: {result.version or 'unknown'}")
        print(f"Runtime: {'WSL' if result.runs_through_wsl else 'native'}")
        print(f"Model: {result.model or 'missing LLM_MODEL'}")
        print(f"LLM API key: {'available' if result.api_key_available else 'missing'}")
        if result.missing_env_vars:
            print(f"Missing env/config: {', '.join(result.missing_env_vars)}")
        else:
            print("Missing env/config: none detected")
        print("Rendered command:")
        print(" ".join(result.command))
        if result.error_message:
            print(f"Error: {result.error_message}")
        if not result.ok:
            raise SystemExit(1)
        return

    if args.command == "export-trajectories":
        records = export_trajectories(
            runs_dir=Path(args.runs),
            output_path=Path(args.output),
            agent=args.agent,
            successful_only=args.successful_only,
            include_logs=args.include_logs,
        )
        print(f"Exported {len(records)} run(s)")
        print(f"Dataset: {Path(args.output).resolve()}")
        return

    if args.command == "apply-patch":
        try:
            result = check_or_apply_patch(
                repo=args.repo,
                run_dir=args.run,
                patch_path=args.patch,
                apply=args.apply,
                yes=args.yes,
                allow_dirty=args.allow_dirty,
                timeout_sec=args.timeout_sec,
            )
        except (FileNotFoundError, ValueError) as exc:
            raise SystemExit(str(exc)) from exc

        print(f"Patch: {result.patch_path}")
        print(f"Repo: {result.repo_path}")
        print(f"Mode: {result.mode}")
        print(f"Status: {result.status}")
        if result.dirty_files:
            print("Dirty worktree files:")
            for item in result.dirty_files:
                print(f"  {item}")
        if result.check_result.stderr.strip():
            print("Check stderr:")
            print(result.check_result.stderr.strip())
        if result.apply_result and result.apply_result.stderr.strip():
            print("Apply stderr:")
            print(result.apply_result.stderr.strip())
        if not result.succeeded:
            raise SystemExit(1)
        return

    if args.command == "dashboard":
        html_path, analysis_path, data_path = generate_dashboard(
            output_dir=Path(args.output),
            runs_dir=Path(args.runs),
            results_csv=Path(args.results_csv) if args.results_csv else None,
            agents=args.agent,
            successful_only=args.successful_only,
            latest_per_task_agent=not args.all_runs,
        )
        print(f"Wrote {html_path}")
        print(f"Wrote {analysis_path}")
        print(f"Wrote {data_path}")
        return

    parser.error(f"unknown command: {args.command}")
