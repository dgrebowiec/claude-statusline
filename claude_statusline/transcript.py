"""Reading Claude Code transcripts (JSONL) without loading big files whole."""
import datetime
import json
import os
import re
from functools import lru_cache
from typing import Any, Dict, List, Optional


def parse_time(value: str) -> datetime.datetime:
    return datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))


def tail_lines(path: str, count: int, max_bytes: int = 4_000_000) -> List[str]:
    """The last `count` lines of a file, reading at most `max_bytes` from its end.

    Several fields look at the same tail, so an unchanged file is read once per run. The list is
    shared between them: do not modify it.
    """
    stat = os.stat(path)
    return _read_tail(path, count, max_bytes, stat.st_size, stat.st_mtime_ns)


@lru_cache(maxsize=4)
def _read_tail(path: str, count: int, max_bytes: int, _size: int, _mtime_ns: int) -> List[str]:
    chunk = 256_000
    with open(path, "rb") as fh:
        start = size = fh.seek(0, os.SEEK_END)
        data = b""
        # read backwards until there are enough lines, so short tails stay cheap
        while start > 0 and size - start < max_bytes and data.count(b"\n") <= count:
            step = min(chunk, start, max_bytes - (size - start))
            start -= step
            fh.seek(start)
            data = fh.read(step) + data
    lines = data.decode("utf-8", errors="replace").splitlines()
    if start > 0 and lines:
        lines = lines[1:]  # the first line may be cut in the middle
    return lines[-count:]


def usage_record(line: str) -> Optional[Dict[str, Any]]:
    """Assistant record with API usage -> {key, time, model, usage}; None for anything else."""
    if '"usage"' not in line:
        return None
    try:
        rec = json.loads(line)
        msg = rec["message"]
        usage = msg.get("usage")
        if not usage:
            return None
        model = msg.get("model") or "?"
        if model == "<synthetic>":
            return None
        return {
            "key": msg.get("id") or rec.get("requestId") or rec.get("uuid"),
            "time": parse_time(rec["timestamp"]),
            "model": model,
            "usage": usage,
        }
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


# Text entries of type "user" that nobody typed as a request. Newer versions mark them with
# `origin` or `isMeta`; the prefixes cover slash commands run locally and older versions.
_NOT_PROMPTS = ("<command-name>", "<local-command-", "<bash-", "<task-notification", "<system-reminder",
                "<teammate-message", "[Request interrupted")


def _is_prompt(rec: Dict[str, Any]) -> bool:
    if rec.get("isMeta") or rec.get("isSidechain") or rec.get("isCompactSummary"):
        return False
    queued = rec.get("type") == "attachment"  # sent while Claude was working
    source = rec["attachment"] if queued else rec
    if queued and (source.get("type") != "queued_command" or source.get("commandMode") != "prompt"):
        return False
    if not queued and rec.get("type") != "user":
        return False
    origin = source.get("origin")
    if origin and origin.get("kind") != "human":
        return False
    content = source.get("prompt") if queued else rec["message"]["content"]
    if isinstance(content, str):
        return not content.startswith(_NOT_PROMPTS)
    if any(block.get("type") == "tool_result" for block in content):
        return False
    texts = [block.get("text") or "" for block in content if block.get("type") == "text"]
    return bool(content) and not any(text.startswith(_NOT_PROMPTS) for text in texts)


def prompt_time(line: str) -> Optional[float]:
    """Unix time of a message the user sent to Claude; None for any other line.

    Tool results, background task notifications, meta entries and compaction summaries are
    stored as "user" entries too; none of them counts.
    """
    if ('"user"' not in line and '"queued_command"' not in line) or '"toolUseResult"' in line:
        return None
    try:
        rec = json.loads(line)
        return parse_time(rec["timestamp"]).timestamp() if _is_prompt(rec) else None
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def is_compaction(line: str) -> bool:
    """True for the record Claude Code writes when it compacts the conversation."""
    if '"compact_boundary"' not in line:
        return False
    try:
        rec = json.loads(line)
        return rec["type"] == "system" and rec["subtype"] == "compact_boundary"
    except (ValueError, KeyError, TypeError):
        return False


def last_model(path: str, lines: int = 200) -> Optional[str]:
    """Model id of the last API call in a transcript, or None."""
    try:
        for line in reversed(tail_lines(path, lines)):
            rec = usage_record(line)
            if rec is not None:
                return rec["model"]
    except OSError:
        pass
    return None


# A skill's instructions open with this line, whether Claude or the user (/name) invoked it.
_SKILL_RE = re.compile(r'"type":"text","text":"Base directory for this skill: ([^"\\]+)')


def last_skill(path: str, lines: int = 2000) -> Optional[str]:
    """Name of the skill invoked last in a transcript (its folder name), or None."""
    try:
        for line in reversed(tail_lines(path, lines)):
            if "Base directory for this skill" not in line or '"type":"user"' not in line:
                continue
            found = _SKILL_RE.findall(line)
            if found:
                return os.path.basename(found[-1].rstrip("/")) or None
    except OSError:
        pass
    return None
