# claude-statusline

A status line for Claude Code that shows what you need to decide between `/compact`,
`/clear` and carrying on:

![The status line of a new install: model, effort, context and limits on the first row, cache, session share and last message on the second](docs/images/statusline.png)

When something needs your attention, a warning shows up next to the field it belongs to:

![The same status line with warnings: the context jumped, the 7-day limit runs out today, the cache is about to expire](docs/images/warnings.png)

The same fields in the `plain` theme, on one row:

```
Opus 5.5 (high) | [#####-----] 50% (200k/400k) | 5h [###-------] 38% (10:30) | 7d [####------] 41% (18.01 20:20) | cache 1h until 09:40 | session 5h ~23% (agents ~8%) · 7d ~1% | last msg ~2% of 5h
```

It uses 0 tokens: it only reads local data and never calls the model.

### Fields

| Field | Shows |
| --- | --- |
| `model`, `effort` | model name and, when Claude Code reports it, the effort level |
| `context` | how full the context is, tokens / window. The window is the point where Claude Code compacts by itself (about 400K on 1M models, see `/autocompact`), or the model's full window with auto-compact off. From 75% `!! /compact` advises to do it yourself at a good moment |
| `5h`, `7d` | plan limits used so far and the time of their reset, from Claude Code's own data |
| `cache` | prompt cache: tier of the last write (`5m` or `1h`) and when it expires |
| `share` | estimate of this session's part of each limit, and its subagents' part of the 5-hour one: `session 5h ~23% (agents ~8%) · 7d ~1%` ([how](#how-the-session-share-is-estimated)) |
| `prompt` | `last msg ~2% of 5h`: estimate of what your last message has used, subagents included |
| `compactions` | `compacted 2×`: how often this session was compacted; hidden until the first time |
| `git` | `⎇ main ±5`: branch and number of changed files; hidden outside a repository |
| `skill` | the skill invoked last in this session, by Claude or as a `/command`; hidden until one is used |
| `cacheio` | tokens the last API call read from and wrote to the cache: `cache read 118k, write 4k` |
| `agents` | each subagent at work on a row of its own below: type, task, model, effort, context, last skill, run time |

### Warnings

They take no room until there is a reason ([thresholds](docs/references/hints.md)):

| Warning | Shows |
| --- | --- |
| `pace` | `▲ out ~14:20` (7d: the day): at the pace so far, the limit runs out well before its reset |
| `cache` | `cache 1h: 4m left · 200k`: a large context's cache is about to expire; afterwards `cache 1h expired · 420k: new session?` |
| `jump` | `+38k in one step`: the context grew by more than 20k tokens in one step |

### Colours

Context and limits are coloured by how full they are: green below 25%, yellow-green below 50%, yellow below
75%, orange below 90%, red above. Model and effort use the same scale from cheap to dear: the model by its input
price (Haiku green, Sonnet yellow, Opus orange, Fable red), the effort by level (`low` green, `medium` yellow,
`high` orange, `xhigh` red, `max` maroon). With these fill colours off (`config --level-colors off`, key `f`) each
field has one fixed colour. Set `NO_COLOR=1` to turn colours off.

## Configure

```bash
claude-statusline configure   # or just: claude-statusline
```

Typed in a terminal, plain `claude-statusline` opens the configurator too (Claude Code always pipes its JSON in, so
the status line itself is unaffected). It starts with the presets and a live preview; nothing is written until
you save.

![The configurator: live preview, the list of presets, and what the chosen one shows](docs/images/configure.png)

### Presets

| Preset | Row 1 | Row 2 |
| --- | --- | --- |
| `minimal` | model, context, 5h, 7d | (one row, short texts) |
| `saver` (new installs) | model, effort, context, 5h, 7d | cache, share, prompt |
| `quality` | model, effort, context, 5h, 7d | cache, compactions, git |
| `full` | model, effort, context, 5h, 7d | cache, share, prompt, compactions, git, skill; `agents` rows below |

All of them warn about `pace` and `cache`, all but `minimal` about `jump` too. A preset never changes the look (theme, bars,
colours, separator), and each can be on one row or two and at either detail level. `custom` is your own set.

`full`, with two subagents at work:

![The full preset: two rows and a row for each running subagent](docs/images/agents.png)

| Key | On the list of presets |
| --- | --- |
| `↑` `↓`, `1`-`5` | choose |
| `←` `→` | one row or two |
| `l` | detail level |
| `v` | preview: calm / with warnings |
| `e` | edit the details of the chosen entry |
| `n` | make a custom set from the chosen preset |
| `enter` | save and exit |
| `q`, `Esc` | quit without saving (asks again if there are unsaved changes) |

### Details

Key `e` opens three pages: Fields (what is shown and on which line), Layout (lines, detail level, warnings) and Look
(theme, bars, colours). Changing a preset's fields or warnings turns it into your custom set.

![The Fields page of the configurator: the fields grouped by line](docs/images/configure-fields.png)

| Key | Action |
| --- | --- |
| `tab` | next page |
| `↑` `↓` (`k` `j`) | select a row |
| `space` | show / hide the field, change the setting |
| `1` `2` | put the field on line 1 / 2 |
| `u` `d` (`Shift+↑` `Shift+↓`) | move the field; past the end of its line it goes to the other one |
| `←` `→` | previous / next value of a setting |
| `t`, `b`, `l`, `c`, `f` | next theme, next bar style, detail level, colours, fill colours |
| `s` / `S` | next separator / type your own |
| `r` | reset to defaults |
| `enter` | save and exit |
| `Esc` | back to the presets; the edits stay |
| `q` | quit without saving |

When the input is not a terminal (for example piped), the configurator takes one text command per line and lists
them itself ([all commands](docs/references/configurator.md#text-mode)).

### Options without the configurator

```bash
claude-statusline config --preset quality               # a ready-made set
claude-statusline config --preset full --rows 1         # other options win over the preset
claude-statusline config --fields model,context/5h,7d   # the slash starts row 2
claude-statusline config --rows 1            # everything on one row; 2: two rows
claude-statusline config --level minimal     # short texts, no bars or reset times; or normal
claude-statusline config --warnings pace,cache   # or none
claude-statusline config --theme plain --separator " · "
claude-statusline config --bars off          # no progress bars on context, 5h and 7d
claude-statusline config --level-colors off  # one colour per field instead of green to red
claude-statusline config --colors off
claude-statusline config --refresh 5         # re-run every 5 s (at least 3); 0 or off: events only
claude-statusline config --agent-panel on    # agent rows in Claude Code < 2.1.325; off: remove
claude-statusline config --show              # print current settings
claude-statusline config --reset             # back to the built-in defaults (not a preset)
claude-statusline preview                    # print a sample line with the current settings
```

Settings are stored in `~/.claude/claude-statusline.json` (override with the `CLAUDE_STATUSLINE_CONFIG`
environment variable). The order in `fields` is the order on the line, and `line2` lists the fields of the second row.
Settings saved before version 1.5 keep their fields, with the plan limits on the second row and no warnings.

On a narrow terminal a row that does not fit gets shorter: first its fields switch to shorter forms,
then the least important ones disappear ([details](docs/references/layout.md)).

### Themes

A theme sets how the fields are drawn (`--theme`, or the Look page of `configure`):

![The five themes](docs/images/themes.png)

| Theme | Look |
| --- | --- |
| `plain` | coloured text, fields split by the separator |
| `blocks` | each field a filled block, gaps between them |
| `slant` (default) | filled blocks joined by slanted edges ◤ |
| `fade` | filled blocks fading into each other ▓▒░ |
| `boxes` | coloured frame `╭─╮ │ │ ╰─╯` around each field: three rows |

Filled themes colour the block by state: context and limits at the same five fill levels as the
text, model and effort in blocks of their own by price and level (two neighbours of the same colour get a
thin `│` between them), cache blue (`1h`), magenta (`5m`) or grey (expired). The shapes are
standard Unicode characters, so no Nerd Font is needed.
Context and the `5h` / `7d` limits fill up towards a limit, so each shows a progress bar
(`--bars off` turns them off; the `minimal` level shows none). All bars share one style (`--bar`, key `b`):

| Bar | Look |
| --- | --- |
| `auto` (default) | `ascii` on `plain` / `boxes`, `bricks` on the filled themes |
| `ascii` | `[####------]` |
| `bricks` | `▮▮▮▮▯▯▯▯▯▯` |
| `dots` | `●●●●○○○○○○` |
| `blocks` | `████░░░░░░` |
| `line` | `━━━━╌╌╌╌╌╌` |

The separator is used by `plain` only. With colours off the filled themes fall back to `plain`.

### Agent panel

> **Claude Code 2.1.325 and later no longer support custom agent rows:** the
> `subagentStatusLine` setting is deprecated and has no effect, the rows below the prompt always
> look the default way. To see each running agent (type, task, model, effort, context, last skill, run
> time) turn on the `agents` field instead: on the Fields page of `claude-statusline configure`, with
> `config --preset full`, or in `--fields`. Each agent then gets a row of its own below the status line.

Turned on by a first `install`; otherwise `claude-statusline config --agent-panel on` sets Claude Code's
`subagentStatusLine` to `claude-statusline subagent` (`off` removes it; a `subagentStatusLine`
of another tool is never touched). While subagents are listed below the prompt, the row of each
running subagent then ends with its run time, tokens, model, effort, last skill, cache and share of the 5-hour
limit so far, in points of the whole limit: at `5h 50%`, `~4.8%` means 4.8 of those 50 points. In the `plain` theme:

```
explorer  Mapping the config module           6m 15s · ↓ 59.3k tokens · Sonnet 5.5 (medium) · skill: plan-tracker · cache 5m until 09:03:20 · 5h ~4.8%
```

`agent_fields` in the settings file chooses and orders these parts (`time`, `tokens`, `model`, `effort`, `skill`,
`cache`, `share`); the rows follow the theme, except `boxes`, which they draw as `plain`.

Claude Code replaces the whole row with what the command returns, so the command redraws the
name, description, run time and tokens the way Claude Code does and adds the share; finished
subagents keep Claude Code's own row. The cost: Claude Code runs the command every 5 s (fixed,
not configurable), so those rows, run time included, update every 5 s instead of every second. That command gets no limit data from Claude Code, so it uses the last reading the
status line logged; it shows nothing until the status line has run once in the current window.

### Refresh interval

Claude Code re-runs the status line after its own updates (a response of the main thread and
similar events). While a subagent works, the main thread waits, so without a timer the line
stands still. `install` therefore sets `refreshInterval` to 10 s in the `statusLine` block of
`~/.claude/settings.json`; change it with `claude-statusline config --refresh SECONDS`
(at least 3 s; `0` or `off` turns the timer off).

What a timed refresh updates while a subagent works:

| Field | Changes? | Why |
|---|---|---|
| `5h`, `7d` | yes | Claude Code takes them from the last API response, subagent calls included |
| `share`, `prompt`, `agents` | yes | they read the subagent transcripts from disk |
| `git` | yes | it asks git on every run |
| `context`, `cache`, `cacheio` | no | they describe the main thread only |

Each run also logs the current limit reading (see
[How the session share is estimated](#how-the-session-share-is-estimated)): the more often it
runs, the shorter the spans each rise is split over. A run takes about 0.2 s, so 10 s costs
about 2% of one CPU core per open session.

`cacheio` shows what the last API call did with the prompt cache: `read` is tokens served from
(a cache hit), `write` is tokens newly stored in it. `minimal` shows `r 118k w 4k`. It reads the same transcript as `cache`, so it shows `cache i/o: none` until
the first call of the session.

It shows only the last call, not the whole session. Each call re-reads the context from the cache,
so summing all calls would count the same context many times over. For the whole session's cache
reads and writes, see the report of [claude-token-report](https://github.com/dgrebowiec/claude-token-report).

## Install

Works on Linux, macOS and Windows. Requires Python 3.9+ and no other packages.

**As a command** (recommended), with [pipx](https://pipx.pypa.io) or [uv](https://docs.astral.sh/uv/):

```bash
pipx install git+https://github.com/dgrebowiec/claude-statusline
# or: uv tool install git+https://github.com/dgrebowiec/claude-statusline
claude-statusline install
```

`install` sets `statusLine` in `~/.claude/settings.json` (with a 10 s
[refresh interval](#refresh-interval), or the one you already had) and keeps a backup of the
file. A first install turns on the [agent panel](#agent-panel) too.
Restart Claude Code or send a message to see it.

Try it once without installing: `uvx --from git+https://github.com/dgrebowiec/claude-statusline claude-statusline preview`

**Or just clone it**, and run it from the clone:

```bash
git clone https://github.com/dgrebowiec/claude-statusline.git
cd claude-statusline
python3 -m claude_statusline preview
```

With a clone, set `statusLine.command` in `~/.claude/settings.json` to
`PYTHONPATH=/path/to/claude-statusline python3 -m claude_statusline` by hand: Claude Code does not run it
from the clone's directory.

## Update

With pipx or uv:

```bash
pipx upgrade claude-statusline        # or: uv tool upgrade claude-statusline
claude-statusline --version           # shows the installed version
```

The `statusLine` entry in `settings.json` does not change on upgrade, so there is no need to run
`install` again. Restart Claude Code or send a message to see the new version.

When an update brings something new to set, the line ends with a dim `✦ new in 1.5: claude-statusline configure`,
if there is room for it. It goes away once you open the configurator or change a setting with `config`, and after 3
days at the latest. It only compares the installed version with the last one you saw; nothing is looked up online.

With a clone, update it with `git pull` in the clone's directory.

## Uninstall

1. Remove the status line from Claude Code's settings:

   ```bash
   claude-statusline uninstall
   ```

   This deletes the `statusLine` and `subagentStatusLine` entries when they point to this tool, and keeps a
   backup of `settings.json`. If you want the previous status line back, copy the most recent
   `~/.claude/settings.json.bak-*` over `settings.json`.

2. Remove the program:

   ```bash
   pipx uninstall claude-statusline
   # or: uv tool uninstall claude-statusline
   ```

3. Optional: delete the cache of window totals and your settings:

   ```bash
   rm -rf ~/.cache/claude-statusline ~/.claude/claude-statusline.json
   ```

Restart Claude Code (or send a message) after uninstalling so the change takes effect.

## How the session share is estimated

Anthropic does not publish how subscription limits are counted. The estimate uses the same
relative weights as [claude-token-report](https://github.com/dgrebowiec/claude-token-report):

- input 1, cache read by the model's price (0.1 on Opus 5, 0.05 on Opus 5.5), cache write 1.25 (5 min) or 2 (1 h), output 5,
- multiplied by the model's price relative to Opus 5 (e.g. Sonnet 5.5 is 0.4).

A fixed ratio of weighted tokens to limit percent does not hold: in one 5-hour window, 1M
weighted tokens took 14 points early on and 18 points an hour later. So the statusline splits
each rise of the limit separately:

- Every run logs Claude Code's reading of the limit (`used_percentage`, 0.1% steps) to
  `~/.cache/claude-statusline/samples.jsonl`, shared by all sessions; only rises and new windows
  are logged, so stale readings of an idle session are skipped.
- Between two readings the limit rose by Δ%. Each session gets
  `Δ% * its weighted tokens in that span / all weighted tokens in that span`.
- The session share is the sum over the window. Weights now only decide how one short rise is
  split between sessions working at the same time, and the shares of all sessions add up to
  the limit.
- Before the first reading of a window (e.g. right after installing), the share is
  `used% * session_weighted_tokens / window_weighted_tokens` over that part.
- A rise in a span without local calls is split like the span before it: usually a reading
  arrived late (an idle session logged an old value first). Usage on another machine or in the
  web app is therefore counted to the local sessions working at that time.

Both totals count usage since the window started (`reset time - 5 h` or `- 7 d`), not the last
5 h or 7 d: usage of the previous window would otherwise inflate the window total.
Only local transcripts in `~/.claude/projects` are counted, including subagents of the session.
Calls of the last 7 days are kept in an index
(`~/.cache/claude-statusline/index.json`); each run reads only lines added to transcripts since
the previous run, so the totals are always current and a run takes about 0.2 s. Only the first run, which builds the
index, can take several seconds.

## Limits

- Without a [refresh interval](#refresh-interval) the line updates only on Claude Code's own
  events, so it stands still while subagents work.
- Cache expiry is estimated from the last cache write or read in the transcript; the server may
  differ slightly.
- `cacheio` counts only the last call of the main transcript; subagent calls are not included.
- Reset times and limit percentages come from Claude Code; they are not shown when Claude Code
  does not send them (e.g. with an API key).

## Development

```bash
pip install -e .[test]
pytest
```

## License

[MIT](LICENSE)
