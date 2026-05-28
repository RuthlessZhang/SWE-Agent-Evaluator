from __future__ import annotations

import shutil
import stat
from dataclasses import dataclass
from pathlib import Path

from swe_eval.models import Task
from swe_eval.utils.file_utils import ensure_dir, write_json
from swe_eval.utils.subprocess_utils import run_command


@dataclass(frozen=True)
class DemoSpec:
    task_id: str
    repo_name: str
    instruction: str
    files: dict[str, str]
    fixed_files: dict[str, str]
    test_command: str


DEMO_SPECS: list[DemoSpec] = [
    DemoSpec(
        task_id="demo_calculator_add_001",
        repo_name="calculator_bug",
        instruction="Fix calculator.add so test_add passes without changing the test.",
        files={
            "calculator.py": """def add(a, b):
    return a - b
""",
            "test_calculator.py": """from calculator import add


def test_add():
    assert add(2, 3) == 5
""",
        },
        fixed_files={
            "calculator.py": """def add(a, b):
    return a + b
""",
        },
        test_command="python -m pytest test_calculator.py",
    ),
    DemoSpec(
        task_id="demo_config_defaults_001",
        repo_name="config_defaults_bug",
        instruction="Fix merge_defaults so missing keys from defaults are preserved and user values override defaults.",
        files={
            "config_loader.py": """def merge_defaults(defaults, user_config):
    return dict(user_config)
""",
            "test_config_loader.py": """from config_loader import merge_defaults


def test_merge_defaults_preserves_missing_keys():
    defaults = {"host": "localhost", "port": 8000, "debug": False}
    user_config = {"port": 9000}

    assert merge_defaults(defaults, user_config) == {
        "host": "localhost",
        "port": 9000,
        "debug": False,
    }
""",
        },
        fixed_files={
            "config_loader.py": """def merge_defaults(defaults, user_config):
    merged = dict(defaults)
    merged.update(user_config)
    return merged
""",
        },
        test_command="python -m pytest test_config_loader.py",
    ),
    DemoSpec(
        task_id="demo_date_parser_001",
        repo_name="date_parser_bug",
        instruction="Fix parse_iso_date so it accepts YYYY-MM-DD strings.",
        files={
            "date_utils.py": """from datetime import datetime


def parse_iso_date(value):
    return datetime.strptime(value, "%Y/%m/%d").date()
""",
            "test_date_utils.py": """from datetime import date

from date_utils import parse_iso_date


def test_parse_iso_date():
    assert parse_iso_date("2026-05-25") == date(2026, 5, 25)
""",
        },
        fixed_files={
            "date_utils.py": """from datetime import datetime


def parse_iso_date(value):
    return datetime.strptime(value, "%Y-%m-%d").date()
""",
        },
        test_command="python -m pytest test_date_utils.py",
    ),
    DemoSpec(
        task_id="demo_path_normalizer_001",
        repo_name="path_normalizer_bug",
        instruction="Fix normalize_path so duplicate separators and trailing separators are removed.",
        files={
            "paths.py": r'''def normalize_path(path):
    return path.replace("\\", "/")
''',
            "test_paths.py": r'''from paths import normalize_path


def test_normalize_path():
    assert normalize_path(r"foo\\bar//baz/") == "foo/bar/baz"
''',
        },
        fixed_files={
            "paths.py": r'''def normalize_path(path):
    normalized = path.replace("\\", "/")
    parts = [part for part in normalized.split("/") if part]
    return "/".join(parts)
''',
        },
        test_command="python -m pytest test_paths.py",
    ),
    DemoSpec(
        task_id="demo_tag_parser_001",
        repo_name="tag_parser_bug",
        instruction="Fix parse_tags so tags are stripped and empty tags are ignored.",
        files={
            "tag_parser.py": """def parse_tags(value):
    return value.split(",")
""",
            "test_tag_parser.py": """from tag_parser import parse_tags


def test_parse_tags_strips_and_ignores_empty_values():
    assert parse_tags(" bug, agent , , eval ") == ["bug", "agent", "eval"]
""",
        },
        fixed_files={
            "tag_parser.py": """def parse_tags(value):
    return [tag for tag in (part.strip() for part in value.split(",")) if tag]
""",
        },
        test_command="python -m pytest test_tag_parser.py",
    ),
]


def create_demo_tasks(
    *,
    demo_root: Path,
    tasks_path: Path,
    force: bool = False,
) -> list[Task]:
    demo_root = demo_root.resolve()
    tasks_path = tasks_path.resolve()
    ensure_dir(demo_root)
    ensure_dir(tasks_path.parent)

    tasks: list[Task] = []
    for spec in DEMO_SPECS:
        repo_path = demo_root / spec.repo_name
        if repo_path.exists():
            if not force:
                raise FileExistsError(f"demo repo already exists: {repo_path}. Use --force to recreate it.")
            _safe_rmtree(repo_path, demo_root)
        ensure_dir(repo_path)

        for relative_path, content in spec.files.items():
            target = repo_path / relative_path
            ensure_dir(target.parent)
            target.write_text(content, encoding="utf-8")

        _git_init_and_commit(repo_path)
        base_commit = _git_stdout(["git", "rev-parse", "HEAD"], cwd=repo_path)
        task = Task(
            id=spec.task_id,
            repo=str(repo_path),
            base_commit=base_commit,
            instruction=spec.instruction,
            test_command=spec.test_command,
            full_test_command=spec.test_command,
            timeout_sec=300,
            allowed_paths=sorted(spec.fixed_files),
            language="python",
            metadata={"dummy_edits": spec.fixed_files},
        )
        tasks.append(task)

    write_json(tasks_path, {"tasks": [task.model_dump(mode="json") for task in tasks]})
    return tasks


def _git_init_and_commit(repo_path: Path) -> None:
    commands = [
        ["git", "init"],
        ["git", "add", "."],
        ["git", "-c", "user.email=demo@example.com", "-c", "user.name=Demo", "commit", "-m", "buggy base"],
    ]
    for command in commands:
        result = run_command(command, cwd=repo_path, timeout_sec=120)
        if not result.succeeded:
            raise RuntimeError(f"command failed in {repo_path}: {' '.join(command)}\n{result.stderr}")


def _git_stdout(command: list[str], *, cwd: Path) -> str:
    result = run_command(command, cwd=cwd, timeout_sec=120)
    if not result.succeeded:
        raise RuntimeError(f"command failed in {cwd}: {' '.join(command)}\n{result.stderr}")
    return result.stdout.strip()


def _safe_rmtree(path: Path, allowed_root: Path) -> None:
    resolved_path = path.resolve()
    resolved_root = allowed_root.resolve()
    if resolved_path == resolved_root or resolved_root not in resolved_path.parents:
        raise ValueError(f"refusing to remove path outside demo root: {resolved_path}")
    shutil.rmtree(resolved_path, onerror=_remove_readonly)


def _remove_readonly(function, path, _exc_info):
    Path(path).chmod(stat.S_IWRITE)
    function(path)
