"""The chat panel when the Claude plan is used up: keep what was not answered, offer to go on after the reset, and do
so (see limits.py for the rules)."""

from __future__ import annotations

import os
import time
from typing import Any

from PySide import QtWidgets

from ..bridge import paths
from . import debuglog, limits
from .common import _doc_key, _save_history


class ResumeMixin:
    parked: dict[str, dict[str, Any]]             # session id -> the chat that waits for the reset
    resumed: dict[str, Any] | None                # the waiting chat the running turn goes on with

    def _init_resume(self) -> None:
        self.parked = limits.load(self._parked_path(), time.time())
        self.resumed = None
        self.limit_status = ""
        self.reset_noted: set[str] = set()

    @staticmethod
    def _parked_path() -> str:
        return os.path.join(paths.bridge_dir(), limits.FILE_NAME)

    def _save_parked(self) -> None:
        limits.save(self._parked_path(), self.parked)

    def _forget_parked(self, sid: str, why: str = "") -> None:
        if self.parked.pop(sid, None) is None:
            return
        self.reset_noted.discard(sid)
        self._save_parked()
        if why:
            self.view.close_card(f"limit:{sid}", why)
        self._show_limit_status("")

    def _shown_sid(self) -> str | None:
        return (self.store.active(self.current_key) or {}).get("id")

    def _always_resume(self) -> bool:
        from ..bridge import settings as bsettings

        try:
            return bool(bsettings.load(paths.bridge_dir())["chat.resume_after_limit"])
        except Exception:  # noqa: BLE001
            return False

    def _park(self, limit: dict[str, Any], messages: list[Any], progress: bool) -> None:
        """The plan ended this turn (or the attempt to go on failed): keep it and show the card."""
        sid, now = self._shown_sid(), time.time()
        back, self.resumed = self.resumed, None
        if not sid:
            self._note("Your Claude plan is used up. Send your message again after the reset.", error=True)
            return
        old = self.parked.get(sid)
        before = old or back or {}
        progress = progress or bool(before.get("progress"))
        if old:                                   # the user wrote again before the reset: both are still open
            messages = old["messages"] + [m for m in messages if list(m) not in old["messages"]]
        if not messages:                          # only the panel's own compaction was stopped
            self._note(f"The {limits.limit_name(limit.get('type'))} of your Claude plan is used up.", error=True)
            return
        tries = back["tries"] + 1 if back and back.get("auto") and not self._went_on() else 0
        auto = bool(before.get("auto") or (not before and self._always_resume()))
        e = limits.entry(messages, limit, now, progress, auto, tries)
        debuglog.log("limit", session=sid, type=e["type"], resets_at=e["resets_at"], auto=e["auto"], tries=tries,
                     progress=progress, messages=len(messages))
        self.view.close_card(f"limit:{sid}", "The plan was still used up; see below.")
        self.parked[sid] = e
        self.reset_noted.discard(sid)
        self._save_parked()
        self._limit_card(sid, e, now)
        QtWidgets.QApplication.alert(self)

    def _went_on(self) -> bool:
        """Claude did something in this turn."""
        return bool(self.turn_steps or self.usage.turn_output)

    def _limit_card(self, sid: str, e: dict[str, Any], now: float) -> None:
        """Draw the card for the state it is in now; the clock changes it from "wait" to "can go on"."""
        how = f"{limits.state(e, now)}:{limits.due_at(e)}"
        shown = self.view.open_card(f"limit:{sid}")
        if shown is not None and shown.get("state") == how:
            return
        title, text, buttons = limits.card(e, sid, now)
        data = {"title": title, "html": text, "rows": [{"html": "", "buttons": buttons}], "state": how}
        if shown is None:
            self.view.add("card", id=f"limit:{sid}", **data)
        else:
            self.view.change_card(f"limit:{sid}", **data)
        _save_history(self._hist_key(), self.view.toHtml())

    def _show_limit_status(self, text: str) -> None:
        if text != self.limit_status:
            self.limit_status = text
            self.status.setText(text)

    def _on_resume_link(self, what: str, sid: str) -> None:
        e = self.parked.get(sid)
        if e is None:
            self.view.close_card(f"limit:{sid}", "No longer waiting.")
            return
        debuglog.log("limit_choice", what=what, session=sid)
        if what == "open":
            key = next((k for k in self.store.data if self.store.find(k, sid)), None)
            if key:
                self._open_conversation(key, sid)
        elif what in ("auto", "off"):
            e["auto"] = what == "auto"
            e["tries"] = 0
            self._save_parked()
            self._check_parked(time.time())
        elif what == "drop":
            self._forget_parked(sid, "Dismissed.")
            _save_history(self._hist_key(), self.view.toHtml())
        elif what == "now":
            self._resume(sid, by_itself=False)

    def _check_parked(self, now: float) -> None:
        """Twice a second while no answer runs. It goes by the clock, so it also works after the computer slept."""
        if not self.parked or self._working() or self.ending or self.signin is not None:
            return
        sid = self._shown_sid()
        e = self.parked.get(sid) if sid else None
        in_front = self.current_key == _doc_key()
        if sid and e:
            if limits.due(e, now) and in_front:
                self._resume(sid, by_itself=True)
                return
            self._limit_card(sid, e, now)
        self._show_limit_status(limits.status(e, now) if e else "")
        for other, waiting in list(self.parked.items()):
            if other != sid and limits.due(waiting, now) and other not in self.reset_noted:
                self.reset_noted.add(other)
                key = next((k for k in self.store.data if self.store.find(k, other)), None)
                if key is None:                   # its chat was deleted
                    self._forget_parked(other)
                    continue
                self._append_buttons([("Open and continue", f"resume:open:{other}", "option")],
                                     text=f"Your usage limit has been reset. The chat about {self.store.label(key)} "
                                          "goes on as soon as you open it.")

    def _resume(self, sid: str, by_itself: bool) -> None:
        if self._working() or sid != self._shown_sid():
            self._note("Wait until Claude is done, then try again.")
            return
        # another FreeCAD may have the same chat open: whoever takes it out of the file sends it
        if by_itself and sid not in limits.load(self._parked_path(), 0):
            self._forget_parked(sid, "Continued in another FreeCAD window.")
            return
        if not self._model_ready():
            return
        e = self.parked[sid]
        session = self._ensure_session()
        if session is None:                       # the reason is in the chat; do not ask twice a second
            e["auto"] = False
            self._save_parked()
            return
        self._forget_parked(sid, f"Continued at {time.strftime('%H:%M')}.")
        debuglog.log("limit_resume", session=sid, by_itself=by_itself, progress=e["progress"], tries=e["tries"])
        self._note("Your usage limit has been reset: Claude goes on." if by_itself else "Claude goes on.")
        self._begin_turn()
        for prompt, blocks in limits.to_send(e):
            self._deliver(session, prompt, blocks)
        self.in_turn = [tuple(m) for m in e["messages"]]        # what is kept if this does not work either
        self.resumed = e
        self._busy(True)

    def _after_turn_limits(self, ev: dict[str, Any], interrupted: bool, messages: list[Any]) -> None:
        """At the end of every turn: park it, try again later, or forget what waited because Claude answered."""
        sid = self._shown_sid()
        if interrupted:
            self.resumed = None
        elif "limit" in ev:
            self._park(ev["limit"], messages, self._went_on())
            return
        elif ev.get("is_error") and self.resumed and not self._went_on():
            # no network right after waking up, for example: the reset is known, so wait a little and try again
            self._park({"type": self.resumed.get("type"), "resets_at": self.resumed.get("resets_at")}, messages, False)
            return
        self.resumed = None
        if sid and (not ev.get("is_error") or self._went_on()):
            self._forget_parked(sid, "Claude is available again.")

    def _limit_messages(self) -> list[Any]:
        """What the ended turn was asked. When it was the panel's own compaction before a sub chat's first message,
        that message counts."""
        if not getattr(self, "compacting", False):
            return list(self.in_turn)
        held, self._after_compact = getattr(self, "_after_compact", None), None
        self.compacting = False
        self.turn_steps = 0
        self.usage.start_turn()
        return [self._compose(held[0], held[1])] if held else []

