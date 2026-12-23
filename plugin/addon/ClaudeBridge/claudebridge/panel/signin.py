"""Sign in to Claude again from FreeCAD: a small window that runs `claude auth login`.

Claude Code's login ends now and then ("OAuth refresh token is no longer valid; run /login"), and /login only
exists in a terminal. The window starts Claude Code's own sign-in, which opens the browser; FreeCAD never sees
the password, and the code some browsers show goes straight to Claude Code. The message that could not be sent
is kept and sent afterwards.
"""

from __future__ import annotations

import html
import os
import shlex
import sys
from typing import Any

import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets

from . import debuglog
from .look import ACCENT
from .stream import plain_terminal_text, sign_in_link


class SignInDialog(QtWidgets.QDialog):
    signed_in = QtCore.Signal()

    def __init__(self, waiting: int, api_key: bool = False, expired: bool = True, parent: Any = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Sign in to Claude")
        self.setMinimumWidth(460)
        self.proc: QtCore.QProcess | None = None
        self.out = ""
        self.link = ""
        self.use_key = False                     # the user chose to enter an API key instead
        lay = QtWidgets.QVBoxLayout(self)
        lay.setSpacing(10)
        title = QtWidgets.QLabel("Sign in to Claude" if not expired else "Your API key was not accepted"
                                 if api_key else "Your Claude sign-in has expired")
        font = title.font()
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 1.25)
        title.setFont(font)
        lay.addWidget(title)
        kept = {0: "", 1: " Your message is kept and sent afterwards."}.get(
            waiting, f" Your {waiting} messages are kept and sent afterwards.")
        text = QtWidgets.QLabel(
            ("Enter a new key, or sign in with your Claude subscription in the browser."
             if api_key and expired else
             "Claude logs you out after a while; this is normal and nothing is lost." if expired else
             "Use the Claude account that has your subscription.") + kept)
        text.setWordWrap(True)
        lay.addWidget(text)
        self.steps = QtWidgets.QLabel()
        self.steps.setWordWrap(True)
        self.steps.setTextFormat(QtCore.Qt.RichText)
        self.waiting = waiting
        lay.addWidget(self.steps)
        self._step(1)

        self.code_row = QtWidgets.QWidget()
        row = QtWidgets.QHBoxLayout(self.code_row)
        row.setContentsMargins(0, 0, 0, 0)
        self.code = QtWidgets.QLineEdit()
        self.code.setPlaceholderText("Code, only if the browser shows one")
        self.code.setEchoMode(QtWidgets.QLineEdit.Password)
        self.code.returnPressed.connect(self.send_code)
        row.addWidget(self.code, 1)
        self.code_btn = QtWidgets.QPushButton("Send code")
        self.code_btn.setAutoDefault(False)
        self.code_btn.clicked.connect(self.send_code)
        row.addWidget(self.code_btn)
        self.code_row.hide()

        self.state = QtWidgets.QLabel("")
        self.state.setWordWrap(True)
        self.state.setOpenExternalLinks(False)
        self.state.linkActivated.connect(self._link)
        lay.addWidget(self.state)
        lay.addWidget(self.code_row)
        buttons = QtWidgets.QHBoxLayout()
        self.key_btn = QtWidgets.QPushButton("Use an API key…")
        self.key_btn.setAutoDefault(False)
        self.key_btn.clicked.connect(self._choose_key)
        buttons.addWidget(self.key_btn)
        buttons.addStretch(1)
        later = QtWidgets.QPushButton("Not now")
        later.setAutoDefault(False)
        later.clicked.connect(self.reject)
        buttons.addWidget(later)
        self.start_btn = QtWidgets.QPushButton("Sign in with browser")
        self.start_btn.setDefault(True)
        self.start_btn.setStyleSheet(f"QPushButton {{ background-color: {ACCENT}; color: white; font-weight: bold; "
                                     "border-radius: 4px; padding: 5px 12px; } "
                                     "QPushButton:disabled { background-color: #777; }")
        self.start_btn.clicked.connect(self.start)
        buttons.addWidget(self.start_btn)
        lay.addLayout(buttons)
        self.start_btn.setFocus()

    def _step(self, now: int) -> None:
        """What to do, with the current step in bold and the finished ones ticked."""
        after = "your message is sent" if self.waiting else "you can go on"
        rows = []
        for n, text in enumerate(("Click <i>Sign in with browser</i>. Your browser opens Claude's page.",
                                  "Log in there and click <i>Authorize</i>.",
                                  f"Come back to FreeCAD. This window closes by itself and {after}."), 1):
            rows.append(f"<tr><td style='padding-right:8px'>{'✓' if n < now else f'{n}.'}</td>"
                        f"<td>{f'<b>{text}</b>' if n == now else text}</td></tr>")
        self.steps.setText(f"<table cellspacing='0' cellpadding='3'>{''.join(rows)}</table>")

    def _link(self, what: str) -> None:
        if what == "copy":
            QtWidgets.QApplication.clipboard().setText(self._terminal_command())
            self.state.setText("Copied. Paste it into a terminal and press Enter; when it says you are signed in, "
                               "close this window and send your message again.")
        else:
            self.open_page()

    @staticmethod
    def _terminal_command() -> str:
        from . import claude_process

        claude = claude_process.find_claude() or "claude"
        return f'& "{claude}" auth login' if sys.platform == "win32" else f"{shlex.quote(claude)} auth login"

    def _slow(self, proc: Any) -> None:
        if self.proc is proc and not self.link:
            self.state.setText("This takes longer than usual. Check your internet connection, or "
                               "<a href='copy'>copy the terminal command</a> to sign in there.")

    def _choose_key(self) -> None:
        self.use_key = True
        self.reject()

    def start(self) -> None:
        from . import claude_process

        if self.proc is not None:
            return
        claude = claude_process.find_claude()
        if not claude:
            self.state.setText("Claude Code was not found. Run /freecad:setup in Claude Code.")
            return
        self.out = self.link = ""
        env = QtCore.QProcessEnvironment()
        for k, v in claude_process.child_env().items():
            if k != "ANTHROPIC_API_KEY":
                env.insert(k, v)
        proc = QtCore.QProcess(self)
        proc.setProgram(claude)
        proc.setArguments(["auth", "login", "--claudeai"])
        proc.setWorkingDirectory(os.path.expanduser("~"))
        proc.setProcessEnvironment(env)
        proc.setProcessChannelMode(QtCore.QProcess.MergedChannels)
        proc.readyReadStandardOutput.connect(self._read)
        proc.finished.connect(self._finished)
        proc.errorOccurred.connect(self._failed)
        self.proc = proc
        self.start_btn.setEnabled(False)
        self.state.setText("Opening your browser…")
        debuglog.log("sign_in", step="start")
        proc.start()
        QtCore.QTimer.singleShot(20000, self, lambda: self._slow(proc))

    def _read(self) -> None:
        if self.proc is None:
            return
        self.out += bytes(self.proc.readAllStandardOutput()).decode("utf-8", "replace")
        if not self.link and sign_in_link(self.out):
            self.link = sign_in_link(self.out)
            self._step(2)
            self.state.setText("Waiting for your browser… No page opened? <a href='page'>Open it again</a>")
            self.code_row.show()

    def open_page(self) -> None:
        if self.link:
            QtGui.QDesktopServices.openUrl(QtCore.QUrl(self.link))

    def send_code(self) -> None:
        code = self.code.text().strip()
        if code and self.proc is not None:
            self.proc.write((code + "\n").encode("utf-8"))
            self.code.clear()
            self.state.setText("Checking the code…")

    def _end(self, message: str) -> None:
        proc, self.proc = self.proc, None
        if proc is not None:
            proc.deleteLater()
        self.start_btn.setEnabled(True)
        self.start_btn.setText("Try again")
        self.code_row.hide()
        self._step(1)
        self.state.setText(f"{html.escape(message)}<br>Try again, or <a href='copy'>copy the terminal command</a> to "
                           "sign in there.")

    def _finished(self, code: int, _status: Any = None) -> None:
        if self.proc is None:
            return
        self._read()
        debuglog.log("sign_in", step="finished", code=int(code))       # never the output: it holds the link
        if code == 0:
            self.proc.deleteLater()
            self.proc = None
            self.signed_in.emit()
            self.accept()
            return
        lines = [ln.strip() for ln in plain_terminal_text(self.out).splitlines()
                 if ln.strip() and "://" not in ln]
        why = lines[-1].split("prompted >")[-1].strip() if lines else ""
        self._end(f"That did not work: {why or f'Claude Code ended with code {code}'}")

    def _failed(self, err: Any) -> None:
        if err == QtCore.QProcess.FailedToStart and self.proc is not None:
            self._end(f"Could not start Claude Code: {self.proc.errorString()}")

    def done(self, result: int) -> None:
        proc, self.proc = self.proc, None
        if proc is not None:                      # "Not now" while the browser is open: end the waiting sign-in
            proc.blockSignals(True)
            proc.kill()
            proc.deleteLater()
        super().done(result)


class SignInMixin:
    signin: SignInDialog | None
    unsent: list[tuple[str, Any]]                 # messages of a turn that could not start for lack of a login

    def ask_sign_in(self, expired: bool = True) -> None:
        """Open the sign-in window (once, however many errors ask for it); expired=False: the user asked for it."""
        if self.signin is not None:
            self.signin.raise_()
            return
        n = len(self.unsent)
        api_key = self.mode() == "api_key"
        if expired:
            self._note(("Your API key was not accepted." if api_key else "Your Claude sign-in has expired.")
                       + (" Your message is kept and sent after you sign in." if n else " Sign in to go on."))
        debuglog.log("sign_in", step="asked", unsent=n, mode=self.mode())
        dlg = SignInDialog(n, api_key, expired, Gui.getMainWindow())
        dlg.signed_in.connect(self._signed_in)
        dlg.finished.connect(self._sign_in_closed)
        self.signin = dlg
        dlg.show()                                # not modal: a modal dialog would stop the bridge
        dlg.raise_()
        dlg.activateWindow()

    def _signed_in(self) -> None:
        from .common import _params

        _params().SetString("AuthMode", "subscription")
        self._update_mode_label()
        self._note("Signed in. Sending your message now." if self.unsent else "Signed in.")
        self._send_unsent()

    def _send_unsent(self) -> None:
        """The old process still holds the old login: start a new one and send what was kept."""
        kept, self.unsent = self.unsent, []
        self._close_session()
        if not kept:
            QtCore.QTimer.singleShot(0, self._refresh_models)
            return
        session = self._ensure_session()
        if session is None:
            self.unsent = kept
            return
        self._begin_turn()
        for prompt, blocks in kept:
            self._deliver(session, prompt, blocks)
        self._busy(True)

    def _sign_in_closed(self, result: int) -> None:
        dlg, self.signin = self.signin, None
        if dlg is None:
            return
        use_key = dlg.use_key
        dlg.deleteLater()
        if result == QtWidgets.QDialog.Accepted:
            return
        if use_key and self.ask_api_key():
            self._send_unsent()
            return
        self._append_buttons([("Sign in", "signin:", "option")])
