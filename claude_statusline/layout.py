"""Fits a line of the status line into the terminal's width.

A field comes with several forms, longest first. While the line is too wide its fields get shorter
one form at a time, the least important one first; only when nothing can shrink any more do fields
disappear. See docs/references/layout.md.
"""
from dataclasses import dataclass
from typing import Callable, List, Optional, Sequence, Tuple

from .themes import Segment, clip, visible_len

# None as the last form: the field may be hidden. Without it, it goes only as a last resort.
Forms = List[Optional[str]]

# Most important first; the last one shrinks and disappears first. A warning has a name of its own,
# so it can outrank the field it belongs to.
IMPORTANCE = ("cache_warning", "pace_5h", "pace_7d", "restart", "context", "5h", "7d", "model",
              "cache", "jump", "effort", "git", "prompt", "share", "compactions", "skill",
              "cacheio")
# The same for the segments of a subagent's row.
AGENT_IMPORTANCE = ("agent", "context", "model", "task", "effort", "time", "skill")


@dataclass
class Item:
    """One segment of a line: its forms and the theme tone they are drawn in."""
    name: str  # a name in IMPORTANCE; an unknown one counts as the least important
    forms: Forms
    tone: str

    def __post_init__(self) -> None:
        """Drop forms that save no room, e.g. a short bar where bars are off."""
        kept = self.forms[:1]
        for form in self.forms[1:]:
            if form is None or visible_len(form) < visible_len(kept[-1] or ""):
                kept.append(form)
        self.forms = kept


def width_of(drawn: str) -> int:
    """Width of drawn text; the widest row when a theme draws several."""
    return max(visible_len(row) for row in drawn.split("\n"))


def _steps(items: List[Item], importance: Sequence[str]) -> List[Tuple[int, int]]:
    """(item, form) changes in the order they are made; form -1 hides the item."""
    ranks = {name: rank for rank, name in enumerate(importance)}
    order = sorted(range(len(items)), key=lambda i: ranks.get(items[i].name, len(ranks)),
                   reverse=True)
    visible = [len([form for form in item.forms if form is not None]) for item in items]
    steps = [(i, form) for form in range(1, max(visible)) for i in order if form < visible[i]]
    steps += [(i, -1) for i in order if items[i].forms[-1] is None]
    # Terminals too narrow even for that: the essential fields go too (fit keeps the last one).
    return steps + [(i, -1) for i in order if items[i].forms[-1] is not None]


def fit(items: List[Item], draw: Callable[[List[Segment]], str], width: Optional[int],
        importance: Sequence[str] = IMPORTANCE, extra: Optional[Segment] = None) -> str:
    """The line of `items` at most `width` columns wide; full length when the width is unknown.

    `extra` is added at the end if there is room left; nothing gets shorter for it.
    """
    shown = {i: item.forms[0] for i, item in enumerate(items) if item.forms and item.forms[0]}
    if not shown:
        return ""

    def line(*more: Segment) -> str:
        return draw([(shown[i], items[i].tone) for i in sorted(shown)] + list(more))

    def fitting(drawn: str) -> str:
        longer = line(extra) if extra else drawn
        return longer if width is None or width_of(longer) <= width else drawn

    drawn = line()
    if width is None or width_of(drawn) <= width:
        return fitting(drawn)
    for i, form in _steps(items, importance):
        if i not in shown:
            continue
        if form >= 0:
            shown[i] = items[i].forms[form]
        elif len(shown) > 1:
            del shown[i]
        drawn = line()
        if width_of(drawn) <= width:
            return fitting(drawn)
    (last, text), = shown.items()
    tone = items[last].tone
    room = width - width_of(draw([("", tone)]))
    return draw([(clip(text, room), tone)]) if room > 0 else ""
