"""Command line entry point.

    claude-statusline                 in a terminal: the editor; with JSON on stdin: print the status line
    claude-statusline configure       interactive editor with a live preview
    claude-statusline config ...      set options directly (see --help)
    claude-statusline preview         print a sample line with the current settings
    claude-statusline subagent        lines for Claude Code's subagentStatusLine (JSON on stdin)
    claude-statusline install         set statusLine in ~/.claude/settings.json
    claude-statusline uninstall       remove that statusLine entry again
"""
import argparse
import json
import os
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

from . import __version__
from . import config as config_module
from . import news
from .config import FIELDS, LEVELS, ROW_COUNTS, WARNINGS, WARNING_DESCRIPTIONS, Config
from .presets import DEFAULT_PRESET, PRESETS, PRESET_NAMES, apply_preset, matching_preset
from .configure import main as run_configure
from .render import colours_enabled, DEFAULT_CACHE_DIR, DEFAULT_PROJECTS_DIR, preview, render
from .subagent import subagent_lines
from .themes import BAR_NAMES, THEME_NAMES
from .settings import (MIN_REFRESH, default_settings_path, get_agent_panel, get_refresh,
                       has_our_statusline, install,
                       set_agent_panel, set_refresh, uninstall)


def _parse_fields(value: str) -> Tuple[List[str], Optional[List[str]]]:
    """(fields in order, those after the "/": the second row; None without a "/")."""
    rows = [[name.strip() for name in row.split(",") if name.strip()] for row in value.split("/")]
    names = [name for row in rows for name in row]
    unknown = [name for name in names if name not in FIELDS]
    if unknown:
        raise argparse.ArgumentTypeError(
            f"unknown field(s): {', '.join(unknown)} (choose from {', '.join(FIELDS)})")
    if len(rows) > 2 or len(rows) == 2 and not all(rows):
        raise argparse.ArgumentTypeError('one "/" at most, with fields on both sides of it')
    return names, rows[1] if len(rows) == 2 else None


def _parse_warnings(value: str) -> List[str]:
    """Comma-separated warnings that may show up; "none" for no warnings."""
    if value.strip().lower() == "none":
        return []
    names = [name.strip() for name in value.split(",") if name.strip()]
    unknown = [name for name in names if name not in WARNINGS]
    if unknown:
        raise argparse.ArgumentTypeError(
            f"unknown warning(s): {', '.join(unknown)} (choose from {', '.join(WARNINGS)}, or none)")
    return [name for name in WARNINGS if name in names]


def _preset_help() -> str:
    return "; ".join(f"{preset.name}: {preset.description}" for preset in PRESETS)


def _parse_refresh(value: str) -> int:
    """Seconds (at least MIN_REFRESH), or 0 / "off" for event-driven updates only."""
    if value.strip().lower() in ("0", "off"):
        return 0
    try:
        seconds = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number of seconds: {value!r}")
    if seconds < MIN_REFRESH:
        raise argparse.ArgumentTypeError(f"at least {MIN_REFRESH} s, or 0/off to turn it off")
    return seconds


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="claude-statusline", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("configure", help="interactive editor with a live preview")
    sub.add_parser("preview", help="print a sample line with the current settings")
    sub.add_parser("subagent", help="share of the 5 h limit per subagent, for "
                                    "subagentStatusLine (JSON on stdin)")
    sub.add_parser("install", help="set statusLine in settings.json (keeps a backup)")
    sub.add_parser("uninstall", help="remove the statusLine entry if it is ours")

    cfg = sub.add_parser("config", help="change options without the editor")
    cfg.add_argument("--preset", choices=PRESET_NAMES, metavar="NAME",
                     help="start from a ready-made set of fields, rows, detail level and warnings (looks "
                          f"stay as they are; other options given with it win). One of: {_preset_help()}")
    cfg.add_argument("--level", choices=LEVELS, help="detail level")
    cfg.add_argument("--fields", type=_parse_fields,
                     help="comma-separated fields in display order, e.g. model,context,5h,7d; "
                          "a / starts the second row: model,context/5h,7d; "
                          f"available: {', '.join(FIELDS)}")
    cfg.add_argument("--theme", choices=THEME_NAMES,
                     help="how fields are drawn: plain text, filled blocks (blocks, slant, fade) "
                          "or coloured borders (boxes)")
    cfg.add_argument("--bar", choices=BAR_NAMES,
                     help="style of the progress bars (auto: ascii on plain, bricks on "
                          "the filled themes)")
    cfg.add_argument("--bars", choices=["on", "off"],
                     help="progress bars on context, 5h and 7d (default: on)")
    cfg.add_argument("--level-colors", choices=["on", "off"],
                     help="colour context and limits by how full they are: green below 25%%, "
                          "yellow-green below 50%%, yellow below 75%%, orange below 90%%, red above; model by "
                          "price, effort by level (default: on)")
    cfg.add_argument("--rows", type=int, choices=ROW_COUNTS,
                     help="1: everything on one row; 2: two rows. Which field goes on which: "
                          "a / in --fields, or keys 1 and 2 in the editor")
    cfg.add_argument("--warnings", type=_parse_warnings, metavar="NAMES",
                     help="comma-separated warnings that may show up, from "
                          f"{', '.join(WARNINGS)}; none: no warnings. "
                          + "; ".join(f"{name}: {text}" for name, text in WARNING_DESCRIPTIONS.items()))
    cfg.add_argument("--separator", help='text between fields (plain theme), e.g. " · "')
    cfg.add_argument("--colors", choices=["on", "off"])
    cfg.add_argument("--refresh", type=_parse_refresh, metavar="SECONDS",
                     help=f"re-run the status line every SECONDS (at least {MIN_REFRESH}) besides "
                          "Claude Code's own updates, so subagent work shows up while it "
                          "happens; 0 or off: only on Claude Code's updates. Stored as "
                          "statusLine.refreshInterval in ~/.claude/settings.json")
    cfg.add_argument("--agent-panel", choices=["on", "off"],
                     help="add each running subagent's 5 h share to its row in Claude Code's "
                          "agent panel (subagentStatusLine). Claude Code then redraws those "
                          "rows every 5 s instead of every second. Ignored by Claude Code 2.1.325 "
                          "and later; use the agents field instead")
    cfg.add_argument("--show", action="store_true", help="print the current settings as JSON")
    cfg.add_argument("--reset", action="store_true", help="restore the defaults")
    return parser


def _refresh_command(seconds: int) -> None:
    path = default_settings_path()
    try:
        set_refresh(path, seconds or None)
    except ValueError as err:
        sys.exit(f"claude-statusline: {err}")
    state = f"every {seconds} s" if seconds else "only on Claude Code's updates"
    print(f"status line refresh: {state} (saved to {path})")


def _agent_panel_command(on: bool) -> None:
    path = default_settings_path()
    try:
        set_agent_panel(path, on)
    except ValueError as err:
        sys.exit(f"claude-statusline: {err}")
    print(f"agent panel: {'on' if on else 'off'} (saved to {path})")


def _config_command(args: argparse.Namespace) -> None:
    if args.refresh is not None:
        _refresh_command(args.refresh)
    if args.agent_panel:
        _agent_panel_command(args.agent_panel == "on")
    if args.refresh is not None or args.agent_panel:
        if not any((args.preset, args.level, args.fields, args.warnings is not None,
                    args.theme, args.bar, args.bars,
                    args.level_colors, args.rows, args.separator is not None, args.colors,
                    args.reset, args.show)):
            return
    path = config_module.config_path()
    if args.reset:
        config = Config()
    else:
        config = config_module.load(path)
    changed = False
    if args.preset:
        apply_preset(config, args.preset)
        changed = True
    if args.level:
        config.level, changed = args.level, True
    if args.fields:
        (config.fields, second), changed = args.fields, True
        if second is not None:
            config.rows = 2
            for name in config.fields:
                config.put_on_line(name, 2 if name in second and name != "agents" else 1)
    if args.theme:
        config.theme, changed = args.theme, True
    if args.bar:
        config.bar, changed = args.bar, True
    if args.bars:
        config.bars, changed = args.bars == "on", True
    if args.level_colors:
        config.level_colors, changed = args.level_colors == "on", True
    if args.rows:
        config.rows, changed = args.rows, True
    if args.warnings is not None:
        config.warnings, changed = args.warnings, True
    if args.separator is not None:
        config.separator, changed = args.separator, True
    if args.colors:
        config.colors, changed = args.colors == "on", True
    if args.reset:
        changed = True
    if changed:
        saved = config_module.save(config, path)
        news.mark_seen()
        print(f"saved to {saved}")
    if args.show or not changed:
        print(json.dumps(config.to_dict(), indent=2, ensure_ascii=False))
        print(f"preset: {matching_preset(config) or 'custom'}")
        refresh = get_refresh(default_settings_path())
        print(f"refresh: every {refresh} s" if refresh else "refresh: only on Claude Code's updates")
        print(f"agent panel: {'on' if get_agent_panel(default_settings_path()) else 'off'}")


def _read_stdin() -> Dict[str, Any]:
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except ValueError:
        payload = {}
    return payload if isinstance(payload, dict) else {}


def _terminal_width() -> Optional[int]:
    """The terminal's width as Claude Code passes it in COLUMNS; None when it does not."""
    try:
        return max(int(os.environ.get("COLUMNS", "")), 0) or None
    except ValueError:
        return None


def _render_stdin() -> str:
    return render(_read_stdin(), width=_terminal_width(), notice=news.notice(time.time()))


def main(argv: Optional[List[str]] = None) -> None:
    parser = _build_parser()
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    if args.command is None:
        if sys.stdin.isatty() and sys.stdout.isatty():
            run_configure()  # typed by hand: Claude Code always pipes its JSON in
        else:
            print(_render_stdin())
    elif args.command == "configure":
        run_configure()
    elif args.command == "subagent":
        settings = config_module.load()
        for line in subagent_lines(_read_stdin(), DEFAULT_PROJECTS_DIR, DEFAULT_CACHE_DIR,
                                   colors=colours_enabled(settings), config=settings):
            print(line)
    elif args.command == "preview":
        print(preview(config_module.load()))
    elif args.command == "config":
        _config_command(args)
    elif args.command == "install":
        path = default_settings_path()
        fresh = not has_our_statusline(path) and not config_module.config_path().exists()
        backup = install(path, agent_panel=fresh)
        print(f"statusLine set in {path}")
        if fresh:  # a first install gets the default set; existing settings stay as they are
            saved = config_module.save(apply_preset(Config(), DEFAULT_PRESET))
            news.mark_seen()
            print(f"preset {DEFAULT_PRESET} saved to {saved} (change it with `claude-statusline configure`)")
        if backup:
            print(f"previous settings backed up to {backup}")
    elif args.command == "uninstall":
        path = default_settings_path()
        if uninstall(path):
            print(f"statusLine removed from {path}")
        else:
            print("nothing to remove (statusLine does not point to claude-statusline)")


if __name__ == "__main__":
    main()
