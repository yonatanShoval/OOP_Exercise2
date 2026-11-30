"""Local settings of the lecturer's window: only the path of the last course list.

The file holds the path, never the list itself, and is blocked by .gitignore.
"""
import json
from pathlib import Path

SETTINGS_PATH = Path(__file__).resolve().parents[1] / "local_settings.json"


def load_last_course(settings_path: Path = SETTINGS_PATH) -> Path | None:
    """The last course list, or None if there is none or the file is gone."""
    try:
        path = Path(json.loads(Path(settings_path).read_text(encoding="utf-8"))["last_course_list"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return path if path.is_file() else None


def save_last_course(course_path: str | Path, settings_path: Path = SETTINGS_PATH) -> None:
    Path(settings_path).write_text(json.dumps({"last_course_list": str(Path(course_path).resolve())}),
                                   encoding="utf-8")
