"""Where the tokens go: the last message, a jump of the context, subagents."""
import json
from datetime import datetime, timezone

import pytest

from claude_statusline.cache import context_growth
from claude_statusline.config import Config, from_dict
from claude_statusline.render import DEMO_NOW, DemoSources, Sources, build, fmt_points, preview
from claude_statusline.transcript import prompt_time

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc).timestamp()
RESET = NOW + 3600  # the 5h window began four hours ago


def _stamp(ago):
    return datetime.fromtimestamp(NOW - ago, timezone.utc).isoformat().replace("+00:00", "Z")


def _call(key, ago, tokens, **usage):
    """One API call of `tokens` weighted tokens (Opus input counts one to one)."""
    return {"type": "assistant", "timestamp": _stamp(ago), "message": {
        "id": key, "model": "claude-opus-5", "usage": {"input_tokens": tokens, **usage}}}


def _user(ago, content="Do it", **extra):
    return {"type": "user", "timestamp": _stamp(ago), "message": {"role": "user", "content": content},
            **extra}


def _tool_result(ago):
    return _user(ago, [{"type": "tool_result", "tool_use_id": "t1", "content": "ok"}], toolUseResult={})


def _write(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    return str(path)


def _line(tmp_path, used=40, resets_at=RESET, width=None, **config):
    payload = {"transcript_path": str(tmp_path / "p" / "s1.jsonl"),
               "rate_limits": {"five_hour": {"used_percentage": used, "resets_at": resets_at}}}
    settings = Config(**{"theme": "plain", "colors": False, "fields": ["prompt"], **config})
    return build(payload, NOW, settings, Sources(tmp_path / "p", tmp_path / "cache"), width)


@pytest.fixture
def session(tmp_path):
    """1000 tokens before the last message; 300 + 100 (subagent) after it. 200 of another session.

    The session used 1400 of 1600, so 35 of 40 points; the last message 400 of 1400, so 10.
    """
    _write(tmp_path / "p" / "s1.jsonl", [
        _user(3000), _call("a", 2900, 500), _user(1000), _call("b", 900, 300), _call("b", 899, 300),
        _tool_result(800),
        _user(700, "<task-notification>done", origin={"kind": "task-notification"})])
    _write(tmp_path / "p" / "s1" / "subagents" / "agent-x.jsonl", [
        _user(2000, isSidechain=True), _call("x", 1900, 500), _call("y", 500, 100),
        _call("b", 900, 300)])  # a copy of the main session's call
    _write(tmp_path / "p" / "s2.jsonl", [_user(100), _call("z", 90, 200)])
    return tmp_path


def test_last_prompt_counts_subagents_and_repeated_entries_once(session):
    assert _line(session) == "last msg ~10% of 5h"
    assert _line(session, level="minimal") == "last msg ~10%"
    assert _line(session, width=15) == "last msg ~10%"


def test_a_new_prompt_starts_the_count_again(session):
    _line(session)  # the index is on disk now; only the added lines are read
    main = session / "p" / "s1.jsonl"
    with open(main, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(_user(50, "Next")) + "\n")
    assert _line(session) == ""  # nothing spent on it yet
    with open(main, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(_call("c", 40, 400)) + "\n")
    # the session: 1800 of 2000 -> 36 points; the new message 400 of 1800
    assert _line(session) == "last msg ~8% of 5h"


def test_prompt_counts_only_the_current_window(session):
    # window since 950 s ago: b, y and z; the session has 400 of 600 tokens, all after the message
    assert _line(session, used=30, resets_at=NOW + 5 * 3600 - 950) == "last msg ~20% of 5h"


def test_prompt_is_hidden_without_data(session, tmp_path):
    assert _line(session, used=None) == ""
    _write(tmp_path / "p" / "s1.jsonl", [_call("a", 100, 500)])
    assert _line(tmp_path) == ""


def _is_prompt(record):
    return prompt_time(json.dumps(record)) is not None


def test_what_counts_as_a_prompt():
    human = {"origin": {"kind": "human"}}
    queued = {"type": "attachment", "timestamp": _stamp(1), "attachment": {
        "type": "queued_command", "commandMode": "prompt", "prompt": "Also this", **human}}
    assert prompt_time(json.dumps(_user(60))) == NOW - 60
    assert _is_prompt(_user(1, **human))
    assert _is_prompt(_user(1, [{"type": "image"}, {"type": "text", "text": "Look"}]))
    assert _is_prompt(_user(1, "<command-message>release</command-message>"))
    assert _is_prompt(_user(1, 'Why is "toolUseResult" here?'))
    assert _is_prompt(queued)


@pytest.mark.parametrize("record", [
    _tool_result(1),
    _user(1, [{"type": "tool_result", "tool_use_id": "t1", "content": "ok"}]),
    _user(1, isMeta=True),
    _user(1, isSidechain=True),
    _user(1, "This session is being continued", isCompactSummary=True),
    _user(1, "done", origin={"kind": "task-notification"}),
    _user(1, "<task-notification>done"),
    _user(1, "<system-reminder>date"),
    _user(1, "<command-name>/clear</command-name>"),
    _user(1, "<local-command-stdout>ok"),
    _user(1, [{"type": "text", "text": "[Request interrupted by user]"}]),
    {"type": "attachment", "timestamp": _stamp(1), "attachment": {
        "type": "queued_command", "commandMode": "task-notification", "prompt": "done"}},
    _call("a", 1, 5),
    {"type": "user", "message": None},
    {"type": "user", "timestamp": _stamp(1), "message": {"content": None}},
])
def test_what_does_not_count_as_a_prompt(record):
    assert not _is_prompt(record)


# --- jump ---

def _jump_line(tmp_path, *sizes, **config):
    calls = [_call(f"m{i}", 100 - i, 10, cache_read_input_tokens=size - 10)
             for i, size in enumerate(sizes)]
    _write(tmp_path / "p" / "s1.jsonl", [r for c in calls for r in (c, c, _tool_result(1))])
    return _line(tmp_path, **{"fields": [], "warnings": ["jump"], **config})


def test_jump_shows_a_big_step(tmp_path):
    assert _jump_line(tmp_path, 10_000, 50_000, 88_000) == "+38k in one step"
    assert _jump_line(tmp_path, 10_000, 50_000, 88_000, width=10) == "+38k"


@pytest.mark.parametrize("sizes", [(50_000, 70_000), (400_000, 40_000), (88_000,), ()])
def test_no_jump_for_a_small_step_a_compaction_or_a_first_call(tmp_path, sizes):
    assert _jump_line(tmp_path, *sizes) == ""


def test_jump_is_off_unless_switched_on(tmp_path):
    assert _jump_line(tmp_path, 10_000, 88_000, warnings=[]) == ""


def test_context_growth_is_negative_after_a_compaction(tmp_path):
    path = _write(tmp_path / "t.jsonl", [_call("a", 2, 400_000), _call("b", 1, 40_000)])
    assert context_growth(path) == -360_000


def test_jump_follows_the_context_field():
    config = from_dict({"fields": ["context", "model"], "warnings": ["jump"], "theme": "plain",
                        "colors": False})
    assert preview(config).index("50%") < preview(config).index("+38k in one step") \
        < preview(config).index("Opus")
    assert "in one step" not in preview(config, calm=True)


# --- subagents' part of the session ---

def test_share_names_the_subagents_part(session):
    # subagent: 600 of the session's 1400 tokens, so 15 of its 35 points
    assert _line(session, fields=["share"]) == "session 5h ~35% (agents ~15%)"
    assert _line(session, fields=["share"], width=20) == "session 5h ~35%"
    assert _line(session, fields=["share"], level="minimal") == "session 5h ~35%"
    assert _line(session, fields=["share"], used=None) == ""


def test_the_subagents_part_counts_the_window_of_the_limit_only(session):
    # window since 950 s ago: b (300, the main session's), y (100, the subagent's) and z (200)
    assert _line(session, fields=["share"], used=30, resets_at=NOW + 5 * 3600 - 950) \
        == "session 5h ~20% (agents ~5%)"


def test_share_without_subagents_or_with_a_failure_still_shows(session, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(Sources, "agents_share", lambda *args: 1 / 0)
        assert _line(session, fields=["share"]) == "session 5h ~35%"
    (session / "p" / "s1" / "subagents" / "agent-x.jsonl").unlink()
    assert "agents" not in _line(session, fields=["share"])


def test_parts_of_a_limit_are_whole_percents():
    assert [fmt_points(p) for p in (0, 0.3, 0.6, 23.2)] == ["~0%", "<1%", "~1%", "~23%"]


def test_old_settings_show_none_of_it():
    text = build({"transcript_path": "demo"}, DEMO_NOW, from_dict({"theme": "plain"}),
                 DemoSources(growth=90_000))
    assert not any(part in text for part in ("last msg", "one step"))
