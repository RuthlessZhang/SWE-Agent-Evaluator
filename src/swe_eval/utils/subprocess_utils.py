from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

from swe_eval.models import CommandResult


def _normalize_timeout_output(value: str | bytes | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


def run_command(
    command: list[str] | str,
    *,
    cwd: Path | None = None,
    timeout_sec: int | None = None,
    env: dict[str, str] | None = None,
) -> CommandResult:
    start = time.perf_counter()
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    try:
        completed = subprocess.run(
            command,
            cwd=str(cwd) if cwd else None,
            env=merged_env,
            timeout=timeout_sec,
            shell=isinstance(command, str),
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
        )
        runtime = time.perf_counter() - start
        return CommandResult(
            command=command,
            exit_code=completed.returncode,
            stdout=completed.stdout or "",
            stderr=completed.stderr or "",
            runtime_sec=runtime,
            timeout=False,
        )
    except subprocess.TimeoutExpired as exc:
        runtime = time.perf_counter() - start
        return CommandResult(
            command=command,
            exit_code=-1,
            stdout=_normalize_timeout_output(exc.stdout),
            stderr=_normalize_timeout_output(exc.stderr) + "\nCommand timed out.",
            runtime_sec=runtime,
            timeout=True,
        )
