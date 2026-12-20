"""Builds the status line from the JSON Claude Code passes on stdin."""
import os
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from . import config as config_module
from . import themes
from .cache import cache_status, context_growth, last_cache_io
from .config import FIELDS, Config
from .layout import AGENT_IMPORTANCE, Forms, Item, fit
from .samples import Samples, write_effort
from .pricing import context_size, display_model, known_input_price
from .agents import Agent, running_agents
from .gitstate import GitState, git_state
from .transcript import last_skill
from .usage import agents_share, compactions, load_index, prompt_share, share_numbers, window_start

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
    "prompt": "38;5;141",  # violet: what the last message used
    "compactions": "38;5;179",  # sand: detail lost to compaction
    "git": "38;5;114",     # soft green
    "tier_1h": "34",       # blue
    "tier_5m": "35",       # magenta
    "expired": "2;31",     # dim red
    "cache_read": "32",    # green: a read is a cache hit
    "cache_write": "33",   # yellow: a write costs more than a plain input
    "usage": "36",         # cyan: a percentage when the level colours are off
}

# Pace: when the limit runs out if usage goes on as so far. Shown only once enough of the window has
# passed to tell, and when that is clearly before the reset (both are parts of the window).
PACE_MIN_ELAPSED = 0.10
PACE_MIN_LEAD = 0.10

# Cache: seconds before the expiry at which the warning appears, per tier, the context in tokens
# from which it is worth one, and how full the context (as a share of the auto-compact window) must
# be to suggest a new session afterwards.
CACHE_WARN_SECONDS = {"1h": 300, "5m": 60}
CACHE_WARN_TOKENS = 50_000
RESTART_MIN_FILL = 50

# Context growth between two API calls, in tokens, above which the jump warning shows.
JUMP_TOKENS = 20_000

# Fill levels: (lowest percent, style), from the top down.
FILL_LEVELS = ((90, "bad"), (75, "high"), (50, "warn"), (25, "fair"), (0, "ok"))

# Model by input price per million tokens, effort by level: the same five colours, cheap to dear.
MODEL_LEVELS = ((8.0, "bad"), (3.5, "high"), (1.5, "warn"), (0.5, "fair"), (0.0, "ok"))
EFFORT_LEVELS = {"low": "ok", "medium": "warn", "high": "high", "xhigh": "bad", "max": "maroon"}

# Git branch names longer than this are cut; the last form of the field cuts them harder.
GIT_BRANCH_MAX = 24
GIT_BRANCH_MIN = 12
GIT_ICON = "\u2387"  # ⎇: plain Unicode, so no Nerd Font is needed

BAR_WIDTH = 10
SHORT_BAR_WIDTH = 5  # when the line is too long for the terminal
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


def fmt_points(pct: float) -> str:
    """An estimated part of a limit, in whole percents like the limit itself: ~23%, <1%."""
    return f"~{round(pct)}%" if round(pct) or not pct else "<1%"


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

    def context_growth(self, transcript: str) -> Optional[int]:
        return context_growth(transcript)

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

    def _part_of_5h(self, part: Callable[..., Optional[float]], transcript: str, used: float,
                    now: float, resets_at: Optional[float]) -> Optional[float]:
        """Points of the 5h limit behind a part of the session (a function of usage.py)."""
        hours = LIMITS["5h"][1]
        numbers = self.share(transcript, hours, used, now, resets_at)
        if numbers is None:
            return None
        return part(transcript, self._index, numbers[0], window_start(hours, now, resets_at))

    def prompt_share(self, transcript: str, used: float, now: float,
                     resets_at: Optional[float] = None) -> Optional[float]:
        """Points of the 5h limit used since the user's last message."""
        return self._part_of_5h(prompt_share, transcript, used, now, resets_at)

    def agents_share(self, transcript: str, used: float, now: float,
                     resets_at: Optional[float] = None) -> Optional[float]:
        """Points of the 5h limit used by the session's subagents."""
        return self._part_of_5h(agents_share, transcript, used, now, resets_at)

    def compactions(self, transcript: str, now: float) -> Optional[int]:
        """How many times the session was compacted."""
        self._load(now)
        return compactions(transcript, self._index)

    def git(self, directory: str) -> Optional[GitState]:
        return git_state(directory)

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


def _model(f: Frame) -> Forms:
    model = f.payload.get("model") or {}
    name = model.get("display_name") or model.get("id") or "?"
    text = bold(name, model_style(_model_id(f), f.config.level_colors), f.on)
    effort = _effort_level(f)
    if "effort" not in f.config.fields or not effort or f.filled:
        return [text]
    style = effort_style(effort, f.config.level_colors)
    return [f"{text} " + paint(f"({effort})", style, f.on)]


def _effort(f: Frame) -> Optional[Forms]:
    """Effort sits next to the model; on its own when the model field is off, and in a block of
    its own on the filled themes, so each has its colour."""
    if "model" in f.config.fields and not f.filled:
        return None
    effort = _effort_level(f)
    if not effort:
        return None
    style = effort_style(effort, f.config.level_colors)
    text = paint(effort, style, f.on)
    return [text] if "model" in f.config.fields else [paint(f"effort: {effort}", style, f.on), text]


def _skill(f: Frame) -> Optional[Forms]:
    """The skill invoked last; nothing until one is."""
    name = f.sources.skill(f.transcript) if f.transcript else None
    if not name:
        return None
    text = paint(name, "skill", f.on)
    return ["skill: " + text, text, None]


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


# used_percentage is a whole number: below this many points the window behind it is too rough to tell.
WINDOW_MIN_PCT = 10
# Rounding alone moves the percentage of the full window by a point.
COMPACT_GAP = 2


def auto_compact_window(tokens: float, size: float, pct: float) -> Optional[float]:
    """The window used_percentage counts against, in round numbers so that it does not flicker:
    the full one, or the smaller auto-compact window. None when the numbers are too small to tell.

    Claude Code does not pass the window itself; with auto-compact off it is the full one.
    """
    if pct < COMPACT_GAP + 1:
        return None
    if pct - int(100 * tokens / size) < COMPACT_GAP:
        return size
    if pct < WINDOW_MIN_PCT:
        return None
    window = 100 * tokens / pct
    step = 50_000 if pct < 50 and window >= 300_000 else 10_000
    return min(size, round(window / step) * step)


# Share of the auto-compact window from which the context counts as nearly full.
CONTEXT_FULL = 75


def _context(f: Frame) -> Forms:
    """Share of the window that counts: up to auto-compact, or the whole one with it off. Percent,
    bar, colour and tokens / window all tell the same."""
    context = f.payload.get("context_window") or {}
    pct = context.get("used_percentage")
    if pct is None:
        return [label + paint("no data", "dim", f.on) for label in ("context: ", "ctx ")]
    pct_int = int(float(pct))
    style = usage_style(f.config, pct_int)
    tokens = context.get("total_input_tokens")
    size = context.get("context_window_size")

    # The mark stays in every form, whatever the colours. Once the cache has expired /compact is not
    # the cheap way out any more; then the cache warning has the advice.
    mark = "!!" if pct_int >= CONTEXT_FULL else ""
    cache = _safe(Frame.cache, f)
    warning = "!! /compact" if mark and not (cache and cache[1] <= f.now) else mark
    known = tokens is not None and size is not None
    window = auto_compact_window(tokens, size, pct_int) if tokens and size else size
    count = fmt_tokens(tokens) if known else ""
    sizes = f"{count}/{fmt_tokens(window)}" if known and window else count

    def form(head: str, detail: str, note: str) -> str:
        parts = [(head, style), (f"({detail})" if detail else "", "dim"), (note, "bad")]
        return " ".join(paint(text, part_style, f.on) for text, part_style in parts if text)

    def bar(width: int) -> str:
        return bar_for(f.config, pct_int, width) if f.config.has_bars() else ""

    forms = [form(f"{bar(BAR_WIDTH)}{pct_int}%", sizes, warning),
            form(f"{bar(SHORT_BAR_WIDTH)}{pct_int}%", sizes, mark),
            form(f"ctx {pct_int}%", count, mark),
            form(f"ctx {pct_int}%", "", mark)]
    return forms[-1:] if f.config.level == "minimal" else forms


def _cache(f: Frame) -> Forms:
    status = f.cache()
    if status is None:
        return ["cache: " + paint("none", "dim", f.on), None]
    tier, expires_at = status
    style = f"tier_{tier}"
    head = "cache " + paint(tier, style, f.on) + " "  # the tier stays in every form
    if expires_at <= f.now:
        return [head + paint("expired", "expired", f.on), None]
    clock = paint(datetime.fromtimestamp(expires_at).strftime("%H:%M"), style, f.on)
    return [head + "until " + clock, head + clock, None]


def _cacheio(f: Frame) -> Forms:
    io = f.sources.cache_io(f.transcript) if f.transcript else None
    if io is None:
        return ["cache i/o: " + paint("none", "dim", f.on), None]
    read, write = io
    short = paint(f"r {fmt_tokens(read)} w {fmt_tokens(write)}", "dim", f.on)
    normal = ("cache read " + paint(fmt_tokens(read), "cache_read", f.on) + ", write "
              + paint(fmt_tokens(write), "cache_write", f.on))
    return [normal, short, None]


def _reset_clock(resets_at: float, now: float) -> str:
    """Local time to the minute: HH:MM today, DD.MM HH:MM on later days."""
    reset = datetime.fromtimestamp(resets_at)
    if reset.date() == datetime.fromtimestamp(now).date():
        return reset.strftime("%H:%M")
    return reset.strftime("%d.%m %H:%M")


def _reset_short(resets_at: float, now: float) -> str:
    """HH:MM today, DD.MM on later days."""
    return _reset_clock(resets_at, now).split(" ")[0]


def _limit(name: str) -> Callable[[Frame], Optional[Forms]]:
    key = LIMITS[name][0]

    def build(f: Frame) -> Optional[Forms]:
        window = (f.payload.get("rate_limits") or {}).get(key) or {}
        used = window.get("used_percentage")
        if used is None:
            return None
        pct = int(float(used))
        style = usage_style(f.config, pct)
        label = paint(name, "label", f.on)

        def form(width: int, reset: str) -> str:
            bar = bar_for(f.config, pct, width) if f.config.has_bars() else ""
            text = f"{label} " + paint(f"{bar}{pct}%", style, f.on)
            return text + " " + paint(f"({reset})", "dim", f.on) if reset else text

        clock = short = ""
        resets_at = window.get("resets_at")
        if f.config.level != "minimal" and resets_at is not None and resets_at > f.now:
            clock = _reset_clock(resets_at, f.now)
            short = _reset_short(resets_at, f.now)
        return [form(BAR_WIDTH, clock), form(SHORT_BAR_WIDTH, short),
                f"{label} " + paint(f"{pct}%", style, f.on)]

    return build


def _share(f: Frame) -> Optional[Forms]:
    """The session's part of each limit, in points of that limit; the subagents' part of the 5h
    one is included in it."""
    if not f.transcript:
        return None
    parts, agents = [], None
    for name, (key, hours) in LIMITS.items():
        window = (f.payload.get("rate_limits") or {}).get(key) or {}
        used, resets_at = window.get("used_percentage"), window.get("resets_at")
        if used is None:
            continue
        numbers = f.sources.share(f.transcript, hours, float(used), f.now, resets_at)
        if numbers is None:
            continue
        parts.append(f"{name} {fmt_points(numbers[0])}")
        if name == "5h":
            agents = _safe(lambda g: g.sources.agents_share(g.transcript, float(used), g.now,
                                                            resets_at), f)
    if not parts:
        return None
    texts = [" \u00b7 ".join(parts), parts[0]]
    if agents and round(agents):
        texts.insert(0, " \u00b7 ".join([f"{parts[0]} (agents {fmt_points(agents)})", *parts[1:]]))
    return [*(paint("session " + text, "share", f.on) for text in texts), None]


def _prompt(f: Frame) -> Optional[Forms]:
    """What the user's last message has cost so far, subagents included."""
    window = (f.payload.get("rate_limits") or {}).get(LIMITS["5h"][0]) or {}
    used = window.get("used_percentage")
    if used is None or not f.transcript:
        return None
    points = f.sources.prompt_share(f.transcript, float(used), f.now, window.get("resets_at"))
    if points is None:
        return None
    text = f"last msg {fmt_points(points)}"
    return [paint(text + " of 5h", "prompt", f.on), paint(text, "prompt", f.on), None]


def _compactions(f: Frame) -> Optional[Forms]:
    """How often the session was compacted, from the first time: each one loses detail."""
    count = f.sources.compactions(f.transcript, f.now) if f.transcript else None
    if not count:
        return None
    return [paint(f"compacted {count}×", "compactions", f.on),
            paint(f"⟳ {count}×", "compactions", f.on), None]


def _cut(name: str, width: int) -> str:
    return name if len(name) <= width else name[:width - 1] + "…"


def _git(f: Frame) -> Optional[Forms]:
    """Branch and changed files of the session's directory; nothing outside a repository."""
    workspace = f.payload.get("workspace") or {}
    directory = workspace.get("current_dir") or f.payload.get("cwd")
    state = f.sources.git(directory) if directory else None
    if state is None:
        return None
    changes = f" ±{state.changed}" if state.changed else ""
    return [paint(f"{GIT_ICON} {_cut(state.branch, width)}{changes}", "git", f.on)
            for width in (GIT_BRANCH_MAX, GIT_BRANCH_MIN)] + [None]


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
        text += " " + paint(f"({effort})", effort_style(effort, graded), on)
    return text


# Field -> its forms, longest first (see layout.py); None when there is nothing to show.
BUILDERS: Dict[str, Callable[[Frame], Optional[Forms]]] = {
    "model": _model,
    "effort": _effort,
    "skill": _skill,
    "context": _context,
    "cache": _cache,
    "5h": _limit("5h"),
    "7d": _limit("7d"),
    "share": _share,
    "prompt": _prompt,
    "compactions": _compactions,
    "git": _git,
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


@dataclass(frozen=True)
class Warn:
    """A segment shown only while `build` returns one, and only with `setting` in Config.warnings."""
    setting: str  # a name in config.WARNINGS
    field: str    # the field it belongs to; it shows up there even with that field off
    build: Callable[[Frame], Optional[Item]]
    replaces: bool = False  # takes the field's place instead of following it


def runs_out_at(f: Frame, name: str) -> Optional[float]:
    """When the 5h / 7d limit is used up if usage goes on at the pace so far.

    None when the usage or the reset time is unknown, the reset is past, the limit is used up
    already, less than PACE_MIN_ELAPSED of the window has gone by, or the limit would last until
    PACE_MIN_LEAD of the window before the reset.
    """
    key, hours = LIMITS[name]
    window = (f.payload.get("rate_limits") or {}).get(key) or {}
    used, resets_at = window.get("used_percentage"), window.get("resets_at")
    if not used or used >= 100 or resets_at is None or resets_at <= f.now:
        return None
    length = hours * 3600
    start = float(resets_at) - length
    elapsed = f.now - start
    if not PACE_MIN_ELAPSED * length <= elapsed <= length:
        return None
    out = start + elapsed * 100 / float(used)
    return out if resets_at - out >= PACE_MIN_LEAD * length else None


def _pace(name: str) -> Callable[[Frame], Optional[Item]]:
    def build(f: Frame) -> Optional[Item]:
        out = runs_out_at(f, name)
        if out is None:
            return None
        moment, today = datetime.fromtimestamp(out), datetime.fromtimestamp(f.now).date()
        if name == "5h":
            when = moment.strftime("~%H:%M")
        else:  # over a week the pace is too rough for an hour
            when = "today" if moment.date() == today else moment.strftime("~%d.%m")
        return Item("pace_" + name, [paint(f"\u25b2 out {when}", "bad", f.on)], "bad")

    return build


def _cache_expiring(f: Frame) -> Optional[Item]:
    """The cache runs out soon: the next message after that writes the whole context again."""
    status = f.cache()
    tokens = (f.payload.get("context_window") or {}).get("total_input_tokens")
    if status is None or not tokens or tokens < CACHE_WARN_TOKENS:
        return None
    tier, expires_at = status
    left = expires_at - f.now
    if not 0 < left <= CACHE_WARN_SECONDS[tier]:
        return None
    # No seconds: the line may stand still between two refreshes.
    clock = f"{int(left // 60)}m" if left >= 60 else "<1m"
    return Item("cache_warning", [paint(text, "bad", f.on) for text in (
        f"cache {tier}: {clock} left \u00b7 {fmt_tokens(tokens)}",
        f"cache {tier}: {clock}")], "bad")


def _restart(f: Frame) -> Optional[Item]:
    """The cache is gone and the context is big: going on here resends all of it at full price."""
    status = f.cache()
    context = f.payload.get("context_window") or {}
    tokens, fill = context.get("total_input_tokens"), context.get("used_percentage")
    if status is None or status[1] > f.now or not tokens or fill is None or fill < RESTART_MIN_FILL:
        return None
    short = f"cache {status[0]} expired \u00b7 {fmt_tokens(tokens)}"
    return Item("restart", [paint(text, "bad", f.on) for text in (
        f"{short}: new session?",
        short)], "bad")


def _jump(f: Frame) -> Optional[Item]:
    """The last step added a lot to the context: a big file or a long tool result."""
    growth = f.sources.context_growth(f.transcript) if f.transcript else None
    if growth is None or growth <= JUMP_TOKENS:
        return None
    short = f"+{fmt_tokens(growth)}"
    return Item("jump", [paint(short + " in one step", "high", f.on), paint(short, "high", f.on), None],
                "high")


# In order of precedence: of the warnings replacing the same field the first one wins.
WARNS: List[Warn] = [Warn("pace", "5h", _pace("5h")), Warn("pace", "7d", _pace("7d")),
                     Warn("cache", "cache", _cache_expiring, replaces=True),
                     Warn("cache", "cache", _restart, replaces=True),
                     Warn("jump", "context", _jump)]


def _safe(build_item: Callable[[Frame], Any], f: Frame) -> Any:
    """What a field or warning builder returns; None when it fails, so that one broken
    indicator hides only itself and the rest of the line stays."""
    try:
        return build_item(f)
    except Exception:
        return None


def _places(config: Config, warns: List[Warn]) -> List[str]:
    """The fields in the configured order; a field that is off but has a warning goes after the
    fields that come before it by default."""
    places = [name for name in config.fields if name != "agents"]
    for warn in warns:
        if warn.field not in places:
            before = FIELDS[:FIELDS.index(warn.field)]
            places.insert(max((places.index(n) + 1 for n in before if n in places), default=0),
                          warn.field)
    return places


def _items(name: str, f: Frame, warns: List[Warn]) -> List[Item]:
    """The segments at one field's place: the field or a warning instead, then other warnings."""
    found = [(warn, _safe(warn.build, f)) for warn in warns if warn.field == name]
    items = [item for warn, item in found if item and warn.replaces][:1]
    if not items and name in f.config.fields:
        forms = _safe(BUILDERS[name], f)
        item_tone = _safe(lambda g: tone(name, g), f) if forms else None
        if forms and item_tone:
            items.append(Item(name, forms, item_tone))
    items += [item for warn, item in found if item and not warn.replaces]
    if f.config.level == "minimal":  # starts from the second form, where there is one
        for item in items:
            if len(item.forms) > 1 and item.forms[1]:
                del item.forms[0]
    return items


def build(payload: Dict[str, Any], now: float, config: Config, sources: Sources,
          width: Optional[int] = None, notice: Sequence[str] = ()) -> str:
    """The status line; with a `width`, no row of it is wider than that.

    `notice` is a note, longest form first, for the end of the last row with room for it."""
    on = colours_enabled(config)
    transcript = payload.get("transcript_path") or None
    if transcript and not sources.has_transcript(transcript):
        transcript = None
    sources.observe_limits(payload, now)
    # Filled themes draw the text plainly: the segment's background carries its colour.
    filled = on and themes.THEMES.get(config.theme, themes.THEMES["plain"]).filled
    frame = Frame(payload, now, config, sources, transcript, on and not filled, filled)
    separator = paint(config.separator, "sep", on)

    def draw(segments: List[themes.Segment]) -> str:
        return themes.join(segments, config.theme, on, separator)

    rows: List[List[Item]] = [[], []]
    warns = [warn for warn in WARNS if warn.setting in config.warnings]
    for name in _places(config, warns):
        rows[config.line_of(name) - 1] += _items(name, frame, warns)
    lines = [fit(row, draw, width) for row in rows]
    for i, text in ((i, text) for text in notice for i in (1, 0) if lines[i]):
        noted = fit(rows[i], draw, width, extra=(paint(text, "dim", frame.on), "none"))
        if noted != lines[i]:
            lines[i] = noted
            break
    if "agents" in config.fields and transcript:
        lines += [fit(_agent_row(agent, frame), draw, width, AGENT_IMPORTANCE)
                  for agent in sources.agents(transcript, now)]
    return "\n".join(line for line in lines if line)


AGENT_LABEL_WIDTH = 40
AGENT_SHORT_LABEL_WIDTH = 20


def _compact_window(f: Frame) -> Optional[Tuple[int, float]]:
    """(window size, auto-compact window) of the main session; None while it is too early to tell."""
    context = f.payload.get("context_window") or {}
    tokens, size = context.get("total_input_tokens"), context.get("context_window_size")
    pct = context.get("used_percentage")
    window = auto_compact_window(tokens, size, pct) if tokens and size and pct else None
    return (size, window) if window else None


def _agent_context(agent: Agent, f: Frame) -> Optional[Item]:
    """How full the subagent's context is, coloured like the main context field: by the
    auto-compact window, taken to be the main session's on a model with the same window."""
    tokens = agent.context_tokens
    if not tokens:
        return None
    size = context_size(agent.model_id)
    if size is None:
        count = paint(fmt_tokens(tokens), "dim", f.on)
        return Item("context", [f"context: {count}", f"ctx {count}"], "none")
    main = _compact_window(f)
    limit = main[1] if main and main[0] == size else size
    pct = int(100 * tokens / limit)
    minimal = f.config.level == "minimal"
    bar = bar_for(f.config, pct, BAR_WIDTH) if f.config.has_bars() else ""
    style = usage_style(f.config, pct)
    forms: Forms = [paint(f"{bar}{pct}%", style, f.on)]
    if not minimal:
        short = paint(f"ctx {pct}%", style, f.on)
        forms = [f"{forms[0]} " + paint(f"({fmt_tokens(tokens)}/{fmt_tokens(limit)})", "dim", f.on),
                 f"{short} " + paint(f"({fmt_tokens(tokens)})", "dim", f.on), short]
    return Item("context", forms, usage_tone(f.config, "context", pct))


def _agent_row(agent: Agent, f: Frame) -> List[Item]:
    """One running subagent: name and task, model, effort, context, skill, run time."""
    from .subagent import fmt_elapsed
    label = agent.description
    if len(label) > AGENT_LABEL_WIDTH:
        label = label[: AGENT_LABEL_WIDTH - 1] + "…"
    row = [Item("agent", [paint(f"\u25b8 {agent.name}", "agent", f.on)], "agent")]
    if label and f.config.level != "minimal":
        row.append(Item("task", [label, themes.clip(label, AGENT_SHORT_LABEL_WIDTH), None],
                        "agent_task"))
    graded = f.config.level_colors
    style = effort_style(agent.effort, graded)
    model = model_text(agent.model_id, None, f.on, graded)
    if model:
        forms: Forms = [model]
        if agent.effort and not f.filled:
            forms = [f"{model} " + paint(f"({agent.effort})", style, f.on)]
        row.append(Item("model", forms, model_style(agent.model_id, graded)))
    if agent.effort and (f.filled or not model):
        row.append(Item("effort", [paint(agent.effort, style, f.on)], style))
    context = _agent_context(agent, f)
    if context:
        row.append(context)
    if agent.skill:
        skill = paint(agent.skill, "skill", f.on)
        row.append(Item("skill", ["skill: " + skill, skill, None], "skill"))
    if agent.started:
        row.append(Item("time", [paint(fmt_elapsed(f.now - agent.started), "dim", f.on), None],
                        "none"))
    return row


def render(payload: Dict[str, Any], now: Optional[float] = None,
           projects_dir: Path = DEFAULT_PROJECTS_DIR,
           cache_dir: Path = DEFAULT_CACHE_DIR,
           config: Optional[Config] = None, sources: Optional[Sources] = None,
           width: Optional[int] = None, notice: Sequence[str] = ()) -> str:
    now = time.time() if now is None else now
    config = config if config is not None else config_module.load()
    sources = sources or Sources(projects_dir, cache_dir)
    return build(payload, now, config, sources, width, notice)


DEMO_NOW = 1_800_000_000.0
DEMO_PAYLOAD: Dict[str, Any] = {
    "model": {"display_name": "Opus 5.5"},
    "effort": {"level": "high"},
    "context_window": {"used_percentage": 50, "total_input_tokens": 200_000,
                       "context_window_size": 1_000_000},
    "transcript_path": "demo",
    "workspace": {"current_dir": "/home/demo/project"},
    "rate_limits": {
        "five_hour": {"used_percentage": 72, "resets_at": DEMO_NOW + 5400},
        "seven_day": {"used_percentage": 96, "resets_at": DEMO_NOW + 300_000},
    },
}


# The same session in a calm state: no limit runs out before its reset.
DEMO_CALM_PAYLOAD: Dict[str, Any] = {
    **DEMO_PAYLOAD,
    "rate_limits": {
        "five_hour": {"used_percentage": 38, "resets_at": DEMO_NOW + 5400},
        "seven_day": {"used_percentage": 41, "resets_at": DEMO_NOW + 300_000},
    },
}


DEMO_CACHE_LEFT = 2400          # seconds until the demo's cache expires
DEMO_CACHE_LEFT_WARNED = 270    # the same with the cache warning on
DEMO_GROWTH = 3_000             # tokens the demo's context gained in the last step
DEMO_GROWTH_WARNED = 38_000     # the same with the jump warning on


class DemoSources(Sources):
    """Fixed numbers for the preview: nothing is read from disk."""

    def __init__(self, cache_left: float = DEMO_CACHE_LEFT, tier: str = "1h",
                 growth: int = DEMO_GROWTH):
        super().__init__()
        self.cache_left = cache_left
        self.tier = tier
        self.growth = growth

    def has_transcript(self, path: str) -> bool:
        return True

    def cache(self, transcript: str) -> Optional[Tuple[str, float]]:
        return self.tier, DEMO_NOW + self.cache_left

    def cache_io(self, transcript: str) -> Optional[Tuple[int, int]]:
        return 196_000, 4_000

    def context_growth(self, transcript: str) -> Optional[int]:
        return self.growth

    def prompt_share(self, transcript, used, now, resets_at=None):
        return 1.8

    def compactions(self, transcript, now):
        return 2

    def git(self, directory):
        return GitState("main", 5)

    def agents_share(self, transcript, used, now, resets_at=None):
        return 7.9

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


def preview(config: Config, width: Optional[int] = None, calm: bool = False) -> str:
    """A sample status line; like the real one, at full length unless a width is given.

    `calm` shows the quiet state, where the warnings that are switched on have nothing to say."""
    payload = DEMO_CALM_PAYLOAD if calm else DEMO_PAYLOAD
    cache_left = DEMO_CACHE_LEFT_WARNED if "cache" in config.warnings and not calm else DEMO_CACHE_LEFT
    growth = DEMO_GROWTH_WARNED if "jump" in config.warnings and not calm else DEMO_GROWTH
    return build(payload, DEMO_NOW, config,
                 DemoSources(cache_left, growth=growth), width)
