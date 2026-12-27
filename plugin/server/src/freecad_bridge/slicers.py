"""No slicer program is ever looked for, read or started: the print files are made without one.

The bridge itself has no such code. Claude writes code and shell commands of its own, though, and went looking for
the slicers installed on the machine. This file stops that in both places: `refused` for Python code (run_python,
run_headless), `deny_rules` for the shell and file tools of the chat. Identical copy in addon and server.
"""

from __future__ import annotations

import re

# product names as they appear in paths and commands
NAMES = ("AnycubicSlicer", "Anycubic Slicer", "OrcaSlicer", "Orca Slicer", "orca-slicer", "BambuStudio", "Bambu Studio",
         "bambu-studio", "PrusaSlicer", "Prusa Slicer", "prusa-slicer", "SuperSlicer", "superslicer", "UltiMaker Cura",
         "Ultimaker Cura", "UltiMaker-Cura", "Ultimaker-Cura", "CuraEngine", "ElegooSlicer", "QIDISlicer", "QIDIStudio",
         "Creality Print", "CrealityPrint", "FlashPrint", "Simplify3D", "ideaMaker", "Slic3r", "slic3r", "ChituBox",
         "CHITUBOX", "LycheeSlicer")
_NAME = re.compile("|".join(sorted({re.escape(n).replace(r"\ ", r"[ _-]?") for n in NAMES})), re.I)
# a name alone is only text (a note, a label); together with one of these the code reaches for the program
_REACH = re.compile(r"subprocess|\bos\s*\.\s*(system|popen|exec|spawn|startfile|listdir|scandir|walk|path)|\bpopen\b|"
                    r"QProcess|startDetached|openUrl|\bopen\s*\(|\bglob\b|\bPath\s*\(|shutil|/Applications|\.app\b|\.exe\b|"
                    r"AppImage|Program Files|Application Support|AppData|\.config", re.I)
WHY = ("No slicer: this tool works without any slicer program, by the user's decision. Do not look for one, read its "
       "files or start it. print_export writes the print files, slice_check simulates the print, check_print checks "
       "the geometry; the user opens the finished file in a slicer themselves.")


def refused(code: str) -> str:
    """Why this code must not run, or "" when it does not reach for a slicer program."""
    plain = re.sub(r"(?m)^\s*#.*$", "", code)
    return WHY if _NAME.search(plain) and _REACH.search(plain) else ""


def deny_rules() -> list[str]:
    """Claude Code permission rules for the chat; a deny rule holds in every permission mode."""
    rules = [f"Bash(*{name}*)" for name in NAMES]
    rules += [f"PowerShell(*{name}*)" for name in NAMES]
    rules += [f"Bash(*grep*{word}*)" for word in ("slicer", "Slicer", "slic|", "|slic", "|orca", "orca|")]
    for folder in ("//Applications", "~/Applications", "~/Library/Application Support", "~/.config",
                   "~/AppData/Roaming", "//c/Program Files"):
        rules += [f"Read({folder}/*{name}*/**)" for name in ("Slicer", "slicer", "BambuStudio", "Cura")]
    return rules
