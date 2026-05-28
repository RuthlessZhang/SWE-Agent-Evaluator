from __future__ import annotations

from pathlib import Path

from swe_eval.models import Task, TestResult
from swe_eval.utils.file_utils import write_json, write_text
from swe_eval.utils.subprocess_utils import run_command


class TestExecutor:
    def run_target_tests(self, task: Task, workspace: Path, run_dir: Path) -> TestResult:
        return self._run_tests(
            task=task,
            workspace=workspace,
            run_dir=run_dir,
            command=task.test_command,
            prefix="target_test",
        )

    def run_full_tests(self, task: Task, workspace: Path, run_dir: Path) -> TestResult | None:
        if not task.full_test_command:
            return None
        return self._run_tests(
            task=task,
            workspace=workspace,
            run_dir=run_dir,
            command=task.full_test_command,
            prefix="full_test",
        )

    def _run_tests(
        self,
        *,
        task: Task,
        workspace: Path,
        run_dir: Path,
        command: str,
        prefix: str,
    ) -> TestResult:
        result = run_command(command, cwd=workspace, timeout_sec=task.timeout_sec)
        stdout_path = write_text(run_dir / "logs" / f"{prefix}_stdout.log", result.stdout)
        stderr_path = write_text(run_dir / "logs" / f"{prefix}_stderr.log", result.stderr)
        test_result = TestResult(
            task_id=task.id,
            command=command,
            passed=result.succeeded,
            exit_code=result.exit_code,
            runtime_sec=result.runtime_sec,
            stdout_path=str(stdout_path),
            stderr_path=str(stderr_path),
            summary=_summarize_test_output(result.stdout, result.stderr),
            timeout=result.timeout,
        )
        write_json(run_dir / f"{prefix}_result.json", test_result)
        if prefix == "target_test":
            write_json(run_dir / "test_result.json", test_result)
        return test_result


def _summarize_test_output(stdout: str, stderr: str) -> str:
    combined = "\n".join(part for part in [stdout, stderr] if part)
    lines = [line.strip() for line in combined.splitlines() if line.strip()]
    if not lines:
        return ""
    interesting = [
        line
        for line in lines
        if "failed" in line.lower()
        or "passed" in line.lower()
        or "error" in line.lower()
        or "timeout" in line.lower()
    ]
    selected = interesting[-5:] if interesting else lines[-5:]
    return "\n".join(selected)

