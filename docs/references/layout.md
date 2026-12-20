# Layout: lines, importance, fitting the terminal

Code: `claude_statusline/layout.py` (fitting), `build()` in `claude_statusline/render.py` (lines,
warnings), `claude_statusline/themes.py` (drawing and measuring).

## Lines

- `rows: 2` (default) or `rows: 1`, everything on one line. An empty line is left out.
- `line2` lists the fields of line 2, hidden ones included; the rest is on line 1 (`Config.line_of`). With
  `rows: 1` it has no effect but is kept. A settings file without the key has the plan limits there
  (`SECOND_ROW_FIELDS` in `config.py`), as before.
- Presets: line 1 is what to glance at (model, effort, context, 5h, 7d), line 2 the details, with the fields
  that come and go last. `minimal` on two lines: model and context, limits below.
- Set by hand: keys `1` / `2` in the configurator, or a slash in `config --fields model,context/5h,7d`.
- Within a line the fields keep the user's order (`fields` in the settings).
- With the `agents` field each running subagent gets a line of its own below.
- The `boxes` theme draws every line as three rows.

## Width

Claude Code passes the terminal's width in the `COLUMNS` environment variable. Only the status line
command reads it (`_terminal_width()` in `cli.py`) and hands it on as `width`. Without a valid
`COLUMNS` nothing is shortened. `preview(config, width=None)` never looks at the environment.

Widths are counted by `visible_len`: colour codes take no room, CJK characters and emoji take two
columns. The whole drawn line is measured, with the theme's padding, edges and frames.

## Fitting

Every field is an `Item`: a name, its forms from the longest to the shortest, and a tone. `None` as
the last form means the field may be hidden. While a line is too wide, `fit()` goes through these
steps and stops at the first result that fits:

1. All fields get one form shorter, one at a time, the least important first; then all of them one
   form more, until every field is at its shortest.
2. Fields that may be hidden disappear, the least important first.
3. Very narrow terminals only: the remaining fields go too, the least important first. The last one
   left is cut with `…`.

| Field | Forms |
| --- | --- |
| `model` | `Opus 5.5 (high)`; on the filled themes the effort is a block of its own |
| `effort` | `high`; without the model field `effort: high` → `high` |
| `skill` | `skill: plan-tracker` → `plan-tracker` → hidden |
| `context` | 10-cell bar `50% (200k/400k)` → 5-cell bar → `ctx 50% (200k)` → `ctx 50%`; from 75% `!! /compact`, shortened to `!!` |
| `compactions` | `compacted 2×` → `⟳ 2×` → hidden |
| `cache` | `cache 1h until 14:03` → `cache 1h 14:03` → hidden; `cache 1h expired`. The tier (`1h` / `5m`) stays in every form |
| `git` | `⎇ main ±5`, a long branch name cut to 24, then to 12 → hidden |
| `5h`, `7d` | 10-cell bar `38% (16:30)` → 5-cell bar → `5h 38%`; a reset on another day `(18.01 20:20)` shortens to its date |
| `share` | `session 5h ~23% (agents ~8%) · 7d ~1%` → `session 5h ~23% · 7d ~1%` → `session 5h ~23%` → hidden |
| `prompt` | `last msg ~2% of 5h` → `last msg ~2%` → hidden |
| `cacheio` | `cache read 118k, write 4k` → `r 118k w 4k` → hidden |

The context counts up to the auto-compact window, as `used_percentage` from Claude Code does; with auto-compact
off that is the full window. Claude Code does not pass the window, so `auto_compact_window()` in `render.py` works
it out from tokens and percent, in round numbers. Below 10% it is too rough to tell: `5% (20k)`.

The `minimal` detail level starts from the second form, and shows context and limits in their last one. Forms that save no room (a short bar with bars off) are
dropped.

Importance, most important first (`IMPORTANCE` in `layout.py`): cache warning, pace warnings, expired-cache
warning, `context`, `5h`, `7d`, `model`, `cache`, jump warning, `effort`, `git`, `prompt`, `share`,
`compactions`, `skill`, `cacheio`.

Subagent lines shrink the same way, with `AGENT_IMPORTANCE`: name, context, model, task, effort,
run time, skill.

## Warnings

A warning takes no room until it is needed. `warnings` in the settings lists those that may show up
(`WARNINGS` in `config.py`: `pace`, `cache`, `jump`); a file without the key has none. See `hints.md`.

A warning is a `Warn(setting, field, build, replaces)` in `WARNS` in `render.py`. `build(frame)`
returns an `Item`, or `None` while there is nothing to warn about. It follows its field, or takes
the field's place with `replaces=True` (the first one in `WARNS` wins). When the field is off, the
warning shows up after the fields that come before it in `FIELDS`.

## Adding a field

1. `FIELDS` and `FIELD_DESCRIPTIONS` in `config.py`; `DETAILS` in `presets.py` if presets have it on line 2.
2. A function in `BUILDERS` in `render.py` that returns its forms, longest first, ending in `None`
   if it may be hidden; it returns `None` when there is nothing to show.
3. Its place in `IMPORTANCE`, a tone in `tone()` and `PALETTE`, demo data in `DemoSources`, a test.
