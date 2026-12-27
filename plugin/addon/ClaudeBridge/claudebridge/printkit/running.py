"""What is being exported right now, for everyone who shows it: started by Claude, the 3D print window or a button.
The job in freecadcmd writes its step into a small file; here it is read. No FreeCAD, no Qt: unit-tested."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable
from typing import Any

FILE = "progress.json"
STEPS = {
    "en": {"start": "Starting", "read": "Reading the model", "clean": "Cleaning overlaps",
           "whole": "Writing the whole model",
           "group": "Choosing what prints together", "joints": "Finding joints", "cut": "Cutting pegs and pockets",
           "lay": "Laying parts on the bed", "files": "Writing the files", "of": "{done} of {all}",
           "step": "Step {n} of {steps}: {text}"},
    "de": {"start": "Wird gestartet", "read": "Modell wird gelesen", "clean": "Überschneidungen werden bereinigt",
           "whole": "Ganzes Modell wird geschrieben", "group": "Aufteilung wird gewählt",
           "joints": "Verbindungen werden gesucht",
           "cut": "Zapfen und Taschen werden geschnitten", "lay": "Teile werden auf das Druckbett gelegt",
           "files": "Dateien werden geschrieben", "of": "{done} von {all}", "step": "Schritt {n} von {steps}: {text}"},
}


def steps_for(options: dict[str, Any]) -> list[str]:
    """The steps this export will take, in order."""
    whole = ["whole"] if options.get("whole", True) and not options.get("plan_only") else []
    split = ["group", "joints", "cut", "lay", "files"] if options.get("split", True) else []
    return ["read", "clean", *whole, *split]


class Writer:
    """In the job: say which step is running. A missing or full disk must not stop the export."""

    def __init__(self, path: str, steps: list[str]) -> None:
        self.path, self.steps, self.last = path, steps, 0.0

    def __call__(self, key: str, done: int = 0, of: int = 0) -> None:
        now = time.monotonic()
        if not self.path or key not in self.steps or (done and now - self.last < 0.3):
            return
        self.last = now
        try:
            with open(self.path + ".new", "w", encoding="utf-8") as f:
                json.dump({"key": key, "n": self.steps.index(key) + 1, "steps": len(self.steps), "done": done,
                           "all": of}, f)
            os.replace(self.path + ".new", self.path)
        except OSError:
            pass


def read(path: str) -> dict[str, Any]:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def words(step: dict[str, Any], lang: str = "en") -> str:
    t = STEPS[lang]
    if not step:
        return t["start"]
    text = t[step["key"]]
    if step.get("all"):
        text += f" ({t['of'].format(done=step['done'], all=step['all'])})"
    return t["step"].format(n=step["n"], steps=step["steps"], text=text)


def share(step: dict[str, Any]) -> float:
    """How far it is, 0 to 1: by steps, not by time (nobody knows the time beforehand)."""
    if not step:
        return 0.0
    return (step["n"] - 1 + (step["done"] / step["all"] if step.get("all") else 0.0)) / step["steps"]


class Job:
    def __init__(self, title: str, cancel: Callable[[], Any], progress: str = "", keep: bool = False) -> None:
        self.title, self.progress, self.keep, self._cancel = title, progress, keep, cancel
        self.started = time.time()
        self.ended = 0.0
        self.state = "running"                 # running, done, failed, stopped
        self.text = self.folder = ""

    def cancel(self) -> None:
        if self.state == "running":
            self._end("stopped", "Nothing more is written.")
            self._cancel()

    def end(self, ok: bool, text: str = "", folder: str = "") -> None:
        """keep: the result stays in view until the user closes it; else it is shown elsewhere."""
        if self.state == "running":
            self.folder = folder
            self._end("done" if ok else "failed", text)
            if ok and not self.keep:
                dismiss(self)

    def _end(self, state: str, text: str) -> None:
        self.state, self.text, self.ended = state, text, time.time()


_jobs: list[Job] = []


def begin(title: str, cancel: Callable[[], Any], progress: str = "", keep: bool = False) -> Job:
    _jobs[:] = [j for j in _jobs if j.state == "running"]       # a new one replaces old results
    _jobs.append(Job(title, cancel, progress, keep))
    return _jobs[-1]


def dismiss(job: Job) -> None:
    if job in _jobs:
        _jobs.remove(job)


def shown() -> Job | None:
    """The job to show: a running one before a finished one."""
    return next((j for j in _jobs if j.state == "running"), _jobs[-1] if _jobs else None)


def active() -> list[Job]:
    return [j for j in _jobs if j.state == "running"]
