from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class Task(BaseModel):
    id: str
    repo: str
    base_commit: str
    instruction: str
    test_command: str
    setup_command: str | None = None
    full_test_command: str | None = None
    timeout_sec: int = 1800
    allowed_paths: list[str] = Field(default_factory=list)
    language: str = "python"
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("id", "repo", "base_commit", "instruction", "test_command")
    @classmethod
    def non_empty_string(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("field must not be empty")
        return value

    @field_validator("timeout_sec")
    @classmethod
    def positive_timeout(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("timeout_sec must be positive")
        return value


class AgentConfig(BaseModel):
    name: str
    type: Literal["dummy", "openhands", "aider"]
    command: list[str] = Field(default_factory=list)
    model: str | None = None
    env: dict[str, str] = Field(default_factory=dict)
    max_turns: int | None = None
    timeout_sec: int | None = None

    @field_validator("name")
    @classmethod
    def non_empty_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("agent name must not be empty")
        return value


class RuntimeConfig(BaseModel):
    output_root: str = "outputs"
    keep_workspace: bool = True
    default_timeout_sec: int = 1800
    command_timeout_sec: int = 600
    max_parallel_runs: int = 1


class RewardConfig(BaseModel):
    target_pass_bonus: float = 1.0
    full_pass_bonus: float = 0.3
    target_fail_penalty: float = -0.5
    timeout_penalty: float = -0.5
    no_patch_penalty: float = -0.2
    over_edit_penalty: float = -0.1
    large_patch_penalty: float = -0.1
    regression_penalty: float = -0.2
    max_changed_files: int = 5
    max_patch_lines: int = 300


class CommandResult(BaseModel):
    command: list[str] | str
    exit_code: int
    stdout: str = ""
    stderr: str = ""
    runtime_sec: float
    timeout: bool = False

    @property
    def succeeded(self) -> bool:
        return self.exit_code == 0 and not self.timeout


class PreparedEnvironment(BaseModel):
    workspace_path: str
    setup_result: CommandResult | None = None


class AgentRunResult(BaseModel):
    task_id: str
    agent_name: str
    status: Literal["completed", "failed", "timeout", "error"]
    start_time: str
    end_time: str
    runtime_sec: float
    exit_code: int | None = None
    raw_log_path: str
    stdout_path: str | None = None
    stderr_path: str | None = None
    patch_path: str | None = None
    changed_files: list[str] = Field(default_factory=list)
    error_message: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class TrajectoryEvent(BaseModel):
    task_id: str
    agent_name: str
    step: int
    event_type: Literal[
        "agent_message",
        "shell_command",
        "shell_result",
        "file_edit",
        "test_run",
        "observation",
        "error",
        "unknown",
    ]
    timestamp: str
    content: str
    command: str | None = None
    file_path: str | None = None
    exit_code: int | None = None
    duration_sec: float | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class TestResult(BaseModel):
    task_id: str
    command: str
    passed: bool
    exit_code: int
    runtime_sec: float
    stdout_path: str
    stderr_path: str
    summary: str | None = None
    timeout: bool = False


class RewardResult(BaseModel):
    task_id: str
    agent_name: str
    reward: float
    target_tests_passed: bool
    full_tests_passed: bool | None = None
    changed_files_count: int
    patch_lines: int
    tool_calls: int | None = None
    timeout: bool
    penalties: dict[str, float] = Field(default_factory=dict)
    bonuses: dict[str, float] = Field(default_factory=dict)


class FailureAnalysis(BaseModel):
    task_id: str
    agent_name: str
    failed: bool
    failure_type: Literal[
        "none",
        "localization_failed",
        "wrong_fix",
        "test_not_run",
        "timeout",
        "over_editing",
        "regression",
        "environment_error",
        "agent_error",
        "unknown",
    ]
    reason: str
    evidence: list[str] = Field(default_factory=list)


class RunSummary(BaseModel):
    run_id: str
    task_id: str
    agent_name: str
    success: bool
    reward: float
    failure_type: str
    runtime_sec: float
    changed_files_count: int
    patch_lines: int
    target_tests_passed: bool
    full_tests_passed: bool | None = None
    output_dir: str

