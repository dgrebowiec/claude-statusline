# Hints and warnings

Warnings are extra segments of the status line. Each is switched on by its name in `warnings` in the
settings file (`~/.claude/claude-statusline.json`, key `"warnings": ["pace"]`); the list is empty by default,
and settings saved by older versions switch nothing on.

## pace: the limit runs out before its reset

Shows `▲ out ~14:20` in red right after the 5h or 7d field: the time the limit is used up if usage goes on
as so far. For the 7d limit only the day, `▲ out ~18.01` or `▲ out today`: over a week the pace is too rough
for an hour.

- Time = start of the window + elapsed time x 100 / `used_percentage`. Example: 52% used in 2.3 h of the
  5 h window gives 100% after 4.4 h.
- Shown only when that is at least `PACE_MIN_LEAD` (10% of the window: 30 minutes, 17 hours) before the
  reset, and at least `PACE_MIN_ELAPSED` (10%) of the window has passed; earlier the pace is too noisy.
- Nothing is shown once the limit is used up, without `resets_at` in the future, or without a usage figure.
- It assumes a constant pace; it is an estimate (`~`), not a promise.
- It shows even when the 5h or 7d field itself is off, and ranks above the fields (`pace_5h`, `pace_7d` in
  `IMPORTANCE`).

## cache: the prompt cache is about to expire

Shows `cache 1h: 4m left · 420k` (shorter: `cache 1h: 4m`) in red in place of the cache field, also when
that field is off.

- Appears `CACHE_WARN_SECONDS` before the expiry: 5 minutes for the 1h cache, 1 minute for the 5m cache.
  Any message sent before the expiry refreshes the cache and clears the warning.
- The token count is the size of the context (`total_input_tokens`). After the expiry the next message
  writes all of it to the cache again. Below `CACHE_WARN_TOKENS` (50k) that costs little: no warning.
- Minutes are rounded down; below one minute it says `<1m`.

### After the expiry

The same switch (`cache`). Shows `cache 1h expired · 420k: new session?` (shorter: `cache 1h expired · 420k`)
in red in the same place.

- Appears once the cache has expired and the context fills at least `RESTART_MIN_FILL` (50%) of the
  auto-compact window; `used_percentage` from Claude Code already counts against that window. With a
  smaller context the normal cache field stays.
- It does not suggest `/compact`, and the context field drops its own `/compact` advice: that reads the whole context once more without the cache, and only the
  messages after it get cheaper. A new session does not read the old context at all.
- The two never show together: one needs the expiry ahead, the other behind.

Both need a cache write in the transcript and a known context size; without them the normal cache field
stays.

**Refresh interval.** Both depend on the clock, but Claude Code redraws the line only after its own
events. In an idle session they appear in time only with a timer: `claude-statusline config --refresh 10`
(`install` sets 10 s). Without one, or with an interval close to a minute or longer, the 5m cache
can expire before its warning is ever drawn.

## jump: the context grew in one step

Shows `+38k in one step` (shorter: `+38k`, then hidden) in orange right after the context field.

- Growth = context of the last API call minus that of the call before it; context = new input + cache
  reads + cache writes. It covers what came in between: tool results, Claude's own answer, your message.
- Shown above `JUMP_TOKENS` (20k), until the next call. A drop after a compaction is not a jump.
- One call is written to the transcript as several entries with the same message id; they count once.
  Subagents have a context of their own and are not looked at. Exact numbers, hence no `~`.

## prompt: cost of the last message (field)

Shows `last msg ~2% of 5h` (shorter: `last msg ~2%`, then hidden): points of the 5-hour limit used
since your last message, by the session and its subagents. Off unless listed in `fields`.

- Estimate = session's share of the 5h limit (the `share` field) x weighted tokens after the message /
  weighted tokens of the session in this window. The limit's readings are too coarse to
  measure one message directly, so it is always part of the session's share, never more. The weights
  follow API prices; how Anthropic really counts the limit is not public.
- Usage reaches the limit reading with a delay, so the number can still move after the work is done. Calls
  of a subagent started earlier count too when they come after the message.
- A message is what the user sent, also while Claude was working. Tool results, background task
  notifications, meta entries, local commands (`/clear`), interruptions and compaction summaries are
  stored as `"type": "user"` too, but are skipped (`prompt_time` in `transcript.py`).
- A message older than the window counts from the window's start. Hidden until the first call after the
  message, and without a reading of the limit.

## compactions: how often the session was compacted (field)

Shows `compacted 2×` (shorter: `⟳ 2×`, then hidden), from the first compaction on. Off unless listed in `fields`.

- Counts the `{"type": "system", "subtype": "compact_boundary"}` records of the whole transcript (`is_compaction`
  in `transcript.py`). The count is kept per transcript in `index.json` next to the offset, so each run reads
  only what was appended (`_read_new` in `usage.py`); `INDEX_VERSION` 4.
- Hidden without a compaction, or when the transcript is not in the index (not touched for 7 days).

## git: branch and changed files (field)

Shows `⎇ main ±5`. Off unless listed in `fields`.

- One call, `git --no-optional-locks status --porcelain=v2 --branch`, in `workspace.current_dir` of the input
  (or `cwd`), only while the field is on (`gitstate.py`). `GIT_TIMEOUT` is 1 s; `GIT_OPTIONAL_LOCKS=0` is set too.
- Changed = modified, added, deleted, renamed, conflicted and untracked files (a new directory counts once).
- No changes: `⎇ main`. Detached HEAD: `@1a2b3c4` (start of the commit id) in place of
  the branch. Branch names over `GIT_BRANCH_MAX` (24) are cut with `…`; the last form cuts to `GIT_BRANCH_MIN` (12).
- Hidden outside a repository, without a git program, on timeout or any error; the rest of the line stays.
- Cost: the run time stayed within noise of v1.4.0 (median of 25 alternating runs on a 46 MB transcript).

## share: the session's part of the limits (field)

`session 5h ~23% (agents ~8%) · 7d ~1%`: points of each limit used by this session, at `5h 38%` 23 of those
38. `agents` is the part its subagents used, already included in the 23; also points of the 5h limit and
counted over the same window. Whole percents, below half a percent `<1%`.

- Subagents' part = session's share x weighted tokens of the files in `<session>/subagents/` / those of the
  whole session, since the window's start. An estimate, because it rests on the weights.
- The subagents' part is hidden without subagents or below half a percent.

The time of the last message is kept per transcript in `index.json` (`INDEX_VERSION` 4), so finding it
does not depend on how long ago it was. The first run after the update rebuilds the index once.

## Failing indicators

A field or warning whose builder raises an error is dropped alone (`_safe` in `render.py`); the rest of
the line is drawn as usual.

## Preview

`preview(config, width, calm=False)` draws the demo data; `calm=True` uses `DEMO_CALM_PAYLOAD`, where no
warning applies, and a cache far from its expiry. With `cache` switched on the default demo has 4 minutes
of cache left, with `jump` a step of 38k; the expired cache is not part of the demo.
