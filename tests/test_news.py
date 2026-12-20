"""The note about new settings after an update."""
import io
import json
import re

from claude_statusline import cli, news
from claude_statusline import config as config_module
from claude_statusline.config import Config
from claude_statusline.configure import Editor, main
from claude_statusline.presets import PRESET_NAMES, preset_config
from claude_statusline.render import DEMO_NOW, DEMO_PAYLOAD, DemoSources, preview, render
from claude_statusline.themes import visible_len

DAY = 24 * 3600
LONG, SHORT = "✦ new in 1.5: claude-statusline configure", "✦ new in 1.5"


def _draw(config, width=None, notice=(LONG, SHORT)):
    return render(DEMO_PAYLOAD, DEMO_NOW, config=config, sources=DemoSources(), width=width, notice=notice)


def test_shown_for_three_days_then_never_again(fresh_news):
    assert news.notice(1000) == [LONG, SHORT]
    assert news.notice(1000 + 3 * DAY) == [LONG, SHORT]
    assert news.notice(1001 + 3 * DAY) == []


def test_gone_once_seen_until_the_next_news(fresh_news, monkeypatch):
    news.notice(1000)
    news.mark_seen()
    assert news.notice(1001) == [] and news.unseen() == ""
    monkeypatch.setattr(news, "VERSION", "1.6")
    assert news.notice(1002)[1] == "✦ new in 1.6"


def test_not_shown_when_it_could_not_be_put_away(fresh_news, tmp_path, monkeypatch):
    blocker = tmp_path / "file"
    blocker.write_text("")
    monkeypatch.setattr(news, "STATE_DIR", blocker / "dir")
    assert news.notice(1000) == []
    news.mark_seen()  # no error either


def test_takes_only_free_room():
    for name in PRESET_NAMES:
        for width in (None, 40, 80, 100, 120, 160, 200):
            config = preset_config(name)
            config.colors = False
            plain, noted = _draw(config, width, ()), _draw(config, width)
            # Without the note the line is what it was: nothing got shorter for it.
            assert re.sub(r" \| ✦ new in 1\.5(: claude-statusline configure)?", "", noted) == plain
            assert width is None or max(map(visible_len, noted.split("\n"))) <= width
    config = Config(theme="plain", colors=False, rows=1, fields=["model"])
    assert _draw(config).endswith(LONG) and _draw(config, 35).endswith(SHORT)
    assert "✦" not in _draw(config, 20) and "✦" not in preview(config)


def test_status_line_shows_it_until_the_configurator_is_opened(fresh_news, tmp_path, monkeypatch, capsys):
    path = tmp_path / "c.json"
    monkeypatch.setenv("CLAUDE_STATUSLINE_CONFIG", str(path))
    config_module.save(Config(fields=["model"]), path)
    before = path.read_bytes()

    def line():
        monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"model": {"display_name": "Opus"}})))
        cli.main([])
        return capsys.readouterr().out
    assert "new in 1.5" in line()
    monkeypatch.setattr("sys.stdin", io.StringIO("q\n"))
    main(path)
    assert "new in 1.5: presets" in capsys.readouterr().out
    assert path.read_bytes() == before  # quit without saving
    assert "new in" not in line()


def test_first_install_and_config_count_as_seen(fresh_news, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CLAUDE_STATUSLINE_CONFIG", str(tmp_path / "c.json"))
    monkeypatch.setattr(cli, "default_settings_path", lambda: tmp_path / "settings.json")
    cli.main(["config", "--show"])
    assert news.unseen()
    cli.main(["config", "--rows", "1"])
    assert not news.unseen()
    news._state_file().unlink()
    (tmp_path / "c.json").unlink()
    cli.main(["install"])
    assert not news.unseen()
    news._state_file().unlink()
    cli.main(["install"])  # an earlier install: they may not know yet
    assert news.unseen()


def test_configurator_tells_the_news_on_80x24():
    editor = Editor(preset_config("saver"), news="new in 1.5: presets")
    lines = editor.screen(80, 23)
    assert "new in 1.5: presets" in "\n".join(lines) and len(lines) <= 23
