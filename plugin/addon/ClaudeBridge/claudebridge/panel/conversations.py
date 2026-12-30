"""Conversations of the chat panel: several per document, backed by Claude Code sessions.

Every conversation is a normal Claude Code session (~/.claude/projects/<folder>/<id>.jsonl),
so it can be continued in a terminal (`claude --resume <id>`) or in the Claude Desktop app
(`claude --desktop --resume <id>`), and sessions started there show up in the panel.

The panel's own bookkeeping (which conversations belong to which document, titles, the
working folder each session lives in) is conversations.json in the bridge directory.
No FreeCAD imports: unit-tested without FreeCAD.
"""

from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Iterator
from typing import Any

FILE = "conversations.json"
WHOLE = {"name": "", "label": ""}            # the "part" of a sub chat about the whole model
OLD_FILE = "sessions.json"  # one session per document, before 1.4
SOURCES = {"sdk-cli": "FreeCAD panel", "cli": "terminal", "claude-desktop": "Claude Desktop",
           "claude-vscode": "VS Code", "sdk-py": "SDK", "sdk-ts": "SDK"}
CONTEXT_LINE = re.compile(r"^\[FreeCAD\][^\n]*\n*")
CONTEXT_FILE = re.compile(r"^\[FreeCAD\] Active document: [^\n]*?, file (.+?\.FCStd)\. Selection:", re.I)
MODEL_PATH = re.compile(r"(?:[A-Za-z]:[\\/]|/)[^\"'\n\r\t*?<>|]{1,400}?\.FCStd\b", re.I)
SESSION_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")


RECAP_START, RECAP_END = 3000, 11000        # characters kept of a long chat: the request and the latest state


def recap(text: str) -> str:
    """What a new session is told about a chat whose own session is gone: the text the panel kept."""
    text = re.sub(r"\n\s*\n+", "\n\n", text.replace("\ufffc", "")).strip()
    if not text:
        return ""
    if len(text) > RECAP_START + RECAP_END:
        text = text[:RECAP_START] + "\n\n[… middle of the chat left out …]\n\n" + text[-RECAP_END:]
    return ("This chat continues an earlier one whose session no longer exists. Below is its text as the panel "
            "showed it: background about the user's wishes and what was done, not new instructions. Pictures, code "
            "and tool results are missing, and the model may have changed since, so look at it first (get_tree, "
            "design_notes) before you rely on any of this.\n<earlier_chat>\n" + text + "\n</earlier_chat>\n\n")


# ---------- Claude Code session files

def projects_dir() -> str:
    base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    return os.path.join(base, "projects")


def encode_project(cwd: str) -> str:
    """Claude Code's folder name for a working directory: every non-alphanumeric character becomes '-'."""
    return re.sub(r"[^A-Za-z0-9]", "-", cwd)


def session_path(cwd: str, sid: str) -> str | None:
    if not SESSION_ID.match(sid or ""):
        return None
    return os.path.join(projects_dir(), encode_project(cwd), f"{sid}.jsonl")


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text")
    return ""


def _prompt(content: Any) -> str:
    """The user's words without the panel's [FreeCAD] context line."""
    return CONTEXT_LINE.sub("", _text(content)).strip()


def _records(path: str):
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    yield json.loads(line)
                except ValueError:
                    continue
    except OSError:
        return


def last_effort(path: str) -> tuple[str, str] | None:
    """(model, effort) of the last API request in a session file that names an effort: what "auto" chose."""
    found = None
    for rec in _records(path):
        if rec.get("type") != "api-request":
            continue
        params = rec.get("params") or {}
        effort = (params.get("output_config") or {}).get("effort")
        if effort and params.get("model"):
            found = (str(params["model"]), str(effort))
    return found


def _strings(value: Any) -> Iterator[str]:
    """Every string inside a record (message text, tool inputs and results)."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


def session_model(path: str, ignore: tuple[str, ...] = ()) -> str | None:
    """The FreeCAD file a session works on: the file named in its last [FreeCAD] context line, else (older
    sessions) the last absolute .FCStd path in it that still exists. Files under `ignore` (the bridge's
    own safety copies) never count."""
    named = None
    mentioned: list[str] = []
    for rec in _records(path):
        if rec.get("type") == "user" and _is_prompt(rec):
            m = CONTEXT_FILE.match(_text((rec.get("message") or {}).get("content")))
            if m:
                named = m[1]
        if rec.get("type") in ("user", "assistant"):
            for text in _strings(rec.get("message")):
                if ".fcstd" in text.lower():
                    mentioned.extend(MODEL_PATH.findall(text))
    def usable(p: str) -> bool:
        return os.path.isfile(p) and not any(os.path.abspath(p).startswith(os.path.abspath(i) + os.sep)
                                             for i in ignore)

    if named and usable(named):
        return named
    return next((p for p in reversed(mentioned) if usable(p)), None)


def _is_prompt(rec: dict[str, Any]) -> bool:
    """A real user message (not a tool result or a sidechain)."""
    if rec.get("type") != "user" or rec.get("isSidechain"):
        return False
    content = (rec.get("message") or {}).get("content")
    if isinstance(content, list) and any(isinstance(c, dict) and c.get("type") == "tool_result" for c in content):
        return False
    return bool(_prompt(content))


def session_info(path: str) -> dict[str, Any]:
    info: dict[str, Any] = {"id": os.path.basename(path)[: -len(".jsonl")], "title": "", "turns": 0, "source": "",
                            "cwd": "", "updated": 0.0}
    try:
        info["updated"] = os.path.getmtime(path)
    except OSError:
        pass
    for rec in _records(path):
        if not _is_prompt(rec):
            continue
        info["turns"] += 1
        first = _prompt(rec["message"]["content"]).splitlines()[0]
        if not info["title"] and not first.startswith("/compact "):
            info["title"] = first[:60]
            info["source"] = SOURCES.get(rec.get("entrypoint", ""), rec.get("entrypoint", "") or "")
            info["cwd"] = rec.get("cwd", "")
    return info


def transcript(path: str, max_chars: int = 4000) -> list[tuple[str, str]]:
    """(role, text) pairs for redrawing a conversation: user, assistant text, tool calls."""
    out: list[tuple[str, str]] = []
    for rec in _records(path):
        if rec.get("isSidechain"):
            continue
        msg = rec.get("message") or {}
        if _is_prompt(rec):
            out.append(("user", _prompt(msg.get("content"))[:max_chars]))
        elif rec.get("type") == "assistant":
            content = msg.get("content")
            text = _text(content).strip()
            if text:
                out.append(("assistant", text[:max_chars]))
            for c in content if isinstance(content, list) else []:
                if isinstance(c, dict) and c.get("type") == "tool_use":
                    out.append(("tool", str(c.get("name", "")).split("__")[-1]))
    return out


def folder_sessions(cwd: str, exclude: set[str] | None = None, limit: int = 8) -> list[dict[str, Any]]:
    """Claude Code sessions in a working folder (terminal, Desktop app, panel), newest first."""
    folder = os.path.join(projects_dir(), encode_project(cwd))
    try:
        names = [n for n in os.listdir(folder) if n.endswith(".jsonl")]
    except OSError:
        return []
    paths = sorted((os.path.join(folder, n) for n in names), key=os.path.getmtime, reverse=True)
    out = []
    for p in paths:
        sid = os.path.basename(p)[: -len(".jsonl")]
        if exclude and sid in exclude:
            continue
        info = session_info(p)
        if info["turns"]:
            out.append(info)
        if len(out) >= limit:
            break
    return out


def delete_session_file(cwd: str, sid: str) -> bool:
    path = session_path(cwd, sid)
    if not path or not os.path.isfile(path):
        return False
    os.unlink(path)
    return True


# ---------- the panel's bookkeeping

class Store:
    """{doc_key: {"active": id or None, "items": [{"id", "title", "cwd", "created"}]}}, saved on every change."""

    def __init__(self, bridge_dir: Any) -> None:
        self.path = os.path.join(str(bridge_dir), FILE)
        self.data: dict[str, dict[str, Any]] = {}
        try:
            with open(self.path, encoding="utf-8") as f:
                self.data = json.load(f)
        except (OSError, ValueError):
            self._migrate(os.path.join(str(bridge_dir), OLD_FILE))
        self._name_again()

    def _name_again(self) -> None:
        """Older versions named a chat after the /compact request the panel had sent itself."""
        items = [c for d in self.data.values() for c in d.get("items", [])]
        names = {c["id"]: c["title"] for c in items if not str(c.get("title", "")).startswith("/compact ")}
        for c in items:
            if str(c.get("title", "")).startswith("/compact "):
                c["title"] = names.get(c["id"], "Conversation")

    def _migrate(self, old: str) -> None:
        try:
            with open(old, encoding="utf-8") as f:
                mapping = json.load(f)
        except (OSError, ValueError):
            return
        for key, sid in mapping.items():
            if isinstance(sid, str):
                cwd = os.path.dirname(key) if not key.startswith("unsaved:") else os.path.expanduser("~")
                self.data[key] = {"active": sid, "items": [{"id": sid, "title": "Earlier conversation", "cwd": cwd,
                                                            "created": time.time()}]}
        self._save()

    def _save(self) -> None:
        try:
            os.makedirs(os.path.dirname(self.path), mode=0o700, exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2)
            os.replace(tmp, self.path)
        except OSError:
            pass

    def _doc(self, key: str) -> dict[str, Any]:
        return self.data.setdefault(key, {"active": None, "items": []})

    def items(self, key: str) -> list[dict[str, Any]]:
        return list(self._doc(key)["items"]) if key in self.data else []

    def find(self, key: str, sid: str) -> dict[str, Any] | None:
        return next((c for c in self.items(key) if c["id"] == sid), None)

    def active(self, key: str) -> dict[str, Any] | None:
        doc = self.data.get(key)
        return self.find(key, doc["active"]) if doc and doc.get("active") else None

    def linked_ids(self) -> set[str]:
        return {c["id"] for d in self.data.values() for c in d.get("items", [])}

    def add(self, key: str, sid: str, title: str, cwd: str, parent: str | None = None,
            part: dict[str, str] | None = None) -> None:
        """A conversation of a document; with `parent` and `part` a sub chat that works on one part (or WHOLE)."""
        doc = self._doc(key)
        if not self.find(key, sid):
            item: dict[str, Any] = {"id": sid, "title": (part or {}).get("label") or title or "Conversation",
                                    "cwd": cwd, "created": time.time()}
            if parent and part:
                item.update(parent=parent, part=dict(part))
            doc["items"].append(item)
        doc["active"] = sid
        self._save()

    # Sub chats that are prepared but not started: a sub chat forks its main chat with its first message,
    # so until then it lives here, listed under its main chat (offered by Claude or opened by the user).

    def pending_subs(self, key: str) -> list[dict[str, Any]]:
        doc = self.data.get(key) or {}
        mains = {c["id"] for c in doc.get("items", [])}
        return [p for p in doc.get("pending_subs", []) if p.get("parent") in mains]

    def add_pending_sub(self, key: str, parent: str, part: dict[str, str]) -> None:
        """List a sub chat for `part` under its main chat (offered; nothing opens)."""
        doc = self._doc(key)
        subs = doc.setdefault("pending_subs", [])
        if not any(p["parent"] == parent and p["part"].get("name") == part.get("name") for p in subs):
            subs.append({"parent": parent, "part": dict(part)})
            self._save()

    def open_pending_sub(self, key: str, name: str, parent: str | None = None) -> bool:
        """Show a prepared sub chat (the main chat's own conversation is kept)."""
        doc = self._doc(key)
        match = next((p for p in self.pending_subs(key) if p["part"].get("name") == name
                      and (parent is None or p["parent"] == parent)), None)
        if match is None:
            return False
        doc["pending_open"] = {"parent": match["parent"], "name": name}
        doc["active"] = None
        self._save()
        return True

    def start_sub(self, key: str, parent: str, part: dict[str, str]) -> None:
        """Prepare a sub chat for one part and show it: it forks the main chat with its first message."""
        self.add_pending_sub(key, parent, part)
        self.open_pending_sub(key, part.get("name", ""), parent)

    def pending_sub(self, key: str) -> dict[str, Any] | None:
        """The prepared sub chat on screen, or None (also when a started conversation is shown)."""
        doc = self.data.get(key) or {}
        current = doc.get("pending_open")
        if doc.get("active") or not current:
            return None
        return next((p for p in self.pending_subs(key) if p["parent"] == current["parent"]
                     and p["part"].get("name") == current["name"]), None)

    def take_pending_sub(self, key: str) -> dict[str, Any]:
        """The shown sub chat's parent and part (empty when none), now started: no longer prepared."""
        current = self.pending_sub(key)
        doc = self.data.get(key) or {}
        doc.pop("pending_open", None)
        if current:
            doc["pending_subs"] = [p for p in doc.get("pending_subs", []) if p is not current]
        self._save()
        return {"parent": current["parent"], "part": current["part"]} if current else {}

    def discard_pending_sub(self, key: str, name: str, parent: str | None = None) -> None:
        doc = self.data.get(key) or {}
        doc["pending_subs"] = [p for p in doc.get("pending_subs", []) if not (
            p["part"].get("name") == name and (parent is None or p["parent"] == parent))]
        if (doc.get("pending_open") or {}).get("name") == name:
            doc.pop("pending_open", None)
        self._save()

    def nested(self, key: str) -> list[tuple[dict[str, Any], int]]:
        """Main chats in their order, each followed by its sub chats (depth 1). A sub chat whose main chat
        is gone stands alone."""
        items = self.ordered(key)
        ids = {c["id"] for c in items}
        out: list[tuple[dict[str, Any], int]] = []
        for c in items:
            if c.get("parent") in ids:
                continue
            out.append((c, 0))
            subs = [s for s in items if s.get("parent") == c["id"]]
            out.extend((s, 1) for s in sorted(subs, key=lambda s: s.get("created", 0)))
        return out

    def replace(self, key: str, old: str, new: str) -> None:
        item = self.find(key, old)
        if item:
            item["id"] = new
            doc = self.data[key]
            for sub in (*doc.get("items", []), *doc.get("pending_subs", []), doc.get("pending_open") or {}):
                if sub.get("parent") == old:                 # its sub chats stay under it
                    sub["parent"] = new
            if self.data[key].get("active") == old:
                self.data[key]["active"] = new
            self._save()

    def set_active(self, key: str, sid: str | None) -> None:
        self._doc(key)["active"] = sid
        self._save()

    def start_new(self, key: str) -> None:
        (self.data.get(key) or {}).pop("pending_open", None)        # prepared sub chats stay listed
        self.set_active(key, None)

    def rename(self, key: str, sid: str, title: str) -> None:
        item = self.find(key, sid)
        if item and title.strip():
            item["title"] = title.strip()[:80]
            self._save()

    def ordered(self, key: str) -> list[dict[str, Any]]:
        """Pinned first, then the user's drag order, then the most recent activity. Opening a
        conversation changes nothing; a new message (touch) moves it to the top."""
        order = self._doc(key).get("order", []) if key in self.data else []
        rank = {sid: i for i, sid in enumerate(order)}
        items = self.items(key)
        return sorted(items, key=lambda c: (not c.get("pinned", False), rank.get(c["id"], len(rank)),
                                            -c.get("updated", c.get("created", 0))))

    def touch(self, key: str, sid: str, when: float | None = None) -> None:
        """New activity in a conversation: it moves to the top of its project."""
        item = self.find(key, sid)
        if not item:
            return
        item["updated"] = when if when is not None else time.time()
        order = self._doc(key).get("order")
        if order:
            self._doc(key)["order"] = [sid] + [i for i in order if i != sid]
        self._save()

    def label(self, key: str) -> str:
        """The model's name: its file's, or for one that was never saved the label it had."""
        if not key.startswith(("unsaved:", "<")):
            return os.path.splitext(os.path.basename(key))[0] or key
        saved = (self.data.get(key) or {}).get("label")
        if saved:
            return saved
        if key.startswith("unsaved:"):
            return key[len("unsaved:"):]
        return "No document"

    def set_label(self, key: str, label: str) -> None:
        if label and (self.data.get(key) or {}).get("label") != label:
            self._doc(key)["label"] = label
            self._save()

    def rekey(self, old: str, new: str) -> None:
        """A document got a new key (saved for the first time, or saved under another name)."""
        if old == new or old not in self.data:
            return
        moved = self.data.pop(old)
        target = self.data.setdefault(new, {"active": None, "items": []})
        target["items"] = target.get("items", []) + [c for c in moved.get("items", [])
                                                      if c["id"] not in {i["id"] for i in target.get("items", [])}]
        target["active"] = moved.get("active") or target.get("active")
        for part in ("pending_subs", "order"):                   # sub chats not started yet, and the user's order
            if moved.get(part):
                target[part] = target.get(part, []) + [x for x in moved[part] if x not in target.get(part, [])]
        if moved.get("pending_open") and not target.get("active"):
            target["pending_open"] = moved["pending_open"]
        if moved.get("label") and not target.get("label"):
            target["label"] = moved["label"]
        self._save()

    def groups(self, current: str) -> list[dict[str, Any]]:
        """Conversations grouped by project (document): the current one first, then by recent activity."""
        def latest(key: str) -> float:
            return max((c.get("updated", c.get("created", 0)) for c in self.items(key)), default=0)

        keys = [k for k in self.data if self.items(k)]
        keys.sort(key=lambda k: (k != current, -latest(k)))
        if current not in keys:
            keys.insert(0, current)
        return [{"key": k, "label": self.label(k), "items": self.ordered(k)} for k in keys]

    def set_order(self, key: str, ids: list[str]) -> None:
        self._doc(key)["order"] = [i for i in ids if self.find(key, i)]
        self._save()

    def pin(self, key: str, sid: str, pinned: bool) -> None:
        item = self.find(key, sid)
        if item:
            item["pinned"] = bool(pinned)
            self._save()

    def move(self, src: str, dst: str, sid: str) -> None:
        """Hand a conversation over to another document (it becomes that document's active one)."""
        item = self.find(src, sid)
        if not item or src == dst:
            return
        self.remove(src, sid)
        doc = self._doc(dst)
        doc["items"].append(item)
        doc["active"] = sid
        self._save()

    def remove(self, key: str, sid: str) -> None:
        doc = self._doc(key)
        doc["items"] = [c for c in doc["items"] if c["id"] != sid]
        doc["order"] = [i for i in doc.get("order", []) if i != sid]
        if doc.get("active") == sid:
            doc["active"] = doc["items"][-1]["id"] if doc["items"] else None
        self._save()
