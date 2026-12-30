"""The "Claude" chat panel: a dock widget on the right of FreeCAD's main window."""

from __future__ import annotations

import html
import json
import os
import sys
import time
from typing import Any

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets

from ..bridge import paths
from . import (
    activity,
    chatlog,
    conversations,
    debuglog,
    dropping,
    look,
    menus,
    secrets,
    sources,
    tips,
    usage,
    window,
)
from .approvals import ApprovalsMixin
from .attachments import AttachmentsMixin
from .chat_view import ChatView
from .claude_process import ClaudeSession
from .common import (
    LOCAL_COMMANDS,
    OBJECT_NAME,
    _doc_key,
    _info_path,
    _load_history,
    _load_info,
    _load_usage,
    _params,
    _save_history,
    _tool_summary,
    _usage_path,
    context_line,
)
from .composer import PLACEHOLDER, ComposerMixin
from .exporting import ExportMixin
from .files_strip import FilesStripMixin
from .results import ResultsMixin
from .resuming import ResumeMixin
from .saving import SavingMixin
from .sidebar import SidebarMixin
from .signin import SignInMixin
from .stream import (
    check_init,
    parse_slash,
    session_lost,
    short_tool_name,
    sign_in_needed,
    turn_summary,
)
from .updater import UpdatesMixin
from .widgets import _ActiveDocWatcher
from .without_model import WithoutModelMixin


class ChatPanel(ComposerMixin, SidebarMixin, ApprovalsMixin, AttachmentsMixin, UpdatesMixin, SignInMixin, SavingMixin,
                ResultsMixin, ResumeMixin, ExportMixin, FilesStripMixin, WithoutModelMixin,
                QtWidgets.QDockWidget):
    def __init__(self, parent: Any = None) -> None:
        super().__init__("Claude", parent)
        self.setObjectName(OBJECT_NAME)
        self.session: ClaudeSession | None = None
        self.info: dict[str, Any] = _load_info()
        self.info["models"] = usage.with_current(self.info.get("models") or [])    # saved by an older version, maybe
        self.perms: dict[str, dict[str, Any]] = {}       # open permission requests by request id
        self.session_always: set[str] = set()            # tools allowed for the rest of this session
        self.attachments: list[dict[str, Any]] = []      # files for the next message
        self.thoughts: list[str] = []
        self.think_open = False
        self.stopping = False
        self.restart_after_turn = False
        self.outbox: list[tuple[str, Any]] = []    # sent, but the session has not started on it yet
        self.lost_sessions: set[str] = set()       # sessions Claude Code no longer has
        self.signin = None                         # the open sign-in window
        self.unsent: list[tuple[str, Any]] = []    # messages waiting for a new login
        self.in_turn: list[tuple[str, Any]] = []   # messages of the running turn
        self.quick_job = None                      # an export or check started from a button
        self.before_picture = None
        self.last_pair: tuple[str, str] = ("", "")
        self.files_dialog = None
        self.recap = ""                            # what a new session is told about the lost one
        self.activity = activity.Activity()
        self.usage = _load_usage()
        self._init_resume()                        # chats that wait until the plan's limit is reset
        self.stall_noted = False
        self.created_in_turn: set[str] = set()     # documents Claude created during the running turn
        self.doc_keys: dict[str, str] = {}         # document name -> its key before the next save
        self.spin = 0
        self.turn_steps = 0
        self.store = conversations.Store(paths.bridge_dir())
        self.pending: dict[str, str] = {}  # title and folder of a conversation until Claude names its session
        self.tool_rows: dict[str, tuple[str, float, Any]] = {}   # name, start, cursor at the end of its line
        self.turn_started = 0.0
        self.ending = False                # FreeCAD is quitting: the chat stays as it is
        self.current_key = _doc_key()
        self.last_text = ""
        self.turn_results: list[str] = []
        self.tool_inputs: dict[str, dict[str, Any]] = {}
        self.shown_pictures: set[str] = set()     # each picture once per turn
        self.came_from: dict[str, str] = {}       # file name -> the web address it was loaded from, in this chat
        self.saved_models = {}
        self.turn_inputs: list[str] = []          # tool inputs of this turn: a script may name the file it writes
        self.max_result_chars = 0

        self.icon_buttons: list[tuple[Any, str]] = []
        self.is_busy = False
        self.dark: bool | None = None
        self.colors = look.theme()
        self.probe = QtWidgets.QTextBrowser(self)         # shows which colours FreeCAD's theme gives a text field
        self.probe.hide()
        body = self.body = QtWidgets.QWidget()
        body.setObjectName("chatBody")
        body.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        outer = QtWidgets.QHBoxLayout(body)
        outer.setContentsMargins(0, 0, 0, 0)
        self.splitter = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        self.splitter.setObjectName("chatSplit")
        self.splitter.setHandleWidth(1)
        self.splitter.setChildrenCollapsible(False)
        outer.addWidget(self.splitter)
        self.sidebar = self._build_sidebar()
        self.splitter.addWidget(self.sidebar)
        chat = QtWidgets.QWidget()
        self.splitter.addWidget(chat)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.splitterMoved.connect(self._remember_sidebar_width)
        lay = QtWidgets.QVBoxLayout(chat)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addLayout(self._build_header())
        lay.addWidget(self._build_files_strip())

        self.view = ChatView()
        self.view.anchorClicked.connect(self._on_link)
        self.view.dropped.connect(self.handle_drop)
        lay.addWidget(self.view, 1)

        below = QtWidgets.QVBoxLayout()
        below.setContentsMargins(10, 4, 10, 10)
        below.setSpacing(6)
        below.addWidget(self._build_export_bar())
        self.approve_bar = QtWidgets.QFrame()
        self.approve_bar.setObjectName("card")
        bar = QtWidgets.QHBoxLayout(self.approve_bar)
        bar.setContentsMargins(12, 6, 8, 6)
        self.approve_label = QtWidgets.QLabel()
        self.approve_label.setMinimumWidth(60)
        bar.addWidget(self.approve_label, 1)
        self.option_lay = QtWidgets.QHBoxLayout()          # answer buttons when Claude asks a question
        bar.addLayout(self.option_lay)
        self.approve_btns: dict[str, QtWidgets.QPushButton] = {}
        for key, label in (("allow", "Allow once"), ("always", "Always"), ("deny", "Deny")):
            btn = QtWidgets.QPushButton(label)
            btn.setObjectName("main" if key == "allow" else "pill")
            btn.clicked.connect(lambda _=False, k=key: self._bar_answer(k))
            bar.addWidget(btn)
            self.approve_btns[key] = btn
        self.approve_bar.setVisible(False)
        below.addWidget(self.approve_bar)

        self.status = QtWidgets.QLabel("")
        self.status.setObjectName("muted")
        self.status.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
        self.status.setContentsMargins(6, 0, 6, 0)
        below.addWidget(self.status)
        below.addWidget(self._build_composer())
        lay.addLayout(below)

        self.setWidget(body)
        title_tips = (("qt_dockwidget_floatbutton", "Undock the chat panel into its own window, or dock it back"),
                      ("qt_dockwidget_closebutton", "Close the chat panel (View → Panels → Claude brings it back)"))
        for name, tip in title_tips:
            btn = self.findChild(QtWidgets.QAbstractButton, name)
            if btn is not None:
                btn.setToolTip(tip)
        self._apply_info(self.info)
        self._load_choices()
        self._update_mode_label()
        visible = _params().GetBool("SidebarVisible", True)
        self.side_btn.setChecked(visible)
        self.sidebar.setVisible(visible)
        width = _params().GetInt("SidebarWidth", 240)
        self.splitter.setSizes([width, max(260, self.width() - width)])
        self._follow_theme()
        self._render_active()
        self._doc_watcher = _ActiveDocWatcher(self)
        App.addDocumentObserver(self._doc_watcher)
        self.ticker = QtCore.QTimer(self)
        self.ticker.setInterval(500)
        self.ticker.timeout.connect(self._tick)
        self.ticker.start()
        debuglog.prune()
        QtCore.QTimer.singleShot(0, self._report_crashes)
        self._init_updates()
        QtCore.QTimer.singleShot(4000, self._refresh_models)
        self.models_timer = QtCore.QTimer(self)          # new models show up without a conversation
        self.models_timer.timeout.connect(self._refresh_models)
        self.models_timer.start(6 * 3600 * 1000)
        self.plan_timer = QtCore.QTimer(self)            # a plan change shows within a minute
        self.plan_timer.timeout.connect(self._update_mode_label)
        self.plan_timer.start(60 * 1000)

    def end(self) -> None:
        """FreeCAD is quitting. Keep the chat, then leave nothing for Qt to deliver to the panel: on a Mac Qt
        still delivers it while the process ends, when Python objects can no longer take it, and FreeCAD
        crashed on quitting."""
        if self.ending:
            return
        self.ending = True
        _save_history(self._hist_key(), self.view.toHtml())
        self._close_session()
        for timer in self.findChildren(QtCore.QTimer):
            timer.stop()
        for obj in [self, *self.findChildren(QtCore.QObject)]:
            QtCore.QCoreApplication.removePostedEvents(obj)

    # ----- settings -----

    def mode(self) -> str:
        return _params().GetString("AuthMode", "subscription")

    def _build_menu(self) -> QtWidgets.QMenu:
        from .. import __version__

        menu = menus.new(self)
        menus.heading(menu, "New")
        menus.add(menu, "New model", self.new_model, "print", "An empty file with its own chat")
        menus.add(menu, "New conversation", self.new_conversation, "plus", "Start afresh about this model")
        menus.add(menu, "New sub chat", self.new_whole_sub, "chat", "Knows what the main chat of this model knows")
        menu.addSeparator()
        menus.heading(menu, "This conversation")
        self.chat_actions = [
            menus.add(menu, "Rename…", self.rename_conversation, "edit"),
            menus.add(menu, "Open in Claude Desktop", self.open_in_desktop, "open"),
            menus.add(menu, "Delete…", self.delete_conversation, "trash")]
        menu.addSeparator()
        account = self.account_menu = menus.new(self, "Claude account")
        account.menuAction().setProperty("line_icon", "user")
        menu.addMenu(account)
        menus.heading(account, "Claude works with")
        group = QtGui.QActionGroup(account) if hasattr(QtGui, "QActionGroup") else QtWidgets.QActionGroup(account)
        self.act_sub = menus.add(account, "Claude subscription", lambda: self.set_mode("subscription"))
        self.act_key = menus.add(account, "API key (pay as you go)", lambda: self.set_mode("api_key"))
        for act in (self.act_sub, self.act_key):
            act.setCheckable(True)
            group.addAction(act)
        account.addSeparator()
        menus.add(account, "Sign in to Claude…", lambda: self.ask_sign_in(expired=False), "user")
        menus.add(account, "Set API key…", self.ask_api_key, "key")
        menus.add(account, "Remove stored API key", self.clear_api_key, "trash")
        menus.add(menu, "Settings…", self._open_settings, "settings")
        menu.addSeparator()
        menus.add(menu, "Check for updates…", lambda: self.check_for_updates(manual=True), "refresh")
        menus.add(menu, "Create debug report…", self.create_debug_report, "file")
        menus.heading(menu, f"ClaudeBridge {__version__}")
        menu.aboutToShow.connect(self._ready_menu)
        return menu

    def _ready_menu(self) -> None:
        """What needs a conversation is grey until there is one."""
        for act in self.chat_actions:
            act.setEnabled(self.store.active(self.current_key) is not None)

    def set_mode(self, mode: str) -> None:
        if mode == "api_key" and not secrets.get_api_key():
            self._update_mode_label()          # the menu's tick stays where it was until a key is stored
            self.ask_api_key()                 # storing one switches to it
            return
        _params().SetString("AuthMode", mode)
        self._update_mode_label()

    def _update_mode_label(self) -> None:
        mode = self.mode()
        self.act_sub.setChecked(mode == "subscription")
        self.act_key.setChecked(mode == "api_key")
        token_type = (self.info.get("account") or {}).get("subscriptionType")
        plan = usage.plan_name(usage.read_profile(), token_type)      # the profile follows an upgrade at once
        text = (plan or "Claude subscription") if mode == "subscription" else "API key (pay as you go)"
        limits = self.usage.limits_text() if mode == "subscription" else ""
        self._show_plan(text, limits, self.usage.level() if limits else "")
        self.mode_label.setToolTip(self.usage.limits_tooltip() if limits else "Plan usage shows here after "
                                   "Claude's first answer (Claude Code reports it with every answer).")

    def ask_api_key(self, then: Any = None, otherwise: Any = None) -> None:
        """Ask for a key and use it; then() once it is stored, otherwise() if there is none."""
        def store(key: str) -> None:
            try:
                secrets.set_api_key(key)
            except Exception as e:
                self._note(f"Could not store the key: {e}", error=True)
                if otherwise:
                    otherwise()
                return
            _params().SetString("AuthMode", "api_key")
            self._note("API key stored. Mode: API key.")
            self._update_mode_label()
            if then:
                then()

        window.ask_text("Claude API key", "Your key from the Claude Console. It is kept in this computer's keychain, "
                        "and Claude's work is billed to it.", store, yes="Use this key", secret=True,
                        otherwise=otherwise, parent=self)

    def clear_api_key(self) -> None:
        secrets.clear_api_key()
        _params().SetString("AuthMode", "subscription")
        self._update_mode_label()
        self._note("API key removed. Mode: subscription.")

    # ----- conversations -----

    def _ask_feedback(self) -> None:
        """After a turn that changed the model: offer a rating (learning.ask_for_feedback)."""
        from ..bridge import settings

        if not settings.load(paths.bridge_dir())["learning.ask_for_feedback"]:
            return
        self.feedback_turn = getattr(self, "feedback_turn", 0) + 1
        n = self.feedback_turn
        self.feedback_ctx = {"turn": n, "request": self.last_text, "result": self.last_result,
                             "doc": self.current_key}
        self._append_buttons([("Yes", f"feedback:good:{n}", "option"), ("Partly", f"feedback:partly:{n}", "option"),
                              ("No", f"feedback:bad:{n}", "option")], text="Did this match what you wanted?")

    def _on_feedback(self, rating: str, turn: int) -> None:
        from ..bridge import learning

        ctx = getattr(self, "feedback_ctx", None)
        if not ctx or ctx["turn"] != turn or ctx.get("done"):
            self._note("This rating is no longer current.")
            return
        ctx["done"] = True
        if rating == "good":
            learning.record_feedback(paths.bridge_dir(), "good", request=ctx["request"] or "",
                                     result=ctx["result"] or "", doc=ctx["doc"] or "", source="panel")
            self._note("Thanks, noted.")
            return
        # inline instead of a dialog (a modal dialog from a Python slot stalls the bridge)
        self.feedback_pending = {"rating": rating, **ctx}
        self.input.setPlaceholderText("What should be different? Enter sends it as feedback (Esc: skip)")
        self.input.setFocus()
        self._note("Tell Claude below what should be different.")

    def _on_link(self, url: QtCore.QUrl) -> None:
        if url.scheme() == "feedback":
            rating, _, turn = (url.path() or url.toString()[len("feedback:"):]).partition(":")
            if rating in ("good", "partly", "bad") and turn.isdigit():
                self._on_feedback(rating, int(turn))
            return
        rest = url.toString()[len(url.scheme()) + 1:]
        if url.scheme() == "perm":
            decision, _, rid = rest.partition(":")
            if decision == "ans":
                rid, _, pick = rid.partition(":")
                qi, _, oi = pick.partition(":")
                if qi.isdigit() and oi.isdigit():
                    self._answer_question(rid, int(qi), int(oi))
            else:
                self._answer_permission(rid, decision)
        elif url.scheme() == "report":
            self.create_debug_report()
        elif url.scheme() == "signin":
            self.ask_sign_in(expired=False)
        elif url.scheme() == "resume":
            what, _, sid = rest.partition(":")
            self._on_resume_link(what, sid)
        elif url.scheme() == "quick":
            what, _, name = QtCore.QUrl.fromPercentEncoding(rest.encode("utf-8")).partition(":")
            self._quick(what, name)
        elif url.scheme() == "update":
            self.update_addon()
        elif url.scheme() == "sub":
            self.new_sub_chat(rest)
        elif url.scheme() == "alone":
            QtCore.QTimer.singleShot(0, lambda: self._on_alone_link(rest))
        elif url.scheme() == "restorecopy":
            self._open_safety_copy(QtCore.QUrl.fromPercentEncoding(rest.encode("utf-8")))
        elif url.scheme() in ("open", "reveal"):
            path = QtCore.QUrl.fromPercentEncoding(rest.encode("utf-8"))      # spaces arrive as %20
            _open_path(path, reveal=url.scheme() == "reveal")
        elif url.scheme() == "stop":
            self.stop()
        elif url.scheme() == "snapshots":
            from ..bridge import paths as bpaths

            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(os.path.join(bpaths.bridge_dir(),
                                                                                  "snapshots")))
        elif url.scheme() == "notes":
            self._show_design_notes()
        elif url.scheme() == "think":
            self._show_thought(int(rest) if rest.isdigit() else -1)
        elif url.scheme() == "import":
            self._import_file(QtCore.QUrl.fromPercentEncoding(rest.encode()))
        elif url.scheme() == "detach":
            idx = int(rest) if rest.isdigit() else -1
            if 0 <= idx < len(self.attachments):
                self.attachments.pop(idx)
                self._render_attachments()
        else:
            QtGui.QDesktopServices.openUrl(url)

    # ----- chat -----

    def _working(self) -> bool:
        return bool(self.session and self.session.busy)

    def _close_session(self) -> None:
        if self.session:
            self.session.blockSignals(True)
            self.session.close()
            self.session = None
        self.outbox, self.in_turn, self.recap = [], [], ""
        self.resumed = None
        self.perms.clear()
        self.session_always.clear()
        self._update_approval_bar()

    def _ensure_session(self) -> ClaudeSession | None:
        if self.session and self.session.running():
            return self.session
        item = self.store.active(self.current_key)
        pending = self.store.pending_sub(self.current_key) if item is None else None
        main = self.store.find(self.current_key, pending["parent"]) if pending else None
        fork = bool(main and os.path.isdir(main["cwd"]) and main["id"] not in self.lost_sessions)
        if item and os.path.isdir(item["cwd"]):                # resume where the session file lives
            sid, cwd = None if item["id"] in self.lost_sessions else item["id"], item["cwd"]
        elif main and fork:
            sid, cwd = main["id"], main["cwd"]                 # a new sub chat: the main chat's history, forked
        else:
            sid, cwd = None, self._doc_folder()
        model = self._model_to_start()
        effort = self.effort_box.currentData() or None
        session = ClaudeSession(sid, self.mode(), cwd, model=model, effort=effort,
                                permission_mode=self.pmode_box.currentData() or None,
                                load_plugin_dir=_params().GetBool("LoadPluginDir", True), fork=fork, parent=self)
        self.outbox = []                                       # nothing from an earlier process is sent again
        before = item or main
        if before and before["id"] in self.lost_sessions:
            self.recap = self._recap_of(before["id"])
        session.event.connect(self._on_event)
        session.ready.connect(self._on_ready)
        session.exited.connect(self._on_exited)
        session.failed.connect(self._on_failed)
        self.session = session
        if not session.start():
            self.session = None
            return None
        return session

    def send(self, text: str | None = None, echo: bool = True) -> None:
        text = (text if isinstance(text, str) else self.input.toPlainText()).strip()
        if not text and not self.attachments:
            return
        slash = parse_slash(text)
        if slash and self._local_command(*slash):
            self.input.clear()
            return
        if not (self.session and self.session.running()) and not self._model_ready():
            return                                 # the text stays in the field until the chat has a model
        if not slash and echo and self._sub_starts_now():
            # a new sub chat forks its main chat, whole history included: compact it first, then send this
            self.input.clear()
            self._show_message(text)
            self._after_compact = (text, self.attachments)
            self.attachments = []
            self._render_attachments()
            self.compacting = True
            self._note("Preparing the sub chat: taking over the main chat's decisions in short form (about a "
                       "minute), then your message is sent.")
            self.send(tips.compact_command(self._current_part()), echo=False)
            return
        fb = getattr(self, "feedback_pending", None)
        if fb and text and not slash:
            self.feedback_pending = None
            self._reset_placeholder()
            text = (f"Feedback on your last result: {fb['rating']}. I say: \"{text}\". First call record_feedback "
                    f"with rating \"{fb['rating']}\", my words, the request and one general lesson worth remembering "
                    "for future models; then fix the model accordingly.")
        attached = self.attachments
        blocks = dropping.content_blocks(attached) if slash else None
        names = [a["name"] for a in attached]
        if echo:
            self.input.clear()
            self._show_message(text)
        self.attachments = []
        self._render_attachments()
        self.last_text = text
        self._note_pending_update()
        queued = self._working()
        session = self._ensure_session()
        if session is None:
            return
        if self.store.active(self.current_key) is None:
            waiting = getattr(self, "_after_compact", None)          # a sub chat is named after its own message
            words = [ln for ln in (waiting[0] if waiting else text).splitlines()
                     if ln.strip() and not ln.lstrip().startswith("[")]
            title = words[0] if words else (names[0] if names else text.splitlines()[0] if text else "Conversation")
            self.pending = {"title": title.strip()[:60], "cwd": session.cwd}
        if not queued:
            self._begin_turn()
        else:
            self._note("Queued: Claude reads it after the current step.")
        active = self.store.active(self.current_key)
        if active:
            self.store.touch(self.current_key, active["id"])
        debuglog.log("send", doc=self.current_key, session=session.session_id, text=text, files=len(names),
                     queued=queued)
        # slash commands go to Claude Code as typed; everything else gets the FreeCAD context line
        self._deliver(session, *((text, blocks) if slash else self._compose(text, attached)))
        self._busy(True)

    def _compose(self, text: str, attached: list[dict[str, Any]]) -> tuple[str, Any]:
        """The message as Claude gets it: with FreeCAD's state, the sub chat's part and the attached files."""
        pictures = [a["path"] for a in attached if a["kind"] == "image"]
        only_pictures = bool(pictures) and len(pictures) == len(attached)
        ask = text or ("Look at the attached picture." if only_pictures else "Look at the attached files.")
        prompt = context_line() + "\n\n" + ask
        focus = tips.part_focus(self._current_part())
        if focus:
            prompt = focus + "\n" + prompt
        if pictures:
            prompt += "\n\n" + usage.picture_line(pictures)
        references = dropping.reference_lines(attached)
        if references:
            prompt += "\n\n" + "\n".join(references)
        return prompt, dropping.content_blocks(attached)

    def _deliver(self, session: ClaudeSession, prompt: str, blocks: Any) -> None:
        self.outbox.append((prompt, blocks))
        self.in_turn.append((prompt, blocks))
        if self.recap and not prompt.startswith("/"):
            prompt, self.recap = self.recap + prompt, ""
        session.send_user(prompt, blocks=blocks)

    @staticmethod
    def _recap_of(sid: str) -> str:
        return conversations.recap(chatlog.loads(_load_history(f"session:{sid}")).to_text())

    def _recover_lost_session(self, sid: str) -> None:
        """Claude Code no longer has this chat's session: go on in a new one that gets the chat's text from
        the panel's own copy, and send what was waiting again."""
        debuglog.log("session_lost", session=sid)
        recap = self._recap_of(sid)
        outbox, held = self.outbox, getattr(self, "_after_compact", None)
        self.lost_sessions.add(sid)
        self._close_session()
        self._note("Claude Code no longer has the session of this chat (it deletes chats that were not used for "
                   "30 days, unless set otherwise). " + ("Claude goes on with the text of the chat kept in FreeCAD; "
                                                        "earlier pictures and code are gone." if recap
                                                        else "Claude starts afresh on the open model."))
        if getattr(self, "compacting", False):       # a sub chat was about to compact its main chat: nothing left to
            self.compacting = False
            self._after_compact = None
            if held:
                self.attachments = held[1]
                self.send(held[0], echo=False)
                return
        session = self._ensure_session()
        if session is None:
            return
        for prompt, blocks in outbox:
            self._deliver(session, prompt, blocks)
        self._busy(True)

    def _reset_placeholder(self) -> None:
        self.input.setPlaceholderText(PLACEHOLDER)

    def skip_feedback(self) -> None:
        fb = getattr(self, "feedback_pending", None)
        if fb:
            from ..bridge import learning

            learning.record_feedback(paths.bridge_dir(), fb["rating"], request=fb.get("request") or "",
                                     result=fb.get("result") or "", doc=fb.get("doc") or "", source="panel")
            self.feedback_pending = None
            self._reset_placeholder()
            self._note("Noted.")

    def _local_command(self, name: str, arg: str) -> bool:
        """Commands the panel handles itself; anything else goes to Claude Code (skills, /compact, …)."""
        if name in ("clear", "new"):
            self.new_conversation()
        elif name == "sub":
            self.new_sub_chat(arg)
        elif name == "model":
            self._select(self.model_box, arg) if arg else self._pop_menu(self.model_chip)
        elif name == "effort":
            self._select(self.effort_box, arg) if arg else self._pop_menu(self.model_chip)
        elif name in ("mode", "permissions"):
            self._select(self.pmode_box, arg) if arg else self._pop_menu(self.mode_chip)
        elif name == "desktop":
            self.open_in_desktop()
        elif name == "usage":
            self._show_usage()
        elif name == "help":
            names = [f"/{n} — {d}" for n, d in LOCAL_COMMANDS]
            names += [f"/{c.get('name')} — {c.get('description', '')}" for c in self.info.get("commands") or []]
            self._note("\n".join(names))
        else:
            return False
        return True

    def _save_usage(self) -> None:
        try:
            with open(_usage_path(), "w", encoding="utf-8") as f:
                json.dump(self.usage.save(), f)
        except OSError:
            pass

    def _show_usage(self) -> None:
        lines = []
        if self.usage.model:
            lines.append(f"Model: {usage.model_name(self.usage.model, self.info.get('models') or [])}")
        lines.append(f"Last answer: {self.usage.turn_text() or 'no answer yet'}")
        limits = self.usage.limits_tooltip()
        lines.append(limits if limits else "Plan limits: not reported yet; Claude Code sends them with every answer.")
        self._note("\n".join(lines))

    def _select(self, box: QtWidgets.QComboBox, value: str) -> None:
        wanted, rows = value.strip().lower(), range(box.count())
        found = [i for i in rows if wanted in (str(box.itemData(i)).lower(), box.itemText(i).lower())]
        found += [i for i in rows if box.itemText(i).lower().startswith(wanted + " ")]    # "opus": its first version
        if found:
            box.setCurrentIndex(found[0])
            return
        self._note(f"Unknown value '{value}'.", error=True)

    def _print_export(self) -> None:
        from ..printkit import dialog

        dialog.show()

    def stop(self) -> None:
        if self._working():
            debuglog.log("stop", activity=self.activity.phase)
            self.stopping = True
            self.status.setText("Stopping…")
            ex = _executor()
            if ex is not None and self.activity.runs("print_export"):
                # runs in another process, which knows nothing of the stop
                ex.abandon("print_export", "the user stopped Claude")
            self.session.interrupt()

    def _begin_turn(self) -> None:
        self.turn_results, self.max_result_chars, self.turn_steps = [], 0, 0
        self.turn_inputs = []
        self.saved_models = {}
        self.tool_inputs, self.shown_pictures = {}, set()
        self.turn_started = time.time()
        self.usage.start_turn()
        if not getattr(self, "compacting", False):
            self._picture_before()
        self.stopping = False
        self.stall_noted = False
        self.activity.start(time.time())

    def _busy(self, busy: bool) -> None:
        self.is_busy = busy
        self.limit_status = ""
        self._update_send()
        if not busy:
            self.view.end_steps()
        self.status.setText("Claude is working…" if busy else "")

    # ----- session info: commands, models, account

    def _on_ready(self, info: dict[str, Any]) -> None:
        info = {**info, "models": usage.with_current(info.get("models") or [])}
        fresh = usage.new_models(self.info.get("models") or [], info.get("models") or [])
        self.info = info
        try:
            with open(_info_path(), "w", encoding="utf-8") as f:
                json.dump({k: info.get(k) for k in ("commands", "models", "account", "agents")}, f)
        except OSError:
            pass
        self._apply_info(info)
        self._update_mode_label()
        if fresh:
            self._note(f"New in the model list: {', '.join(fresh)}. Pick it below the text field.")

    def _refresh_models(self) -> None:
        """At start and every few hours: ask Claude Code for its model list (no conversation, no tokens), so a
        new model shows up before the first message instead of after it."""
        if self.session and self.session.running():
            return                                     # a running session already brought the current list
        from .claude_process import probe_info

        def done(info: Any) -> None:
            if info and info.get("models") and not (self.session and self.session.running()):
                self._on_ready(info)
            debuglog.log("model_list_refresh", ok=bool(info and info.get("models")))

        probe_info(done, parent=self)

    def _apply_info(self, info: dict[str, Any]) -> None:
        cmds = LOCAL_COMMANDS + [(c.get("name", ""), c.get("description", ""))
                                 for c in info.get("commands") or [] if c.get("name")
                                 and not c["name"].startswith("__")]
        self.input.set_commands(cmds)
        for box in (self.model_box, self.effort_box, self.pmode_box):
            box.blockSignals(True)
        self.model_box.clear()
        saved = _params().GetString("Model", "default")
        models = info.get("models") or usage.first_models(saved)
        for label, value, tip in usage.model_items(models):
            self.model_box.addItem(label, value)
            self.model_box.setItemData(self.model_box.count() - 1, tip, QtCore.Qt.ToolTipRole)
        self._select_quiet(self.model_box, usage.listed_value(saved, models))
        self._fill_effort()
        self._select_quiet(self.pmode_box, _params().GetString("PermissionMode", "default"))
        for box in (self.model_box, self.effort_box, self.pmode_box):
            box.blockSignals(False)
        self._update_chips()

    def _fill_effort(self) -> None:
        current = _params().GetString("Effort", "")
        model = next((m for m in self.info.get("models") or [] if m.get("value") == self.model_box.currentData()), {})
        levels = model.get("supportedEffortLevels") or ["low", "medium", "high", "xhigh", "max"]
        self.effort_box.clear()
        known = self._auto_effort()
        chosen = self.model_box.currentData() or "default"
        resolved = model.get("resolvedModel") or self._model_to_start() or ""
        last = known.get(resolved) or known.get(chosen)
        auto_label, auto_tip = tips.effort_auto_item(last, resolved or chosen)
        self.effort_box.addItem(auto_label, "")
        self.effort_box.setItemData(0, auto_tip, QtCore.Qt.ToolTipRole)
        for lv in levels:
            self.effort_box.addItem(f"Effort: {lv}", lv)
            self.effort_box.setItemData(self.effort_box.count() - 1, tips.EFFORT_TIPS.get(lv, ""),
                                        QtCore.Qt.ToolTipRole)
        self._select_quiet(self.effort_box, current)
        self._update_chips()

    @staticmethod
    def _auto_effort() -> dict[str, str]:
        """The effort Claude Code last chose on "auto", per model (from the session files)."""
        try:
            data = json.loads(_params().GetString("AutoEffort", "") or "{}")
        except ValueError:
            return {}
        return data if isinstance(data, dict) else {}

    def _learn_auto_effort(self) -> None:
        """After a turn on "auto": read the effort Claude Code used and show it in the effort list."""
        item = self.store.active(self.current_key)
        path = conversations.session_path(item["cwd"], item["id"]) if item else None
        found = conversations.last_effort(path) if path else None
        if not found or self.effort_box.currentData():
            return
        known = self._auto_effort()
        chosen = self.model_box.currentData() or "default"          # the alias the list shows, e.g. "opus"
        if known.get(found[0]) != found[1] or known.get(chosen) != found[1]:
            known[found[0]] = known[chosen] = found[1]
            _params().SetString("AutoEffort", json.dumps(known))
            self.effort_box.blockSignals(True)
            self._fill_effort()
            self.effort_box.blockSignals(False)

    @staticmethod
    def _select_quiet(box: QtWidgets.QComboBox, value: str) -> None:
        idx = box.findData(value)
        box.setCurrentIndex(idx if idx >= 0 else 0)

    def _model_to_start(self) -> str | None:
        chosen = self.model_box.currentData() or "default"
        return usage.model_to_start(chosen, self.info.get("models") or usage.first_models(chosen))

    def _on_model_changed(self, _i: int) -> None:
        value = self.model_box.currentData() or "default"
        _params().SetString("Model", value)
        self.effort_box.blockSignals(True)
        self._fill_effort()
        self.effort_box.blockSignals(False)
        if self.session and self.session.running():
            self.session.control("set_model", model=self._model_to_start() or "default")
        self._update_mode_label()

    def _on_effort_changed(self, _i: int) -> None:
        _params().SetString("Effort", self.effort_box.currentData() or "")
        if self.session and self.session.running():     # effort is a start option: resume with it next time
            if self._working():
                self.restart_after_turn = True
            else:
                self._close_session()

    def _on_pmode_changed(self, _i: int) -> None:
        mode = self.pmode_box.currentData() or "default"
        _params().SetString("PermissionMode", mode)
        if self.session and self.session.running():
            self.session.control("set_permission_mode", mode=mode)
        if mode == "bypassPermissions":
            self._note("Bypass permissions: Claude acts without asking, including shell commands and file changes.",
                       error=True)

    # ----- events

    def _on_event(self, ev: dict[str, Any]) -> None:
        """Every event from Claude Code. A bug in handling one must not silently stop the panel:
        it is logged with its traceback and shown once, with a debug report button."""
        try:
            self._handle_event(ev)
        except Exception as e:
            import traceback

            debuglog.log("panel_error", event=ev.get("kind"), error=repr(e), traceback=traceback.format_exc())
            App.Console.PrintError(f"ClaudeBridge chat: error handling {ev.get('kind')}: {e!r}\n")
            if not getattr(self, "_error_noted", False):
                self._error_noted = True
                self._note(f"The chat panel hit an internal error ({e!r}); it keeps going, but please create a "
                           "debug report.", error=True)
                self._append_buttons([("Create debug report", "report:", "option")])

    def _handle_event(self, ev: dict[str, Any]) -> None:
        kind = ev.get("kind")
        if kind not in ("text_delta", "thinking_delta"):
            debuglog.log("event", **{k: v for k, v in ev.items() if k not in ("content", "images")})
        if session_lost(ev) and self.session and self.session.session_id:
            self._recover_lost_session(self.session.session_id)
            return
        if sign_in_needed(ev):
            self._login_lost(ev)
            return
        if kind == "init" and self.activity.phase == "idle":   # a queued message got a turn of its own
            self._begin_turn()
            self._busy(True)
        was = self.activity.phase
        progressed = self.activity.on_event(ev, time.time())
        self.usage.on_event(ev)
        if kind in ("rate_limit", "result"):
            self._save_usage()
            self._update_mode_label()
        if progressed:            # a thinking update that repeats its token count does not end a stall
            self.stall_noted = False
        if was == "thinking" and self.activity.phase != "thinking":
            self._thought_line()
        if kind not in ("text_delta", "text", "thinking_delta", "thinking_start"):
            self._close_text()
        if kind not in ("thinking_delta", "thinking_start"):
            self.think_open = False
        if kind == "init":
            sid = ev.get("session_id")
            self.outbox = []
            if sid:
                item = self.store.active(self.current_key)
                if item is None:
                    self.store.add(self.current_key, sid, self.pending.get("title", ""),
                                   self.pending.get("cwd", self._doc_folder()),
                                   **self.store.take_pending_sub(self.current_key))
                    _save_history(f"session:{sid}", self.view.toHtml())
                elif item["id"] != sid:
                    self.store.replace(self.current_key, item["id"], sid)
                self.refresh_conversations()
            for problem in check_init(ev, self.mode()):
                self._note(problem, error=True)
        elif kind in ("text_delta", "text"):
            self.view.write(ev.get("text", ""))
        elif kind in ("thinking_start", "thinking_delta"):
            if not self.think_open:
                self.thoughts.append("")
                self.think_open = True
            self.thoughts[-1] += ev.get("text", "")
        elif kind == "tool_use":
            name = short_tool_name(ev.get("name", "?"))
            self.turn_steps += 1
            doing = sources.doing(name, ev.get("input") or {})
            self.status.setText(f"{doing or look.step_text(name)}…")
            step = str(ev.get("id") or name)
            self.tool_rows[step] = (name, time.time())
            if name not in ("TodoWrite", "ToolSearch"):      # ToolSearch only loads tool definitions
                self.view.step_start(step, name, look.step_text(name), _tool_summary(ev.get("input") or {}), doing)
            self.status.repaint()          # visible before FreeCAD's GUI thread may block on the call
            self._source_start(str(ev.get("id")), name, ev.get("input") or {})
            self.turn_inputs.append(json.dumps(ev.get("input") or {}))
        elif kind == "todos":
            self.view.todos(ev.get("items") or [])
        elif kind == "tool_result":
            step = str(ev.get("id"))
            name, t0 = self.tool_rows.pop(step, ("tool", time.time()))
            if name in ("TodoWrite", "ToolSearch"):
                return
            dt = time.time() - t0
            self.max_result_chars = max(self.max_result_chars, int(ev.get("size", 0)))
            if not ev.get("is_error") and ev.get("content"):
                self.turn_results.append(ev["content"])
                self._save_step(ev["content"])
            self.view.step_done(step, not ev.get("is_error"), dt, str(ev.get("summary", ""))[:200])
            self._source_result(name, ev)
        elif kind == "permission_request":
            self._permission_card(ev)
        elif kind == "api_retry":
            what = f"error {ev['status']}" if ev.get("status") else "no answer"
            what += f" ({ev['error']})" if ev.get("error") else ""
            self._note(f"The Claude API answered with {what}. Claude Code tries again in "
                       f"{ev.get('delay_s', 0):.0f} s (attempt {ev.get('attempt')} of {ev.get('max_retries')}).",
                       error=True)
        elif kind == "permission_denied":
            self._note(f"Not allowed by your Claude Code settings: {ev.get('tool')}", error=True)
        elif kind == "control_response" and not ev.get("ok"):
            self._note(f"Claude Code refused: {ev.get('error')}", error=True)
        elif kind == "result":
            if self.activity.phase == "thinking":
                self._thought_line()
            self._finish_turn(ev)
        elif kind == "invalid":
            App.Console.PrintLog(f"ClaudeBridge chat: {ev.get('line')}\n")

    def _login_lost(self, ev: dict[str, Any]) -> None:
        """Keep what could not be sent and ask for a new sign-in instead of showing "run /login"."""
        if ev.get("kind") == "result":
            self.activity.on_event(ev, time.time())
            self.unsent += [m for m in self.in_turn if m not in self.unsent]
            self.in_turn, self.before_picture = [], None
            if not self._working():
                self.activity.stop()
                self._busy(False)
        self.ask_sign_in()

    def _finish_turn(self, ev: dict[str, Any]) -> None:
        interrupted = self.stopping and ev.get("is_error")
        used_up = "limit" in ev and not interrupted
        if ev.get("is_error") and not interrupted and not used_up and (ev.get("text") or ev.get("errors")):
            self._note(str(ev.get("text") or "; ".join(ev["errors"]))[:600], error=True)
        if interrupted:
            self._note("Stopped.")
        if self._working():          # queued messages follow
            return
        dt = time.time() - self.turn_started
        asked = self._limit_messages() if used_up else self.in_turn
        self.in_turn = []
        if not ev.get("is_error"):
            self.unsent = []                       # signed in elsewhere and asked again: do not send it twice
        self.activity.stop()
        self._busy(False)
        active = self.store.active(self.current_key)
        if active:
            self.store.touch(self.current_key, active["id"])
            self.refresh_conversations()
        changed = self._render_turn_summary()
        self._autosave()
        self._render_new_files()
        if changed:
            self._picture_after()
            self._quick_buttons()
        self.before_picture = None
        if changed and not interrupted and not used_up:
            self._ask_feedback()
        parts = [f"Done in {dt:.0f} s"]
        if answered := self.usage.turn_models(self.info.get("models") or []):
            parts.append(answered)
        if self.turn_steps:
            parts.append(f"{self.turn_steps} step{'s' if self.turn_steps != 1 else ''}")
        if self.usage.turn_text():
            parts.append(self.usage.turn_text())
        if self.mode() == "api_key" and ev.get("cost_usd"):
            parts.append(f"${ev['cost_usd']:.2f}")
        if not interrupted and not used_up and not getattr(self, "compacting", False):
            self._append(look.footer(parts, self._theme()))
        self.status.setText("")                    # the line under the answer says it
        self.stopping = False
        self._after_turn_limits(ev, bool(interrupted), asked)
        _save_history(self._hist_key(), self.view.toHtml())
        self._learn_auto_effort()
        if self.restart_after_turn:
            self.restart_after_turn = False
            self._close_session()
        QtCore.QTimer.singleShot(0, self.switch_document)  # catch up on a document switch during the turn
        self._maybe_compact(bool(interrupted) or used_up)

    def _sub_starts_now(self) -> bool:
        """True for the first message of a prepared sub chat that will fork its main chat."""
        if self.session and self.session.running():
            return False
        if self.store.active(self.current_key) is not None:
            return False
        pending = self.store.pending_sub(self.current_key)
        main = self.store.find(self.current_key, pending["parent"]) if pending else None
        return bool(main and os.path.isdir(main["cwd"]) and main["id"] not in self.lost_sessions)

    def _maybe_compact(self, interrupted: bool) -> None:
        """Long chats re-read their whole history with every request. Past chat.compact_at_k the panel asks
        Claude Code to compact it: decisions and dimensions stay, code, pictures and reasoning go."""
        if getattr(self, "compacting", False):               # this was the compaction's own turn
            self.compacting = False
            self.usage.context = 0
            waiting = getattr(self, "_after_compact", None)
            self._after_compact = None
            if waiting and not interrupted:                  # a sub chat's first message, held back until now
                self.attachments = waiting[1]
                self.send(waiting[0], echo=False)
                return
            self._note("Chat compacted: decisions, dimensions and open points are kept; the next answers "
                       "cost much less.")
            return
        from ..bridge import paths as bpaths
        from ..bridge import settings as bsettings

        try:
            threshold = float(bsettings.load(bpaths.bridge_dir())["chat.compact_at_k"])
        except Exception:
            threshold = 200.0
        if interrupted or not (self.session and self.session.running()) \
                or not usage.should_compact(self.usage.context, threshold):
            return
        self.compacting = True
        self._note(f"This chat has grown to {usage.short(self.usage.context)} tokens, which every new answer "
                   "re-reads. Compacting it now (about a minute)…")
        self.send(tips.compact_command(self._current_part()), echo=False)

    def _on_exited(self, code: int) -> None:
        self._close_text()
        debuglog.log("exited", code=code, activity=self.activity.phase)
        self.activity.stop()
        if self.in_turn:                          # ended in the middle of an answer: keep what is there
            self.last_summary = turn_summary(self.turn_results)
            self._autosave()
        if self.session is not None and code != 0:
            self._note(f"Claude Code ended unexpectedly (code {code}); your next message resumes the "
                       "conversation.", error=True)
            self._append_buttons([("Create debug report", "report:", "option")])
        self.session = None
        self.perms.clear()
        self._update_approval_bar()
        self._busy(False)

    # ----- permission prompts

    def _tick(self) -> None:
        """Every half second while Claude works: what it is doing, and whether it went quiet."""
        now = time.time()
        gap = now - getattr(self, "_last_tick", now)
        self._last_tick = now
        self._follow_theme()
        self._show_export()
        self._show_model_files()
        if self.perms:
            self.approve_bar.setVisible(self._bar_needed())
        if not self._working():
            self._check_parked(now)
            return
        if gap > 5:          # the GUI thread was blocked: FreeCAD computed something, that is not a stall
            self.activity.alive(now)
        self.spin = (self.spin + 1) % 4
        text = self.activity.describe(now)
        ex = _executor()
        if text and not self.perms:
            busy = activity.held(getattr(ex, "current_op", ""), time.monotonic() - getattr(ex, "op_started", 0.0))
            self.status.setText(busy or text + "." * self.spin)
        from ..bridge import paths as bpaths
        from ..bridge import settings as bsettings

        limit = bsettings.load(bpaths.bridge_dir())["chat.stall_seconds"]
        note = self.activity.long_thinking(now, activity.LONG_THINKING_SECONDS)
        if note:
            debuglog.log("long_thinking", note=note)
            self._note(note)
        warning = self.activity.stall(now, limit)
        if warning and not self.stall_noted:
            self.stall_noted = True
            debuglog.log("stall", warning=warning, activity=self.activity.phase,
                         freecad_op=getattr(ex, "current_op", ""))
            self._note(warning, error=True)
            self._append_buttons([("Stop", "stop:", "deny"), ("Create debug report", "report:", "option")])

    def _thought_line(self) -> None:
        secs = self.activity.last_thought_seconds
        if secs is None:
            return
        idx = len(self.thoughts) - 1
        text = self.thoughts[idx] if idx >= 0 else ""
        self._close_text()                               # what Claude writes next is a new answer below
        self.view.thought(secs, idx if text.strip() else None)
        self.activity.last_thought_seconds = None

    def _report_crashes(self) -> None:
        from ..addon import _state

        for c in _state.pop("crashes", []):
            first = next((ln for ln in str(c.get("detail", "")).splitlines() if ln.strip()), "")
            debuglog.log("crash_noticed", **c)
            self._note(f"FreeCAD crashed on {c.get('started')} while Claude ran {c.get('op')} in "
                       f"{c.get('doc')}: {first[:120]}. FreeCAD's document recovery offers the last autosave; "
                       "the bridge also keeps copies of unsaved work.", error=True)
            self._append_buttons([("Open copies", "snapshots:", "option"),
                                  ("Create debug report", "report:", "option")])

    def create_debug_report(self) -> None:
        """Everything needed to understand a problem, in one file (secrets redacted)."""
        import platform
        import sys as _sys

        from .. import __version__
        from ..bridge import audit, crashguard, diagnostics
        from ..bridge import paths as bpaths
        from ..bridge import settings as bsettings

        bd = bpaths.bridge_dir()
        ex = _executor()
        s = self.session
        sections = {
            "Versions": "\n".join([f"ClaudeBridge {__version__}", f"FreeCAD {'.'.join(App.Version()[:3])}",
                                   f"Python {_sys.version.split()[0]}", f"{platform.platform()}",
                                   f"Claude Code {self.info.get('claude_code_version', '?')}",
                                   f"Plugin root {bpaths.load_config().get('plugin_root', '?')}"]),
            "Settings": json.dumps(bsettings.load(bd), indent=2),
            "Chat panel": "\n".join([
                f"document key: {self.current_key}",
                f"conversation: {(self.store.active(self.current_key) or {}).get('id')}",
                f"session running: {bool(s and s.running())}, in a turn: {s.turn.open if s else False}, "
                f"waiting for a turn: {s.turn.waiting if s else False}",
                f"activity: {self.activity.phase} — {self.activity.describe(time.time())}",
                f"open approvals: {len(self.perms)}, auto: {self.auto_btn.isChecked()}",
                f"model: {self.model_box.currentData()}, effort: {self.effort_box.currentData()}, "
                f"mode: {self.pmode_box.currentData()}"]),
            "FreeCAD": "\n".join([f"executor busy: {bool(ex and ex.busy)}, current op: {getattr(ex, 'current_op', '')}",
                                  "documents: " + ", ".join(f"{d.Label} ({len(d.Objects)} objects)"
                                                            for d in App.listDocuments().values())]),
            "Conversation (last part)": self.view.toPlainText()[-6000:],
        }
        if ex is not None and getattr(ex, "console", None) is not None:
            try:
                lines = ex.console.since(0, "log", 400)["lines"]
                sections["Report view (last messages)"] = "\n".join(
                    f"{m.get('level', '')}: {m.get('text', '')}" for m in lines[-80:])
            except Exception:
                pass
        logs = {"Panel log": debuglog.path_today(), "Audit log": audit.log_path(),
                "Crashes": os.path.join(bd, crashguard.CRASH_LOG)}
        path = diagnostics.write_report(bd, sections, logs)
        debuglog.log("report", path=path)
        QtWidgets.QApplication.clipboard().setText(path)
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(os.path.dirname(path)))
        self._note(f"Debug report written (path copied): {path}. Secrets are redacted; attach it to an issue "
                   "or send it to whoever helps you.")

    def _show_thought(self, idx: int) -> None:
        if not 0 <= idx < len(self.thoughts):
            return
        dlg = window.Window("Claude's thinking", self)
        dlg.setAttribute(QtCore.Qt.WA_DeleteOnClose, True)
        lay = QtWidgets.QVBoxLayout(dlg)
        lay.setContentsMargins(16, 16, 16, 16)
        view = QtWidgets.QTextBrowser()
        view.setPlainText(self.thoughts[idx] or "(no thinking text)")
        lay.addWidget(view)
        dlg.resize(520, 420)
        dlg.show()

    # ----- drag and drop, attachments

    def _show_design_notes(self) -> None:
        doc = App.ActiveDocument
        notes = doc.getObject("DesignNotes") if doc else None
        if notes is None or not getattr(notes, "Text", ""):
            self._note("This document has no design notes yet.")
            return
        self.view.add("claude", md=notes.Text)

    def _render_turn_summary(self) -> bool:
        s = turn_summary(self.turn_results)
        self.last_summary = s
        parts = []
        for key, label in (("created", "created"), ("changed", "changed"), ("deleted", "deleted")):
            if s[key]:
                names = ", ".join(s[key][:4]) + (" …" if len(s[key]) > 4 else "")
                parts.append(f"{len(s[key])} {label} ({html.escape(names)})")
        self.last_result = "; ".join(parts)
        line = look.changes_line(s, self._theme())
        if line:
            self._append(line)
        if "DesignNotes" in s["created"] + s["changed"]:
            self._append("<div><a href='notes:'>Why it looks like this</a> (design notes, saved with the "
                         "document)</div>")
        for e in s["errors"][:5]:
            self._note(f"{e.get('label') or e.get('name', '?')} is in an error state ({', '.join(e.get('state', []))})",
                       error=True)
        return bool(s["created"] or s["changed"] or s["deleted"])

    def _render_new_files(self) -> None:
        """Files Claude wrote in this answer (exports, saves, script output), each with a link to open it and
        one to show it in its folder. Temporary files and the bridge's own copies are left out."""
        import tempfile

        from ..bridge import paths as bpaths

        candidates = [p for content in self.turn_results + self.turn_inputs for p in look.files_in(content)]
        skip = [tempfile.gettempdir(), "/tmp", "/private/tmp", "/var/folders", "/private/var/folders",
                bpaths.bridge_dir(), os.path.join(os.path.expanduser("~"), ".claude")]
        fresh = look.fresh_files(candidates, self.turn_started - 1, skip)
        if fresh:
            self._append(look.files_table(fresh, self._theme(), _file_browser()))

    def _on_failed(self, message: str) -> None:
        self._busy(False)
        self._note(message, error=True)

    def _open_settings(self) -> None:
        from .prefs import show

        show()

    def _note_pending_update(self) -> None:
        from ..addon import pending_update

        newer = pending_update()
        if newer and not getattr(self, "_update_noted", False):
            self._update_noted = True
            self._note(f"ClaudeBridge {newer} is installed: restart FreeCAD to load it.")

    # ----- rendering -----

    def _append_buttons(self, items: list[tuple[str, str, str]], tips: dict[str, str] | None = None,
                        text: str = "") -> None:
        self.view.add("buttons", buttons=[list(i) for i in items], tips=tips or {}, text=text)

    def _append(self, fragment: str) -> None:
        self.view.add("html", html=fragment)

    def _show_message(self, text: str) -> None:
        self.view.add("user", text=text, pictures=[a["path"] for a in self.attachments if a["kind"] == "image"],
                      files=[a["name"] for a in self.attachments if a["kind"] != "image"])

    def _close_text(self) -> None:
        self.view.end_writing()

    def _note(self, text: str, error: bool = False) -> None:
        self.view.add("note", text=text, error=error)

    def _theme(self) -> dict[str, str]:
        """Names of colours instead of colours: stored entries follow a change between light and dark."""
        return look.TOKENS

    def transcript(self) -> str:
        return self.view.toPlainText()


def _file_browser() -> str:
    return {"darwin": "Finder", "win32": "Explorer"}.get(sys.platform, "folder")


def _open_path(path: str, reveal: bool) -> None:
    """Open a file with its app, or show it selected in its folder (Finder, Explorer, the file manager)."""
    if not os.path.exists(path):
        return
    if reveal and sys.platform == "darwin":
        QtCore.QProcess.startDetached("/usr/bin/open", ["-R", path])
    elif reveal and sys.platform == "win32":
        QtCore.QProcess.startDetached("explorer", ["/select,", os.path.normpath(path)])
    else:
        target = os.path.dirname(path) if reveal else path
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(target))


_panel: dict[str, Any] = {}


def _executor() -> Any:
    from ..addon import _state

    return _state.get("executor")


def get_panel() -> ChatPanel | None:
    return _panel.get("widget")


def ensure_panel(show: bool = True) -> ChatPanel:
    panel = get_panel()
    if panel is None:
        mw = Gui.getMainWindow()
        panel = ChatPanel(mw)
        mw.addDockWidget(QtCore.Qt.RightDockWidgetArea, panel)
        _panel["widget"] = panel
        if not _params().GetBool("SidebarIntroduced", False):    # once: room for the conversation list
            _params().SetBool("SidebarIntroduced", True)
            QtCore.QTimer.singleShot(0, lambda: mw.resizeDocks([panel], [580], QtCore.Qt.Horizontal))
    panel.setVisible(show)
    if show:
        panel.raise_()
    return panel


def toggle_panel() -> None:
    """Menu/shortcut toggle; only this persists visibility (closing FreeCAD hides docks too)."""
    panel = get_panel()
    show = panel is None or not panel.isVisible()
    ensure_panel(show=show)
    _params().SetBool("PanelVisible", show)
    if show:
        get_panel().input.setFocus()
