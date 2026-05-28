from __future__ import annotations

import json
from pathlib import Path
import re

from swe_eval.models import AgentRunResult, Task, TestResult, TrajectoryEvent
from swe_eval.utils.file_utils import read_text_if_exists, write_jsonl
from swe_eval.utils.time_utils import utc_now_iso


class TrajectoryLogger:
    def build(
        self,
        *,
        task: Task,
        agent_result: AgentRunResult,
        changed_files: list[str],
        target_test_result: TestResult | None,
        full_test_result: TestResult | None,
    ) -> list[TrajectoryEvent]:
        events: list[TrajectoryEvent] = []
        step = 1
        timestamp = utc_now_iso()

        events.append(
            TrajectoryEvent(
                task_id=task.id,
                agent_name=agent_result.agent_name,
                step=step,
                event_type="observation",
                timestamp=timestamp,
                content=task.instruction,
                metadata={"phase": "task_instruction"},
            )
        )
        step += 1

        raw_log = read_text_if_exists(Path(agent_result.raw_log_path))
        for command in _extract_commands(raw_log):
            events.append(
                TrajectoryEvent(
                    task_id=task.id,
                    agent_name=agent_result.agent_name,
                    step=step,
                    event_type="shell_command",
                    timestamp=timestamp,
                    content=command,
                    command=command,
                )
            )
            step += 1

        chat_events = _parse_aider_chat_history(
            task=task,
            agent_result=agent_result,
            start_step=step,
            timestamp=timestamp,
        )
        events.extend(chat_events)
        step += len(chat_events)

        openhands_events = _parse_openhands_json_log(
            task=task,
            agent_result=agent_result,
            start_step=step,
            timestamp=timestamp,
        )
        events.extend(openhands_events)
        step += len(openhands_events)

        if raw_log:
            events.append(
                TrajectoryEvent(
                    task_id=task.id,
                    agent_name=agent_result.agent_name,
                    step=step,
                    event_type="agent_message",
                    timestamp=timestamp,
                    content=_truncate(raw_log, 4000),
                    metadata={"source": "raw_agent.log"},
                )
            )
            step += 1

        for changed_file in changed_files:
            events.append(
                TrajectoryEvent(
                    task_id=task.id,
                    agent_name=agent_result.agent_name,
                    step=step,
                    event_type="file_edit",
                    timestamp=timestamp,
                    content=f"Changed file: {changed_file}",
                    file_path=changed_file,
                )
            )
            step += 1

        for label, result in [("target", target_test_result), ("full", full_test_result)]:
            if result is None:
                continue
            events.append(
                TrajectoryEvent(
                    task_id=task.id,
                    agent_name=agent_result.agent_name,
                    step=step,
                    event_type="test_run",
                    timestamp=timestamp,
                    content=result.summary or result.command,
                    command=result.command,
                    exit_code=result.exit_code,
                    duration_sec=result.runtime_sec,
                    metadata={"test_scope": label, "passed": result.passed, "timeout": result.timeout},
                )
            )
            step += 1

        if agent_result.status in {"failed", "timeout", "error"}:
            events.append(
                TrajectoryEvent(
                    task_id=task.id,
                    agent_name=agent_result.agent_name,
                    step=step,
                    event_type="error",
                    timestamp=timestamp,
                    content=agent_result.error_message or f"Agent status: {agent_result.status}",
                    metadata={"status": agent_result.status},
                )
            )

        return events

    def write_jsonl(self, events: list[TrajectoryEvent], output_path: Path) -> Path:
        return write_jsonl(output_path, events)


def _extract_commands(raw_log: str) -> list[str]:
    commands: list[str] = []
    for raw_line in raw_log.splitlines():
        line = raw_line.strip()
        lower = line.lower()
        if not line:
            continue
        if line.startswith("$ "):
            commands.append(line[2:].strip())
        elif "pytest" in lower:
            commands.append(line)
        elif lower.startswith(("python ", "python3 ", "pip ", "git ")):
            commands.append(line)
        if len(commands) >= 20:
            break
    return commands


def _parse_aider_chat_history(
    *,
    task: Task,
    agent_result: AgentRunResult,
    start_step: int,
    timestamp: str,
) -> list[TrajectoryEvent]:
    chat_path_value = agent_result.metadata.get("aider_chat_history_path")
    if not chat_path_value:
        return []
    chat_text = read_text_if_exists(Path(str(chat_path_value)))
    if not chat_text:
        return []

    events: list[TrajectoryEvent] = []
    step = start_step
    lines = chat_text.splitlines()
    for index, raw_line in enumerate(lines):
        line = raw_line.strip()
        normalized = _strip_aider_quote(line)
        if not normalized:
            continue

        if _looks_like_aider_invocation(normalized):
            events.append(
                TrajectoryEvent(
                    task_id=task.id,
                    agent_name=agent_result.agent_name,
                    step=step,
                    event_type="shell_command",
                    timestamp=timestamp,
                    content=normalized,
                    command=normalized,
                    metadata={"source": "aider_chat_history", "phase": "aider_invocation"},
                )
            )
            step += 1
            continue

        if normalized.startswith("Model: "):
            events.append(
                TrajectoryEvent(
                    task_id=task.id,
                    agent_name=agent_result.agent_name,
                    step=step,
                    event_type="observation",
                    timestamp=timestamp,
                    content=normalized,
                    metadata={"source": "aider_chat_history", "phase": "model_selected"},
                )
            )
            step += 1
            continue

        if normalized.startswith("Added ") and normalized.endswith(" to the chat."):
            file_path = normalized.removeprefix("Added ").removesuffix(" to the chat.")
            events.append(
                TrajectoryEvent(
                    task_id=task.id,
                    agent_name=agent_result.agent_name,
                    step=step,
                    event_type="observation",
                    timestamp=timestamp,
                    content=normalized,
                    file_path=file_path,
                    metadata={"source": "aider_chat_history", "phase": "file_added_to_context"},
                )
            )
            step += 1
            continue

        if normalized.startswith("#### "):
            events.append(
                TrajectoryEvent(
                    task_id=task.id,
                    agent_name=agent_result.agent_name,
                    step=step,
                    event_type="observation",
                    timestamp=timestamp,
                    content=normalized.removeprefix("#### ").strip(),
                    metadata={"source": "aider_chat_history", "phase": "user_message"},
                )
            )
            step += 1
            continue

        if normalized.startswith("Applied edit to "):
            file_path = normalized.removeprefix("Applied edit to ").strip()
            events.append(
                TrajectoryEvent(
                    task_id=task.id,
                    agent_name=agent_result.agent_name,
                    step=step,
                    event_type="file_edit",
                    timestamp=timestamp,
                    content=normalized,
                    file_path=file_path,
                    metadata={"source": "aider_chat_history", "phase": "applied_edit"},
                )
            )
            step += 1
            continue

        if normalized.startswith("Tokens: "):
            events.append(
                TrajectoryEvent(
                    task_id=task.id,
                    agent_name=agent_result.agent_name,
                    step=step,
                    event_type="agent_message",
                    timestamp=timestamp,
                    content=normalized,
                    metadata={"source": "aider_chat_history", "phase": "token_usage"},
                )
            )
            step += 1
            continue

        proposed_file = _proposed_edit_file(lines, index)
        if proposed_file:
            events.append(
                TrajectoryEvent(
                    task_id=task.id,
                    agent_name=agent_result.agent_name,
                    step=step,
                    event_type="agent_message",
                    timestamp=timestamp,
                    content=f"Aider proposed an edit for {proposed_file}.",
                    file_path=proposed_file,
                    metadata={"source": "aider_chat_history", "phase": "proposed_edit"},
                )
            )
            step += 1

    return events


def _parse_openhands_json_log(
    *,
    task: Task,
    agent_result: AgentRunResult,
    start_step: int,
    timestamp: str,
) -> list[TrajectoryEvent]:
    if agent_result.metadata.get("runner") != "openhands":
        return []
    log_path_value = agent_result.metadata.get("openhands_json_log_path") or agent_result.stdout_path
    if not log_path_value:
        return []
    log_text = read_text_if_exists(Path(str(log_path_value)))
    if not log_text:
        return []

    events: list[TrajectoryEvent] = []
    step = start_step
    for line in log_text.splitlines():
        raw = line.strip()
        if not raw.startswith("{"):
            continue
        try:
            item = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if not isinstance(item, dict):
            continue

        command = _openhands_command(item)
        file_path = _openhands_file_path(item)
        content = _openhands_content(item)
        kind = str(item.get("event_type") or item.get("type") or item.get("source") or "").lower()

        if command:
            events.append(
                TrajectoryEvent(
                    task_id=task.id,
                    agent_name=agent_result.agent_name,
                    step=step,
                    event_type="shell_command",
                    timestamp=timestamp,
                    content=command,
                    command=command,
                    metadata={"source": "openhands_json", "phase": "shell_command"},
                )
            )
            step += 1
        elif file_path and ("edit" in kind or "write" in kind):
            events.append(
                TrajectoryEvent(
                    task_id=task.id,
                    agent_name=agent_result.agent_name,
                    step=step,
                    event_type="file_edit",
                    timestamp=timestamp,
                    content=content or f"OpenHands edited {file_path}",
                    file_path=file_path,
                    metadata={"source": "openhands_json", "phase": "file_edit"},
                )
            )
            step += 1
        elif "error" in kind:
            events.append(
                TrajectoryEvent(
                    task_id=task.id,
                    agent_name=agent_result.agent_name,
                    step=step,
                    event_type="error",
                    timestamp=timestamp,
                    content=content or raw,
                    metadata={"source": "openhands_json", "phase": "error"},
                )
            )
            step += 1
        elif content:
            events.append(
                TrajectoryEvent(
                    task_id=task.id,
                    agent_name=agent_result.agent_name,
                    step=step,
                    event_type="agent_message",
                    timestamp=timestamp,
                    content=_truncate(content, 2000),
                    metadata={"source": "openhands_json", "phase": "agent_message"},
                )
            )
            step += 1

        if len(events) >= 100:
            break

    return events


def _openhands_command(item: dict) -> str | None:
    for key in ("command", "cmd"):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    for key in ("action", "args", "data"):
        value = item.get(key)
        if isinstance(value, dict):
            command = _openhands_command(value)
            if command:
                return command
    return None


def _openhands_file_path(item: dict) -> str | None:
    for key in ("file_path", "path", "filename"):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    for key in ("action", "args", "data"):
        value = item.get(key)
        if isinstance(value, dict):
            file_path = _openhands_file_path(value)
            if file_path:
                return file_path
    return None


def _openhands_content(item: dict) -> str | None:
    for key in ("content", "message", "text", "thought", "observation"):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    for key in ("action", "args", "data"):
        value = item.get(key)
        if isinstance(value, dict):
            content = _openhands_content(value)
            if content:
                return content
    return None


def _strip_aider_quote(line: str) -> str:
    if line.startswith("> "):
        return line[2:].strip().removesuffix("  ").strip()
    return line.removesuffix("  ").strip()


def _looks_like_aider_invocation(line: str) -> bool:
    normalized = line.replace("\\", "/").lower()
    return ("aider " in normalized or normalized.endswith("/aider")) and "--message" in normalized


def _proposed_edit_file(lines: list[str], index: int) -> str | None:
    line = lines[index].strip()
    if line.startswith(">") or line.startswith("#") or not line:
        return None
    if not re.match(r"^[A-Za-z0-9_./\\-]+\.[A-Za-z0-9]+$", line):
        return None
    if index + 1 < len(lines) and lines[index + 1].strip().startswith("```"):
        return line.replace("\\", "/")
    return None


def _truncate(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + "\n...[truncated]"
