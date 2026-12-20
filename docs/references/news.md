# News after an update

Code: `claude_statusline/news.py`. State: `~/.cache/claude-statusline/news.json`.

- After an update the status line ends with a dim `✦ new in 1.5: claude-statusline configure` (shorter:
  `✦ new in 1.5`). `render(..., notice=...)` gets it from the status line command only; previews never show it.
- It takes only room that is free once the line is fitted (`extra` in `fit()`): no field gets shorter for it. The
  last line is tried first, then the one above; without room it is not shown.
- It goes away for good when the configurator is opened (saved or not) or settings are changed with
  `claude-statusline config`, and at the latest after 3 days (`SHOW_SECONDS`).
- A first `install` marks the news as seen. The configurator tells them on its first screen, once.
- It compares the installed version's `VERSION` with the last one seen. Nothing is looked up on the
  network, so it does not tell that a newer release is out.
- For a release: change `VERSION` and `TEXT` only when there is something new to set.
