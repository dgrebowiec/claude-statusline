"""Branch and changed files of the session's directory, from one `git status` call."""
import os
import subprocess
from typing import NamedTuple, Optional

GIT_TIMEOUT = 1.0  # seconds; a slow repository must not slow the status line
DETACHED_SHA_LENGTH = 7


class GitState(NamedTuple):
    branch: str    # the branch name, or "@" and the start of the commit id when HEAD is detached
    changed: int   # files modified, added, deleted, renamed, conflicted or untracked


def parse_status(text: str) -> Optional[GitState]:
    """GitState from `git status --porcelain=v2 --branch` output; None without a branch header."""
    head = oid = None
    changed = 0
    for line in text.splitlines():
        if line.startswith("# branch.head "):
            head = line[len("# branch.head "):]
        elif line.startswith("# branch.oid "):
            oid = line[len("# branch.oid "):]
        elif line[:2] in ("1 ", "2 ", "u ", "? "):
            changed += 1
    if not head:
        return None
    if head == "(detached)":
        head = "@" + (oid or "")[:DETACHED_SHA_LENGTH] if oid and oid != "(initial)" else "(detached)"
    return GitState(head, changed)


def git_state(directory: str, timeout: float = GIT_TIMEOUT) -> Optional[GitState]:
    """The repository state of `directory`; None outside a repository, without git, or when
    git takes longer than `timeout`. Takes no locks, so it never blocks a git command of yours."""
    try:
        done = subprocess.run(
            ["git", "--no-optional-locks", "status", "--porcelain=v2", "--branch"],
            cwd=directory, capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout, stdin=subprocess.DEVNULL,
            env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"})
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return parse_status(done.stdout) if done.returncode == 0 else None
