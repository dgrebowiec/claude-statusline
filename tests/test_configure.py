"""The configurator's two screens: presets first, then the details."""
import json
import re

import pytest

from claude_statusline import config as config_module
from claude_statusline.config import (FIELD_DESCRIPTIONS, FIELDS, WARNING_DESCRIPTIONS, WARNINGS, Config,
                                      from_dict)
from claude_statusline.configure import CHOICES, TABS, Editor, run
from claude_statusline.presets import PRESET_NAMES, matching_preset, preset_config
from claude_statusline.render import preview
from claude_statusline.themes import THEME_NAMES, visible_len

OWN = {"fields": ["7d", "model"], "rows": 1, "theme": "plain", "level": "minimal",
       "warnings": ["jump"]}


def _plain(lines):
    return re.sub(r"\033\[[0-9;]*m", "", "\n".join(lines))


def _press(editor, *keys):
    result = None
    for key in keys:
        result = editor.handle_key(key, lambda prompt: "")
    return result


# --- choosing a preset ---

def test_own_settings_start_on_custom_and_enter_keeps_them():
    editor = Editor(from_dict(OWN))
    assert editor.choice == "custom" and _press(editor, "enter") == "save"
    assert editor.config == from_dict(OWN)


@pytest.mark.parametrize("name", PRESET_NAMES)
def test_settings_equal_to_a_preset_start_on_it(name):
    editor = Editor(preset_config(name))
    assert editor.choice == name and _press(editor, "enter") == "save"
    assert editor.config == preset_config(name)


@pytest.mark.parametrize("number,name", enumerate(PRESET_NAMES, 1))
def test_a_digit_and_enter_save_a_preset_and_keep_the_look(number, name):
    editor = Editor(from_dict(OWN))
    assert _press(editor, str(number), "enter") == "save"
    assert matching_preset(editor.config) == name
    assert editor.config.theme == "plain"


def test_arrows_go_through_the_list_and_back_to_the_own_settings():
    editor = Editor(from_dict(OWN))
    seen = []
    for _ in CHOICES:
        _press(editor, "down")
        seen.append(editor.choice)
    assert seen == list(CHOICES)
    assert editor.config == from_dict(OWN)
    _press(editor, "up")
    assert editor.choice == "full" and _press(editor, "q") == "quit"  # only looked: no question


def test_screen_lists_the_presets_and_the_contents_of_the_chosen_one():
    editor = Editor(from_dict(OWN))
    _press(editor, "2")
    screen = _plain(editor.screen(80, 23))
    assert all(name in screen for name in CHOICES) and "recommended" in screen
    assert "Line 1    model, effort, context, 5h, 7d" in screen
    assert "Line 2    cache, session share, last message" in screen
    assert "Warnings  pace, cache, jump" in screen


def test_v_switches_the_preview_between_calm_and_warnings():
    editor = Editor(preset_config("saver"))
    assert "▲" in "\n".join(editor.screen(120))
    _press(editor, "v")
    assert "▲" not in "\n".join(editor.screen(120)) and not editor.dirty


# --- details ---

def test_title_tells_when_a_preset_turns_into_a_custom_set():
    editor = Editor(preset_config("saver"))
    _press(editor, "e")
    assert editor.view == "details" and editor.title == "saver"
    _press(editor, "space")
    assert editor.title == "custom, based on saver · not saved yet"
    assert editor.title in editor.screen(80)[0]
    assert editor.message == "now a custom set based on saver"
    _press(editor, "down")
    assert editor.message == ""  # said once
    _press(editor, "up", "space")
    assert editor.title == "saver" and not editor.dirty
    _press(editor, "t")
    assert editor.title == "saver · not saved yet"  # a new look is no custom set


def test_n_makes_a_custom_set_from_a_preset():
    editor = Editor(preset_config("saver"))
    assert "none yet: press n on a preset" in "\n".join(editor.screen(80))
    _press(editor, "3", "n")
    assert (editor.view, editor.title) == ("details", "custom, based on quality · not saved yet")
    _press(editor, "esc")  # unedited, it stays the custom entry
    assert editor.choice == "custom" and matching_preset(editor.config) == "quality"
    assert "your own set, based on quality, not saved yet" in "\n".join(editor.screen(80))


def test_n_asks_before_it_replaces_a_custom_set():
    editor = Editor(from_dict(OWN))
    _press(editor, "2", "n")
    assert editor.view == "presets" and "replaces your custom set" in editor.message
    _press(editor, "v", "n")
    assert editor.view == "presets"  # another key in between: it asks again
    _press(editor, "5")
    assert editor.config == from_dict(OWN)
    _press(editor, "2", "n", "n")
    assert (editor.view, editor.choice, editor.base) == ("details", "custom", "saver")
    assert editor.config.theme == "plain"  # the look stays


def test_editing_a_preset_tells_that_it_takes_the_place_of_the_custom_set():
    editor = Editor(from_dict(OWN))
    _press(editor, "2", "e", "space")
    assert editor.message == "now a custom set based on saver, in place of the one you had"


def test_text_mode_makes_a_custom_set():
    editor = Editor(preset_config("saver"))
    editor.handle_line("minimal", input)
    editor.handle_line("new", input)
    assert (editor.choice, editor.base, editor.message) == ("custom", "minimal", "")


def test_edits_survive_going_back_and_looking_at_presets():
    editor = Editor(from_dict(OWN))
    _press(editor, "2", "e", "space", "esc")  # saver without the model field
    assert (editor.view, editor.choice) == ("presets", "custom")
    edited = list(editor.config.fields)
    assert "model" not in edited and "effort" in edited
    assert "not saved yet" in "\n".join(editor.screen(80))
    _press(editor, "3")
    assert matching_preset(editor.config) == "quality"
    _press(editor, "5")
    assert editor.config.fields == edited
    assert _press(editor, "q") is None and _press(editor, "q") == "quit"


def test_a_new_look_goes_with_every_preset_and_leaves_the_own_fields():
    editor = Editor(from_dict(OWN))
    _press(editor, "2", "e", "t", "esc")
    assert editor.choice == "saver" and editor.config.theme == "blocks"
    _press(editor, "5")
    assert (editor.config.theme, editor.config.fields) == ("blocks", ["7d", "model"])


def test_going_back_without_edits_changes_nothing():
    editor = Editor(from_dict(OWN))
    _press(editor, "1", "e", "tab", "tab", "tab", "esc")
    assert editor.choice == "minimal" and not editor.dirty
    _press(editor, "5")
    assert editor.config == from_dict(OWN)


def test_every_setting_has_a_row_and_changes():
    """All settings but the agent panel's fields can be changed on the details screen."""
    changed = set()
    for tab in TABS:
        for index in range(len(Editor(Config(theme="plain")).rows(tab))):
            editor = Editor(Config(theme="plain"), view="details")
            editor.tab, editor.cursor = tab, index
            _press(editor, "space")
            before, after = Config(theme="plain").to_dict(), editor.config.to_dict()
            difference = {key for key in after if after[key] != before[key]}
            assert len(difference) == 1, (tab, index)
            changed |= difference
    assert changed == set(Config().to_dict()) - {"agent_fields", "line2"}  # line2: keys 1 and 2


# --- lines ---

def _lines(editor):
    return dict(editor.groups())


def test_keys_1_and_2_put_a_field_on_a_line():
    editor = Editor(preset_config("saver"), view="details")
    editor.goto("field", "cache")
    _press(editor, "1")
    assert "cache" in _lines(editor)["Line 1"] and editor.current() == ("field", "cache")
    assert editor.entry == "custom"
    first = preview(editor.config).split("\n")[0]
    assert "cache" in first
    _press(editor, "2")
    assert editor.entry == "saver" and not editor.dirty  # back where it was
    editor.goto("field", "git")  # hidden: it shows up on the chosen line
    _press(editor, "1")
    assert "git" in _lines(editor)["Line 1"]


def test_key_2_on_one_line_makes_two():
    editor = Editor(Config(rows=1, fields=["model", "context", "agents"], line2=[]), view="details")
    _press(editor, "1")
    assert editor.config.rows == 1 and "already" in editor.message
    _press(editor, "2")
    assert editor.config.rows == 2 and _lines(editor)["Line 2"] == ["model"]
    editor.goto("field", "agents")
    _press(editor, "2")
    assert _lines(editor)["Below"] == ["agents"] and "always" in editor.message


def test_a_line_can_be_emptied_and_filled_again():
    editor = Editor(Config(rows=2, fields=["model", "5h"], line2=["5h"]), view="details")
    _press(editor, "d")
    assert _lines(editor)["Line 2"] == ["model", "5h"] and "Line 1" not in _lines(editor)
    _press(editor, "u")
    assert _lines(editor)["Line 1"] == ["model"]


@pytest.mark.parametrize("name", PRESET_NAMES)
def test_a_preset_on_one_line_or_two_is_still_that_preset(name):
    editor = Editor(from_dict(OWN))
    editor.choose(name)
    rows = editor.config.rows
    _press(editor, "right")
    assert editor.config.rows == 3 - rows and editor.entry == name and editor.dirty
    assert len(preview(Config(**{**vars(editor.config), "fields": [
        f for f in editor.config.fields if f != "agents"], "theme": "plain"})).split("\n")) == 3 - rows
    _press(editor, "5")
    assert editor.config == from_dict(OWN)
    editor.choose(name)
    assert editor.config.rows == 3 - rows  # each preset remembers its own number
    again = Editor(from_dict(editor.config.to_dict()))
    assert (again.choice, again.config.rows, again.dirty) == (name, 3 - rows, False)
    _press(again, "left")
    assert again.dirty


@pytest.mark.parametrize("name", PRESET_NAMES)
def test_l_changes_the_detail_level_of_a_preset_and_keeps_it(name):
    editor = Editor(from_dict(OWN))
    editor.choose(name)
    before = editor.config.level
    _press(editor, "l")
    after = editor.config.level
    assert after != before and editor.entry == name and editor.dirty
    assert f"\033[7m {after} \033[0m" in "\n".join(editor.screen(80, 23))
    _press(editor, "5")
    assert editor.config == from_dict(OWN)
    _press(editor, "l")
    assert editor.config.level == "normal" and editor.choice == "custom"  # works there as well
    editor.choose(name)
    assert editor.config.level == after  # each entry has its own
    again = Editor(from_dict(editor.config.to_dict()))
    assert (again.choice, again.config.level, again.dirty) == (name, after, False)


def test_text_mode_moves_a_field_to_the_other_line():
    editor = Editor(preset_config("saver"))
    number = editor.order.index("cache") + 1
    editor.handle_line(f"line{number}", input)
    assert "cache" in _lines(editor)["Line 1"]


def test_reset_restores_the_defaults_but_not_the_agent_panel():
    editor = Editor(from_dict({**OWN, "bars": False, "agent_fields": ["share"]}), view="details")
    _press(editor, "r")
    assert editor.config == Config(agent_fields=["share"])


# --- screen size ---

@pytest.mark.parametrize("theme", THEME_NAMES)
@pytest.mark.parametrize("no_color", [False, True])
def test_everything_fits_80x24(theme, no_color, monkeypatch):
    if no_color:
        monkeypatch.setenv("NO_COLOR", "1")
    else:
        monkeypatch.delenv("NO_COLOR", raising=False)
    for calm in (False, True):
        for choice in CHOICES:
            start = Config(theme=theme, warnings=list(WARNINGS), fields=preset_config("full").fields[1:])  # the longest list of names
            editor = Editor(start)
            editor.calm = calm
            editor.choose(choice)
            lines = editor.screen(80, 23)
            text = "\n".join(lines)
            assert len(lines) <= 23 and max(map(visible_len, lines)) <= 80
            assert "…" not in text.split(" minimal ")[1]
            assert all(name in text for name in CHOICES) and "q quit" in _plain(lines[-1:])
            assert "   Warnings  " in _plain(lines) and "   Line 1  " in _plain(lines)
            whole = preview(editor.config, 78, calm).split("\n")
            assert all("  " + row in lines for row in whole)  # the preview is not cut
            _press(editor, "e")
            for tab in TABS:
                for index in range(len(editor.rows(tab))):
                    editor.tab, editor.cursor = tab, index
                    lines = editor.screen(80, 23)
                    assert len(lines) <= 23 and max(map(visible_len, lines)) <= 80
                    body = lines[next(i for i, l in enumerate(lines) if "next page" in l):]
                    assert "▸" in "\n".join(body) and "…" not in "\n".join(body)
            if no_color:
                assert "\033[3" not in "\n".join(lines)


def test_low_and_narrow_screens_do_not_overflow():
    for view in ("presets", "details"):
        editor = Editor(Config(theme="boxes"), view=view)
        for width, height in ((40, 12), (20, 12), (80, 10), (80, 5)):
            lines = editor.screen(width, height)
            assert len(lines) <= height and max(map(visible_len, lines)) <= width


# --- saving ---

def test_saving_leaves_the_agent_panel_alone(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    settings = tmp_path / ".claude" / "settings.json"
    settings.parent.mkdir()
    settings.write_text('{"subagentStatusLine": {"type": "command", "command": "x subagent"}}')
    before = settings.read_text()
    path = tmp_path / "c.json"
    path.write_text(json.dumps({**OWN, "agent_fields": ["share", "time"]}))
    answers = iter(["saver", "w"])
    assert run(path, ask=lambda prompt: next(answers), out=lambda s: None) == path
    saved = config_module.load(path)
    assert matching_preset(saved) == "saver" and saved.agent_fields == ["share", "time"]
    assert settings.read_text() == before


def test_quitting_leaves_the_file_byte_for_byte(tmp_path):
    path = tmp_path / "c.json"
    path.write_text(json.dumps(OWN))
    answers = iter(["full", "t", "1", "q"])
    assert run(path, ask=lambda prompt: next(answers), out=lambda s: None) is None
    assert path.read_text() == json.dumps(OWN)


def test_text_mode_sets_layout_warnings_and_goes_back_to_custom():
    editor = Editor(from_dict(OWN))
    for command in ("p", "l", "warn1", "rows", "v"):
        assert editor.handle_line(command, input) is None and editor.message == ""
    config = editor.config
    assert (config.bars, config.level, config.rows) == (False, "normal", 2)
    assert config.warnings == ["pace", "jump"] and editor.calm
    editor.handle_line("full", input)
    assert matching_preset(editor.config) == "full"
    editor.handle_line("custom", input)
    assert editor.config.warnings == ["pace", "jump"] and editor.config.fields == ["7d", "model"]
    editor.handle_line("a", input)
    assert "unknown command" in editor.message  # the old agent panel switch
    editor.handle_line("99", input)
    assert editor.message == "no field 99"


def test_every_field_and_warning_has_a_description_that_fits():
    assert set(FIELD_DESCRIPTIONS) == set(FIELDS) and set(WARNING_DESCRIPTIONS) == set(WARNINGS)
    for text in (*FIELD_DESCRIPTIONS.values(), *WARNING_DESCRIPTIONS.values()):
        assert visible_len(text) <= 62, text
