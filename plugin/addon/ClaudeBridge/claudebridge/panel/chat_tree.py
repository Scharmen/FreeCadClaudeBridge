"""What the chat list shows: every model with its chats, every chat with its sub chats (no FreeCAD, no Qt).

Models are grouped by whether they are the current one, open, or closed. A closed model is one line until it is
unfolded, so a long history does not bury what is open.
"""

from __future__ import annotations

import os
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .conversations import Store

CURRENT, OPEN, CLOSED, FOLDER = "Current model", "Other open models", "Closed models", "Other chats in this folder"
MISSING = "Its model is not open"


@dataclass
class Row:
    kind: str                       # section, model, chat, sub
    text: str
    sub: str = ""                   # the small line below a chat, or what stands on the right of a model
    data: tuple[Any, ...] = ()      # what a click opens
    tip: str = ""
    current: bool = False
    folded: bool = False
    part: bool = False              # a sub chat for one part (else about the whole model)
    last: bool = False              # the last sub chat of its main chat: the tree line ends here


def _count(n: int, what: str) -> str:
    return f"{n} {what}{'' if n == 1 else 's'}"


def _sub_rows(store: Store, key: str, main: dict[str, Any], active: dict[str, Any] | None,
              when: Callable[[float], str]) -> list[Row]:
    rows = []
    shown = store.pending_sub(key) if active is None else None
    for p in store.pending_subs(key):
        if p["parent"] != main["id"]:
            continue
        label, name = p["part"].get("label"), p["part"].get("name")
        about = f"for the part {label}" if name else "about the whole model"
        here = bool(shown and shown["parent"] == main["id"] and shown["part"].get("name") == name)
        rows.append(Row("sub", label or "New sub chat", "Not started yet", ("pendsub", key, name, main["id"]),
                        f"Sub chat {about}, not started yet: open it and type a message; it begins with the main "
                        "chat's history.\nRight-click to remove it", here, part=bool(name)))
    for c, depth in store.nested(key):
        if not depth or c.get("parent") != main["id"]:
            continue
        part = c.get("part") or {}
        name, label = part.get("name"), part.get("label")
        time = when(c.get("updated") or c.get("created", 0))
        what = f"Part {label}" if name and label != c["title"] else "Part" if name else "Whole model"
        tip = (f"Sub chat for the part {label} ({name})\nIt changes only this part; the main chat above holds the "
               "full model." if name else "Sub chat about the whole model; it started with what the main chat above "
                                          "knew.")
        rows.append(Row("sub", c["title"], f"{what} · {time}", ("conv", key, c["id"]),
                        f"{c['title']}\n{tip}\nRight-click for more", bool(active and c["id"] == active["id"]),
                        part=bool(name)))
    if rows:
        rows[-1].last = True
    return rows


def _names(store: Store, keys: list[str]) -> dict[str, str]:
    """Models with the same name also say where they are."""
    seen = Counter(store.label(k) for k in keys)
    out = {}
    for k in keys:
        name = store.label(k)
        where = "never saved" if k.startswith("unsaved:") else os.path.basename(os.path.dirname(k))
        out[k] = f"{name} ({where})" if seen[name] > 1 and where and where != name else name
    return out


def _model_rows(store: Store, key: str, label: str, here: bool, is_open: bool, folded: bool,
                when: Callable[[float], str]) -> list[Row]:
    active = store.active(key) if here else None
    items = store.items(key)
    latest = max((c.get("updated") or c.get("created", 0) for c in items), default=0)
    place = "Never saved" if key.startswith("unsaved:") else "" if key.startswith("<") else key
    state = "Open" if is_open else "Closed; a click on one of its chats opens it"
    if here:
        state = "Current model" if is_open else MISSING
    tip = "\n".join(t for t in (label, place, state, _count(len(items), "chat") if items else "") if t)
    side = when(latest) if folded and latest else ""
    rows = [Row("model", label, side, ("model", key), tip, here, folded)]
    if folded:
        return rows
    if here and active is None and not store.pending_sub(key):
        rows.append(Row("chat", "New conversation", "Not started yet", ("pending", None), "Type a message to start it",
                        True))
    for c, depth in store.nested(key):
        if depth:
            continue
        subs = _sub_rows(store, key, c, active, when)
        parts = ["Pinned"] if c.get("pinned") else []
        parts.append(when(c.get("updated") or c.get("created", 0)))
        if subs:
            parts.append(_count(len(subs), "sub chat"))
        rows.append(Row("chat", c["title"], " · ".join(p for p in parts if p), ("conv", key, c["id"]),
                        f"{c['title']}\nModel: {label}\nDrag to reorder; right-click for more (also: a sub chat for "
                        "one part)", bool(active and c["id"] == active["id"])))
        rows += subs
    return rows


def rows(store: Store, current: str, is_open: Callable[[str], bool], when: Callable[[float], str],
         folds: dict[str, bool] | None = None, others: list[dict[str, Any]] | None = None) -> list[Row]:
    """The whole list. `folds` holds what the user folded or unfolded; closed models start folded."""
    groups: dict[str, list[Row]] = {CURRENT: [], MISSING: [], OPEN: [], CLOSED: []}
    keys = [g["key"] for g in store.groups(current)]
    names = _names(store, keys)
    for key in keys:
        here = key == current
        gone = here and not is_open(key) and not key.startswith("<")         # a chat shown without its model
        opened = is_open(key)
        folded = (folds or {}).get(key, not (here or opened))
        group = MISSING if gone else CURRENT if here else OPEN if opened else CLOSED
        groups[group] += _model_rows(store, key, names[key], here, not gone and (here or opened), folded, when)
    out = []
    for title, found in groups.items():
        if found:
            out += [Row("section", title), *found]
    if others:
        out.append(Row("section", FOLDER, tip="Started in a terminal or the Claude Desktop app"))
        out += [Row("chat", i["title"], " · ".join(p for p in (i["source"] or "Session", when(i["updated"])) if p),
                    ("ext", i), f"{i['title']}\nStarted in: {i['source'] or '?'}\nClick to open it")
                for i in others]
    return out
