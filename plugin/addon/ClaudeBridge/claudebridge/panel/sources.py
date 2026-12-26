"""What Claude looks at and where it comes from: the pictures a tool gave it, the web pages it reads and the
files it loads. The chat shows them, so the user can see whether it is the right thing. The pictures are the
very ones Claude got, taken from Claude Code's output: the addon itself loads nothing from the web. No FreeCAD
or Qt imports: unit-tested.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import html
import json
import os
import re
import shlex
from typing import Any

TYPES = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "image/gif": ".gif"}
KEEP = 400               # saved pictures; the oldest go first
MAX_PICTURES = 4         # of one tool call in the chat (a PDF can bring many pages)
MAX_HITS = 6
MAX_LINKS = 4
COMPARES = ("compare_to_picture",)
STUDY = "study_picture"
_URL = re.compile(r"https?://[^\s\"'<>|)\\`]+", re.I)
_PARTS = re.compile(r"https?://(?:[^/@?#\\\s]*@)?([^/:?#\\\s]+)(?::\d+)?([^?#\s]*)", re.I)     # host and path


# ----- pictures

def save_picture(folder: str, media_type: str, data: str) -> str | None:
    """The picture as a file named by its content, so the same one is kept once."""
    ending = TYPES.get(media_type)
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        return None
    if ending is None or not raw:
        return None
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, hashlib.sha256(raw).hexdigest()[:24] + ending)
    if not os.path.exists(path):
        with open(path, "wb") as f:
            f.write(raw)
    else:
        os.utime(path)
    return path


def prune(folder: str, keep: int = KEEP) -> None:
    files = [e.path for e in os.scandir(folder) if e.is_file()]
    for path in sorted(files, key=os.path.getmtime, reverse=True)[keep:]:
        os.unlink(path)


def is_comparison(name: str) -> bool:
    return name in COMPARES


def _close_up(name: str, inp: dict[str, Any]) -> bool:
    return name == STUDY and bool(inp.get("tile") or inp.get("crop"))


def is_wide(name: str, inp: dict[str, Any]) -> bool:
    """Several pictures side by side: shown larger."""
    return is_comparison(name) or _close_up(name, inp)


def _picture_path(name: str, inp: dict[str, Any]) -> str:
    shows = name in (*COMPARES, "image_to_3d", STUDY, "Read")
    return str(inp.get("path") or inp.get("file_path") or "") if shows else ""


def captions(name: str, inp: dict[str, Any], count: int, came_from: dict[str, str]) -> list[str]:
    path = _picture_path(name, inp)
    if not path:
        return ["Claude looks at the model"] * count
    file = os.path.basename(path)
    about = [str(inp["tile"])] if inp.get("tile") else ["detail"] if inp.get("crop") else []
    if file in came_from:
        about.append(f"from {host(came_from[file])}")
    file += f" ({', '.join(about)})" if about else ""
    if _close_up(name, inp):
        views = "picture, brightened, detail" + (", height guess" if inp.get("light") or inp.get("known") else "")
        return [f"Claude reads the details of {file}: {views}"] * count
    if not is_comparison(name):
        return [f"Claude looks at {file}"] * count
    views = inp.get("views")
    views = [str(v) for v in views] if isinstance(views, list) and views else ["current"]
    return [f"{file} ↔ model, {views[i] if i < len(views) else i + 1}" for i in range(count)]


# ----- the web

def host(url: str) -> str:
    m = _PARTS.match(url)
    return m.group(1).lower() if m else ""


def _path(url: str) -> str:
    m = _PARTS.match(url)
    return m.group(2) if m else ""


def _is_web(url: Any) -> bool:
    return isinstance(url, str) and url.lower().startswith(("https://", "http://")) and bool(host(url))


def _link(url: str, text: str = "") -> str:
    if not text:                                  # without the query: it may hold a key, and it is long
        text = host(url) + _path(url).rstrip("/")
        text = text if len(text) <= 80 else text[:80] + "…"
    return f"<a href='{html.escape(url, quote=True)}'>{html.escape(text)}</a>"


def _loaded(inp: dict[str, Any]) -> list[str]:
    """Web addresses a command or script names. The text of a written file does not count: it loads nothing."""
    text = " ".join(str(inp[k]) for k in ("command", "code") if inp.get(k))
    return [u for u in dict.fromkeys(m.rstrip(".,;:") for m in _URL.findall(text)) if _is_web(u)]


def downloads(command: str) -> dict[str, str]:
    """File name -> address, for curl and wget calls that say where they write. Names from variables are left out:
    better no source than a wrong one."""
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|\n")
        lexer.whitespace, lexer.whitespace_split = " \t\r", True
        words = list(lexer)
    except ValueError:
        return {}
    calls: list[list[str]] = [[]]
    for w in words:
        if w and set(w) <= set(";&|\n"):
            calls.append([])
        else:
            calls[-1].append(w)
    out: dict[str, str] = {}
    for call in calls:
        tool = next((os.path.basename(w) for w in call if os.path.basename(w) in ("curl", "wget")), "")
        urls = [w for w in call if _is_web(w)]
        if not tool or len(urls) != 1:
            continue
        flags = ("-o", "--output") if tool == "curl" else ("-O", "--output-document")
        name = next((call[i + 1] for i, w in enumerate(call[:-1])
                     if w in flags or (w[:1] == "-" and w[1:2] != "-" and len(w) > 2 and w[-1] == flags[0][1])), "")
        if not name and (tool == "wget" or any(w == "--remote-name" or re.fullmatch(r"-[a-zA-Z]*O[a-zA-Z]*", w)
                                               for w in call)):
            name = _path(urls[0])
        name = os.path.basename(name)
        if name and "$" not in name:
            out[name] = urls[0]
    return out


def web_start(name: str, inp: dict[str, Any], t: dict[str, str]) -> str:
    """Shown as soon as Claude opens a page or loads a file."""
    if name == "WebFetch":
        if not _is_web(inp.get("url")):
            return ""
        what = str(inp.get("prompt") or "").strip().replace("\n", " ")
        what = what if len(what) <= 160 else what[:160] + "…"
        asks = f"<br><font color='{t['muted']}'><small>looks for: {html.escape(what)}</small></font>" if what else ""
        return f"<div>reads {_link(inp['url'])}{asks}</div>"
    urls = _loaded(inp)
    if not urls:
        return ""
    more = f" and {len(urls) - MAX_LINKS} more" if len(urls) > MAX_LINKS else ""
    return f"<div>web address: {', '.join(_link(u) for u in urls[:MAX_LINKS])}{more}</div>"


def search_hits(text: str) -> list[tuple[str, str]]:
    """(title, address) of a web search, from the "Links: [...]" lists in Claude Code's answer."""
    out: dict[str, str] = {}
    for m in re.finditer(r"Links:\s*(?=\[)", text):
        try:
            found, _ = json.JSONDecoder().raw_decode(text, m.end())
        except ValueError:
            continue
        for hit in found:
            if isinstance(hit, dict) and _is_web(hit.get("url")):
                out.setdefault(hit["url"], str(hit.get("title") or host(hit["url"])))
    return [(title, url) for url, title in out.items()]


def web_found(name: str, text: str, t: dict[str, str]) -> str:
    """Shown when a web search has its answer."""
    hits = search_hits(text) if name == "WebSearch" else []
    if not hits:
        return ""
    rows = [f"<br>• {_link(url, title[:90])} <font color='{t['muted']}'><small>{html.escape(host(url))}</small></font>"
            for title, url in hits[:MAX_HITS]]
    more = f"<br><font color='{t['muted']}'><small>{len(hits) - MAX_HITS} more</small></font>" \
        if len(hits) > MAX_HITS else ""
    return f"<div>found:{''.join(rows)}{more}</div>"


# ----- the status line

def doing(name: str, inp: dict[str, Any]) -> str:
    """What the status line says while the tool runs; "" for tools that need no more than their name."""
    path = _picture_path(name, inp)
    file = os.path.basename(path)
    if is_comparison(name) and file:
        return f"Comparing the model with {file}"
    if file and (name in ("image_to_3d", STUDY) or file.lower().endswith((*TYPES.values(), ".jpeg"))):
        return f"Looking at {file}"
    if name == "WebFetch" and _is_web(inp.get("url")):
        return f"Reading {host(inp['url'])}"
    if name == "WebSearch" and inp.get("query"):
        return f"Searching the web for “{str(inp['query'])[:60]}”"
    came = downloads(str(inp.get("command") or ""))
    return f"Loading {next(iter(came))} from {host(next(iter(came.values())))}" if came else ""
