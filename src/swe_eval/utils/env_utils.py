from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path


def get_env_value(name: str) -> str | None:
    value = os.environ.get(name)
    if value:
        return value
    return get_wsl_env_value(name)


def get_wsl_env_value(name: str) -> str | None:
    if os.name != "nt" or not shutil.which("wsl"):
        return None
    with tempfile.TemporaryDirectory(prefix="swe-eval-env-") as temp_dir:
        script_path = Path(temp_dir) / "read_env.sh"
        script_path.write_text(
            "\n".join(
                [
                    "set +e",
                    "if [ -f ~/.bashrc ]; then source ~/.bashrc >/dev/null 2>&1 || true; fi",
                    f"printf '%s' \"${{{name}:-}}\"",
                    "",
                ]
            ),
            encoding="utf-8",
            newline="\n",
        )
        wsl_path = _to_wsl_path(script_path)
        if not wsl_path:
            return None
        try:
            result = subprocess.run(
                ["wsl", "bash", wsl_path],
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
                timeout=30,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        if result.returncode != 0:
            return None
        return result.stdout.strip() or None


def _to_wsl_path(path: Path) -> str | None:
    try:
        result = subprocess.run(
            ["wsl", "wslpath", "-a", str(path.resolve()).replace("\\", "/")],
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None
