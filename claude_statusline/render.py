"""Builds the one-line status from the JSON Claude Code passes on stdin."""
import os
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import config as config_module
from . import themes
from .cache import cache_status, last_cache_io
from .config import SECOND_ROW_FIELDS, Config
from .samples import Samples, write_effort
from .pricing import context_size, display_model, known_input_price
from .agents import Agent, running_agents
from .transcript import last_skill
from .usage import load_index, share_numbers

DEFAULT_PROJECTS_DIR = Path.home() / ".claude" / "projects"
DEFAULT_CACHE_DIR = Path.home() / ".cache" / "claude-statusline"

RESET = "\033[0m"
# Style name -> SGR parameters. Colours are chosen so each kind of data reads as its own group.
STYLES = {
    "model": "1;36",       # bold cyan
    "effort": "1;95",      # bold bright magenta
    "skill": "38;5;183",   # lilac
    "agent": "1;38;5;43",  # bold sea green: a subagent's name
    "sep": "2",            # dim
    "fair": "38;5;148",    # yellow-green
    "warn": "33",          # yellow
    "high": "38;5;208",    # orange
    "bad": "31",           # red
    "maroon": "38;5;88",   # maroon: max effort
    "ok": "32",            # green
    "dim": "2",
    "label": "1",          # bold
    "share": "3;36",       # italic cyan
    "tier_1h": "34",       # blue
    "tier_5m": "35",       # magenta
    "expired": "2;31",     # dim red
    "cache_read": "32",    # green: a read is a cache hit
    "cache_write": "33",   # yellow: a write costs more than a plain input
    "usage": "36",         # cyan: a percentage when the level colours are off
}

# Fill levels: (lowest percent, style), from the top down.
FILL_LEVELS = ((90, "bad"), (75, "high"), (50, "warn"), (25, "fair"), (0, "ok"))

# Model by input price per million tokens, effort by level: the same five colours, cheap to dear.
MODEL_LEVELS = ((8.0, "bad"), (3.5, "high"), (1.5, "warn"), (0.5, "fair"), (0.0, "ok"))
EFFORT_LEVELS = {"low": "ok", "medium": "warn", "high": "high", "xhigh": "bad", "max": "maroon"}

BAR_WIDTH = 20
AGENT_BAR_WIDTH = 10  # agent rows hold more segments
LIMITS = {"5h": ("five_hour", 5), "7d": ("seven_day", 168)}  # field -> (payload key, hours)


def colours_enabled(config: Config) -> bool:
    """Colours need the config setting on and no NO_COLOR (https://no-color.org)."""
    return config.colors and "NO_COLOR" not in os.environ


def paint(text: str, style: str, enabled: bool) -> str:
    if not enabled:
        return text
    return f"\033[{STYLES[style]}m{text}{RESET}"


def level(pct: float) -> str:
    """Style by how full a field is: green, yellow-green from 25%, yellow from 50%,
    orange from 75%, red from 90%."""
    for lowest, style in FILL_LEVELS:
        if pct >= lowest:
            return style
    return "ok"


def usage_style(config: Config, pct: float) -> str:
    """Style of a filling field: by level when level colours are on, else one fixed colour."""
    return level(pct) if config.level_colors else "usage"


def usage_tone(config: Config, name: str, pct: float) -> str:
    """Theme tone of a filling field: its level, or with level colours off a colour of its own,
    so neighbouring blocks stay apart."""
    return level(pct) if config.level_colors else f"usage_{name}"


def model_style(model_id: Optional[str], graded: bool) -> str:
    """The colour of a model: by its price with graded colours on, else the fixed model colour."""
    price = known_input_price(model_id or "") if graded else None
    if price is None:
        return "model"
    return next(style for lowest, style in MODEL_LEVELS if price >= lowest)


def effort_style(effort: Optional[str], graded: bool) -> str:
    return EFFORT_LEVELS.get((effort or "").lower(), "effort") if graded else "effort"


def bold(text: str, style: str, enabled: bool) -> str:
    code = STYLES[style]
    return paint(text, style, enabled) if code.startswith("1;") or not enabled else f"\033[1;{code}m{text}{RESET}"


def fmt_tokens(n: float) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    return f"{int(n) // 1000}k"


class Sources:
    """Where cache state and session share come from. The preview swaps in fixed values."""

    def __init__(self, projects_dir: Path = DEFAULT_PROJECTS_DIR,
                 cache_dir: Path = DEFAULT_CACHE_DIR):
        self.projects_dir = projects_dir
        self.cache_dir = cache_dir
        self._index = None
        self._samples = None

    def has_transcript(self, path: str) -> bool:
        return os.path.isfile(path)

    def cache(self, transcript: str) -> Optional[Tuple[str, float]]:
        return cache_status(transcript)

    def cache_io(self, transcript: str) -> Optional[Tuple[int, int]]:
        return last_cache_io(transcript)

    def skill(self, transcript: str) -> Optional[str]:
        return last_skill(transcript)

    def agents(self, transcript: str, now: float) -> List[Agent]:
        return running_agents(transcript, now)

    def _load(self, now: float) -> None:
        """Index and limit readings, once per run for all fields."""
        if self._index is None:
            self._index = load_index(str(self.projects_dir), self.cache_dir, now)
            self._samples = Samples(self.cache_dir, now)

    def share(self, transcript: str, hours: int, used: float, now: float,
              resets_at: Optional[float] = None,
              paths: Optional[List[str]] = None) -> Optional[Tuple[float, float, float]]:
        self._load(now)
        return share_numbers(transcript, hours, used, str(self.projects_dir), self.cache_dir,
                             now, resets_at, self._index, self._samples, paths)

    def observe_limits(self, payload: Dict[str, Any], now: float) -> None:
        """Log this run's reading of the limits for every session to split rises by."""
        level_name = (payload.get("effort") or {}).get("level")
        if level_name:
            write_effort(self.cache_dir, level_name)
        limits = payload.get("rate_limits") or {}
        if not any((limits.get(key) or {}).get("resets_at") for key, _ in LIMITS.values()):
            return
        self._load(now)
        for key, hours in LIMITS.values():
            window = limits.get(key) or {}
            used, resets_at = window.get("used_percentage"), window.get("resets_at")
            if used is not None and resets_at is not None:
                self._samples.observe(hours, float(used), float(resets_at), now)


@dataclass
class Frame:
    """Everything one render needs; each field builder reads from here."""
    payload: Dict[str, Any]
    now: float
    config: Config
    sources: Sources
    transcript: Optional[str]
    on: bool
    filled: bool = False  # a filled theme: effort gets a block of its own, next to the model
    _cache: Any = field(default=False, repr=False)  # False: not read yet

    def cache(self) -> Optional[Tuple[str, float]]:
        """Cache tier and expiry of the transcript, read once per render."""
        if self._cache is False:
            self._cache = self.sources.cache(self.transcript) if self.transcript else None
        return self._cache


def _model_id(f: Frame) -> str:
    """The model id, or one made from its display name (Opus 5.5 -> opus-5-5) for the price."""
    model = f.payload.get("model") or {}
    return model.get("id") or (model.get("display_name") or "").lower().replace(" ", "-").replace(".", "-")


def _effort_level(f: Frame) -> Optional[str]:
    return (f.payload.get("effort") or {}).get("level")


def _model(f: Frame) -> str:
    model = f.payload.get("model") or {}
    name = model.get("display_name") or model.get("id") or "?"
    text = bold(name, model_style(_model_id(f), f.config.level_colors), f.on)
    effort = _effort_level(f)
    if "effort" in f.config.fields and effort and not f.filled:
        text += " " + paint(f"(effort: {effort})", effort_style(effort, f.config.level_colors), f.on)
    return text


def _effort(f: Frame) -> Optional[str]:
    """Effort sits next to the model; on its own when the model field is off, and in a block of
    its own on the filled themes, so each has its colour."""
    if "model" in f.config.fields and not f.filled:
        return None
    effort = _effort_level(f)
    if not effort:
        return None
    return paint(f"effort: {effort}", effort_style(effort, f.config.level_colors), f.on)


def _skill(f: Frame) -> Optional[str]:
    """The skill invoked last; nothing until one is."""
    name = f.sources.skill(f.transcript) if f.transcript else None
    if not name:
        return None
    text = paint(name, "skill", f.on)
    return text if f.config.level == "minimal" else "skill: " + text


def progress_bar(config: Config, filled: int, width: int = BAR_WIDTH) -> str:
    """A bar of `filled` cells in the configured style; on the filled themes the empty cells are
    dimmed."""
    on_block = colours_enabled(config) and themes.THEMES.get(config.theme, themes.THEMES["plain"]).filled
    name = config.bar if config.bar in themes.BARS else themes.DEFAULT_BAR
    if name == "auto":
        name = "bricks" if on_block else "ascii"
    full, empty, before, after = themes.BARS[name]
    rest = empty * (width - filled)
    if on_block and rest:
        rest = f"\033[2m{rest}\033[22m"
    return before + full * filled + rest + after


def bar_for(config: Config, pct: int, width: int = BAR_WIDTH) -> str:
    """The bar of a field at `pct` percent, followed by a space."""
    filled = max(0, min(pct * width // 100, width))
    return progress_bar(config, filled, width) + " "


# Rounding alone makes the two context percentages differ by a point.
COMPACT_GAP = 2


def _context(f: Frame) -> str:
    """Share of the whole window, and of the auto-compact window when that one is smaller.

    Claude Code counts used_percentage against the auto-compact window (about 400K on 1M
    models), so next to tokens / window size it would contradict them. The colour and the
    warnings follow it all the same: compaction is what comes first.
    """
    context = f.payload.get("context_window") or {}
    pct = context.get("used_percentage")
    if pct is None:
        return "context: " + paint("no data", "dim", f.on)
    pct_int = int(float(pct))
    style = usage_style(f.config, pct_int)
    tokens = context.get("total_input_tokens")
    size = context.get("context_window_size")
    shown = int(100 * tokens / size) if tokens and size else pct_int
    if abs(pct_int - shown) < COMPACT_GAP:
        shown = pct_int
    if f.config.level == "minimal":
        return paint(f"{shown}%", style, f.on)
    bar = bar_for(f.config, shown) if f.config.has_bar("context") else ""
    out = paint(f"{bar}{shown}%", style, f.on)
    if tokens is not None and size is not None:
        detail = f"({fmt_tokens(tokens)}/{fmt_tokens(size)}"
        if f.config.level == "detailed":
            detail += f", {fmt_tokens(size - tokens)} left"
        out += " " + paint(detail + ")", "dim", f.on)
    if pct_int > shown:
        out += " " + paint(f"auto-compact: {pct_int}%", style, f.on)
    # The warnings stay, whatever the colours.
    if pct_int >= 75:
        out += " " + paint("!! FULL: run /compact or start a new session", "bad", f.on)
    elif pct_int >= 50:
        out += " " + paint("! high", "warn", f.on)
    return out


def _cache(f: Frame) -> str:
    status = f.cache()
    if status is None:
        return "cache: " + paint("none", "dim", f.on)
    tier, expires_at = status
    style = f"tier_{tier}"
    clock = datetime.fromtimestamp(expires_at).strftime("%H:%M:%S")
    head = "cache " + paint(tier, style, f.on)
    if expires_at <= f.now:
        return head + ": " + paint(f"expired at {clock}", "expired", f.on)
    text = head + ": until " + paint(clock, style, f.on)
    if f.config.level == "detailed":
        text += " " + paint(f"(ttl {'60m' if tier == '1h' else '5m'})", "dim", f.on)
    return text


def _cacheio(f: Frame) -> str:
    io = f.sources.cache_io(f.transcript) if f.transcript else None
    if io is None:
        return "cache i/o: " + paint("none", "dim", f.on)
    read, write = io
    if f.config.level == "minimal":
        return paint(f"r {fmt_tokens(read)} w {fmt_tokens(write)}", "dim", f.on)
    if f.config.level == "detailed":
        return ("cache read " + paint(f"{read:,}", "cache_read", f.on) + ", write "
                + paint(f"{write:,}", "cache_write", f.on) + " tokens in the last call")
    return ("cache read " + paint(fmt_tokens(read), "cache_read", f.on) + ", write "
            + paint(fmt_tokens(write), "cache_write", f.on))


def _reset_clock(resets_at: float, now: float, detailed: bool) -> str:
    """Local time of a limit reset: HH:MM today, DD.MM HH:MM on later days."""
    reset = datetime.fromtimestamp(resets_at)
    if reset.date() == datetime.fromtimestamp(now).date():
        text = reset.strftime("%H:%M")
    else:
        text = reset.strftime("%d.%m %H:%M")
    if detailed:
        text += reset.strftime(" (%a)")
    return text


def _limit(name: str) -> Callable[[Frame], Optional[str]]:
    key = LIMITS[name][0]

    def build(f: Frame) -> Optional[str]:
        window = (f.payload.get("rate_limits") or {}).get(key) or {}
        used = window.get("used_percentage")
        if used is None:
            return None
        pct = int(float(used))
        bar = bar_for(f.config, pct) if f.config.has_bar(name) else ""
        text = (paint(name, "label", f.on) + ": "
                + paint(f"{bar}{pct}%", usage_style(f.config, pct), f.on))
        if f.config.level == "minimal":
            return text
        resets_at = window.get("resets_at")
        if resets_at is not None and resets_at > f.now:
            clock = _reset_clock(resets_at, f.now, f.config.level == "detailed")
            text += " " + paint(f"(reset {clock})", "dim", f.on)
        return text

    return build


def _share(f: Frame) -> Optional[str]:
    if not f.transcript:
        return None
    parts = []
    for name, (key, hours) in LIMITS.items():
        window = (f.payload.get("rate_limits") or {}).get(key) or {}
        used = window.get("used_percentage")
        if used is None:
            continue
        numbers = f.sources.share(f.transcript, hours, float(used), f.now,
                                  window.get("resets_at"))
        if numbers is None:
            continue
        share, session, window = numbers
        text = f"{name} ~{share:.1f}%"
        if f.config.level == "detailed":
            text += f" ({fmt_tokens(session)} of {fmt_tokens(window)} wt)"
        parts.append(text)
    if not parts:
        return None
    prefix = "session " if f.config.level == "minimal" else "session: "
    return paint(prefix + " · ".join(parts), "share", f.on)


def cache_short(status: Tuple[str, float], now: float, on: bool) -> str:
    """cache 5m until 14:03:22 / cache 5m expired 14:03:22, for rows that are short on room."""
    tier, expires_at = status
    clock = datetime.fromtimestamp(expires_at).strftime("%H:%M:%S")
    head = "cache " + paint(tier, f"tier_{tier}", on) + " "
    if expires_at <= now:
        return head + paint(f"expired {clock}", "expired", on)
    return head + paint(f"until {clock}", f"tier_{tier}", on)


def model_text(model_id: Optional[str], effort: Optional[str], on: bool,
               graded: bool = True) -> Optional[str]:
    """Model name and, when known, its effort, painted as in the main status line."""
    if not model_id:
        return None
    text = bold(display_model(model_id), model_style(model_id, graded), on)
    if effort:
        text += " " + paint(f"(effort: {effort})", effort_style(effort, graded), on)
    return text


BUILDERS: Dict[str, Callable[[Frame], Optional[str]]] = {
    "model": _model,
    "effort": _effort,
    "skill": _skill,
    "context": _context,
    "cache": _cache,
    "5h": _limit("5h"),
    "7d": _limit("7d"),
    "share": _share,
    "cacheio": _cacheio,
}


def _used(f: Frame, name: str) -> Optional[float]:
    if name == "context":
        return (f.payload.get("context_window") or {}).get("used_percentage")
    key = LIMITS[name][0]
    return ((f.payload.get("rate_limits") or {}).get(key) or {}).get("used_percentage")


def tone(name: str, f: Frame) -> str:
    """The colour group of a field's segment, for themes: the state where there is one."""
    if name in ("context", "5h", "7d"):
        used = _used(f, name)
        return "none" if used is None else usage_tone(f.config, name, float(used))
    if name == "cache":
        status = f.cache()
        if status is None:
            return "none"
        return "expired" if status[1] <= f.now else f"tier_{status[0]}"
    if name == "model":
        return model_style(_model_id(f), f.config.level_colors)
    if name == "effort":
        return effort_style(_effort_level(f), f.config.level_colors)
    return name


def build(payload: Dict[str, Any], now: float, config: Config, sources: Sources) -> str:
    on = colours_enabled(config)
    transcript = payload.get("transcript_path") or None
    if transcript and not sources.has_transcript(transcript):
        transcript = None
    sources.observe_limits(payload, now)
    # Filled themes draw the text plainly: the segment's background carries its colour.
    filled = on and themes.THEMES.get(config.theme, themes.THEMES["plain"]).filled
    frame = Frame(payload, now, config, sources, transcript, on and not filled, filled)
    rows: List[List[Tuple[str, str]]] = [[], []]
    for name in config.fields:
        if name == "agents":
            continue
        text = BUILDERS[name](frame)
        if text:
            row = 1 if config.rows == 2 and name in SECOND_ROW_FIELDS else 0
            rows[row].append((text, tone(name, frame)))
    if "agents" in config.fields and transcript:
        rows += [_agent_row(agent, frame) for agent in sources.agents(transcript, now)]
    separator = paint(config.separator, "sep", on)
    return "\n".join(themes.join(row, config.theme, on, separator) for row in rows if row)


AGENT_LABEL_WIDTH = 40


def _compact_window(f: Frame) -> Optional[Tuple[int, float]]:
    """(window size, auto-compact window) of the main session, from its two context shares.

    used_percentage is a whole number, so below 5% the result would be too rough to use.
    """
    context = f.payload.get("context_window") or {}
    tokens, size = context.get("total_input_tokens"), context.get("context_window_size")
    pct = context.get("used_percentage")
    if not tokens or not size or not pct or pct < 5:
        return None
    return size, min(size, 100 * tokens / pct)


def _agent_context(agent: Agent, f: Frame) -> Optional[Tuple[str, str]]:
    """How full the subagent's context is, coloured like the main context field: by the
    auto-compact window, taken to be the main session's on a model with the same window."""
    tokens = agent.context_tokens
    if not tokens:
        return None
    size = context_size(agent.model_id)
    if size is None:
        return "context: " + paint(fmt_tokens(tokens), "dim", f.on), "none"
    main = _compact_window(f)
    limit = main[1] if main and main[0] == size else size
    pct, fill = int(100 * tokens / size), 100 * tokens / limit
    minimal = f.config.level == "minimal"
    bar = bar_for(f.config, pct, AGENT_BAR_WIDTH) if f.config.has_bar("context") and not minimal else ""
    text = paint(f"{bar}{pct}%", usage_style(f.config, fill), f.on)
    if not minimal:
        text += " " + paint(f"({fmt_tokens(tokens)}/{fmt_tokens(size)})", "dim", f.on)
    return text, usage_tone(f.config, "context", fill)


def _agent_row(agent: Agent, f: Frame) -> List[Tuple[str, str]]:
    """One running subagent: name and task, model, effort, context, skill, run time."""
    from .subagent import fmt_elapsed
    label = agent.description
    if len(label) > AGENT_LABEL_WIDTH:
        label = label[: AGENT_LABEL_WIDTH - 1] + "…"
    row = [(paint(f"\u25b8 {agent.name}", "agent", f.on), "agent")]
    if label and f.config.level != "minimal":
        row.append((label, "agent_task"))
    graded = f.config.level_colors
    model = model_text(agent.model_id, None if f.filled else agent.effort, f.on, graded)
    if model:
        row.append((model, model_style(agent.model_id, graded)))
    if agent.effort and (f.filled or not model):
        row.append((paint(f"effort: {agent.effort}", effort_style(agent.effort, graded), f.on),
                    effort_style(agent.effort, graded)))
    context = _agent_context(agent, f)
    if context:
        row.append(context)
    if agent.skill:
        row.append(("skill: " + paint(agent.skill, "skill", f.on), "skill"))
    if agent.started:
        row.append((paint(fmt_elapsed(f.now - agent.started), "dim", f.on), "none"))
    return row


def render(payload: Dict[str, Any], now: Optional[float] = None,
           projects_dir: Path = DEFAULT_PROJECTS_DIR,
           cache_dir: Path = DEFAULT_CACHE_DIR,
           config: Optional[Config] = None, sources: Optional[Sources] = None) -> str:
    now = time.time() if now is None else now
    config = config if config is not None else config_module.load()
    sources = sources or Sources(projects_dir, cache_dir)
    return build(payload, now, config, sources)


DEMO_NOW = 1_800_000_000.0
DEMO_PAYLOAD: Dict[str, Any] = {
    "model": {"display_name": "Opus 5.5"},
    "effort": {"level": "high"},
    "context_window": {"used_percentage": 42, "total_input_tokens": 420_000,
                       "context_window_size": 1_000_000},
    "transcript_path": "demo",
    "rate_limits": {
        "five_hour": {"used_percentage": 72, "resets_at": DEMO_NOW + 5400},
        "seven_day": {"used_percentage": 96, "resets_at": DEMO_NOW + 300_000},
    },
}


class DemoSources(Sources):
    """Fixed numbers for the preview: nothing is read from disk."""

    def has_transcript(self, path: str) -> bool:
        return True

    def cache(self, transcript: str) -> Optional[Tuple[str, float]]:
        return "1h", DEMO_NOW + 2400

    def cache_io(self, transcript: str) -> Optional[Tuple[int, int]]:
        return 118_432, 4_120

    def skill(self, transcript: str) -> Optional[str]:
        return "plan-tracker"

    def agents(self, transcript: str, now: float) -> List[Agent]:
        return [Agent("worker", "Implement the config parser", now - 375, "claude-sonnet-5-5",
                      "medium", "kotlin-android", 310_000),
                Agent("Explore", "Map the cache module", now - 42, "claude-haiku-5-5", None, None,
                      64_000)]

    def observe_limits(self, payload, now):
        pass

    def share(self, transcript, hours, used, now, resets_at=None, paths=None):
        if paths is not None:
            return 4.8, 240_000, 5_100_000
        if hours == 5:
            return 23.2, 1_180_000, 5_100_000
        return 0.6, 1_180_000, 196_000_000


def preview(config: Config) -> str:
    return build(DEMO_PAYLOAD, DEMO_NOW, config, DemoSources())
