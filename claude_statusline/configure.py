"""Interactive configurator with a live preview.

In a terminal it is a full-screen editor driven by keys: first a choice of preset, then (key e)
the details on three pages: Fields, Layout, Look. When stdin is not a terminal (pipes, tests) it
falls back to one text command per line. Both work on one `Editor`.
See docs/references/configurator.md.
"""
import copy
import dataclasses
import os
import sys
import textwrap
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from . import config as config_module
from . import news as news_module
from .config import (DEFAULT_SEPARATOR, FIELD_DESCRIPTIONS, FIELDS, LEVELS, ROW_COUNTS,
                     WARNING_DESCRIPTIONS, WARNINGS, Config)
from .presets import DEFAULT_PRESET, PRESET_NAMES, PRESETS, apply_preset, get_preset, matching_preset
from .render import FILL_LEVELS, STYLES, preview
from .themes import BAR_NAMES, THEME_NAMES, THEMES, clip, visible_len

SEPARATOR_PRESETS = [" | ", " · ", " │ ", " / ", "  "]

CUSTOM = "custom"  # the entry below the presets: the user's own set
CHOICES = PRESET_NAMES + (CUSTOM,)
PRESET_KEYS = ("fields", "rows", "line2", "level", "warnings")  # what a preset sets
TABS = ("Fields", "Layout", "Look")

# How the list of a preset's fields names them, where the setting's own name is terse.
FIELD_LABELS = {"prompt": "last message", "share": "session share", "cacheio": "cache tokens",
                "agents": "subagent rows"}

LEVEL_NOTES = {"minimal": "short texts, no bars or reset times",
               "normal": "bars, token counts, reset times"}
SEPARATOR_NOTE = "only the plain theme has a separator"
BAR_NOTES = {"auto": "ascii on plain and boxes, otherwise bricks"}

# (key, what it does) pairs; the keys stand out from the words.
Keys = Sequence[Tuple[str, str]]
PRESET_HELP: Keys = (("↑↓", "choose"), ("e", "edit"), ("n", "new custom"), ("v", "calm / warnings"),
                     ("enter", "save"), ("q", "quit"))
CHANGE_HELP: Keys = (("↑↓", "select"), ("←→", "change"), ("v", "calm / warnings"), ("tab", "next page"))
TAB_HELP: Dict[str, Keys] = {
    "Fields": (("↑↓", "select"), ("space", "show/hide"), ("1 2", "put on line"), ("u d", "move"),
               ("v", "calm / warnings")),
    "Layout": CHANGE_HELP,
    "Look": CHANGE_HELP,
}
DETAILS_HELP: Keys = (("enter", "save"), ("esc", "back"), ("r", "reset to defaults"), ("q", "quit"))

LINE_HELP = """commands:
  <preset>   minimal, saver, quality, full, or custom for your own set
  new        make a custom set from the chosen preset
  <n>        show or hide field n          u<n> / d<n>  move field n up / down
  rows       one line / two lines          line<n>      field n to the other line
  l          next detail level
  warn<n>    warning n on / off
  t          next theme                    t<n>         pick theme n
  b          next bar style                b<n>         pick bar style n
  p          bars on / off                 f            fill colours on / off
                                           c            colours on / off
  s          set separator                 r            reset to defaults
  v          preview calm / with warnings
  w          save and exit                 q            quit without saving"""

REVERSE = "\033[7m"
BOLD = "\033[1m"
DIM = "\033[2m"
RESET = "\033[0m"
ON = "\033[32m"
ACCENT = "\033[36m"
NOTICE = "\033[33m"

INDENT = 2          # columns before the preview
LABEL_WIDTH = 9     # labels of what the chosen entry shows
MIN_BODY = 3        # lines the scrolling list always keeps
COMFORTABLE_BODY = 10  # below this the blank lines go, to make room for the list

Row = Tuple[str, Optional[str]]  # (kind, key): field / warning with a name, or a setting
Line = Tuple[int, str]  # (how early it may be left out on a low screen, text)
KEEP, PREVIEW, EXTRA, TITLE, BLANK = range(5)  # the highest goes first; KEEP never does


def dim(text: str) -> str:
    return f"{DIM}{text}{RESET}"


def coloured(text: str, code: str) -> str:
    return text if "NO_COLOR" in os.environ else f"{code}{text}{RESET}"


def mark(on: bool) -> str:
    return coloured("●", ON) if on else dim("○")


def accent(text: str) -> str:
    return BOLD + coloured(text, ACCENT) + RESET


def options(values: Sequence[object], current: object) -> str:
    """All the values of a setting side by side, the current one in reverse video."""
    return "".join(f"{REVERSE} {value} {RESET}" if value == current else dim(f" {value} ")
                   for value in values)


def on_off(on: bool) -> str:
    return options(("on", "off"), "on" if on else "off")


def key_help(keys: Keys) -> str:
    return " " + "   ".join(f"{accent(key)} {dim(what)}" for key, what in keys)


def rule(title: str, width: int, note: str = "") -> str:
    """A line across the screen that opens a section: its title, and a note at the right end."""
    note = f" {note} " if note else ""
    fill = max(width - visible_len(title) - len(note) - 6, 1)
    return f"{dim('──')} {title} {dim('─' * fill + note + '──')}"


def fill_legend(on: bool) -> str:
    """The levels of the fill colours, each in its own colour."""
    steps = sorted(FILL_LEVELS)
    legend = []
    for i, (lowest, style) in enumerate(steps):
        upper = steps[i + 1][0] if i + 1 < len(steps) else 100
        text = f"■ {lowest}–{upper}%"
        legend.append(coloured(text, f"\033[{STYLES[style]}m") if on else dim(text))
    return "  ".join(legend)


def display_order(config: Config) -> List[str]:
    """Enabled fields in their order first, then the disabled ones."""
    return list(config.fields) + [name for name in FIELDS if name not in config.fields]


def line_of(config: Config, name: str) -> str:
    """The group of the Fields page a field belongs to."""
    if name not in config.fields:
        return "Off"
    if name == "agents":
        return "Below"
    return f"Line {config.line_of(name)}"


def uses_separator(config: Config) -> bool:
    """Only the plain theme draws it; without colours the filled themes look like plain too."""
    return config.theme == "plain" or not config.colors and THEMES[config.theme].filled


def without(lines: List[Line], height: int, lowest: int) -> List[Line]:
    """`lines` cut down to `height` by leaving out those that may go, down to the kind `lowest`."""
    lines = list(lines)
    for kind in range(BLANK, lowest - 1, -1):
        for index in range(len(lines) - 1, -1, -1):
            if len(lines) <= height:
                return lines
            if lines[index][0] == kind:
                del lines[index]
    return lines


def copy_settings(source: Config, target: Config, keys: Optional[Sequence[str]] = None) -> Config:
    """Copies the settings (all, or only `keys`) into `target`, which stays the same object."""
    for name in keys or [f.name for f in dataclasses.fields(config_module.Config)]:
        setattr(target, name, copy.deepcopy(getattr(source, name)))
    return target


class Editor:
    """Editing state shared by the full-screen and the line-based front ends.

    `loaded` is what the settings file holds, `own` what the entry "custom" stands for (the loaded
    settings until something is edited) and `config` what is previewed and saved: `own` with the
    chosen preset on top, plus the edits made since.
    """

    def __init__(self, config: Config, view: str = "presets", news: str = ""):
        self.config = config
        self.news = news  # what an update brought, told on the first screen
        self.loaded = copy.deepcopy(config)
        self.own = copy.deepcopy(config)
        # Own settings start on "custom", so that a lone enter never replaces them.
        self.choice = matching_preset(config) or CUSTOM
        # (lines, detail level) of each preset; those of the custom set are in `own`.
        self.variants = {preset.name: (preset.rows, preset.level) for preset in PRESETS}
        if self.choice != CUSTOM:
            self.variants[self.choice] = (config.rows, config.level)
        self._loaded_variants = dict(self.variants)
        # Stable order of all fields: toggling only flips the checkbox, u/d is what moves.
        self.order = display_order(config)
        self.view = view  # "presets" or "details"
        self.calm = False  # the preview's state
        self.tab = TABS[0]
        self._cursors: Dict[str, int] = {tab: 0 for tab in TABS}  # index into rows() per page
        self.message = ""
        self.base: Optional[str] = None  # the preset the custom set was made from, when known
        self._quit_armed = False
        self._new_armed = False

    # --- presets ---

    def _with_choice(self, config: Config, variants: Dict[str, Tuple[int, str]]) -> Config:
        """A copy of `config` with the chosen preset on top, in its variant."""
        result = copy.deepcopy(config)
        if self.choice != CUSTOM:
            apply_preset(result, self.choice)
            result.rows, result.level = variants[self.choice]
        return result

    @property
    def modified(self) -> bool:
        """The chosen entry is no longer what the preset or the settings file holds."""
        return self.config != self._with_choice(self.loaded, self._loaded_variants)

    @property
    def dirty(self) -> bool:
        """Something was edited, so quitting asks first. Trying out presets does not count."""
        return (self.modified or self.own != self.loaded
                or self.variants != self._loaded_variants)

    @property
    def has_custom(self) -> bool:
        """There is a custom set already: `own` is none of the presets."""
        return matching_preset(self.own) is None

    @property
    def entry(self) -> str:
        """The entry being edited: a preset becomes custom once its fields or warnings change."""
        return CUSTOM if self.choice == CUSTOM else matching_preset(self.config) or CUSTOM

    @property
    def title(self) -> str:
        base = self.base if self.choice == CUSTOM else self.choice
        based = f", based on {base}" if self.entry == CUSTOM and base else ""
        return self.entry + based + (" · not saved yet" if self.dirty else "")

    def keep_edits(self) -> None:
        """Takes the edits over, so that choosing another entry does not lose them."""
        if self.entry != CUSTOM:  # still a preset: only the look and the variant may have changed
            looks = [f.name for f in dataclasses.fields(config_module.Config)
                     if f.name not in PRESET_KEYS]
            copy_settings(self.config, self.own, looks)
            self.choice = self.entry
            self.variants[self.choice] = (self.config.rows, self.config.level)
            return
        if self.choice != CUSTOM:
            self.base, self.choice = self.choice, CUSTOM
        copy_settings(self.config, self.own)

    def new_custom(self) -> None:
        """A custom set that starts as a copy of the chosen preset, opened for editing."""
        if self.choice != CUSTOM:
            self.keep_edits()
        if self.choice != CUSTOM:
            self.base, self.choice = self.choice, CUSTOM
            copy_settings(self.config, self.own)
        self.view = "details"

    def choose(self, name: str) -> None:
        self.keep_edits()
        self.choice = name
        copy_settings(self._with_choice(self.own, self.variants), self.config)
        self.order = display_order(self.config)
        self._cursors = {tab: 0 for tab in TABS}

    def move_choice(self, step: int) -> None:
        self.choose(CHOICES[(CHOICES.index(self.choice) + step) % len(CHOICES)])

    # --- rows the cursor runs over ---

    def rows(self, tab: Optional[str] = None) -> List[Row]:
        """The selectable rows of a page (the open one by default)."""
        tab = tab or self.tab
        if tab == "Fields":
            return [("field", name) for _, names in self.groups() for name in names]
        if tab == "Layout":
            return [("rows", None), ("level", None)] + [("warning", name) for name in WARNINGS]
        rows: List[Row] = [(kind, None) for kind in ("theme", "bars", "bar", "level_colors", "colors")]
        return rows + [("separator", None)] if uses_separator(self.config) else rows

    def groups(self) -> List[Tuple[str, List[str]]]:
        """The fields by the line they are on, each group in the line's order."""
        groups = [(title, [name for name in self.order if line_of(self.config, name) == title])
                  for title in ("Line 1", "Line 2", "Below", "Off")]
        return [(title, names) for title, names in groups if names]

    @property
    def cursor(self) -> int:
        return min(self._cursors[self.tab], len(self.rows()) - 1)  # the separator row may go

    @cursor.setter
    def cursor(self, index: int) -> None:
        self._cursors[self.tab] = index

    def current(self) -> Row:
        return self.rows()[self.cursor]

    def goto(self, kind: str, key: Optional[str] = None) -> None:
        """Opens the page that holds a row and puts the cursor on it."""
        for tab in TABS:
            if (kind, key) in self.rows(tab):
                self.tab = tab
                self.cursor = self.rows().index((kind, key))
                return
        raise ValueError(f"no such row: {kind} {key}")

    def move_cursor(self, step: int) -> None:
        self.cursor = (self.cursor + step) % len(self.rows())

    def switch_tab(self, step: int) -> None:
        self.tab = TABS[(TABS.index(self.tab) + step) % len(TABS)]

    # --- operations ---

    def activate(self) -> None:
        """Space on the current row: show/hide a field, change a setting."""
        kind, key = self.current()
        if kind == "field":
            self.toggle(str(key))
        else:
            self.change(1)

    def change(self, step: int) -> None:
        """←→ on the current row: the previous / next value of a setting. Not for fields."""
        kind, key = self.current()
        if kind == "theme":
            self.cycle_theme(step)
        elif kind == "bar":
            self.cycle_bar(step)
        elif kind == "warning":
            self.toggle_warning(str(key))
        elif kind == "separator":
            self.next_separator(step)
        elif kind == "rows":
            self.cycle_rows(step)
        elif kind == "level":
            self.cycle_level(step)
        elif kind in ("bars", "level_colors", "colors"):
            self.flip(kind)

    def _apply_order(self, enabled: Sequence[str]) -> None:
        """Enabled fields, in the editor's order, become the config's fields."""
        selected = self.current()
        self.config.fields = [name for name in self.order if name in enabled]
        self.cursor = self.rows().index(selected)  # it follows its field to another group

    def toggle(self, name: str) -> None:
        enabled = set(self.config.fields)
        if enabled == {name}:
            self.message = "at least one field must stay on"
            return
        self._apply_order(enabled ^ {name})

    def put_on_line(self, name: str, line: int) -> None:
        """Puts a field on line 1 or 2, among the others there by its order; shows a hidden one."""
        if name == "agents":
            self.message = "subagent rows always go below the line"
            return
        if line == 1 == self.config.rows and name in self.config.fields:
            self.message = "everything is on one line already"
            return
        selected = self.current()
        if line == 2 and self.config.rows == 1:
            self.config.rows = 2
            self.message = "two lines now"
        self.config.put_on_line(name, line)
        self.config.fields = [n for n in self.order if n in self.config.fields or n == name]
        self.cursor = self.rows().index(selected)

    def _cross(self, name: str, line: int) -> None:
        """From the end of line 1 to the start of line 2, or back."""
        selected = self.current()
        there = [n for n in self.order if line_of(self.config, n) == f"Line {line}"]
        self.config.put_on_line(name, line)
        if there:
            self.order.remove(name)
            self.order.insert(self.order.index(there[0]) if line == 2
                              else self.order.index(there[-1]) + 1, name)
        self.config.fields = [n for n in self.order if n in self.config.fields]
        self.cursor = self.rows().index(selected)

    def move(self, name: str, step: int) -> None:
        """A shown field changes places with the next one on its line, at the end of it goes over
        to the other line; a hidden one moves in the list."""
        selected = self.current()
        group = line_of(self.config, name)
        j = self.order.index(name) + step
        while group != "Off" and 0 <= j < len(self.order) and (
                line_of(self.config, self.order[j]) != group):
            j += step
        if not 0 <= j < len(self.order):
            if self.config.rows == 2 and (group, step) in (("Line 1", 1), ("Line 2", -1)):
                self._cross(name, 2 if step > 0 else 1)
                return
            self.message = f"{name} is already {'first' if step < 0 else 'last'} on its line"
            return
        i = self.order.index(name)
        self.order[i], self.order[j] = self.order[j], self.order[i]
        self.config.fields = [field for field in self.order if field in self.config.fields]
        self.cursor = self.rows().index(selected)

    def cycle_level(self, step: int = 1) -> None:
        self.config.level = LEVELS[(LEVELS.index(self.config.level) + step) % len(LEVELS)]

    def cycle_rows(self, step: int = 1) -> None:
        self.config.rows = ROW_COUNTS[(ROW_COUNTS.index(self.config.rows) + step) % len(ROW_COUNTS)]

    def cycle_theme(self, step: int = 1) -> None:
        index = THEME_NAMES.index(self.config.theme) + step
        self.config.theme = THEME_NAMES[index % len(THEME_NAMES)]

    def cycle_bar(self, step: int = 1) -> None:
        self.config.bar = BAR_NAMES[(BAR_NAMES.index(self.config.bar) + step) % len(BAR_NAMES)]

    def next_separator(self, step: int = 1) -> None:
        if not uses_separator(self.config):
            self.message = SEPARATOR_NOTE
            return
        current = self.config.separator
        if current in SEPARATOR_PRESETS:
            index = SEPARATOR_PRESETS.index(current) + step
        else:
            index = 0 if step > 0 else -1
        self.config.separator = SEPARATOR_PRESETS[index % len(SEPARATOR_PRESETS)]

    def set_separator(self, text: str) -> None:
        self.config.separator = text or DEFAULT_SEPARATOR

    def ask_separator(self, ask: Callable[[str], str]) -> None:
        if uses_separator(self.config):
            self.set_separator(ask("separator (empty = default): "))
        else:
            self.message = SEPARATOR_NOTE

    def flip(self, setting: str) -> None:
        """An on/off setting: bars, level_colors or colors."""
        setattr(self.config, setting, not getattr(self.config, setting))

    def toggle_warning(self, name: str) -> None:
        warnings = set(self.config.warnings) ^ {name}
        self.config.warnings = [warning for warning in WARNINGS if warning in warnings]

    def reset(self) -> None:
        """Every setting of the configurator back to its default; the agent panel's stay."""
        agent_fields = self.config.agent_fields
        copy_settings(Config(), self.config)
        self.config.agent_fields = agent_fields
        self.order = display_order(self.config)
        self._cursors = {tab: 0 for tab in TABS}

    # --- input ---

    def handle_key(self, key: str, ask: Callable[[str], str]) -> Optional[str]:
        """One key of the full-screen editor. Returns 'save', 'quit' or None."""
        self.message = ""
        if key == "ctrl-c":
            return "quit"
        if key == "esc" and self.view == "details":
            self.keep_edits()
            self.view, self._quit_armed = "presets", False
            return None
        if key in ("q", "esc"):
            if self.dirty and not self._quit_armed:
                self._quit_armed = True
                self.message = "unsaved changes: press q again to quit, enter to save"
                return None
            return "quit"
        self._quit_armed = False
        if key != "n":
            self._new_armed = False
        if key in ("enter", "w"):
            return "save"
        if key == "v":
            self.flip_state()
        elif self.view == "presets":
            self._preset_key(key)
        else:
            before = self.entry
            self._details_key(key, ask)
            if self.entry == CUSTOM != before and not self.message:
                self.message = f"now a custom set based on {self.choice}" + (
                    ", in place of the one you had" if self.has_custom else "")
        return None

    def _preset_key(self, key: str) -> None:
        if key in ("up", "k"):
            self.move_choice(-1)
        elif key in ("down", "j"):
            self.move_choice(1)
        elif key in [str(n) for n in range(1, len(CHOICES) + 1)]:
            self.choose(CHOICES[int(key) - 1])
        elif key in ("left", "right"):
            self.cycle_rows()
        elif key == "l":
            self.cycle_level()
        elif key == "e":
            self.view = "details"
        elif key == "n":
            if self.has_custom and self.choice != CUSTOM and not self._new_armed:
                self._new_armed = True
                self.message = "this replaces your custom set: press n again to go on"
                return
            self._new_armed = False
            self.new_custom()

    def _move_current(self, step: int) -> None:
        kind, key = self.current()
        if kind != "field":
            return
        if key not in self.config.fields:
            self.message = "show the field first, then move it"
        else:
            self.move(str(key), step)

    def _put_current(self, line: int) -> None:
        kind, key = self.current()
        if kind == "field":
            self.put_on_line(str(key), line)

    def _details_key(self, key: str, ask: Callable[[str], str]) -> None:
        actions = {
            "up": lambda: self.move_cursor(-1), "k": lambda: self.move_cursor(-1),
            "down": lambda: self.move_cursor(1), "j": lambda: self.move_cursor(1),
            "tab": lambda: self.switch_tab(1), "shift-tab": lambda: self.switch_tab(-1),
            "space": self.activate, "x": self.activate,
            "u": lambda: self._move_current(-1), "shift-up": lambda: self._move_current(-1),
            "d": lambda: self._move_current(1), "shift-down": lambda: self._move_current(1),
            "1": lambda: self._put_current(1), "2": lambda: self._put_current(2),
            "left": lambda: self.change(-1), "right": lambda: self.change(1),
            "l": self.cycle_level,
            "t": self.cycle_theme,
            "b": self.cycle_bar,
            "s": self.next_separator,
            "S": lambda: self.ask_separator(ask),
            "c": lambda: self.flip("colors"),
            "f": lambda: self.flip("level_colors"),
            "r": self.reset,
        }
        if key in actions:
            actions[key]()

    def _pick(self, command: str, prefix: str, names: Sequence[str], what: str) -> Optional[str]:
        """'t3' -> the third of `names`; sets the message when there is no such number."""
        number = int(command[len(prefix):])
        if 1 <= number <= len(names):
            return names[number - 1]
        self.message = f"no {what} {number}"
        return None

    def handle_line(self, command: str, ask: Callable[[str], str]) -> Optional[str]:
        """One text command of the line-based editor. Returns 'save', 'quit' or None."""
        self.message = ""
        if command == "w":
            return "save"
        if command == "q":
            return "quit"
        actions: Dict[str, Callable[[], None]] = {
            "l": self.cycle_level, "rows": self.cycle_rows, "t": self.cycle_theme,
            "b": self.cycle_bar, "r": self.reset,
            "c": lambda: self.flip("colors"), "f": lambda: self.flip("level_colors"),
            "p": lambda: self.flip("bars"),
            "v": self.flip_state, "new": self.new_custom,
            "s": lambda: self.ask_separator(ask),
        }
        # prefix -> (names the number picks from, what they are called, action)
        numbered: Dict[str, Tuple[Sequence[str], str, Callable[[str], None]]] = {
            "": (self.order, "field", self.toggle),
            "u": (self.order, "field", lambda name: self.move(name, -1)),
            "d": (self.order, "field", lambda name: self.move(name, 1)),
            "t": (THEME_NAMES, "theme", lambda name: setattr(self.config, "theme", name)),
            "b": (BAR_NAMES, "bar style", lambda name: setattr(self.config, "bar", name)),
            "line": (self.order, "field",
                     lambda name: self.put_on_line(name, 3 - self.config.line_of(name))),
            "warn": (WARNINGS, "warning", self.toggle_warning),
        }
        prefix = command.rstrip("0123456789")
        if command in CHOICES:
            self.choose(command)
        elif command in actions:
            actions[command]()
        elif prefix != command and prefix in numbered:
            names, what, action = numbered[prefix]
            name = self._pick(command, prefix, names, what)
            if name is not None:
                action(name)
        else:
            self.message = f"unknown command: {command!r}"
        return None

    def flip_state(self) -> None:
        """The preview: calm or with warnings."""
        self.calm = not self.calm

    # --- output ---

    def preview_lines(self, width: Optional[int]) -> List[str]:
        """The status line in the state that shows what is being chosen."""
        return preview(self.config, width, self.calm).split("\n")

    def summary(self, name: str) -> str:
        """A few words about an entry of the list of presets."""
        if name == CUSTOM:
            unsaved = "" if self.own == self.loaded else ", not saved yet"
            if self.base:
                return f"your own set, based on {self.base}{unsaved}"
            return f"your own set{unsaved}" if self.has_custom else "none yet: press n on a preset"
        return get_preset(name).summary

    def state_note(self) -> str:
        if self.calm:
            return "calm state · v: with warnings"
        shown = "with warnings" if self.config.warnings else "near the limits, warnings are off"
        return f"{shown} · v: calm state"

    def _contents(self, width: int) -> List[Line]:
        """What the chosen entry shows, below the list of presets."""
        shown = [(title, ", ".join(FIELD_LABELS.get(name, name) for name in names))
                 for title, names in self.groups() if title in ("Line 1", "Line 2")]
        shown.append(("Warnings", ", ".join(self.config.warnings) or "none"))
        if "agents" in self.config.fields:
            shown.append(("Below", "a row for each subagent at work"))
        lines: List[Line] = []
        for label, text in shown:
            wrapped = textwrap.wrap(text.replace(" ", "\0").replace(",\0", ", "),  # names stay whole
                                    max(width - LABEL_WIDTH - 4, 16))
            for i, part in enumerate(wrapped):
                head = dim(f"{'' if i else label:<{LABEL_WIDTH}}")
                lines.append((EXTRA, "   " + head + " " + part.replace("\0", " ")))
        return lines

    def _header(self, title: str, width: int) -> List[Line]:
        """The first section: the preview under the screen's title."""
        state = "calm" if self.calm else "with warnings" if self.config.warnings else "near the limits"
        return ([(KEEP, rule(accent(title), width, f"preview: {state}"))]
                + self._preview_block(width) + [(BLANK, "")])

    def _preset_screen(self, width: int, height: Optional[int]) -> List[str]:
        lines = self._header("claude-statusline", width)
        if self.news:
            lines += [(TITLE, f" {coloured('✦ ' + self.news, NOTICE)}"), (BLANK, "")]
        lines.append((TITLE, rule(accent("Presets"), width)))
        for number, name in enumerate(CHOICES, start=1):
            chosen = name == self.choice
            summary = self.summary(name)
            note = "   " + coloured("recommended", ON) if name == DEFAULT_PRESET else ""
            lines.append((KEEP, self._row(chosen, f"{name:<9}", (summary if chosen else dim(summary)) + note,
                                          dim(str(number)) + " ")))
        lines += [(BLANK, ""), (TITLE, rule(accent(self.choice), width)), (KEEP, self._variant())]
        lines += self._contents(width)
        footer: List[Line] = [(BLANK, ""), (KEEP, self._help(PRESET_HELP))]
        if height is not None:
            lines = without(lines + footer, height, PREVIEW)
            footer = []
        return [text for _, text in lines + footer]

    def _variant(self) -> str:
        """Lines and detail level of the chosen entry, with the keys that change them."""
        return (f"   {dim('Lines'.ljust(LABEL_WIDTH))}{options(ROW_COUNTS, self.config.rows)} {accent('←→')}"
                f"      {dim('Detail')}  {options(LEVELS, self.config.level)} {accent('l')}")

    def _preview_block(self, width: int) -> List[Line]:
        rows = [" " * INDENT + row for row in self.preview_lines(max(width - INDENT, 1))]
        return [(PREVIEW if i else KEEP, row) for i, row in enumerate(rows)]

    def _help(self, keys: Keys) -> str:
        """The last line of the screen: the keys, or a message in their place."""
        return f" {BOLD}{coloured(self.message, NOTICE)}{RESET}" if self.message else key_help(keys)

    def _row(self, selected: bool, label: str, text: str, before: str = "") -> str:
        """A selectable row; under the cursor it has ▸ and its label on the accent colour, so that
        it does not look like a chosen value."""
        pointer = accent("▸") if selected else " "
        label = REVERSE + coloured(f" {label} ", ACCENT) + RESET if selected else f" {label} "
        return f" {pointer} {before}{label} {text}"

    def _checkbox(self, row: Row, on: bool, name: str, description: str) -> str:
        selected = row == self.current()
        label = f"{name:<11}"
        return self._row(selected, label if on or selected else dim(label),
                         description if selected else dim(description), mark(on) + " ")

    def _fields_page(self) -> List[str]:
        lines = []
        for title, names in self.groups():
            lines += [""] if lines else []
            lines.append(f" {BOLD}{title}{RESET}")
            lines += [self._checkbox(("field", name), title != "Off", name, FIELD_DESCRIPTIONS[name])
                      for name in names]
        return lines

    def _settings(self, rows: Sequence[Tuple[str, str, str, str]]) -> Tuple[List[str], str]:
        """Rows of (kind, label, value, note), and the note of the one under the cursor."""
        kind = self.current()[0]
        return ([self._row(kind == name, f"{label:<12}", value) for name, label, value, _ in rows],
                next((note for name, _, _, note in rows if name == kind), ""))

    def _layout_page(self) -> List[str]:
        cfg = self.config
        lines, note = self._settings((
            ("rows", "Lines", options(ROW_COUNTS, cfg.rows),
             "keys 1 and 2 on the Fields page: which field goes where" if cfg.rows == 2
             else "everything on one line"),
            ("level", "Detail", options(LEVELS, cfg.level), LEVEL_NOTES[cfg.level]),
        ))
        lines += ["", f" {BOLD}Warnings{RESET}   {dim('shown only when there is a reason')}"]
        lines += [self._checkbox(("warning", name), name in cfg.warnings, name, WARNING_DESCRIPTIONS[name])
                  for name in WARNINGS]
        return lines + self._note(note)

    def _look_page(self) -> List[str]:
        cfg = self.config
        rows = [
            ("theme", "Theme", options(THEME_NAMES, cfg.theme), THEMES[cfg.theme].description),
            ("bars", "Bars", on_off(cfg.bars), "the minimal detail level shows none"
             if cfg.level == "minimal" else "on context, 5h and 7d"),
            ("bar", "Bar style", options(BAR_NAMES, cfg.bar), BAR_NOTES.get(cfg.bar, "")),
            ("level_colors", "Fill colours", on_off(cfg.level_colors),
             fill_legend(cfg.level_colors and cfg.colors)),
            ("colors", "Colours", on_off(cfg.colors), "off: plain text, no colours at all"),
        ]
        if uses_separator(cfg):
            separator = cfg.separator.replace("\n", " ")
            rows.append(("separator", "Separator", f' "{separator}"', "S: type your own"))
        lines, note = self._settings(rows)
        return lines + self._note(note)

    @staticmethod
    def _note(note: str) -> List[str]:
        """What the value under the cursor means, below the page's rows."""
        return ["", f"   {dim('→')} {note if RESET in note else dim(note)}"] if note else []

    def _details_screen(self, width: int, height: Optional[int]) -> List[str]:
        header = self._header(self.title, width)
        header += [(KEEP, rule(options(TABS, self.tab), width, "tab: next page")), (BLANK, "")]
        body = {"Fields": self._fields_page, "Layout": self._layout_page,
                "Look": self._look_page}[self.tab]()
        footer = ["", key_help(TAB_HELP[self.tab]), self._help(DETAILS_HELP)]
        if height is not None:
            room = height - len(footer)
            if len(header) + len(body) > room:  # no room for air between the groups
                body = [line for line in body if line]
            header = without(header, room - min(len(body), COMFORTABLE_BODY), BLANK)
            header = without(header, room - MIN_BODY, PREVIEW)
            body = self._scrolled(body, max(MIN_BODY, room - len(header)))
        return [text for _, text in header] + body + footer

    def _scrolled(self, body: List[str], room: int) -> List[str]:
        """`room` lines of the list, with the cursor among them."""
        if len(body) <= room:
            return body
        cursor_line = next(i for i, line in enumerate(body) if "▸" in line)
        top = min(max(0, cursor_line - room // 2), len(body) - room)
        visible = body[top:top + room]
        if top > 0:
            visible[0] = "   " + dim("▲ more")
        if top + room < len(body):
            visible[-1] = "   " + dim("▼ more")
        return visible

    def screen(self, width: int, height: Optional[int] = None) -> List[str]:
        """Lines of the full-screen editor, none wider than `width`."""
        draw = self._preset_screen if self.view == "presets" else self._details_screen
        lines = draw(width, height)
        return [clip(line, width) for line in lines[-(height or len(lines)):]]


# --- terminal handling ---

KEYS = {
    "\x1b[A": "up", "\x1b[B": "down", "\x1b[C": "right", "\x1b[D": "left",
    "\x1bOA": "up", "\x1bOB": "down", "\x1bOC": "right", "\x1bOD": "left",
    "\x1b[1;2A": "shift-up", "\x1b[1;2B": "shift-down",
    "\t": "tab", "\x1b[Z": "shift-tab",
    "\x1b": "esc", " ": "space", "\r": "enter", "\n": "enter", "\x03": "ctrl-c",
}
WINDOWS_ARROWS = {"H": "up", "P": "down", "K": "left", "M": "right",
                  "\x0f": "shift-tab"}


def decode_key(sequence: str) -> str:
    """Raw characters of one key press -> key name (or the character itself)."""
    if sequence in KEYS:
        return KEYS[sequence]
    return sequence if len(sequence) == 1 else ""


class Terminal:
    """Single-key input and full-screen drawing: termios on POSIX, msvcrt on Windows."""

    def __enter__(self) -> "Terminal":
        if os.name == "nt":
            os.system("")  # turns on ANSI escape handling in the Windows console
        else:
            import termios
            import tty
            self._fd = sys.stdin.fileno()
            self._saved = termios.tcgetattr(self._fd)
            tty.setcbreak(self._fd)
        sys.stdout.write("\033[?1049h\033[?25l")  # alternate screen, hide cursor
        sys.stdout.flush()
        return self

    def __exit__(self, *exc) -> None:
        sys.stdout.write("\033[?25h\033[?1049l")
        sys.stdout.flush()
        if os.name != "nt":
            import termios
            termios.tcsetattr(self._fd, termios.TCSADRAIN, self._saved)

    def read_key(self) -> str:
        if os.name == "nt":
            import msvcrt
            char = msvcrt.getwch()
            if char in ("\x00", "\xe0"):
                return WINDOWS_ARROWS.get(msvcrt.getwch(), "")
            return decode_key(char)
        import select
        data = os.read(self._fd, 1)
        if data == b"\x1b":
            while len(data) < 8 and select.select([self._fd], [], [], 0.03)[0]:
                data += os.read(self._fd, 1)
        elif data and data[0] >= 0xC0:  # first byte of a multi-byte UTF-8 character
            while select.select([self._fd], [], [], 0)[0] and len(data) < 4:
                data += os.read(self._fd, 1)
        return decode_key(data.decode("utf-8", errors="ignore"))

    def draw(self, lines: List[str]) -> None:
        sys.stdout.write("\033[H\033[2J" + "\n".join(lines) + "\n")
        sys.stdout.flush()

    def ask(self, prompt: str) -> str:
        """Reads a line of text with normal echo, then returns to key mode."""
        if os.name != "nt":
            import termios
            import tty
            termios.tcsetattr(self._fd, termios.TCSADRAIN, self._saved)
        sys.stdout.write("\033[?25h")
        sys.stdout.flush()
        try:
            return input(prompt)
        except EOFError:
            return ""
        finally:
            sys.stdout.write("\033[?25l")
            sys.stdout.flush()
            if os.name != "nt":
                tty.setcbreak(self._fd)


def _editor(path: Path) -> Editor:
    editor = Editor(config_module.load(path), news=news_module.unseen())
    news_module.mark_seen()
    return editor


def save(editor: Editor, path: Path, out: Callable[[str], None]) -> Path:
    saved = config_module.save(editor.config, path)
    out(f"saved to {saved}")
    return saved


def run_tui(path: Optional[Path] = None) -> Optional[Path]:
    """Full-screen editor. Returns the path it saved to, or None when the user quit."""
    import shutil
    path = path or config_module.config_path()
    editor = _editor(path)
    result = None
    with Terminal() as term:
        try:
            while result is None:
                size = shutil.get_terminal_size()
                term.draw(editor.screen(size.columns, size.lines - 1))
                result = editor.handle_key(term.read_key(), term.ask)
        except KeyboardInterrupt:
            result = "quit"
    if result == "save":
        return save(editor, path, print)
    print("not saved")
    return None


# --- line-based fallback ---

def _numbered(prefix: str, names: Sequence[str], on: Sequence[str]) -> str:
    """'b1=auto*  b2=ascii ...': what the numbers stand for, a star on what is on."""
    return "  ".join(f"{prefix}{i}={name}{'*' if name in on else ''}"
                     for i, name in enumerate(names, 1))


def show(editor: Editor, out: Callable[[str], None]) -> None:
    import shutil
    config = editor.config
    width = shutil.get_terminal_size().columns - INDENT if sys.stdout.isatty() else None
    out("")
    if editor.news:
        out(editor.news)
    out(f"preview ({editor.state_note()}):")
    for line in editor.preview_lines(width):
        out(" " * INDENT + line)
    out("")
    out(f"settings: {editor.title}")
    out("presets (type the name to pick):")
    for name in CHOICES:
        note = " (recommended)" if name == DEFAULT_PRESET else ""
        out(f"  ({'o' if name == editor.choice else ' '}) {name:<8} {editor.summary(name)}{note}")
    out("fields:")
    for index, name in enumerate(editor.order, start=1):
        box = "x" if name in config.fields else " "
        out(f"  {index:>2}. [{box}] {name:<11} {line_of(config, name).lower():<6}  {FIELD_DESCRIPTIONS[name]}")
    out(f"layout: lines {config.rows}   level {config.level}")
    out("warnings (* on): " + _numbered("warn", WARNINGS, config.warnings))
    out("themes (* on): " + _numbered("t", THEME_NAMES, [config.theme]))
    out("bar styles (* on): " + _numbered("b", BAR_NAMES, [config.bar]))
    out(f"bars: {_on_off(config.bars)}   colours: {_on_off(config.colors)}   fill colours: {_on_off(config.level_colors)}"
        f"   separator: {config.separator!r}")
    out("")
    out(LINE_HELP)


def _on_off(value: bool) -> str:
    return "on" if value else "off"


def apply(config: Config, command: str, ask: Callable[[str], str],
          out: Callable[[str], None]) -> Optional[str]:
    """Applies one text command to `config`. Returns 'save', 'quit' or None."""
    editor = Editor(config)
    result = editor.handle_line(command, ask)
    if editor.message:
        out(editor.message)
    return result


def run(path: Optional[Path] = None, ask: Callable[[str], str] = input,
        out: Callable[[str], None] = print) -> Optional[Path]:
    """Line-based editor. Returns the path it saved to, or None when the user quit."""
    path = path or config_module.config_path()
    editor = _editor(path)
    while True:
        show(editor, out)
        try:
            command = ask("> ").strip()
        except EOFError:
            command = "q"
        result = editor.handle_line(command, ask)
        if editor.message:
            out(editor.message)
        if result == "save":
            return save(editor, path, out)
        if result == "quit":
            out("not saved")
            return None


def main(path: Optional[Path] = None) -> Optional[Path]:
    """Full-screen editor in a terminal, line-based otherwise."""
    if sys.stdin.isatty() and sys.stdout.isatty():
        return run_tui(path)
    return run(path)
