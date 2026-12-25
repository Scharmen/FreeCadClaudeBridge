"""Saving the models Claude changes: after each step, and once more when the answer is done.

Work that only lived in the open FreeCAD was lost when FreeCAD closed or crashed. The setting chat.autosave switches
both off. FreeCAD's backup file (.FCBak) keeps the model as it was before the answer.
"""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import FreeCAD as App
import FreeCADGui as Gui

from . import look
from .stream import step_save_due, turn_summary


@contextmanager
def _no_backup() -> Iterator[None]:
    """A second save within one answer must not push the model from before the answer out of the backup file."""
    prefs = App.ParamGet("User parameter:BaseApp/Preferences/Document")
    was = prefs.GetBool("CreateBackupFiles", True)
    prefs.SetBool("CreateBackupFiles", False)
    try:
        yield
    finally:
        prefs.SetBool("CreateBackupFiles", was)


class SavingMixin:
    saved_models: dict[str, tuple[float, float]]  # in this answer: document -> when it was saved, how long it took

    @staticmethod
    def _saves() -> bool:
        from ..bridge import paths as bpaths
        from ..bridge import settings as bsettings

        try:
            return bool(bsettings.load(bpaths.bridge_dir())["chat.autosave"])
        except Exception:  # noqa: BLE001
            return True

    def _save_model(self, doc: Any) -> None:
        from ..bridge.ops import save_document
        from .dock import _executor

        started = time.monotonic()
        if doc.Name in self.saved_models:
            with _no_backup():
                save_document(doc, ex=_executor())
        else:
            save_document(doc, ex=_executor())
        now = time.monotonic()
        self.saved_models[doc.Name] = (now, now - started)

    def _save_step(self, result: str) -> None:
        """A step is done: save what it changed. A model that takes long to save is saved less often."""
        names = turn_summary([result])["documents"]
        if not names or not self._saves():
            return
        for name in names:
            if name not in App.listDocuments():
                continue
            doc = App.getDocument(name)
            gdoc = Gui.getDocument(name)
            if not doc.FileName or not gdoc.Modified or gdoc.getInEdit() is not None \
                    or not step_save_due(self.saved_models.get(name), time.monotonic()):
                continue
            try:
                self._save_model(doc)
            except Exception:  # noqa: BLE001, S112 (the save after the answer reports it)
                continue

    def _autosave(self) -> None:
        """The answer is done: save the models it changed."""
        on = self._saves()
        saved, unsaved = [], []
        for name in (getattr(self, "last_summary", None) or {}).get("documents") or []:
            if name not in App.listDocuments():
                continue
            doc = App.getDocument(name)
            if not doc.FileName:
                unsaved.append(doc.Label)
            elif on:
                try:
                    if name not in self.saved_models or Gui.getDocument(name).Modified:
                        self._save_model(doc)
                    saved.append(os.path.basename(doc.FileName))
                except Exception as exc:  # noqa: BLE001 (read-only file, full disk)
                    self._note(f"Could not save {doc.Label}: {exc}", error=True)
        if saved:
            self._append(look.footer([f"Saved {', '.join(saved)}"], self._theme()))
        if unsaved:
            self._note(f"{', '.join(unsaved)} has no file yet, so it is lost when FreeCAD closes: ask Claude to "
                       "save it, or use File → Save As.")
