from __future__ import annotations

from swe_eval.models import AgentRunResult, RewardConfig, RewardResult, TestResult, TrajectoryEvent


class RewardEvaluator:
    def __init__(self, config: RewardConfig | None = None) -> None:
        self.config = config or RewardConfig()

    def evaluate(
        self,
        *,
        task_id: str,
        agent_result: AgentRunResult,
        target_test_result: TestResult | None,
        full_test_result: TestResult | None,
        changed_files: list[str],
        patch_lines: int,
        trajectory_events: list[TrajectoryEvent] | None = None,
    ) -> RewardResult:
        bonuses: dict[str, float] = {}
        penalties: dict[str, float] = {}
        reward = 0.0
        target_passed = bool(target_test_result and target_test_result.passed)
        full_passed = None if full_test_result is None else full_test_result.passed
        timeout = agent_result.status == "timeout" or bool(target_test_result and target_test_result.timeout)

        if target_passed:
            bonuses["target_pass_bonus"] = self.config.target_pass_bonus
            reward += self.config.target_pass_bonus
        else:
            penalties["target_fail_penalty"] = self.config.target_fail_penalty
            reward += self.config.target_fail_penalty

        if full_passed is True:
            bonuses["full_pass_bonus"] = self.config.full_pass_bonus
            reward += self.config.full_pass_bonus
        elif target_passed and full_passed is False:
            penalties["regression_penalty"] = self.config.regression_penalty
            reward += self.config.regression_penalty

        if timeout:
            penalties["timeout_penalty"] = self.config.timeout_penalty
            reward += self.config.timeout_penalty

        if not changed_files:
            penalties["no_patch_penalty"] = self.config.no_patch_penalty
            reward += self.config.no_patch_penalty

        if len(changed_files) > self.config.max_changed_files:
            penalties["over_edit_penalty"] = self.config.over_edit_penalty
            reward += self.config.over_edit_penalty

        if patch_lines > self.config.max_patch_lines:
            penalties["large_patch_penalty"] = self.config.large_patch_penalty
            reward += self.config.large_patch_penalty

        tool_calls = None
        if trajectory_events is not None:
            tool_calls = sum(1 for event in trajectory_events if event.event_type in {"shell_command", "test_run"})

        return RewardResult(
            task_id=task_id,
            agent_name=agent_result.agent_name,
            reward=round(reward, 4),
            target_tests_passed=target_passed,
            full_tests_passed=full_passed,
            changed_files_count=len(changed_files),
            patch_lines=patch_lines,
            tool_calls=tool_calls,
            timeout=timeout,
            penalties=penalties,
            bonuses=bonuses,
        )

