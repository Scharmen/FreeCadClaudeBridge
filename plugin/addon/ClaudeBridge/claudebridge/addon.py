"""Addon lifecycle: start the bridge server and chat panel, register menu commands."""

from __future__ import annotations

import os
import sys
from typing import Any

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

from . import __version__

PARAMS = "User parameter:BaseApp/Preferences/Mod/ClaudeBridge"
COMMANDS = ["ClaudeBridge_TogglePanel", "ClaudeBridge_Status", "ClaudeBridge_Restart", "ClaudeBridge_RotateToken",
            "ClaudeBridge_OpenLog", "ClaudeBridge_Settings", "ClaudeBridge_PrintExport"]
_state: dict[str, Any] = {}


def params() -> Any:
    return App.ParamGet(PARAMS)


def log(msg: str) -> None:
    App.Console.PrintLog(msg + "\n")


def boot() -> None:
    """Called from InitGui.py. Defers the real start until the event loop runs."""
    _register_commands()
    try:
        from .panel import prefs

        prefs.register()
    except Exception as e:
        App.Console.PrintError(f"ClaudeBridge: could not add the preferences page: {e}\n")
    QtCore.QTimer.singleShot(0, start)


def start() -> None:
    if "server" in _state:
        return
    _collect_crashes()
    p = params()
    if p.GetBool("Autostart", True):
        try:
            _start_server(p.GetString("Transport", "auto"))
        except Exception as e:
            App.Console.PrintError(f"ClaudeBridge: could not start the bridge: {e}\n")
    if p.GetBool("ShowPanel", True):
        try:
            from .panel.dock import ensure_panel

            ensure_panel(show=p.GetBool("PanelVisible", True))
        except Exception as e:
            App.Console.PrintError(f"ClaudeBridge: could not create the chat panel: {e}\n")
    app = QtWidgets.QApplication.instance()
    if app and not _state.get("quit_hooked"):
        app.aboutToQuit.connect(stop)
        # Cmd+Q on a Mac ends the process right inside FreeCAD's window closing: aboutToQuit never comes
        QtCore.QObject.connect(Gui.getMainWindow(), QtCore.SIGNAL("mainWindowClosed()"), _window_closed)
        _state["quit_hooked"] = True


def _collect_crashes() -> None:
    """Calls that were running when FreeCAD died last time; the chat panel reports them once."""
    try:
        from .bridge import crashguard, paths

        crashes = crashguard.collect_crashes(paths.bridge_dir(), alive=pid_alive)
        _state["crashes"] = crashes
        for c in crashes:
            App.Console.PrintWarning(f"ClaudeBridge: FreeCAD crashed on {c.get('started')} while Claude ran "
                                     f"{c.get('op')} in {c.get('doc')}.\n")
    except Exception as e:
        App.Console.PrintLog(f"ClaudeBridge: crash check failed: {e}\n")


def pid_alive(pid: int) -> bool:
    if pid <= 0 or pid == os.getpid():
        return pid == os.getpid()
    if sys.platform == "win32":
        import ctypes

        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # type: ignore[attr-defined]
        if not handle:
            return False
        code = ctypes.c_ulong()
        ok = ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))  # type: ignore[attr-defined]
        ctypes.windll.kernel32.CloseHandle(handle)  # type: ignore[attr-defined]
        return bool(ok) and code.value == 259
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def _start_server(transport: str) -> None:
    from .bridge.executor import Executor
    from .bridge.transport import BridgeServer

    home = App.getHomePath()
    info = {
        "freecad_version": ".".join(App.Version()[:3]),
        "user_app_data": App.getUserAppDataDir(),
        "freecad_home": home,
        "python": sys.version.split()[0],
        **_freecadcmd_info(home),
    }
    executor = _state.get("executor") or Executor()
    server = BridgeServer(executor, __version__, info, log, transport)
    server.start()
    _state.update(executor=executor, server=server)
    App.Console.PrintMessage(f"ClaudeBridge {__version__} ready\n")


def _freecadcmd_info(home: str) -> dict[str, Any]:
    """How to start this FreeCAD's freecadcmd. Inside an AppImage the bundle is a temporary mount,
    so the AppImage itself is called with the `freecadcmd` argument."""
    appimage = os.environ.get("APPIMAGE")
    if appimage and os.path.isfile(appimage):
        return {"freecadcmd": appimage, "freecadcmd_cmd": [appimage, "freecadcmd"]}
    for name in ("freecadcmd", "FreeCADCmd", "freecadcmd.exe", "FreeCADCmd.exe"):
        path = os.path.join(home, "bin", name)
        if os.path.isfile(path):
            return {"freecadcmd": path, "freecadcmd_cmd": [path]}
    return {"freecadcmd": None, "freecadcmd_cmd": None}


def _window_closed() -> None:
    """FreeCAD's window is closed for good and its documents with it; the process ends any moment."""
    from .panel.dock import get_panel

    stop()
    panel = get_panel()
    if panel is not None:
        panel.end()
    window = Gui.getMainWindow()
    if sys.platform == "darwin" and window.property("QuitOnClosed") is not None:
        # FreeCAD would now ask macOS to end the process on the spot: its own clean-up is skipped, and Python
        # objects that are still there can crash it. Leaving the event loop ends FreeCAD the usual way.
        window.setProperty("QuitOnClosed", None)
        QtCore.QCoreApplication.exit(0)


def stop() -> None:
    server = _state.pop("server", None)
    if server:
        server.stop()
    executor = _state.get("executor")
    if executor:
        executor.stop_later()


def restart() -> None:
    stop()
    _start_server(params().GetString("Transport", "auto"))


def _installed() -> dict[str, Any]:
    import json

    marker = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".installed.json")
    try:
        with open(marker, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


_loaded = _installed()          # what this FreeCAD runs


def pending_update() -> str | None:
    """Version of an addon installed after this FreeCAD started (it loads on the next start). A newer build of
    the same version counts too."""
    now = _installed()
    if not now.get("version") or (now["version"] == __version__
                                  and now.get("installed_at") == _loaded.get("installed_at")):
        return None
    return str(now["version"])


def installed_when() -> str:
    import time

    at = _loaded.get("installed_at")
    return time.strftime(", installed %d.%m.%Y %H:%M", time.localtime(at)) if isinstance(at, (int, float)) else ""


def status_text() -> str:
    server = _state.get("server")
    if not server:
        return "ClaudeBridge is not running."
    busy = _state["executor"].busy
    text = (f"ClaudeBridge {__version__}\nListening on: {server.address}\n"
            f"GUI thread: {'busy' if busy else 'idle'}\nPID: {server.pid}")
    newer = pending_update()
    if newer:
        text += f"\n\nClaudeBridge {newer} is installed: restart FreeCAD to load it."
    return text


class _Command:
    def __init__(self, menu: str, tip: str, fn: Any, accel: str = "", icon: str = "") -> None:
        self.menu, self.tip, self.fn, self.accel, self.icon = menu, tip, fn, accel, icon

    def GetResources(self) -> dict[str, str]:  # noqa: N802 (FreeCAD API)
        res = {"MenuText": self.menu, "ToolTip": self.tip}
        if self.accel:
            res["Accel"] = self.accel
        if self.icon:
            res["Pixmap"] = self.icon
        return res

    def Activated(self) -> None:  # noqa: N802
        self.fn()

    def IsActive(self) -> bool:  # noqa: N802
        return True


def _toggle_panel() -> None:
    from .panel.dock import toggle_panel

    toggle_panel()


def _tell(title: str, text: str) -> None:
    from .panel import window

    window.tell(title, text, Gui.getMainWindow())


def _show_status() -> None:
    _tell("Claude Bridge status", status_text())


def rotate_token() -> None:
    from .bridge import paths, protocol

    paths.write_token(protocol.new_token())
    _tell(
        "New token written",
        "Claude Code uses it from its next call; no restart needed.")


def open_log() -> None:
    from PySide import QtGui

    from .bridge import audit

    path = audit.log_path()
    if not os.path.exists(path):
        _tell("No audit log yet", f"It appears with Claude's first action: {path}")
        return
    QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(path))


def _show_settings() -> None:
    from .panel import prefs

    prefs.show()


def _print_export() -> None:
    from .printkit import dialog

    dialog.show()


class _PrintButton:
    """Puts the print export into every workbench: File menu and File toolbar."""

    def modifyMenuBar(self) -> list[dict[str, str]]:  # noqa: N802 (FreeCAD API)
        return [{"insert": COMMANDS[6], "menuItem": "Std_Export", "after": ""}]

    def modifyToolBars(self) -> list[dict[str, str]]:  # noqa: N802
        return [{"append": COMMANDS[6], "toolBar": "File"}]


def _register_commands() -> None:
    if _state.get("commands"):
        return
    icon = os.path.join(os.path.dirname(os.path.abspath(__file__)), "printkit", "print.svg")
    Gui.addCommand(COMMANDS[6], _Command("3D print export…", "Export the model for a 3D printer: as one print, or "
                                         "split by colour with connectors and an assembly guide", _print_export,
                                         icon=icon))
    if hasattr(Gui, "addWorkbenchManipulator"):
        _state["print_button"] = _PrintButton()
        Gui.addWorkbenchManipulator(_state["print_button"])
    Gui.addCommand(COMMANDS[0], _Command("Claude chat panel", "Show or hide the Claude chat panel",
                                         _toggle_panel, "Ctrl+Alt+K"))
    Gui.addCommand(COMMANDS[1], _Command("Bridge status", "Show the Claude bridge status", _show_status))
    Gui.addCommand(COMMANDS[2], _Command("Restart bridge", "Restart the Claude bridge server", restart))
    Gui.addCommand(COMMANDS[3], _Command("Rotate token", "Create a new shared token for Claude Code", rotate_token))
    Gui.addCommand(COMMANDS[4], _Command("Open audit log", "Open the log of everything Claude ran in FreeCAD",
                                         open_log))
    Gui.addCommand(COMMANDS[5], _Command("Settings…", "Claude Bridge settings: chat panel, connection, memory "
                                         "limits of headless jobs", _show_settings))
    _state["commands"] = True
