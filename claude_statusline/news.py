"""Tells once, after an update, that there is something new to set: a quiet note at the end of the
status line and a line in the configurator. No network: only the installed version counts.
See docs/references/news.md."""
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

# Change both only in a release that adds something to set; the note then shows up again.
VERSION = "1.5"
TEXT = "presets, two-line layout, warnings"

SHOW_SECONDS = 3 * 24 * 3600
STATE_DIR = Path.home() / ".cache" / "claude-statusline"


def _state_file() -> Path:
    return STATE_DIR / "news.json"


def _load() -> Dict[str, Any]:
    """What is known about the current news; empty when they have not been shown yet."""
    try:
        state = json.loads(_state_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return state if isinstance(state, dict) and state.get("version") == VERSION else {}


def _save(state: Dict[str, Any]) -> bool:
    path = _state_file()
    tmp = path.with_name(f"{path.name}.{os.getpid()}")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps({"version": VERSION, **state}), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        return False
    return True


def notice(now: float) -> List[str]:
    """The note for the status line, longest form first; empty once seen or SHOW_SECONDS old."""
    state = _load()
    if state.get("seen"):
        return []
    since: Optional[Any] = state.get("since")
    if not isinstance(since, (int, float)):
        since = now
        if not _save({"since": now}):  # it could not be put away later, so it does not start
            return []
    if now - since > SHOW_SECONDS:
        return []
    short = f"✦ new in {VERSION}"
    return [f"{short}: claude-statusline configure", short]


def unseen() -> str:
    """The line for the configurator; empty when the news have been seen."""
    return "" if _load().get("seen") else f"new in {VERSION}: {TEXT}"


def mark_seen() -> None:
    if not _load().get("seen"):
        _save({"seen": True})
