"""The conversation as data: a list of entries (your message, Claude's answer, a group of steps, a note, pictures,
a card with buttons). The view draws them; this file saves and loads them. No FreeCAD or Qt imports: unit-tested.

A saved chat is an HTML file, as before. Its first line is a comment that holds the entries, the rest is a plain
version of them, so a panel from before the new look still shows the chat."""

from __future__ import annotations

import html
import json
import os
import re
from typing import Any

from . import look

MARK = "<!--claude-chat 2 "
SHOWN_STEPS = 3          # different kinds of steps named in a group's headline


# ---------- a group of steps in words

def running(group: dict[str, Any]) -> dict[str, Any] | None:
    """The step that started last among those without a result."""
    return next((r for r in reversed(group["rows"]) if r["state"] == "run"), None)


def headline(group: dict[str, Any]) -> tuple[str, bool]:
    """What the folded group says, and whether a step in it failed."""
    now = running(group)
    if now is not None:
        return (now.get("doing") or now["text"]).rstrip("…") + "…", False
    steps = [r for r in group["rows"] if r["state"] != "thought"]
    if not steps:
        return group["rows"][-1]["text"] if group["rows"] else "", False
    kinds = list(dict.fromkeys(r["text"] for r in steps))
    said = [kinds[0], *(k[:1].lower() + k[1:] for k in kinds[1:SHOWN_STEPS])]
    text = ", ".join(said) + (" and more" if len(kinds) > SHOWN_STEPS else "")
    parts = [text, f"{len(steps)} step{'s' if len(steps) != 1 else ''}"]
    failed = sum(r["state"] == "bad" for r in steps)
    if failed:
        parts.append(f"{failed} failed")
    seconds = sum(r.get("s") or 0 for r in steps)
    if seconds >= 1:
        parts.append(f"{seconds:.0f} s" if seconds < 120 else f"{seconds / 60:.0f} min")
    return " · ".join(parts), bool(failed)


def details(group: dict[str, Any]) -> str:
    """The unfolded group: a row per step with its kind as an icon, what it was called with, and its time."""
    t = look.TOKENS
    out = []
    for r in group["rows"]:
        text, state = html.escape(r["text"]), r["state"]
        if state == "thought":
            text = f"<a href='think:{r['idx']}'>{text}</a>" if r.get("idx") is not None else text
            out.append(_row(look.step_icon("thinking"), t["muted"], f"<font color='{t['muted']}'>{text}</font>", ""))
            continue
        body = text + (f"<br><font color='{t['muted']}'><small><code>{html.escape(r['name'])}</code> "
                       f"{html.escape(r.get('detail') or '')}</small></font>")
        if r.get("error"):
            body += f"<br><font color='{t['error']}'><small>{html.escape(r['error'])}</small></font>"
        took = f"{r['s']:.1f} s" if r.get("s") is not None else ""
        end = f"<font color='{t['error']}'>failed</font> {took}" if state == "bad" else took
        out.append(_row(look.step_icon(r["name"]), t["error"] if state == "bad" else t["muted"], body, end))
    return f"<table cellspacing='0' cellpadding='3' width='100%'>{''.join(out)}</table>"


def _row(icon: str, color: str, body: str, end: str) -> str:
    return (f"<tr><td width='23'>{look.icon(icon, color)}</td><td>{body}</td><td align='right'>"
            f"<font color='{look.TOKENS['muted']}'><small>{end}</small></font></td></tr>")


def sources_html(group: dict[str, Any]) -> str:
    """Web addresses of the group's steps: always visible, also when it is folded."""
    if not group.get("web"):
        return ""
    muted = look.TOKENS["muted"]
    rows = "".join(_row("globe", muted, f"<font color='{muted}'><small>{w}</small></font>", "") for w in group["web"])
    return f"<table cellspacing='0' cellpadding='3' width='100%'>{rows}</table>"


def todo_html(items: list[dict[str, Any]]) -> str:
    rows = []
    for item in items:
        text = html.escape(str(item.get("content") or item.get("activeForm") or ""))
        state = item.get("status", "pending")
        if state == "completed":
            rows.append(f"<font color='{look.TOKENS['ok']}'>✓</font> <font color='{look.TOKENS['muted']}'>"
                        f"<s>{text}</s></font>")
        elif state == "in_progress":
            rows.append(f"<font color='{look.TOKENS['accent']}'>●</font> <b>{text}</b>")
        else:
            rows.append(f"<font color='{look.TOKENS['muted']}'>○</font> {text}")
    return "<br>".join(rows)


# ---------- plain versions

_BREAK = re.compile(r"<br\s*/?>|</(?:p|div|tr|li|h\d|table)>", re.I)


def plain(fragment: str) -> str:
    text = re.sub(r"<(head|style)\b.*?</\1>", "", fragment, flags=re.S | re.I)
    text = re.sub(r"[ \t]*\n[ \t]*", " " if "<" in fragment else "\n", text)
    text = re.sub(r"</td>\s*<td[^>]*>", "  ", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", _BREAK.sub("\n", text))
    return re.sub(r"\n[ \n]*\n", "\n", html.unescape(text).replace("\xa0", " ")).strip(" \n")


def item_text(item: dict[str, Any]) -> str:
    kind = item["k"]
    if kind == "user":
        names = [os.path.basename(p) for p in item.get("pictures") or []] + list(item.get("files") or [])
        return f"You: {item['text']}" + (f"\n[{', '.join(names)}]" if names else "")
    if kind == "claude":
        return f"Claude: {look.calm(item['md'])}"
    if kind == "steps":
        return "\n".join(x for x in (headline(item)[0], plain(sources_html(item)), plain(details(item))) if x)
    if kind == "note":
        return item["text"]
    if kind == "pictures":
        labels = "\n".join(label for label, _ in item["pictures"] if label)
        return labels + (f"\n{item['caption']}" if item.get("caption") else "")
    if kind == "card":
        rows = "\n".join(plain(r["html"]) + " " + " · ".join(b[0] for b in r["buttons"]) for r in item["rows"])
        return "\n".join(x for x in (item["title"], plain(item["html"]), rows, item.get("done")) if x)
    if kind == "buttons":
        return " ".join(x for x in (item.get("text"), " · ".join(b[0] for b in item["buttons"])) if x)
    if kind == "todos":
        return "Tasks\n" + plain(todo_html(item["todos"]))
    return plain(item["html"])


def item_html(item: dict[str, Any]) -> str:
    """One entry in the simple HTML every version of the panel can show."""
    kind = item["k"]
    if kind in ("html", "old"):
        return item["html"]
    if kind == "steps":
        return f"<p><b>{html.escape(headline(item)[0])}</b></p>{sources_html(item)}{details(item)}"
    if kind == "todos":
        return f"<p>{todo_html(item['todos'])}</p>"
    if kind == "pictures":
        return look.pictures([(a, b) for a, b in item["pictures"]], 240, look.TOKENS, item.get("caption") or "")
    text = html.escape(item_text(item)).replace("\n", "<br>")
    if kind == "user":
        shown = "".join(f"<br><img src='{look.file_url(p)}' width='120'>" for p in item.get("pictures") or [])
        return f"<p><b>{text}</b>{shown}</p>"
    return f"<p>{text}</p>"


# ---------- the log

class ChatLog:
    def __init__(self, items: list[dict[str, Any]] | None = None) -> None:
        self.items: list[dict[str, Any]] = items or []

    def add(self, kind: str, **data: Any) -> int:
        self.items.append({"k": kind, **data})
        return len(self.items) - 1

    def _group(self) -> int:
        if self.items and self.items[-1]["k"] == "steps":
            return len(self.items) - 1
        return self.add("steps", rows=[])

    def step_start(self, step_id: str, name: str, text: str, detail: str, doing: str = "") -> int:
        i = self._group()
        self.items[i]["rows"].append({"id": step_id, "name": name, "text": text, "detail": detail, "doing": doing,
                                      "state": "run"})
        return i

    def step_done(self, step_id: str, ok: bool, seconds: float, error: str = "") -> int | None:
        """Ends a step in the group it began in; the group's place, or None if the step is unknown."""
        for i in range(len(self.items) - 1, -1, -1):
            for r in self.items[i].get("rows", []) if self.items[i]["k"] == "steps" else []:
                if r.get("id") == step_id and r["state"] == "run":
                    r.update(state="ok" if ok else "bad", s=round(seconds, 1))
                    if error and not ok:
                        r["error"] = error
                    return i
        return None

    def thought(self, seconds: int, idx: int | None) -> int:
        i = self._group()
        text = f"Thought for {seconds} s" if seconds >= 1 else "Thought briefly"
        self.items[i]["rows"].append({"name": "thinking", "text": text, "idx": idx, "state": "thought"})
        return i

    def web(self, fragment: str) -> int:
        i = self._group()
        self.items[i].setdefault("web", []).append(fragment)
        return i

    def end_steps(self) -> list[int]:
        """Steps without a result when the turn is over (stopped, or the process ended) are not running any more."""
        ended = []
        for i, item in enumerate(self.items):
            if item["k"] == "steps" and running(item) is not None:
                ended.append(i)
                for r in item["rows"]:
                    if r["state"] == "run":
                        r["state"] = "ended"
        return ended

    def todos(self, items: list[dict[str, Any]]) -> tuple[int, bool]:
        """Claude's task list; within one turn the same entry is updated. (its place, whether it is new)"""
        for i in range(len(self.items) - 1, -1, -1):
            if self.items[i]["k"] == "todos":
                self.items[i]["todos"] = items
                return i, False
            if self.items[i]["k"] == "user":
                break
        return self.add("todos", todos=items), True

    def to_text(self) -> str:
        return "\n\n".join(t for t in map(item_text, self.items) if t.strip())

    def dumps(self, theme: dict[str, str]) -> str:
        if not self.items:
            return ""
        data = json.dumps(self.items, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e") \
            .replace("--", "-\\u002d")
        return f"{MARK}{data}-->\n" + look.without_icons(look.paint("".join(map(item_html, self.items)), theme))


def loads(saved: str) -> ChatLog:
    if not saved.strip():
        return ChatLog()
    if saved.startswith(MARK):
        head, _, rest = saved.partition("-->\n")
        try:
            items = json.loads(head[len(MARK):])
            if not all(isinstance(i, dict) and i.get("k") for i in items):
                raise ValueError
            log = ChatLog(items)
            log.end_steps()
            return log
        except (ValueError, TypeError):
            saved = rest
    return ChatLog([{"k": "old", "html": saved}])
