"""The Claude plan is used up: what the stopped chat still has to send, when it can go on, and its card.

Claude Code says which limit it was and when it resets (stream.py puts it on the result as "limit"). The chat keeps
what was not answered and goes on after the reset, by itself if the user wants that. Waiting chats are kept in
resume.json, so they survive a restart of FreeCAD. No FreeCAD or Qt imports: unit-tested.
"""

from __future__ import annotations

import json
import os
from typing import Any

from .usage import WINDOW_LABELS, _when

FILE_NAME = "resume.json"
MARGIN = 60              # seconds after the reset: clocks differ a little
RETRY = 15 * 60          # wait at least this long when the named reset has passed and did not help
MAX_TRIES = 3            # automatic attempts in a row that got nowhere
KEEP_DAYS = 14

CONTINUE = ("[The usage limit of the Claude plan stopped your last answer; it has been reset. This is no new request: "
            "go on where you stopped. Look at the model as it is now, keep what is finished and do the rest.]")


def entry(messages: list[Any], limit: dict[str, Any], now: float, progress: bool = False, auto: bool = False,
          tries: int = 0) -> dict[str, Any]:
    """A waiting chat. messages: [prompt, content blocks] not answered yet; progress: Claude had started on them."""
    resets = limit.get("resets_at")
    return {"messages": [list(m) for m in messages], "type": limit.get("type"), "resets_at": resets, "at": now,
            "progress": progress, "tries": tries, "auto": bool(auto and resets and tries < MAX_TRIES)}


def due_at(e: dict[str, Any]) -> float | None:
    resets = e.get("resets_at")
    if not resets:
        return None
    return resets + MARGIN if resets > e["at"] else e["at"] + RETRY


def due(e: dict[str, Any], now: float) -> bool:
    at = due_at(e)
    return bool(e.get("auto") and at is not None and now >= at)


def to_send(e: dict[str, Any]) -> list[tuple[str, Any]]:
    """The same messages again if Claude had not started on them; else one that asks it to go on. That one quotes
    them, because Claude may not have read a message sent while it was working."""
    messages = [(m[0], m[1]) for m in e["messages"]]
    if not e.get("progress"):
        return messages
    quoted = "\n\n".join(m[0] for m in messages)
    blocks = [b for m in messages[1:] for b in m[1] or []]
    return [(f"{CONTINUE}\n\nWhat I had asked:\n\n{quoted}" if quoted else CONTINUE, blocks or None)]


def limit_name(kind: Any) -> str:
    name = WINDOW_LABELS.get(str(kind), ("", ""))[1]
    return name[:1].lower() + name[1:] if name else "usage limit"


def state(e: dict[str, Any], now: float) -> str:
    at = due_at(e)
    if e.get("auto"):
        return "auto"
    return "unknown" if at is None else "reset" if now >= at else "offer"


def card(e: dict[str, Any], sid: str, now: float) -> tuple[str, str, list[list[str]]]:
    """Title, text and buttons for the chat's card."""
    now_btn, drop = ["Try now", f"resume:now:{sid}", "option"], ["Dismiss", f"resume:drop:{sid}", "deny"]
    title = f"The {limit_name(e.get('type'))} of your Claude plan is used up"
    kept = "Your model is as Claude left it, and your message is kept."
    at = due_at(e)
    how = state(e, now)
    if at is None or how == "unknown":
        return title, f"{kept} Claude Code did not say when it resets.", [now_btn, drop]
    clock = _when(at, now)
    if how == "auto":
        return (title, f"{kept} This chat continues automatically at <b>{clock}</b>. Keep FreeCAD open with this model "
                       "in front; if the computer sleeps, it goes on after waking up.",
                [["Do not continue automatically", f"resume:off:{sid}", "option"], now_btn])
    if how == "reset":
        return "Your Claude plan has been reset", "This chat can go on where it stopped.", \
            [["Continue", f"resume:now:{sid}", "allow"], drop]
    return title, f"{kept} You can go on at <b>{clock}</b>.", \
        [[f"Continue automatically at {clock}", f"resume:auto:{sid}", "allow"], now_btn, drop]


def status(e: dict[str, Any], now: float) -> str:
    at = due_at(e)
    if not e.get("auto") or at is None:
        return ""
    left = max(0, int(at - now + 59) // 60)
    days, hours, minutes = left // 1440, left // 60 % 24, left % 60
    parts = [f"{n} {unit}" for n, unit in ((days, "d"), (hours, "h"), (minutes, "min")) if n][:2]
    return f"Usage limit reached · continues at {_when(at, now)} (in {' '.join(parts) or 'a moment'})"


def load(path: Any, now: float) -> dict[str, dict[str, Any]]:
    """Waiting chats of an earlier FreeCAD. If the reset passed meanwhile, the chat is offered instead of started:
    nobody expects an old request to run when a file is opened days later."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        out = {sid: e for sid, e in data.items() if e["messages"] and e["at"] > now - KEEP_DAYS * 86400}
        for e in out.values():
            if due(e, now):
                e["auto"] = False
        return out
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def save(path: Any, waiting: dict[str, dict[str, Any]]) -> None:
    tmp = f"{path}.tmp"
    try:
        with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            json.dump(waiting, f)
        os.replace(tmp, path)
    except OSError:
        pass
