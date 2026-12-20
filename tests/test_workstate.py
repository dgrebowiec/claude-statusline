"""Work state: the compaction counter and the git branch."""
import json
import shutil
import time
import subprocess
from unittest import mock

import pytest

from claude_statusline import gitstate
from claude_statusline.config import Config
from claude_statusline.render import DemoSources, Sources, build, preview
from claude_statusline.transcript import is_compaction

NOW = time.time()  # transcripts older than a week are not indexed
BOUNDARY = {"type": "system", "subtype": "compact_boundary", "timestamp": "2026-12-16T10:00:00Z"}


def _write(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in records))
    return str(path)


def _line(tmp_path, transcript, level="normal", width=None):
    payload = {"transcript_path": transcript}
    config = Config(theme="plain", colors=False, fields=["compactions"], level=level)
    return build(payload, NOW, config, Sources(tmp_path / "p", tmp_path / "cache"), width)


def test_no_compaction_shows_nothing(tmp_path):
    path = _write(tmp_path / "p" / "s.jsonl", [{"type": "user", "message": {"content": "hi"}}])
    assert _line(tmp_path, path) == ""


def test_two_compactions_are_counted_and_shrink(tmp_path):
    path = _write(tmp_path / "p" / "s.jsonl", [BOUNDARY, {"type": "user"}, BOUNDARY])
    assert _line(tmp_path, path) == "compacted 2×"
    assert _line(tmp_path, path, width=8) == "⟳ 2×"


def test_new_compactions_are_added_without_rereading(tmp_path):
    path = _write(tmp_path / "p" / "s.jsonl", [BOUNDARY])
    assert _line(tmp_path, path) == "compacted 1×"
    _write(tmp_path / "p" / "s.jsonl", [BOUNDARY, BOUNDARY])
    assert _line(tmp_path, path) == "compacted 3×"


def test_only_the_boundary_record_counts():
    assert is_compaction(json.dumps(BOUNDARY))
    assert not is_compaction(json.dumps({"type": "user", "message": {"content": "compact_boundary"}}))
    assert not is_compaction('{"subtype":"compact_boundary" broken')


def test_a_missing_transcript_hides_the_counter(tmp_path):
    assert _line(tmp_path, str(tmp_path / "none.jsonl")) == ""


STATUS = "# branch.oid abcdef0123456789\n# branch.head {head}\n{files}"


def test_status_parsing():
    files = "1 .M N... 100644 100644 100644 a b f.py\n? new.txt\nu UU N... 1 2 3 4 a b c d\n"
    assert gitstate.parse_status(STATUS.format(head="main", files=files)) == ("main", 3)
    assert gitstate.parse_status(STATUS.format(head="main", files="")) == ("main", 0)
    assert gitstate.parse_status(STATUS.format(head="(detached)", files="")) == ("@abcdef0", 0)
    assert gitstate.parse_status("") is None


def _git_line(state, width=None, level="normal"):
    class Fake(DemoSources):
        def git(self, directory):
            return state
    payload = {"workspace": {"current_dir": "/x"}}
    config = Config(theme="plain", colors=False, fields=["git"], level=level)
    return build(payload, NOW, config, Fake(), width)


def test_git_texts():
    assert _git_line(gitstate.GitState("main", 5)) == "⎇ main ±5"
    assert _git_line(gitstate.GitState("main", 0)) == "⎇ main"
    assert _git_line(gitstate.GitState("@abcdef0", 2), width=13) == "⎇ @abcdef0 ±2"
    assert _git_line(gitstate.GitState("main", 5), level="minimal") == "⎇ main ±5"
    assert _git_line(None) == ""


def test_a_long_branch_name_is_cut():
    name = "feature/" + "x" * 40
    line = _git_line(gitstate.GitState(name, 5), width=30)
    assert line == "⎇ " + name[:23] + "… ±5"
    assert _git_line(gitstate.GitState(name, 5), width=20) == "⎇ " + name[:11] + "… ±5"


def test_git_reads_the_directory_of_the_session():
    seen = []

    class Spy(DemoSources):
        def git(self, directory):
            seen.append(directory)
    for payload in ({"workspace": {"current_dir": "/a"}, "cwd": "/b"}, {"cwd": "/b"}, {}):
        build(payload, NOW, Config(theme="plain", fields=["git"]), Spy())
    assert seen == ["/a", "/b"]


def test_git_is_not_run_while_the_field_is_off():
    class Spy(DemoSources):
        def git(self, directory):
            raise AssertionError("git was run")
    build({"cwd": "/a"}, NOW, Config(theme="plain"), Spy())


def test_preview_shows_both_fields():
    text = preview(Config(theme="plain", colors=False, fields=["compactions", "git"]))
    assert "compacted 2×" in text and "⎇ main ±5" in text


needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")


@needs_git
def test_a_real_repository(tmp_path):
    def run(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)
    run("init", "-q", "-b", "trunk")
    (tmp_path / "a.txt").write_text("a")
    (tmp_path / "b.txt").write_text("b")
    assert gitstate.git_state(str(tmp_path)) == ("trunk", 2)


@needs_git
def test_a_directory_without_git_repository(tmp_path):
    assert gitstate.git_state(str(tmp_path)) is None
    assert gitstate.git_state(str(tmp_path / "missing")) is None


def test_no_git_program():
    with mock.patch("subprocess.run", side_effect=FileNotFoundError):
        assert gitstate.git_state("/tmp") is None


def test_git_taking_too_long():
    with mock.patch("subprocess.run", side_effect=subprocess.TimeoutExpired("git", 1)):
        assert gitstate.git_state("/tmp") is None


def test_git_is_run_with_a_timeout_and_without_locks():
    done = subprocess.CompletedProcess([], 0, stdout=STATUS.format(head="main", files=""))
    with mock.patch("subprocess.run", return_value=done) as run:
        assert gitstate.git_state("/tmp") == ("main", 0)
    assert "--no-optional-locks" in run.call_args.args[0]
    assert run.call_args.kwargs["timeout"] == gitstate.GIT_TIMEOUT
