"""User settings: detail level, which fields to show and in what order, theme, separator, colours."""
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from .themes import BAR_NAMES, DEFAULT_BAR, DEFAULT_THEME, THEME_NAMES

FIELDS = ("model", "effort", "skill", "context", "compactions", "cache", "5h", "7d", "share", "prompt",
          "cacheio", "git", "agents")
# What a field tells and, where that is not plain, how it looks on the line. At most 62 characters:
# the configurator shows them whole on 80 columns.
FIELD_DESCRIPTIONS = {
    "model": "model name",
    "effort": "effort level, next to the model",
    "skill": "the skill used last in this session",
    "context": "how full the context is, up to the auto-compact point",
    "cache": "prompt cache: its type (1h or 5m) and when it expires",
    "5h": "5-hour limit: used so far (time of the reset)",
    "7d": "7-day limit: used so far (time of the reset)",
    "share": "this session's part of the 5h and 7d limits, with subagents",
    "prompt": "last msg ~2%: part of the 5h limit your last message used",
    "compactions": "compacted 2×: how many times this session was compacted",
    "git": "⎇ main ±5: branch and number of changed files",
    "cacheio": "tokens the last call read from and wrote to the cache",
    "agents": "a row for each subagent at work",
}
AGENT_FIELDS = ("time", "tokens", "model", "effort", "skill", "cache", "share")
AGENT_FIELD_DESCRIPTIONS = {
    "time": "how long the subagent has been working",
    "tokens": "tokens the subagent has used",
    "model": "model name",
    "effort": "effort level",
    "skill": "the skill it invoked last",
    "cache": "prompt cache tier and expiry time",
    "share": "its share of the 5-hour limit",
}
# Shown only while there is something to warn about; each one is switched on separately.
WARNINGS = ("pace", "cache", "jump")
WARNING_DESCRIPTIONS = {
    "pace": "▲ out ~14:20: when a limit runs out, if well before its reset",
    "cache": "a large context's cache is about to expire or has expired",
    "jump": "+38k in one step: the context grew by more than 20k tokens",
}
# On the second row, with two rows, unless the settings say otherwise (Config.line2).
SECOND_ROW_FIELDS = ("5h", "7d", "share", "prompt")
ROW_COUNTS = (1, 2)
LEVELS = ("minimal", "normal")
DEFAULT_FIELDS = ["model", "effort", "skill", "context", "cache", "5h", "7d", "share", "cacheio"]
DEFAULT_SEPARATOR = " | "


@dataclass
class Config:
    level: str = "normal"
    fields: List[str] = field(default_factory=lambda: list(DEFAULT_FIELDS))
    separator: str = DEFAULT_SEPARATOR
    colors: bool = True
    agent_fields: List[str] = field(default_factory=lambda: list(AGENT_FIELDS))
    theme: str = DEFAULT_THEME
    bar: str = DEFAULT_BAR
    bars: bool = True  # progress bars on context, 5h and 7d; the minimal level shows none
    level_colors: bool = True  # green / yellow / red by how full a field is
    rows: int = 2
    # The fields that go to the second row when there are two, hidden ones included: each keeps its
    # place while it is off or everything is on one row.
    line2: List[str] = field(default_factory=lambda: list(SECOND_ROW_FIELDS))
    warnings: List[str] = field(default_factory=list)  # names from WARNINGS that may show up

    def has_bars(self) -> bool:
        return self.bars and self.level != "minimal"

    def line_of(self, name: str) -> int:
        """1 or 2: the row a field is drawn on (`agents` has rows of its own)."""
        return 2 if self.rows == 2 and name in self.line2 else 1

    def put_on_line(self, name: str, line: int) -> None:
        """Chooses the field's row among two; FIELDS order, so that equal choices compare equal."""
        chosen = set(self.line2) - {name} | ({name} if line == 2 else set())
        self.line2 = [field_name for field_name in FIELDS if field_name in chosen]

    def to_dict(self) -> Dict[str, Any]:
        return {"level": self.level, "fields": list(self.fields), "theme": self.theme, "bar": self.bar,
                "bars": self.bars, "level_colors": self.level_colors,
                "rows": self.rows, "line2": list(self.line2),
                "separator": self.separator, "colors": self.colors,
                "agent_fields": list(self.agent_fields), "warnings": list(self.warnings)}


def config_path() -> Path:
    override = os.environ.get("CLAUDE_STATUSLINE_CONFIG")
    if override:
        return Path(override)
    return Path.home() / ".claude" / "claude-statusline.json"


def from_dict(data: Any) -> Config:
    """Tolerant parsing: anything wrong falls back to the default for that key."""
    if not isinstance(data, dict):
        return Config()
    level = data.get("level")
    fields: List[str] = []
    for name in data.get("fields") or []:
        if name in FIELDS and name not in fields:
            fields.append(name)
    agent_fields: List[str] = []
    for name in data.get("agent_fields") or []:
        if name in AGENT_FIELDS and name not in agent_fields:
            agent_fields.append(name)
    bars = data.get("bars")
    if isinstance(bars, list):  # 1.4.0 and before: a list of the fields with a bar
        bars = bool(bars)
    warnings = data.get("warnings")  # missing in files saved by 1.4.0 and before: none
    line2 = data.get("line2")  # missing in files saved by 1.4.0 and before: the plan limits
    if not isinstance(line2, list):
        line2 = SECOND_ROW_FIELDS
    level_colors = data.get("level_colors")
    separator = data.get("separator")
    colors = data.get("colors")
    theme = data.get("theme")
    return Config(
        level=level if level in LEVELS else "normal",
        fields=fields or list(DEFAULT_FIELDS),
        separator=separator if isinstance(separator, str) else DEFAULT_SEPARATOR,
        colors=colors if isinstance(colors, bool) else True,
        agent_fields=agent_fields or list(AGENT_FIELDS),
        theme=theme if theme in THEME_NAMES else DEFAULT_THEME,
        bar=data.get("bar") if data.get("bar") in BAR_NAMES else DEFAULT_BAR,
        bars=bars if isinstance(bars, bool) else True,
        level_colors=level_colors if isinstance(level_colors, bool) else True,
        rows=data.get("rows") if data.get("rows") in ROW_COUNTS else 2,
        line2=[name for name in FIELDS if name in line2 and name != "agents"],
        warnings=[name for name in WARNINGS if name in warnings] if isinstance(warnings, list) else [],
    )


def load(path: Optional[Path] = None) -> Config:
    path = path or config_path()
    try:
        return from_dict(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return Config()


def save(config: Config, path: Optional[Path] = None) -> Path:
    path = path or config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config.to_dict(), indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")
    return path
