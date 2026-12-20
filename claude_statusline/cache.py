"""State of the prompt cache, from the last API calls in the transcript."""
from typing import Any, Dict, Optional, Tuple

from .transcript import tail_lines, usage_record

TTL_SECONDS = {"5m": 300, "1h": 3600}


def context_tokens(transcript: str, lines: int = 400) -> Optional[int]:
    """Tokens in the context of the last API call: new input, cache reads and cache writes."""
    for line in reversed(tail_lines(transcript, lines)):
        rec = usage_record(line)
        if rec is not None:
            return _context_size(rec["usage"])
    return None


def context_growth(transcript: str, lines: int = 400) -> Optional[int]:
    """Tokens the context gained between the last two API calls; negative after a compaction.

    A call is written as several entries with the same message id; they count once. None with
    fewer than two calls.
    """
    last = None  # (key, context size) of the last call
    for line in reversed(tail_lines(transcript, lines)):
        rec = usage_record(line)
        if rec is None:
            continue
        if last is None:
            last = rec["key"], _context_size(rec["usage"])
        elif rec["key"] != last[0]:
            return last[1] - _context_size(rec["usage"])
    return None


def _context_size(usage: Dict[str, Any]) -> int:
    read, write = _cache_io(usage)
    return (usage.get("input_tokens") or 0) + read + write


def _cache_io(usage: Dict[str, Any]) -> Tuple[int, int]:
    read = usage.get("cache_read_input_tokens") or 0
    write = usage.get("cache_creation_input_tokens")
    if write is None:
        tiers = usage.get("cache_creation") or {}
        write = ((tiers.get("ephemeral_5m_input_tokens") or 0)
                 + (tiers.get("ephemeral_1h_input_tokens") or 0))
    return read, write


def last_cache_io(transcript: str, lines: int = 400) -> Optional[Tuple[int, int]]:
    """(tokens read from the cache, tokens written to it) by the last API call, or None."""
    for line in reversed(tail_lines(transcript, lines)):
        rec = usage_record(line)
        if rec is None:
            continue
        return _cache_io(rec["usage"])
    return None


def cache_status(transcript: str, lines: int = 400) -> Optional[Tuple[str, float]]:
    """(tier, expiry as a Unix timestamp) of the last cache write, or None when none is found.

    The tier is the one of the last write. Each read refreshes the entry for its own tier,
    so the expiry is the last cache touch plus that tier's TTL.
    """
    last_touch = None
    last_write = None
    for line in tail_lines(transcript, lines):
        if '"cache_creation"' not in line:
            continue
        rec = usage_record(line)
        if rec is None:
            continue
        cache_creation = rec["usage"].get("cache_creation")
        if not cache_creation:
            continue
        last_touch = rec["time"]
        write_1h = cache_creation.get("ephemeral_1h_input_tokens", 0) or 0
        write_5m = cache_creation.get("ephemeral_5m_input_tokens", 0) or 0
        if write_1h or write_5m:
            last_write = "1h" if write_1h else "5m"
    if last_touch is None or last_write is None:
        return None
    return last_write, last_touch.timestamp() + TTL_SECONDS[last_write]
