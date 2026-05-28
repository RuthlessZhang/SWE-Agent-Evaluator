from __future__ import annotations

from swe_eval.models import AgentRunResult, CommandResult, FailureAnalysis, RewardConfig, TestResult


class FailureAnalyzer:
    def __init__(self, reward_config: RewardConfig | None = None) -> None:
        self.reward_config = reward_config or RewardConfig()

    def analyze(
        self,
        *,
        task_id: str,
        agent_result: AgentRunResult,
        target_test_result: TestResult | None,
        full_test_result: TestResult | None,
        changed_files: list[str],
        setup_result: CommandResult | None = None,
    ) -> FailureAnalysis:
        evidence: list[str] = []

        if setup_result is not None and not setup_result.succeeded:
            evidence.append("setup command failed")
            return self._failed(task_id, agent_result.agent_name, "environment_error", "Setup command failed.", evidence)

        if agent_result.status == "timeout":
            evidence.append("agent timed out")
            return self._failed(task_id, agent_result.agent_name, "timeout", "Agent execution timed out.", evidence)

        if target_test_result is None:
            evidence.append("target test result is missing")
            return self._failed(task_id, agent_result.agent_name, "test_not_run", "Target tests were not run.", evidence)

        if target_test_result.timeout:
            evidence.append("target test command timed out")
            return self._failed(task_id, agent_result.agent_name, "timeout", "Target tests timed out.", evidence)

        if agent_result.status == "error" and not changed_files:
            evidence.append(agent_result.error_message or "agent error")
            return self._failed(task_id, agent_result.agent_name, "agent_error", "Agent failed before producing a patch.", evidence)

        if target_test_result.passed:
            if full_test_result is not None and not full_test_result.passed:
                evidence.append("target tests passed but full tests failed")
                return self._failed(task_id, agent_result.agent_name, "regression", "Patch introduced or exposed regressions.", evidence)
            return FailureAnalysis(
                task_id=task_id,
                agent_name=agent_result.agent_name,
                failed=False,
                failure_type="none",
                reason="Target tests passed.",
                evidence=[],
            )

        if not changed_files:
            evidence.append("no changed files")
            return self._failed(
                task_id,
                agent_result.agent_name,
                "localization_failed",
                "No patch was produced and target tests failed.",
                evidence,
            )

        if len(changed_files) > self.reward_config.max_changed_files:
            evidence.append(f"changed files: {len(changed_files)}")
            return self._failed(
                task_id,
                agent_result.agent_name,
                "over_editing",
                "Patch touched too many files and target tests failed.",
                evidence,
            )

        evidence.append("patch exists but target tests failed")
        return self._failed(task_id, agent_result.agent_name, "wrong_fix", "Patch did not fix target tests.", evidence)

    def _failed(
        self,
        task_id: str,
        agent_name: str,
        failure_type: str,
        reason: str,
        evidence: list[str],
    ) -> FailureAnalysis:
        return FailureAnalysis(
            task_id=task_id,
            agent_name=agent_name,
            failed=True,
            failure_type=failure_type,  # type: ignore[arg-type]
            reason=reason,
            evidence=evidence,
        )

