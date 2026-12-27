"""Preferences page "Claude Bridge" (Edit → Preferences): five areas, one setting per row.

Addon switches live in FreeCAD's parameters; the rest goes to settings.json in the bridge
directory, because the MCP server (outside FreeCAD) applies it too.
"""

from __future__ import annotations

from typing import Any

from PySide import QtCore, QtGui, QtWidgets

from ..bridge import paths, settings
from . import icons, pref_pages, window

GROUP = "Claude Bridge"
TRANSPORTS = {"auto": "Automatic", "unix": "Unix socket", "tcp": "TCP on 127.0.0.1"}


def _params() -> Any:
    from ..addon import params

    return params()


class PreferencesPage:
    """FreeCAD instantiates this class and shows `self.form`; it calls loadSettings/saveSettings. The areas are on the
    left, one setting per row on the right (texts in pref_pages.py)."""

    def __init__(self) -> None:
        self.form = QtWidgets.QWidget()
        self.form.setWindowTitle(GROUP)
        self._total = settings.total_memory()
        self.controls: dict[str, Any] = {}
        self.nav = QtWidgets.QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setFixedWidth(168)
        self.nav.setIconSize(QtCore.QSize(18, 18))
        self.nav.setAccessibleName("Areas")
        self.stack = QtWidgets.QStackedWidget()
        for key, name, _icon in pref_pages.PAGES:
            self.nav.addItem(QtWidgets.QListWidgetItem(name))
            parts = [window.label(name, "title"), window.label(pref_pages.INTRO[key], "muted"),
                     *getattr(self, f"_{key}_page")()]
            self.stack.addWidget(window.scrolled(window.column(*parts)))
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.setCurrentRow(0)
        lay = QtWidgets.QHBoxLayout(self.form)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.nav)
        lay.addWidget(self.stack, 1)
        self.form.setMinimumSize(620, 400)
        window.guard_wheel(self.form)
        self.dress()

    def dress(self) -> None:
        colors = window.dress(self.form)
        if icons.available():
            for i, (_key, _name, icon) in enumerate(pref_pages.PAGES):
                self.nav.item(i).setIcon(QtGui.QIcon(icons.pixmap(icon, colors["muted"])))

    # ----- the areas

    def _general_page(self) -> list[Any]:
        card = window.Card()
        self.show_panel, self.autostart, self.check_updates = window.Switch(), window.Switch(), window.Switch()
        card.row("Show the Claude chat", self.show_panel, "The panel at the side of FreeCAD. Applies after a restart.")
        card.row("Start with FreeCAD", self.autostart,
                 "Without it, Claude cannot work in FreeCAD until you start the bridge. Applies after a restart.")
        card.row("Look for updates", self.check_updates,
                 "Once a day. The chat offers a new version; nothing is installed without your click.")
        self.projects = QtWidgets.QLineEdit()
        line = QtWidgets.QHBoxLayout()
        line.setSpacing(8)
        line.addWidget(self.projects, 1)
        line.addWidget(window.button("Choose…", self._browse_projects))
        self.projects.setAccessibleName("Projects folder")
        card.row("Projects folder", line, "Every model gets its own folder here, with its exports, print files and "
                                          "reference pictures.", wide=True)
        return [card]

    def _chat_page(self) -> list[Any]:
        return [self._card(pref_pages.on_page("chat"))]

    def _safety_page(self) -> list[Any]:
        return [self._card(pref_pages.on_page("safety"))]

    def _learning_page(self) -> list[Any]:
        card = self._card(pref_pages.on_page("learning"))
        self.lessons_label = window.label("", "muted")
        words = QtWidgets.QHBoxLayout()
        words.setSpacing(8)
        words.addWidget(self.lessons_label, 1)
        words.addWidget(window.button("Open", self._open_lessons))
        forget = window.button("Forget everything…", self._forget)
        forget.setObjectName("danger")
        words.addWidget(forget)
        card.row("What Claude has learned", words, "A text file you can read and change.", wide=True)
        return [card]

    def _advanced_page(self) -> list[Any]:
        jobs = self._card(pref_pages.BACKGROUND)
        self.preview = window.label("", "muted", rich=True)
        jobs.row("", self.preview, wide=True)
        rest = self._card([k for k in pref_pages.on_page("advanced") if k not in pref_pages.BACKGROUND])
        self.transport = QtWidgets.QComboBox()
        for value, text in TRANSPORTS.items():
            self.transport.addItem(text, value)
        rest.row("Connection to Claude Code", self.transport,
                 "Always stays on this computer. Applies after a restart.")
        return [window.label("Background calculations", "heading"), jobs, window.label("Technical", "heading"), rest]

    def _card(self, keys: list[str]) -> Any:
        card = window.Card()
        for key in keys:
            _page, name, what, zero = pref_pages.ROWS[key]
            self.controls[key] = control = self._control(settings.SCHEMA[key], zero)
            card.row(name, control, what)
        return card

    def _control(self, spec: tuple, zero: str) -> Any:
        if pref_pages.is_switch(spec):
            return window.Switch()
        default, lo, hi, unit, _text = spec
        if isinstance(default, int):
            spin = QtWidgets.QSpinBox()
        else:
            spin = QtWidgets.QDoubleSpinBox()
            spin.setDecimals(1)
            spin.setSingleStep(0.5 if unit == "GB" else 1.0)
        spin.setRange(lo, hi)
        spin.setSuffix(f" {unit}")
        if zero:
            spin.setSpecialValueText(zero)
        spin.setMinimumWidth(130)
        spin.setToolTip(f"Default {default:g} {unit}, allowed {lo:g}–{hi:g} {unit}")
        spin.valueChanged.connect(self._update_preview)
        return spin

    # ----- FreeCAD calls these

    def loadSettings(self) -> None:  # noqa: N802 (FreeCAD API)
        p = _params()
        self.autostart.setChecked(p.GetBool("Autostart", True))
        self.show_panel.setChecked(p.GetBool("ShowPanel", True))
        self.transport.setCurrentIndex(max(0, self.transport.findData(p.GetString("Transport", "auto"))))
        values = settings.load(paths.bridge_dir())
        self._set_values(values)
        self.check_updates.setChecked(p.GetBool("CheckUpdates", True))
        from ..bridge import projects

        self.projects.setText(p.GetString(projects.PARAM, "") or projects.default_root())
        self._update_lessons()
        self._update_preview()

    def saveSettings(self) -> None:  # noqa: N802 (FreeCAD API)
        p = _params()
        p.SetBool("Autostart", self.autostart.isChecked())
        p.SetBool("ShowPanel", self.show_panel.isChecked())
        p.SetString("Transport", self.transport.currentData())
        p.SetBool("CheckUpdates", self.check_updates.isChecked())
        from ..bridge import projects

        folder = self.projects.text().strip()
        p.SetString(projects.PARAM, "" if not folder or folder == projects.default_root() else folder)
        settings.save(paths.bridge_dir(), self.values())

    # ----- helpers

    def _browse_projects(self) -> None:
        folder = QtWidgets.QFileDialog.getExistingDirectory(self.form, "Projects folder", self.projects.text())
        if folder:
            self.projects.setText(folder)

    def values(self) -> dict[str, Any]:
        return {key: int(w.isChecked()) if isinstance(w, window.Switch) else w.value()
                for key, w in self.controls.items()}

    def _set_values(self, values: dict[str, Any]) -> None:
        for key, w in self.controls.items():
            if isinstance(w, window.Switch):
                w.setChecked(bool(values[key]))
            else:
                w.setValue(values[key])

    def restore_defaults(self) -> None:
        """The defaults of the area that is shown; nothing is saved yet."""
        page = pref_pages.PAGES[self.nav.currentRow()][0]
        self._set_values({**self.values(), **{k: settings.defaults()[k] for k in pref_pages.on_page(page)}})
        if page == "general":
            from ..bridge import projects

            for w in (self.show_panel, self.autostart, self.check_updates):
                w.setChecked(True)
            self.projects.setText(projects.default_root())
        elif page == "advanced":
            self.transport.setCurrentIndex(0)

    def _update_lessons(self) -> None:
        from ..bridge import learning

        items = learning.lessons(paths.bridge_dir())
        self.lessons_label.setText("Nothing yet." if not items else
                                   f"{len(items)} lesson{'s' if len(items) != 1 else ''} so far.")

    def _open_lessons(self) -> None:
        from ..bridge import learning

        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(learning.ensure_file(paths.bridge_dir())))

    def _forget(self) -> None:
        from ..bridge import learning

        def forget() -> None:
            learning.forget(paths.bridge_dir())
            self._update_lessons()

        window.confirm("Forget everything Claude learned?", "Your feedback and all learned preferences are deleted. "
                       "This cannot be undone.", "Forget everything", forget, self.form.window())

    def _update_preview(self, *_: Any) -> None:
        if not self._total:
            self.preview.setText("The memory of this computer is unknown.")
            return
        b = settings.memory_budget(self._total, self.values())
        gb = settings.GB
        self.preview.setText(f"On this computer with {self._total / gb:.0f} GB: <b>{b['reserve'] / gb:.1f} GB</b> "
                             f"always stay free, one calculation may use up to <b>{b['hard_cap'] / gb:.1f} GB</b>.")


def register() -> None:
    import FreeCADGui as Gui

    Gui.addPreferencePage(PreferencesPage, GROUP)


_window: Any = None


def show() -> None:
    """Open the page in its own non-modal window.

    Gui.showPreferences() runs the modal Preferences dialog inside a Python call, which holds
    the GIL until the dialog closes and so freezes the bridge's listener thread. A non-modal
    window returns at once; Edit → Preferences still shows the same page.
    """
    global _window
    import FreeCADGui as Gui

    if _window is not None and _window.isVisible():
        _window.raise_()
        _window.activateWindow()
        return
    page = PreferencesPage()
    page.loadSettings()
    dlg = window.Window("Claude Bridge settings", Gui.getMainWindow())
    lay = QtWidgets.QVBoxLayout(dlg)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(0)
    lay.addWidget(page.form, 1)

    def save() -> None:
        page.saveSettings()
        dlg.accept()

    footer = QtWidgets.QFrame()
    footer.setObjectName("footer")
    row = QtWidgets.QHBoxLayout(footer)
    row.setContentsMargins(16, 12, 16, 12)
    row.setSpacing(8)
    row.addWidget(window.button("Defaults for this area", page.restore_defaults))
    row.addStretch(1)
    row.addWidget(window.button("Cancel", dlg.reject))
    row.addWidget(window.button("Save", save, main=True))
    lay.addWidget(footer)
    dlg.resize(760, 560)
    dlg.page = page  # keep the page alive with the window
    dlg.show()
    _window = dlg
