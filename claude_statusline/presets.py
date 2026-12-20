"""Ready-made sets: which fields and on which row, the detail level and which warnings. Looks
(theme, bars, colours, separator) are never touched. The number of rows and the detail level
are only suggestions: with others it is still that preset."""
from dataclasses import dataclass
from typing import Optional, Tuple

from .config import SECOND_ROW_FIELDS, Config

DEFAULT_PRESET = "saver"  # what a fresh install gets
# The second row of most presets. The first one answers "how much is left" at a glance (model,
# context, limits) and looks the same in each of them; the details go below, with those that come
# and go (compactions, git, skill) last, so that they push nothing aside.
DETAILS = ("skill", "compactions", "cache", "share", "prompt", "cacheio", "git")


@dataclass(frozen=True)
class Preset:
    name: str
    description: str
    fields: Tuple[str, ...]
    rows: int  # the suggested number
    warnings: Tuple[str, ...]
    summary: str  # a few words for the configurator's list
    level: str = "normal"  # the suggested one
    line2: Tuple[str, ...] = DETAILS  # the second row, when there are two


PRESETS = (
    Preset("minimal", "The essentials on one short row: model, context and the two plan limits.",
           ("model", "context", "5h", "7d"), 1, ("pace", "cache"),
           "the essentials: model, context, limits", "minimal", SECOND_ROW_FIELDS),
    Preset("saver", "Watch your limits and spending: where the tokens go, when the cache runs out.",
           ("model", "effort", "context", "5h", "7d", "cache", "share", "prompt"), 2,
           ("pace", "cache", "jump"), "where your tokens go"),
    Preset("quality", "Keep an eye on the work: compactions and git next to the context.",
           ("model", "effort", "context", "5h", "7d", "cache", "compactions", "git"), 2,
           ("pace", "cache", "jump"), "context health, compactions, git"),
    Preset("full", "Saver and quality together, with the skill and a row for each subagent.",
           ("model", "effort", "context", "5h", "7d", "cache", "share", "prompt",
            "compactions", "git", "skill", "agents"), 2,
           ("pace", "cache", "jump"), "saver and quality, a row for each subagent"),
)
PRESET_NAMES = tuple(preset.name for preset in PRESETS)


def get_preset(name: str) -> Preset:
    for preset in PRESETS:
        if preset.name == name:
            return preset
    raise ValueError(f"unknown preset: {name!r} (choose from {', '.join(PRESET_NAMES)})")


def apply_preset(config: Config, name: str) -> Config:
    """Sets fields, their rows, level and warnings of `config` from the named preset."""
    preset = get_preset(name)
    config.fields = list(preset.fields)
    config.rows = preset.rows
    config.line2 = list(preset.line2)
    config.warnings = list(preset.warnings)
    config.level = preset.level
    return config


def preset_config(name: str) -> Config:
    """A new Config with the preset on top of the defaults."""
    return apply_preset(Config(), name)


def matching_preset(config: Config) -> Optional[str]:
    """The preset with the config's fields on the same rows and its warnings, if any; whatever
    the number of rows and the detail level."""
    for preset in PRESETS:
        shown = set(preset.fields)  # where a hidden field would go makes no difference
        if (list(preset.fields) == config.fields
                and shown & set(preset.line2) == shown & set(config.line2)
                and list(preset.warnings) == list(config.warnings)):
            return preset.name
    return None
