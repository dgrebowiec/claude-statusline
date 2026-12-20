# Changelog

## 1.5.0
- The status line fits the terminal: when a line is too long, its fields get shorter and only then the least important ones disappear. Subagent rows too. Claude Code passes the width in `COLUMNS`; without it nothing is shortened.
- Shorter texts: `Opus 5.5 (high)`, `50% (200k/400k)`, `cache 1h until 14:03`, `5h 38% (16:30)`, `session 5h ~23% · 7d ~1%`. Bars are 10 cells wide, estimates are whole percents. The context field keeps one warning, `!! /compact` from 75%.
- Context: one measure instead of two. Percent, bar, colour and tokens / window all count up to the point where Claude Code compacts by itself, e.g. `91% (364k/400k) !! /compact` instead of `36% (364k/1.0M) · compact 91%`; with auto-compact off, to the model's full window. Subagent rows too.
- CJK characters and emoji count as two columns, so frames of the `boxes` theme line up around them.
- New warning `pace`: a red `▲ out ~14:20` (7d: the day, `▲ out ~18.01`) after the 5h or 7d field when, at the pace so far, that limit runs out well before it resets. Warnings are off by default (`warnings` in the settings file). A field or warning that fails to build now hides only itself.
- New warning `cache`, in place of the cache field when the context is 50k tokens or more: `cache 1h: 4m left · 420k` counts down the last 5 minutes of a 1h cache (last minute of a 5m one); `cache 1h expired · 420k: new session?` follows once it has expired and the context is at 50% of the auto-compact window or more. In an idle session it needs the refresh interval.
- New warning `jump`: an orange `+38k in one step` after the context field when the context grew by more than 20k tokens between the last two API calls.
- New field `prompt`, off by default: `last msg ~2% of 5h`, an estimate of how much of the 5h limit your last message has used so far, subagents included.
- The `share` field names the subagents' part of the 5h limit when there is one: `session 5h ~23% (agents ~8%) · 7d ~1%`.
- New field `compactions`, off by default: `compacted 2×`, from the first compaction of the session on, as a reminder that details were lost.
- New field `git`, off by default: `⎇ main ±5`, the branch and the number of changed files. Read with one `git status` call in the session's directory, with a one-second limit and without taking locks; hidden outside a repository, without git or when git is slow.
- Presets: `claude-statusline config --preset minimal|saver|quality|full` sets fields, their rows, detail level and warnings in one go and leaves theme, bars, colours and separator alone; other options in the same command win. `config --show` names the preset. New `config` option `--warnings`.
- Choose what is on which row: keys `1` and `2` on the Fields page of the configurator (`u` / `d` also cross from one row to the other), or a slash in `config --fields model,context/5h,7d`. Settings saved before keep the plan limits on the second row.
- Presets on two rows: the first row is what to glance at (model, effort, context, 5h, 7d), the second the details (cache, session share, last message, compactions, git, skill). Every preset can be on one row or two (`←` `→` in the configurator, `--rows`) and at either detail level (`l`, `--level`) without turning into a custom set.
- `claude-statusline install` saves the `saver` preset on a first install (no settings file and no earlier statusLine entry of ours) and turns on the rows of Claude Code's agent panel, which only versions before 2.1.325 draw. A `subagentStatusLine` of another tool stays. Existing settings files are never touched.
- New configurator: it opens with the presets and a live preview, `enter` saves the chosen one (`1`-`5` pick directly). Your own set is the entry `custom`, where the cursor starts when your settings match no preset. `n` makes a custom set from a preset; editing a preset does too, and the editor says so. `e` opens the details on three pages, Fields (grouped by line), Layout and Look; `v` switches the preview between the calm state and the one with warnings. Settings show all their values side by side, and the keys stand out in the help. It fits an 80x24 terminal.
- After an update a dim `✦ new in 1.5: claude-statusline configure` at the end of the line tells that there is something new to set. It takes only free room and goes away when you open the configurator or change a setting with `config`, at the latest after 3 days; new installs do not get it.
- Simpler options: the detail level `detailed` is gone (settings with it now give `normal`), `minimal` shortens every field, and bars are one switch, `config --bars on|off` (an old list of fields counts as on, an empty one as off).
- The agent panel (Claude Code before 2.1.325) is gone from the configurator. Saved settings, `config --agent-panel` and the `subagent` command work as before.
- The usage index is rebuilt once on the first run after the update.

## 1.4.0
- `agents` rows show how full each subagent's context is: bar, percent, tokens / window, coloured like the main context field.
- Agent panel (Claude Code before 2.1.325): model and effort use the fill colours too.
- Context: the percentage matches the tokens shown next to it again. Claude Code now counts `used_percentage` against the auto-compact window (about 400K on 1M models), which gave `51% (202k/1.0M)`; now `20% (202k/1.0M) auto-compact: 51%`. Colour and warnings follow the auto-compact share.

## 1.3.1
- Model and effort coloured from cheap to dear on the five fill colours: the model by its input price (Haiku green, Sonnet yellow, Opus orange, Fable red), the effort by level (`low` green, `medium` yellow, `high` orange, `xhigh` red, `max` maroon); in the agent rows too. Fill colours off (`config --level-colors off`, key `f`) keeps the fixed cyan and magenta.
- Filled themes (`slant`, `blocks`, `fade`) draw the effort in a block of its own next to the model, so each shows its colour.

## 1.3.0
- New installs get the `slant` theme, two rows, progress bars on context, `5h` and `7d`, and the `cacheio` field; settings saved by 1.2.0 keep their theme and fields, and take the new rows and bars defaults.
- README: screenshots of the status line and the configurator.
- New `agents` field (off by default): each running subagent on a row of its own below the status line, with its task, model, effort, last skill and run time. Claude Code 2.1.325 deprecated `subagentStatusLine` (it no longer has any effect), so the agent panel works only on older versions; turn on `agents` to see each agent's details instead.
- New `skill` field (on by default): the skill invoked last in this session, read from the transcript; hidden until one is used. The agent panel shows each subagent's last skill too.
- Progress bars on the `5h` and `7d` limits too, each switched on or off on its own (`config --bars`, Progress bar section of `configure`); by default only context has one.
- Two-row layout (`config --rows 2`): the session on the first row, the plan limits on the second.
- Fill colours are now an option, on by default (`config --level-colors`, key `f`), with five levels: 0 / 25 / 50 / 75 / 90%; the configurator shows them as a coloured legend.
- Filled themes: with fill colours off, context, `5h` and `7d` each get a colour of their own; neighbours of the same colour get a thin line between them.

## 1.2.0
- Plain `claude-statusline` typed in a terminal opens the configurator (Claude Code pipes its JSON in, so the status line is unaffected).
- Themes (`plain`, `blocks`, `slant`, `fade`, `boxes`) and progress bar styles (`--theme`, `--bar`).
- Redesigned configurator with sections for fields, themes, appearance and the agent panel.

## 1.1.1
- Configurator: agent panel on/off switch and an effort field.

## 1.1.0
- Agent panel: each subagent's model, effort, cache and 5 h share, with its own section in `configure`.
- The agent panel is opt-in: `config --agent-panel on|off`.

## 1.0.1
- Session share is counted from the start of the limit window.

## 1.0.0
- First release: model, effort, context, prompt cache, 5 h / 7 d limits, session share, `cacheio` field, detail levels, interactive configurator.
