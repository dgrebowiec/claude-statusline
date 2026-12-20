import io
import json
from datetime import datetime

import pytest

from claude_statusline import cli, render as render_module
from claude_statusline import config as config_module
from claude_statusline.config import DEFAULT_FIELDS, FIELDS, LEVELS, Config, from_dict
from claude_statusline.layout import IMPORTANCE, Item, fit
from claude_statusline.render import DEMO_NOW, DEMO_PAYLOAD, DemoSources, Warn, build, preview
from claude_statusline.themes import THEME_NAMES, clip, visible_len

# What 1.4.0 wrote for a user who never touched the new settings.
OLD_FILE = {"level": "normal", "fields": list(DEFAULT_FIELDS), "theme": "plain", "bar": "auto",
            "bars": ["context", "5h", "7d"], "level_colors": True, "rows": 2, "separator": " | ",
            "colors": False, "agent_fields": ["time"]}


def _payload(context_pct):
    return {**DEMO_PAYLOAD, "context_window": {**DEMO_PAYLOAD["context_window"],
                                               "used_percentage": context_pct}}


def _widest(text):
    return max(map(visible_len, text.split("\n")))


@pytest.mark.parametrize("theme", THEME_NAMES)
@pytest.mark.parametrize("width", [1, 10, 25, 40, 60, 80, 120, 180])
def test_no_line_is_wider_than_the_terminal(theme, width):
    for level in LEVELS:
        for rows in (1, 2):
            for colors in (True, False):
                for pct in (42, 60, 96, None):
                    config = Config(theme=theme, level=level, rows=rows, colors=colors,
                                    fields=list(FIELDS))  # the subagents' rows too
                    text = build(_payload(pct), DEMO_NOW, config, DemoSources(), width)
                    assert _widest(text) <= width, (level, rows, colors, pct, text)
                    if width >= 80 and rows == 2:
                        for part in ("Opus 5.5", "5h", "7d", "worker", "Explore"):
                            assert part in text


def test_settings_from_an_older_version_keep_their_fields_and_order():
    clock = datetime.fromtimestamp(DEMO_NOW + 2400).strftime("%H:%M")
    reset = datetime.fromtimestamp(DEMO_NOW + 300_000).strftime("%d.%m %H:%M")
    config = from_dict(OLD_FILE)
    assert config.warnings == []
    first, second = preview(config).split("\n")
    assert first == ("Opus 5.5 (high) | skill: plan-tracker | [#####-----] 50% (200k/400k)"
                     f" | cache 1h until {clock} | cache read 196k, write 4k")
    assert second.startswith("5h [#######---] 72% (")
    assert second.endswith(f" | 7d [#########-] 96% ({reset})"
                           " | session 5h ~23% (agents ~8%) · 7d ~1%")
    assert preview(config, 500) == preview(config)


def test_own_field_order_is_kept_while_shrinking():
    config = Config(theme="plain", colors=False, rows=1, fields=["7d", "cache", "context", "model"])
    for width in (200, 100, 60):
        text = preview(config, width)
        places = [text.index(part) for part in ("7d", "cache", "50%", "Opus")]
        assert places == sorted(places), text


def test_fields_shrink_before_any_disappears_the_least_important_first():
    def line(width):
        items = [Item("skill", ["skill: abc", "abc", None], ""),
                 Item("context", ["context 42%", "42%"], ""),
                 Item("cacheio", ["read 118k", "r 118k", None], "")]
        return fit(items, lambda segments: "|".join(text for text, _ in segments), width)

    assert line(None) == line(32) == "skill: abc|context 42%|read 118k"
    assert line(31) == "skill: abc|context 42%|r 118k"
    assert line(28) == "abc|context 42%|r 118k"
    assert line(21) == "abc|42%|r 118k"
    assert line(13) == "abc|42%"
    assert line(6) == "42%"
    assert line(2) == "4…"
    assert line(0) == ""


def test_context_warning_survives_in_the_short_forms():
    config = Config(theme="plain", colors=False, fields=["context"])
    for width in (None, 50, 20, 11):
        assert "!!" in build(_payload(80), DEMO_NOW, config, DemoSources(), width)


def test_context_advises_compact_only_while_the_cache_is_warm():
    config = Config(theme="plain", colors=False, fields=["context"])
    assert build(_payload(80), DEMO_NOW, config, DemoSources()).endswith("!! /compact")
    assert build(_payload(80), DEMO_NOW, config, DemoSources(-60)).endswith("80% (200k/250k) !!")


def test_clip_counts_columns_and_keeps_colour_codes():
    assert clip("abcdef", 6) == "abcdef" and clip("abcdef", 4) == "abc…"
    assert clip("\033[31mabcdef\033[0m", 3) == "\033[31mab…\033[0m"
    assert visible_len("日本") == 4 and clip("日本語", 4) == "日…"


# --- warnings ---

def _warns(monkeypatch, *warns):
    monkeypatch.setattr(render_module, "WARNS", list(warns))


def _pace(f):
    return Item("pace_5h", ["▲ ~114% by reset", "▲ ~114%"], "bad")


def _expiring(f):
    return Item("cache_warning", ["cache 1h: 4m left", "cache 4m"], "bad")


def test_warnings_show_only_when_switched_on_and_needed(monkeypatch):
    _warns(monkeypatch, Warn("pace", "5h", _pace), Warn("jump", "context", lambda f: None),
           Warn("cache", "cache", _expiring, replaces=True))
    config = Config(theme="plain", colors=False)
    assert "114%" not in preview(config) and "4m left" not in preview(config)
    config.warnings = ["pace", "cache", "jump"]
    first, second = preview(config).split("\n")
    assert "| cache 1h: 4m left |" in first and "until" not in first
    assert second.split(" | ")[1] == "▲ ~114% by reset"
    for width in (80, 120, 180):
        assert _widest(preview(config, width)) <= width


def test_warning_of_a_hidden_field_shows_where_the_field_would_be(monkeypatch):
    _warns(monkeypatch, Warn("cache", "cache", _expiring, replaces=True))
    config = Config(theme="plain", colors=False, rows=1, fields=["model", "context", "5h"],
                    warnings=["cache"])
    parts = preview(config).split(" | ")
    assert parts[2] == "cache 1h: 4m left" and parts[3].startswith("5h")


def test_warnings_setting_is_parsed_and_saved(tmp_path):
    assert from_dict({"warnings": ["jump", "restart", "pace"]}).warnings == ["pace", "jump"]
    assert from_dict({"warnings": "pace"}).warnings == []
    path = config_module.save(Config(warnings=["cache"]), tmp_path / "c.json")
    assert config_module.load(path).warnings == ["cache"]


def test_every_field_has_an_importance():
    assert set(FIELDS) - {"agents"} <= set(IMPORTANCE)


# --- the width Claude Code passes ---

def test_cli_fits_the_line_to_columns(tmp_path, monkeypatch, capsys):
    path = tmp_path / "c.json"
    path.write_text(json.dumps(OLD_FILE))
    monkeypatch.setenv("CLAUDE_STATUSLINE_CONFIG", str(path))
    payload = {key: DEMO_PAYLOAD[key] for key in ("model", "effort", "context_window")}

    def run(columns):
        monkeypatch.setenv("COLUMNS", columns)
        monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(payload)))
        cli.main([])
        return capsys.readouterr().out.rstrip("\n")

    full = run("")
    assert _widest(full) > 60
    assert _widest(run("60")) <= 60
    assert run("wide") == run("0") == run("-5") == full


def test_preview_does_not_depend_on_columns(monkeypatch):
    full = preview(Config())
    monkeypatch.setenv("COLUMNS", "40")
    assert preview(Config()) == full


def _limits(five=None, seven=None):
    def window(used, left, hours):
        return None if used is None else {"used_percentage": used,
                                          "resets_at": DEMO_NOW + left * hours * 3600}
    return {"rate_limits": {"five_hour": window(*five, 5) if five else None,
                            "seven_day": window(*seven, 168) if seven else None}}


def _pace_line(payload, **kw):
    config = from_dict({"fields": ["5h", "7d"], "warnings": ["pace"], "level": "normal"})
    return build(payload, DEMO_NOW, config, DemoSources(), **kw)


def test_pace_tells_when_the_limit_runs_out():
    # 52% used in 2.3 h: the whole limit in 4.42 h, 2.12 h from now
    clock = datetime.fromtimestamp(DEMO_NOW + (2.3 / 0.52 - 2.3) * 3600).strftime("%H:%M")
    line = _pace_line(_limits(five=(52, 0.54)))
    assert f"\u25b2 out ~{clock}" in line
    assert line.index("5h") < line.index("\u25b2")


def test_pace_of_the_week_gives_the_day_only():
    out = datetime.fromtimestamp(DEMO_NOW + (84 / 0.60 - 84) * 3600)  # half of the week gone
    line = _pace_line(_limits(seven=(60, 0.5)))
    assert "\u25b2 out ~" + out.strftime("%d.%m") + " " in line and out.strftime("%d.%m %H:%M") not in line
    assert "\u25b2 out today" in _pace_line(_limits(seven=(99.9, 0.5)))  # in 5 minutes


@pytest.mark.parametrize("five", [
    (50, 0.5), (40, 0.5), (None, 0.5), (0, 0.5), (12, 0.97),
    (100, 0.5),     # used up already
    (72, 0.3),      # runs out 8 minutes before the reset
    (11, 0.897)])   # too early to tell from a point or two
def test_pace_stays_quiet(five):
    assert "\u25b2" not in _pace_line(_limits(five=five))


def test_pace_forecast_needs_a_reset_time_in_the_future():
    payload = {"rate_limits": {"five_hour": {"used_percentage": 90}}}
    assert "\u25b2" not in _pace_line(payload)
    assert "\u25b2" not in _pace_line(_limits(five=(90, -0.1)))


def test_pace_is_off_unless_switched_on():
    config = from_dict({"fields": ["5h"]})
    assert "\u25b2" not in build(_limits(five=(52, 0.54)), DEMO_NOW, config, DemoSources())


def test_preview_shows_the_calm_and_the_warned_state():
    config = from_dict({"warnings": ["pace"]})
    assert "\u25b2" in preview(config)
    assert "\u25b2" not in preview(config, calm=True)
    assert "\u25b2" not in preview(from_dict({}))


def test_a_failing_indicator_hides_only_itself(monkeypatch):
    def broken(f):
        raise ValueError("no data")
    monkeypatch.setattr(render_module, "WARNS", [Warn("pace", "5h", broken)])
    monkeypatch.setitem(render_module.BUILDERS, "effort", broken)
    config = from_dict({"fields": ["model", "effort", "5h"], "warnings": ["pace"]})
    line = build(DEMO_PAYLOAD, DEMO_NOW, config, DemoSources())
    assert "Opus" in line and "5h" in line and "effort" not in line


# --- cache warning and restart hint ---

def _cache_line(left, tier="1h", pct=60, tokens=420_000, fields=("cache",), width=None,
                warnings=("cache",)):
    config = Config(theme="plain", colors=False, fields=list(fields), warnings=list(warnings))
    payload = {"transcript_path": "demo", "context_window": {
        "used_percentage": pct, "total_input_tokens": tokens, "context_window_size": 1_000_000}}
    return build(payload, DEMO_NOW, config, DemoSources(left, tier), width)


@pytest.mark.parametrize("tier, left, clock", [
    ("1h", 300, "5m"), ("1h", 299, "4m"), ("1h", 60, "1m"), ("1h", 59, "<1m"), ("1h", 0.5, "<1m"),
    ("5m", 60, "1m"), ("5m", 30, "<1m")])
@pytest.mark.parametrize("pct, tokens, size", [(60, 420_000, "420k"), (5, 50_000, "50k")])
def test_cache_warning_counts_down_the_last_minutes(tier, left, clock, pct, tokens, size):
    assert (_cache_line(left, tier, pct, tokens)
            == f"cache {tier}: {clock} left · {size}")


def test_a_small_context_is_not_worth_a_cache_warning():
    assert _cache_line(270, pct=5, tokens=49_999).startswith("cache 1h until ")


@pytest.mark.parametrize("tier, left", [("1h", 301), ("1h", 3600), ("5m", 61), ("5m", 300)])
def test_fresh_cache_keeps_the_normal_field(tier, left):
    assert _cache_line(left, tier).startswith(f"cache {tier} until ")
    assert _cache_line(left, tier, fields=()) == ""


@pytest.mark.parametrize("tier", ["1h", "5m"])
@pytest.mark.parametrize("left", [0, -1, -7200])
def test_restart_hint_needs_an_expired_cache_and_a_big_context(tier, left):
    hint = f"cache {tier} expired \u00b7 420k: new session?"
    assert _cache_line(left, tier, pct=50) == _cache_line(left, tier, pct=96) == hint
    assert _cache_line(left, tier, pct=49) == f"cache {tier} expired"


def test_cache_hints_get_shorter_in_a_narrow_terminal():
    assert _cache_line(270, width=26) == "cache 1h: 4m left \u00b7 420k"
    assert _cache_line(270, width=12) == "cache 1h: 4m"
    assert _cache_line(-1, width=26) == "cache 1h expired \u00b7 420k"


def test_cache_hints_share_a_switch_and_show_without_the_field():
    assert _cache_line(270, fields=()) == _cache_line(270)
    assert _cache_line(-1, fields=()) == _cache_line(-1)
    assert "until" in _cache_line(270, warnings=[])
    assert _cache_line(-1, warnings=[]) == "cache 1h expired"


def test_cache_hints_without_data_leave_the_normal_field(monkeypatch):
    assert "until" in _cache_line(270, tokens=None)
    assert _cache_line(-1, tokens=None) == "cache 1h expired"
    assert _cache_line(-1, pct=None) == "cache 1h expired"
    monkeypatch.setattr(DemoSources, "cache", lambda self, transcript: None)
    assert _cache_line(270) == "cache: none"


def test_preview_shows_the_cache_warning_unless_calm():
    config = from_dict({"warnings": ["pace", "cache"]})
    assert "4m left · 200k" in preview(config)
    assert "until" in preview(config, calm=True) and "left" not in preview(config, calm=True)
