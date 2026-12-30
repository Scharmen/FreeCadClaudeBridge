"""A chat whose model is not open and cannot be opened: never saved, moved, deleted or damaged.

Such a chat used to be handed to the model in front with the click that opened it, although it had nothing to do with
it. Now it is only shown, stays where it is, and the user says where it goes on.
"""

from __future__ import annotations

import html
import os
from typing import Any

import FreeCAD as App
from PySide import QtCore

from . import debuglog
from .common import NO_DOC, _doc_key, _save_history, doc_key

CARD = "nomodel"


class WithoutModelMixin:
    def _show_without_model(self, key: str) -> None:
        """Show a chat (the active one of `key`) although its model is not there."""
        if self.ending or self._working():
            return
        debuglog.log("without_model", key=key)
        _save_history(self._hist_key(), self.view.toHtml())
        self._close_session()
        self.current_key = key
        self._render_active()
        self._offer_a_model()

    def _offer_a_model(self) -> None:
        key, front = self.current_key, App.ActiveDocument
        name = self.store.label(key)
        if key.startswith("unsaved:"):
            why = f"\"{name}\" is not open, and there is no file of it."
        elif os.path.isfile(key):
            why = f"FreeCAD could not open {key}."
        else:
            why = f"There is no file {key} any more. If you moved it, open it in FreeCAD first."
        text = html.escape(f"{why} The chat is only shown; nothing was changed. Where should it go on?")
        buttons = [["New, empty model", "alone:new", "option"]]
        if front is not None:
            if self.store.active(key) is not None:
                buttons.append([f"Add to {front.Label}", "alone:here", "option"])
            buttons.append([f"Back to {front.Label}", "alone:back", "deny"])
        data = {"title": "Its model is not open", "html": text, "rows": [{"html": "", "buttons": buttons}]}
        if self.view.open_card(CARD) is None:
            self.view.add("card", id=CARD, **data)
        else:
            self.view.change_card(CARD, **data)
        _save_history(self._hist_key(), self.view.toHtml())

    def _on_alone_link(self, what: str) -> None:
        key = self.current_key
        if self._working() or self.view.open_card(CARD) is None:
            return
        if what == "back":
            self.switch_document()
            return
        item, front = self.store.active(key), App.ActiveDocument
        if what == "here":
            if item is None or front is None or doc_key(front) == key:
                return
            self.store.move(key, doc_key(front), item["id"])
            doc = front
        else:
            name = self.store.label(key)
            doc = App.newDocument()
            doc.Label = name
            self.store.rekey(key, doc_key(doc))
        debuglog.log("alone", what=what, src=key, dst=doc_key(doc))
        self._close_session()
        self.current_key = doc_key(doc)
        self.view.close_card(CARD, f"It goes on in {doc.Label}.")
        _save_history(self._hist_key(), self.view.toHtml())
        self._bring_up(doc)
        self.refresh_conversations()
        self.input.setFocus()

    def _close_model_card(self) -> None:
        """The model is there again (opened by hand, or its file is back)."""
        if self.view.open_card(CARD) is not None and self._doc_for_key(self.current_key) is not None:
            self.view.close_card(CARD, "Its model is open again.")

    def _model_ready(self) -> bool:
        """Before something is sent: the model of the chat on screen is in front. Brings it up if it is not; False if
        it is not there, then the chat asks where to go on."""
        key = self.current_key
        if key == _doc_key():
            return True
        doc: Any = self._doc_for_key(key)
        if doc is None and os.path.isfile(key):
            doc = self._open_model(key)
        if doc is not None:
            if doc_key(doc) != key:                    # opened under another spelling of its path
                self.store.rekey(key, doc_key(doc))
                self.current_key = doc_key(doc)
            self._bring_up(doc)
            return True
        if key == NO_DOC or not self.store.items(key):          # nothing that belongs to another model
            self.switch_document()
            return True
        self._offer_a_model()
        return False

    def _open_or_show(self, key: str) -> Any:
        """The model of a chat from the list, opened if needed; None if it is not there (then the chat is shown)."""
        doc = self._doc_for_key(key)
        if doc is None and os.path.isfile(key):
            doc = self._open_model(key, tell=False)
            if doc is None:            # FreeCAD still reports the document it gave up on: show the chat after that
                QtCore.QTimer.singleShot(0, lambda: self._show_without_model(key))
                return None
        if doc is None:
            self._show_without_model(key)
        elif doc_key(doc) != key:                      # the file opened under another spelling of its path
            self.store.rekey(key, doc_key(doc))
        return doc
