"""Local settings of the lecturer's window: paths only, never the content of any file.

- the last course list (loaded by itself on start);
- the folder of the last transcript and of the last links file (where the file dialogs start).
The file is blocked by .gitignore.
"""
import json
from pathlib import Path

SETTINGS_PATH = Path(__file__).resolve().parents[1] / "local_settings.json"


def _read(settings_path) -> dict:
    try:
        data = json.loads(Path(settings_path).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(settings_path, key: str, value: str) -> None:
    data = _read(settings_path)  # keep the other settings
    data[key] = value
    Path(settings_path).write_text(json.dumps(data), encoding="utf-8")


def load_last_course(settings_path: Path = SETTINGS_PATH) -> Path | None:
    """The last course list, or None if there is none or the file is gone."""
    value = _read(settings_path).get("last_course_list")
    if not isinstance(value, str):
        return None
    path = Path(value)
    return path if path.is_file() else None


def save_last_course(course_path, settings_path: Path = SETTINGS_PATH) -> None:
    _write(settings_path, "last_course_list", str(Path(course_path).resolve()))


def load_last_dir(key: str, settings_path: Path = SETTINGS_PATH) -> Path | None:
    """The folder of the last file picked for `key` ("transcript" or "links"), if it still exists."""
    value = _read(settings_path).get(f"last_{key}_dir")
    if not isinstance(value, str):
        return None
    path = Path(value)
    return path if path.is_dir() else None


def save_last_dir(key: str, file_path, settings_path: Path = SETTINGS_PATH) -> None:
    _write(settings_path, f"last_{key}_dir", str(Path(file_path).resolve().parent))
