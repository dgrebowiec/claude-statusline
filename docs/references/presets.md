# Presets

A preset is a ready-made set of fields, their rows, detail level and warnings. It never touches the look: theme, bars,
colours and separator stay as they are. Code: `claude_statusline/presets.py`.

| Preset | Rows | Fields | Warnings | Meant for |
|--------|------|--------|----------|-----------|
| `minimal` | 1 | model, context / 5h, 7d | pace, cache | the essentials, at the `minimal` detail level |
| `saver` | 2 | model, effort, context, 5h, 7d / cache, share, prompt | all three | watching limits and spending |
| `quality` | 2 | model, effort, context, 5h, 7d / cache, compactions, git | all three | watching the work: context, compactions, branch |
| `full` | 2 | model, effort, context, 5h, 7d / cache, share, prompt, compactions, git, skill; `agents` rows | all three | a wide terminal and work with subagents |

The slash is where row 2 starts. The number of rows and the detail level are suggestions: a preset with
others (`←` `→` and `l` in the configurator, `--preset full --rows 1 --level minimal`) is still that preset.

Warnings: `pace`, `cache`, `jump` (see `hints.md`). `cacheio` is in no preset: read + write is nearly always
the size of the context, and a big write is what `jump` shows.

## Use

- `claude-statusline config --preset saver`: applies the preset; other options in the same command win
  (`--preset full --rows 1`). An unknown name is an error and leaves the file alone.
- `claude-statusline config --show` prints the settings and `preset: <name>` (or `custom`).
- `claude-statusline install` on a system with no settings file and no earlier statusLine entry of ours
  saves `saver`. An existing settings file is never overwritten, and someone already running the bar
  without a file keeps today's look. `Config()` itself is unchanged.
- `--warnings pace,cache` (or `none`) sets the warnings directly.

## API (for the configurator)

- `PRESETS` (tuple of `Preset`: `name`, `description`, `fields`, `rows`, `warnings`,
  `summary`, `level`, `line2`),
  `PRESET_NAMES`, `DEFAULT_PRESET`.
- `apply_preset(config, name)` changes a `Config` in place; `preset_config(name)` returns a new one.
- `matching_preset(config)` returns the name of the preset the config equals (fields and which
  of them are on row 2, warnings; not the number of rows or the level), or `None`.
