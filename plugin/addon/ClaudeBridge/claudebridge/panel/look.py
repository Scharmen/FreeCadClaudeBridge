"""How the chat looks: the colours, what a step is called, and the pieces that are drawn from Qt's rich text
(change line, files, print check). Messages, cards and buttons are widgets, see chat_view.py. No FreeCAD or Qt
imports: unit-tested.
"""

from __future__ import annotations

import html
from typing import Any

ACCENT = "#d97757"          # Claude's orange

STEP_TEXTS = {
    "run_python": "Ran FreeCAD code", "run_headless": "Computed in the background",
    "run_command": "Ran a FreeCAD command", "make_part": "Built a part", "sculpt": "Sculpted a figure",
    "view": "Looked at the model", "inspect_views": "Looked at the model",
    "compare_to_picture": "Compared with a picture", "image_to_3d": "Read a picture",
    "export": "Exported", "print_export": "Made the print files", "import": "Imported a file",
    "document": "Worked on the document", "selection": "Read the selection", "get_tree": "Read the model",
    "get_object": "Measured", "get_changes": "Read the changes", "get_console": "Read FreeCAD's messages",
    "api_help": "Looked up FreeCAD's API", "design_notes": "Wrote design notes",
    "design_library": "Looked up a design", "record_feedback": "Noted your feedback",
    "status": "Checked the connection", "sub_chat": "Prepared sub chats", "flex_test": "Tested the bending",
    "check_print": "Checked the print", "check_fit": "Checked the fit", "slice_check": "Checked the layers",
    "Bash": "Ran a command", "Read": "Read a file", "Edit": "Edited a file", "Write": "Wrote a file",
    "Glob": "Searched files", "Grep": "Searched files", "WebSearch": "Searched the web",
    "WebFetch": "Read a web page", "Task": "Asked a helper", "Agent": "Asked a helper", "Skill": "Read instructions",
}


def step_text(name: str) -> str:
    """What a finished step is called in the chat."""
    if name in STEP_TEXTS:
        return STEP_TEXTS[name]
    return "Checked the model" if name.startswith("check_") else f"Used {name}"


def theme(dark: bool = False) -> dict[str, str]:
    if dark:
        return {"page": "#1f1f1e", "text": "#ececea", "bubble": "#32322f", "card": "#282826", "line": "#42423e",
                "hover": "#3a3a37", "muted": "#a5a49d", "link": "#7fb2f0", "ok": "#5cc98a", "error": "#ff8a80",
                "error_bg": "#3a2523", "table_head": "#32322f", "table_line": "#42423e", "zebra": "#252523",
                "accent": ACCENT}
    return {"page": "#fcfbf8", "text": "#1f1e1c", "bubble": "#efede6", "card": "#ffffff", "line": "#dad7ce",
            "hover": "#e9e6dd", "muted": "#68665f", "link": "#2563b0", "ok": "#1e7a45", "error": "#b3261e",
            "error_bg": "#fdecea", "table_head": "#f1eee6", "table_line": "#dad7ce", "zebra": "#f8f6f1",
            "accent": ACCENT}


TOKENS = {name: f"@{name}@" for name in theme()}      # stands for a colour in stored entries


def paint(fragment: str, t: dict[str, str]) -> str:
    """A stored entry in the colours of the current theme."""
    for name, token in TOKENS.items():
        fragment = fragment.replace(token, t[name])
    return fragment


def changes_line(summary: dict[str, Any], t: dict[str, str]) -> str:
    parts = []
    for key in ("created", "changed", "deleted"):
        names = summary.get(key) or []
        if names:
            shown = ", ".join(html.escape(str(n)) for n in names[:4]) + (" …" if len(names) > 4 else "")
            parts.append(f"<b>{len(names)}</b> {key} <font color='{t['muted']}'>{shown}</font>")
    return f"<div>{' &nbsp;·&nbsp; '.join(parts)}</div>" if parts else ""


def footer(parts: list[str], t: dict[str, str]) -> str:
    return f"<div><font color='{t['muted']}'><small>{' · '.join(parts)}</small></font></div>"


def markdown_for_qt(md: str) -> str:
    """Qt's Markdown reader loses a table, and all text after it, when a cell holds HTML such as <br> (which
    Claude uses for line breaks in cells). Cells cannot hold several lines in Qt anyway: join them with " · ";
    outside tables a <br> becomes a Markdown line break."""
    import re

    br = re.compile(r"\s*<br\s*/?>\s*", re.I)
    lines = []
    for line in md.split("\n"):
        if line.lstrip().startswith("|"):
            lines.append(br.sub(" · ", line))
        else:
            lines.append(br.sub("  \n", line))
    return "\n".join(lines)


FILE_TYPES = ("fcstd", "step", "stp", "iges", "igs", "brep", "stl", "3mf", "obj", "ply", "amf", "dxf", "svg",
              "pdf", "png", "jpg", "jpeg", "gcode", "bgcode", "zip", "csv", "json", "txt", "md", "html")
# nothing in this list runs when it is opened (no .py or macros: Windows would execute them)
_PATH = None


def _path_re() -> Any:
    import re

    global _PATH
    if _PATH is None:
        _PATH = re.compile(r"(?:[A-Za-z]:[\\/]|/)[^\n\"'<>|*?]{0,400}?\.(?:" + "|".join(FILE_TYPES) + r")\b", re.I)
    return _PATH


def _strings(value: Any) -> Any:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


def files_in(text: str) -> list[str]:
    """Absolute file paths in a tool result (JSON or plain text), also with spaces in them. A match that
    swallowed words before the real path ("the folder /a contains /a/b.stl") yields each later start too;
    the caller keeps the ones that exist."""
    import json

    try:
        texts = list(_strings(json.loads(text)))
    except (ValueError, TypeError):
        texts = [text]
    out: list[str] = []
    for t in texts:
        for m in _path_re().finditer(t):
            cand = m.group(0)
            starts = [0] + [i + 1 for i, ch in enumerate(cand) if ch == " " and cand[i + 1:i + 2] in ("/", "\\")
                            or (ch == " " and len(cand) > i + 3 and cand[i + 2] == ":")]
            for s in starts:
                if cand[s:] not in out:
                    out.append(cand[s:])
    return out


def fresh_files(candidates: list[str], since: float, skip: list[str]) -> list[str]:
    """The candidates that exist as files, were written at or after `since`, and are not in a skipped folder
    (temporary files, the bridge's own copies); each once."""
    import os

    skip_dirs = [os.path.normcase(os.path.abspath(d)) + os.sep for d in skip if d]
    out: list[str] = []
    for c in candidates:
        try:
            if not os.path.isfile(c) or os.path.getmtime(c) < since:
                continue
        except OSError:
            continue
        norm = os.path.normcase(os.path.abspath(c))
        if any(norm.startswith(d) for d in skip_dirs) or any(os.path.samefile(c, o) for o in out):
            continue
        out.append(c)
    return out


def files_table(paths: list[str], t: dict[str, str], browser: str) -> str:
    """New files of this answer: the name opens the file, the second link shows it in its folder."""
    import os

    if not paths:
        return ""
    rows = []
    for p in paths[:8]:
        folder = os.path.basename(os.path.dirname(p)) or p
        rows.append(f"<tr><td><a href='open:{html.escape(p, quote=True)}'>{html.escape(os.path.basename(p))}</a>"
                    f"</td><td><a href='reveal:{html.escape(p, quote=True)}'>Show in {browser}</a> "
                    f"<font color='{t['muted']}'>({html.escape(folder)})</font></td></tr>")
    more = f"<tr><td colspan='2'><font color='{t['muted']}'>… {len(paths) - 8} more</font></td></tr>" \
        if len(paths) > 8 else ""
    return (f"<div><b>New files</b></div><table cellspacing='0' cellpadding='3'>{''.join(rows)}{more}</table>")


# ---------- before and after

def changed_cells(a: bytes, b: bytes, width: int, height: int, threshold: int = 24) -> set[tuple[int, int]]:
    """Where two small pictures (4 bytes per pixel, same size) differ."""
    out = set()
    for i in range(0, min(len(a), len(b), width * height * 4), 4):
        if a[i:i + 3] != b[i:i + 3] and sum(abs(a[i + k] - b[i + k]) for k in range(3)) > threshold:
            out.add(((i // 4) % width, i // 4 // width))
    return out


def outline(cells: set[tuple[int, int]], grow: int = 1) -> list[tuple[int, int, int, int]]:
    """The lines around the changed places, in cell units (x0, y0, x1, y1), a little outside of them."""
    span = range(-grow, grow + 1)
    big = {(x + dx, y + dy) for x, y in cells for dx in span for dy in span}
    lines = []
    for x, y in big:
        for neighbour, line in (((x - 1, y), (x, y, x, y + 1)), ((x + 1, y), (x + 1, y, x + 1, y + 1)),
                                ((x, y - 1), (x, y, x + 1, y)), ((x, y + 1), (x, y + 1, x + 1, y + 1))):
            if neighbour not in big:
                lines.append(line)
    return lines


def pictures(items: list[tuple[str, str]], width: int, t: dict[str, str], caption: str = "") -> str:
    """Pictures side by side, (label, path); a click opens one in full size."""
    cells = "".join(
        f"<td><font color='{t['muted']}'><small>{html.escape(label)}</small></font><br>"
        f"<a href='open:{html.escape(path, quote=True)}'><img src='{file_url(path)}' width='{width}'></a></td>"
        for label, path in items)
    below = f"<div><font color='{t['muted']}'><small>{html.escape(caption)}</small></font></div>" if caption else ""
    return f"<table cellspacing='4' cellpadding='0' style='margin-top:6px'><tr>{cells}</tr></table>{below}"


def file_url(path: str) -> str:
    from pathlib import Path

    return html.escape(Path(path).as_uri(), quote=True)


def check_table(report: dict[str, Any], t: dict[str, str]) -> str:
    """The print check's answer in words: what must be fixed (✗) and what depends on the printer (!)."""
    rows = []
    prints = report.get("prints") or []
    for p in prints:
        found = [("✗", t["error"], x) for x in p.get("problems") or []] + \
                [("!", t["muted"], x) for x in p.get("warnings") or []]
        if not found:
            continue
        names = p.get("objects") or []
        rows.append(f"<tr><td colspan='2'><b>{html.escape(', '.join(map(str, names[:4])))}"
                    f"{' …' if len(names) > 4 else ''}</b></td></tr>")
        for sign, color, x in found[:6]:
            fix = f"<br><font color='{t['muted']}'>{html.escape(str(x['fix']))}</font>" if x.get("fix") else ""
            rows.append(f"<tr><td><font color='{color}'>{sign}</font></td><td>{html.escape(str(x.get('cause', '')))}"
                        f"{fix}</td></tr>")
    head = (f"<font color='{t['ok']}'>✓ Ready to print</font>" if report.get("ok") and prints
            else "Nothing to check" if not prints else f"<font color='{t['error']}'>Fix before printing</font>")
    return (f"<div><b>Print check: {head}</b></div>"
            + (f"<table cellspacing='0' cellpadding='4'>{''.join(rows)}</table>" if rows else ""))
