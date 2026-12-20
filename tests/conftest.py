import pytest

from claude_statusline import news


@pytest.fixture(autouse=True)
def _no_terminal_width(monkeypatch):
    """The terminal the tests run in must not shorten the lines they check."""
    monkeypatch.delenv("COLUMNS", raising=False)


@pytest.fixture(autouse=True)
def _news_seen(monkeypatch, tmp_path_factory):
    """No note about news in the lines the tests check, and no state in the real home."""
    monkeypatch.setattr(news, "STATE_DIR", tmp_path_factory.mktemp("news"))
    news.mark_seen()


@pytest.fixture
def fresh_news(_news_seen):
    """Just updated: the news have not been shown yet."""
    news._state_file().unlink()
