import json

import pytest

from claude_statusline import cli
from claude_statusline import config as config_module
from claude_statusline.config import Config, FIELDS, WARNINGS
from claude_statusline.presets import (DEFAULT_PRESET, PRESET_NAMES, PRESETS, apply_preset,
                                       matching_preset, preset_config)
from claude_statusline.render import preview
from claude_statusline.themes import THEME_NAMES, visible_len


def test_every_preset_uses_known_names_and_pace_and_cache():
    for preset in PRESETS:
        assert set(preset.fields) <= set(FIELDS) and len(set(preset.fields)) == len(preset.fields)
        assert set(preset.warnings) <= set(WARNINGS)
        assert {"pace", "cache"} <= set(preset.warnings)
        assert preset.description


@pytest.mark.parametrize("name", PRESET_NAMES)
@pytest.mark.parametrize("width", [80, 120, 180])
def test_preset_saves_loads_and_draws(name, width, tmp_path):
    path = tmp_path / "c.json"
    config_module.save(preset_config(name), path)
    loaded = config_module.load(path)
    assert matching_preset(loaded) == name
    for calm in (False, True):
        out = preview(loaded, width=width, calm=calm)
        assert out.strip()
        assert all(visible_len(line) <= width for line in out.split("\n"))


def test_apply_preset_leaves_the_look_alone():
    config = Config(theme=THEME_NAMES[-1], separator=" · ", bars=False, colors=False)
    apply_preset(config, "full")
    assert (config.theme, config.separator, config.bars, config.colors) == (
        THEME_NAMES[-1], " · ", False, False)
    assert "agents" in config.fields
    apply_preset(config, "minimal")
    assert config.level == "minimal"
    apply_preset(config, "saver")
    assert config.level == "normal"


def test_matching_preset_is_none_for_custom_settings():
    assert matching_preset(Config()) is None
    config = preset_config("saver")
    config.fields.append("git")
    assert matching_preset(config) is None


def test_cli_preset_then_other_options_win(tmp_path, monkeypatch, capsys):
    path = tmp_path / "c.json"
    monkeypatch.setenv("CLAUDE_STATUSLINE_CONFIG", str(path))
    cli.main(["config", "--preset", "quality", "--rows", "1", "--warnings", "jump"])
    config = config_module.load(path)
    assert config.fields == list(next(p for p in PRESETS if p.name == "quality").fields)
    assert (config.rows, config.warnings) == (1, ["jump"])
    cli.main(["config", "--show"])
    assert '"warnings"' in capsys.readouterr().out


def test_cli_slash_splits_the_fields_into_rows(tmp_path, monkeypatch, capsys):
    path = tmp_path / "c.json"
    monkeypatch.setenv("CLAUDE_STATUSLINE_CONFIG", str(path))
    cli.main(["config", "--rows", "1", "--theme", "plain", "--colors", "off"])
    cli.main(["config", "--fields", "5h,model / context,cache"])
    config = config_module.load(path)
    assert config.fields == ["5h", "model", "context", "cache"] and config.rows == 2
    first, second = preview(config).split("\n")
    assert first.startswith("5h") and "Opus" in first and "50%" in second and "cache" in second
    cli.main(["config", "--rows", "1"])
    cli.main(["config", "--rows", "2"])
    assert preview(config_module.load(path)) == preview(config)  # one row forgets nothing
    for wrong in ("model/", "model/5h/7d"):
        with pytest.raises(SystemExit):
            cli.main(["config", "--fields", wrong])
    assert config_module.load(path) == config


def test_settings_without_line2_keep_the_plan_limits_below():
    old = config_module.from_dict({"fields": ["model", "share", "context", "5h"], "rows": 2})
    assert [old.line_of(name) for name in old.fields] == [1, 2, 1, 2]
    assert config_module.from_dict({"line2": ["git", "nope", "agents", 3]}).line2 == ["git"]
    assert config_module.from_dict({"line2": []}).line2 == []


def test_cli_unknown_preset_changes_nothing(tmp_path, monkeypatch):
    path = tmp_path / "c.json"
    path.write_text('{"fields": ["model"]}', encoding="utf-8")
    monkeypatch.setenv("CLAUDE_STATUSLINE_CONFIG", str(path))
    with pytest.raises(SystemExit) as exc:
        cli.main(["config", "--preset", "nope"])
    assert exc.value.code == 2
    assert path.read_text(encoding="utf-8") == '{"fields": ["model"]}'


def _install(tmp_path, monkeypatch, settings=None, config=None):
    settings_path = tmp_path / "settings.json"
    config_path = tmp_path / "c.json"
    if settings is not None:
        settings_path.write_text(json.dumps(settings), encoding="utf-8")
    if config is not None:
        config_path.write_text(config, encoding="utf-8")
    monkeypatch.setattr(cli, "default_settings_path", lambda: settings_path)
    monkeypatch.setenv("CLAUDE_STATUSLINE_CONFIG", str(config_path))
    cli.main(["install"])
    return config_path


def test_install_on_a_fresh_system_saves_the_default_preset(tmp_path, monkeypatch):
    path = _install(tmp_path, monkeypatch)
    config = config_module.load(path)
    assert matching_preset(config) == DEFAULT_PRESET
    # No subagent rows in the main status line; those of Claude Code's agent panel are on.
    assert "agents" not in config.fields and "agents" not in Config().fields
    settings = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert settings["subagentStatusLine"]["command"].endswith(" subagent")


def test_install_leaves_the_agent_panel_of_others_and_of_earlier_installs(tmp_path, monkeypatch):
    foreign = {"subagentStatusLine": {"type": "command", "command": "other"}}
    _install(tmp_path, monkeypatch, settings=foreign)
    settings_path = tmp_path / "settings.json"
    assert json.loads(settings_path.read_text(encoding="utf-8"))["subagentStatusLine"]["command"] == "other"
    settings_path.write_text("{}", encoding="utf-8")
    cli.main(["install"])  # the settings file exists by now: someone who had it off keeps it off
    assert "subagentStatusLine" not in json.loads(settings_path.read_text(encoding="utf-8"))


def test_install_keeps_an_existing_config_file(tmp_path, monkeypatch):
    path = _install(tmp_path, monkeypatch, config='{"fields": ["model"]}')
    assert path.read_text(encoding="utf-8") == '{"fields": ["model"]}'


def test_install_over_our_old_entry_writes_no_config(tmp_path, monkeypatch):
    entry = {"statusLine": {"type": "command", "command": "claude-statusline"}}
    path = _install(tmp_path, monkeypatch, settings=entry)
    assert not path.exists()
    assert config_module.load(path) == Config()
