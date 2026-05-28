from __future__ import annotations

import re
from pathlib import Path

from swe_eval.artifacts import collect_patch_artifacts, save_run_inputs
from swe_eval.environment import EnvironmentError, EnvironmentManager
from swe_eval.evaluation.failure_analyzer import FailureAnalyzer
from swe_eval.evaluation.reward import RewardEvaluator
from swe_eval.evaluation.test_executor import TestExecutor
from swe_eval.models import (
    AgentConfig,
    AgentRunResult,
    FailureAnalysis,
    RewardConfig,
    RuntimeConfig,
    RunSummary,
    Task,
)
from swe_eval.runners import build_runner
from swe_eval.trajectory.logger import TrajectoryLogger
from swe_eval.utils.file_utils import ensure_dir, write_json, write_text
from swe_eval.utils.time_utils import timestamp_for_path, utc_now_iso


def run_task(
    *,
    task: Task,
    agent_config: AgentConfig,
    runtime_config: RuntimeConfig | None = None,
    reward_config: RewardConfig | None = None,
) -> RunSummary:
    runtime_config = runtime_config or RuntimeConfig()
    reward_config = reward_config or RewardConfig()
    output_root = Path(runtime_config.output_root)
    runs_root = ensure_dir(output_root / "runs")
    run_id = _make_run_id(task.id, agent_config.name, runs_root)
    run_dir = ensure_dir(runs_root / run_id)
    save_run_inputs(run_dir, task, agent_config)

    workspace: Path | None = None
    setup_result = None
    agent_result: AgentRunResult | None = None
    target_test_result = None
    full_test_result = None
    changed_files: list[str] = []
    patch_lines = 0

    try:
        env_manager = EnvironmentManager(command_timeout_sec=runtime_config.command_timeout_sec)
        prepared = env_manager.prepare(task, run_dir)
        workspace = Path(prepared.workspace_path)
        setup_result = prepared.setup_result

        if setup_result is not None and not setup_result.succeeded:
            agent_result = _make_synthetic_agent_result(
                task=task,
                agent_config=agent_config,
                run_dir=run_dir,
                status="error",
                message="Setup command failed; agent execution skipped.",
            )
        else:
            runner = build_runner(agent_config)
            agent_result = runner.run(task, agent_config, workspace, run_dir)

        patch_path, changed_files, patch_lines = collect_patch_artifacts(workspace, run_dir)
        agent_result.patch_path = str(patch_path)
        agent_result.changed_files = changed_files
        write_json(run_dir / "agent_result.json", agent_result)

        if setup_result is None or setup_result.succeeded:
            test_executor = TestExecutor()
            target_test_result = test_executor.run_target_tests(task, workspace, run_dir)
            full_test_result = test_executor.run_full_tests(task, workspace, run_dir)

        trajectory_logger = TrajectoryLogger()
        trajectory_events = trajectory_logger.build(
            task=task,
            agent_result=agent_result,
            changed_files=changed_files,
            target_test_result=target_test_result,
            full_test_result=full_test_result,
        )
        trajectory_logger.write_jsonl(trajectory_events, run_dir / "trajectory.jsonl")

        reward = RewardEvaluator(reward_config).evaluate(
            task_id=task.id,
            agent_result=agent_result,
            target_test_result=target_test_result,
            full_test_result=full_test_result,
            changed_files=changed_files,
            patch_lines=patch_lines,
            trajectory_events=trajectory_events,
        )
        write_json(run_dir / "reward.json", reward)

        failure = FailureAnalyzer(reward_config).analyze(
            task_id=task.id,
            agent_result=agent_result,
            target_test_result=target_test_result,
            full_test_result=full_test_result,
            changed_files=changed_files,
            setup_result=setup_result,
        )
        write_json(run_dir / "failure.json", failure)

    except EnvironmentError as exc:
        agent_result = _make_synthetic_agent_result(
            task=task,
            agent_config=agent_config,
            run_dir=run_dir,
            status="error",
            message=str(exc),
        )
        write_json(run_dir / "agent_result.json", agent_result)
        write_text(run_dir / "artifacts" / "patch.diff", "")
        write_json(run_dir / "artifacts" / "changed_files.json", [])
        trajectory_logger = TrajectoryLogger()
        trajectory_events = trajectory_logger.build(
            task=task,
            agent_result=agent_result,
            changed_files=[],
            target_test_result=None,
            full_test_result=None,
        )
        trajectory_logger.write_jsonl(trajectory_events, run_dir / "trajectory.jsonl")
        reward = RewardEvaluator(reward_config).evaluate(
            task_id=task.id,
            agent_result=agent_result,
            target_test_result=None,
            full_test_result=None,
            changed_files=[],
            patch_lines=0,
            trajectory_events=trajectory_events,
        )
        write_json(run_dir / "reward.json", reward)
        failure = FailureAnalysis(
            task_id=task.id,
            agent_name=agent_config.name,
            failed=True,
            failure_type="environment_error",
            reason=str(exc),
            evidence=[str(exc)],
        )
        write_json(run_dir / "failure.json", failure)

    target_passed = bool(target_test_result and target_test_result.passed)
    full_passed = None if full_test_result is None else full_test_result.passed
    success = target_passed and full_passed is not False
    runtime_sec = agent_result.runtime_sec if agent_result else 0.0
    summary = RunSummary(
        run_id=run_id,
        task_id=task.id,
        agent_name=agent_config.name,
        success=success,
        reward=reward.reward,
        failure_type=failure.failure_type,
        runtime_sec=runtime_sec,
        changed_files_count=len(changed_files),
        patch_lines=patch_lines,
        target_tests_passed=target_passed,
        full_tests_passed=full_passed,
        output_dir=str(run_dir),
    )
    write_json(run_dir / "summary.json", summary)
    return summary


def run_benchmark(
    *,
    tasks: list[Task],
    agent_configs: list[AgentConfig],
    runtime_config: RuntimeConfig | None = None,
    reward_config: RewardConfig | None = None,
) -> list[RunSummary]:
    summaries: list[RunSummary] = []
    for agent_config in agent_configs:
        for task in tasks:
            summaries.append(
                run_task(
                    task=task,
                    agent_config=agent_config,
                    runtime_config=runtime_config,
                    reward_config=reward_config,
                )
            )
    return summaries


def _make_run_id(task_id: str, agent_name: str, runs_root: Path) -> str:
    base = f"{timestamp_for_path()}_{_slug(task_id)}_{_slug(agent_name)}"
    candidate = base
    counter = 2
    while (runs_root / candidate).exists():
        candidate = f"{base}_{counter}"
        counter += 1
    return candidate


def _slug(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", value).strip("_") or "run"


def _make_synthetic_agent_result(
    *,
    task: Task,
    agent_config: AgentConfig,
    run_dir: Path,
    status: str,
    message: str,
) -> AgentRunResult:
    raw_log_path = write_text(run_dir / "logs" / "raw_agent.log", message)
    stdout_path = write_text(run_dir / "logs" / "agent_stdout.log", "")
    stderr_path = write_text(run_dir / "logs" / "agent_stderr.log", message)
    now = utc_now_iso()
    return AgentRunResult(
        task_id=task.id,
        agent_name=agent_config.name,
        status=status,  # type: ignore[arg-type]
        start_time=now,
        end_time=now,
        runtime_sec=0.0,
        exit_code=-1,
        raw_log_path=str(raw_log_path),
        stdout_path=str(stdout_path),
        stderr_path=str(stderr_path),
        error_message=message,
    )
