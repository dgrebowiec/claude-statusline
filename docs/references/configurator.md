# Configurator

`claude-statusline configure` (or plain `claude-statusline` typed in a terminal). Code:
`claude_statusline/configure.py`. Nothing is written until you save.

## Screen 1: presets

The preview, the list of presets (see `presets.md`) with `custom` below them, and what the chosen
entry shows. `custom` is your own set; there is one, and presets themselves never change. The cursor starts on the preset your settings
equal, otherwise on `custom`, so a lone `enter` never changes them. Choosing a preset keeps the look
(theme, bars, colours, separator). With other lines or another detail level a preset stays that preset; each
entry has its own.

| Key | Action |
| --- | --- |
| `↑` `↓` (`k` `j`), `1`-`5` | choose an entry |
| `←` `→` | one line or two |
| `l` | detail level, `minimal` or `normal` |
| `enter` (`w`) | save it and exit |
| `e` | edit the details of the chosen entry |
| `n` | make a custom set from the chosen preset and edit it; asks first when it would replace yours |
| `v` | preview: calm state / with warnings |
| `q`, `esc` | quit without saving; asks first when something was edited |

## Screen 2: details

The title names the entry. Changing a preset's fields, what is on which line or warnings turns it into
your custom set: the title becomes `custom, based on saver · not saved yet` and the bottom line says so
once, also when it takes the place of a custom set you had. Three pages:

- **Fields**: the fields by place: Line 1, Line 2, Below (subagent rows), Off. `space` shows or hides
  a field; the cursor follows it to its group, so a second `space` takes it back to its old place.
  `1` / `2` put a field on line 1 or 2 (a hidden one shows up there; `2` on one line makes two). `u` / `d` move
  a field along its line, and past its end to the other line. One field always stays on.
- **Layout**: lines (1 or 2), detail level (`minimal` or `normal`) and the three warnings.
- **Look**: theme, bars on or off, bar style, fill colours, colours, and the separator where it is drawn
  (theme `plain`, or a filled theme without colours).

| Key | Action |
| --- | --- |
| `tab`, `shift+tab` | next / previous page |
| `↑` `↓` (`k` `j`) | select a row |
| `space` (`x`) | show / hide, switch, next value |
| `←` `→` | previous / next value (Layout, Look) |
| `1` `2` | put the field on line 1 / 2 (Fields) |
| `u` `d` (`shift+↑` `shift+↓`) | move the field (Fields) |
| `v` | preview: calm state / with warnings |
| `r` | reset everything to the defaults |
| `enter` (`w`) | save and exit |
| `esc` | back to the presets; the edits stay |
| `q` | quit without saving; asks first when something was edited |

Shortcuts on every page: `t` next theme, `b` next bar style, `l` next detail level, `s` next separator,
`S` type your own separator, `c` colours, `f` fill colours.

Back on screen 1, the edited set is the entry `custom` ("based on saver, not saved yet"). If only the look
changed, the preset stays chosen and the other presets get the new look too.

## Drawing

Every section opens with a line across the screen (`rule()`): the preview (with the name of the set on
screen 2), the presets, the chosen preset, the pages. A setting shows all its values side by side with the current
one in reverse video (`options()`); the cursor is `▸` and a label on the accent colour. What the value under the
cursor means is told once, below the page. Keys stand out in the help lines (`key_help()`).

## Low and narrow screens

The preview is fitted to the screen's width. At 80x24 everything fits in every theme; the list on screen 2
scrolls (`▲ more`, `▼ more`). When a preview is tall (theme `boxes`, subagent rows), the blank lines and then
the lines above the presets go. Each line is cut to the screen's width. With `NO_COLOR` set the screens use only bold, dim
and reverse video.

## Text mode

When input or output is not a terminal, the same editor takes one command per line:

| Command | Action |
| --- | --- |
| `minimal`, `saver`, `quality`, `full`, `custom` | choose an entry |
| `new` | make a custom set from the chosen preset |
| `<n>`, `u<n>`, `d<n>` | show / hide field n, move it up / down (hidden fields too) |
| `line<n>` | field n to the other line |
| `rows`, `l` | lines, detail level |
| `warn<n>` | warning n on / off |
| `t`, `t<n>`, `b`, `b<n>`, `p` | theme, bar style, bars on / off |
| `c`, `f`, `s`, `r`, `v` | colours, fill colours, separator, reset, preview state |
| `w`, `q` | save and exit, quit without saving |

## Agent panel

The configurator has no settings for the agent panel (`subagentStatusLine`, ignored by Claude Code
2.1.325 and later). It saves `agent_fields` as it found them and never touches `settings.json`;
`claude-statusline config --agent-panel` and the `subagent` command work as before. A first `install` turns the panel on.

## Code

`Editor` holds the state for both modes: `loaded` (the file), `own` (the entry `custom`), `choice`, `base` and
`config` (what is previewed and saved). `variants` holds the lines and detail level of each preset. `choose()` puts a preset on top of `own`; `keep_edits()` takes edits
over into `own`. `handle_key` and `handle_line` are the two inputs, `screen(width, height)` and `show()`
the two outputs. A new setting needs a row in `rows()`, a line on its page, and a text command.
