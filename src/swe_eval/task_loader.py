from __future__ import annotations

from pathlib import Path

from pydantic import ValidationError

from swe_eval.models import AgentConfig, RewardConfig, RuntimeConfig, Task
from swe_eval.utils.file_utils import read_json


class TaskLoaderError(ValueError):
    pass


def _coerce_task_items(raw: object) -> list[object]:
    if isinstance(raw, list):
        return raw
    if isinstance(raw, dict):
        if "tasks" in raw:
            tasks = raw["tasks"]
            if not isinstance(tasks, list):
                raise TaskLoaderError("'tasks' must be a list")
            return tasks
        return [raw]
    raise TaskLoaderError("task file must contain a task object, a task list, or a {'tasks': [...]} object")


def load_tasks(path: str | Path) -> list[Task]:
    path = Path(path)
    raw = read_json(path)
    items = _coerce_task_items(raw)
    tasks: list[Task] = []
    errors: list[str] = []
    for index, item in enumerate(items):
        try:
            tasks.append(Task.model_validate(item))
        except ValidationError as exc:
            errors.append(f"task[{index}] validation failed: {exc}")
    if errors:
        raise TaskLoaderError("\n".join(errors))

    seen: set[str] = set()
    duplicates: set[str] = set()
    for task in tasks:
        if task.id in seen:
            duplicates.add(task.id)
        seen.add(task.id)
    if duplicates:
        raise TaskLoaderError(f"duplicate task ids: {', '.join(sorted(duplicates))}")
    return tasks


def load_task(path: str | Path) -> Task:
    tasks = load_tasks(path)
    if len(tasks) != 1:
        raise TaskLoaderError(f"expected exactly one task, got {len(tasks)}")
    return tasks[0]


def load_agent_configs(path: str | Path) -> list[AgentConfig]:
    raw = read_json(Path(path))
    if isinstance(raw, dict) and "agents" in raw:
        raw_agents = raw["agents"]
    else:
        raw_agents = raw
    if not isinstance(raw_agents, list):
        raise TaskLoaderError("agent config must contain a list or {'agents': [...]}")

    agents = [AgentConfig.model_validate(item) for item in raw_agents]
    names = [agent.name for agent in agents]
    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        raise TaskLoaderError(f"duplicate agent names: {', '.join(duplicates)}")
    return agents


def load_agent_config(path: str | Path, name: str) -> AgentConfig:
    agents = load_agent_configs(path)
    for agent in agents:
        if agent.name == name:
            return agent
    available = ", ".join(agent.name for agent in agents)
    raise TaskLoaderError(f"agent '{name}' not found. Available agents: {available}")


def load_reward_config(path: str | Path | None) -> RewardConfig:
    if path is None:
        return RewardConfig()
    return RewardConfig.model_validate(read_json(Path(path)))


def load_runtime_config(path: str | Path | None) -> RuntimeConfig:
    if path is None:
        return RuntimeConfig()
    return RuntimeConfig.model_validate(read_json(Path(path)))

