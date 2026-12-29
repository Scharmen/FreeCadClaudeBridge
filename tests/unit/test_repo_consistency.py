"""CI checks from the implementation plan: identical protocol copies, matching versions and names."""

import json
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ADDON = ROOT / "plugin/addon/ClaudeBridge"
SERVER = ROOT / "plugin/server"


def test_shared_copies_identical():
    for name in ("protocol.py", "settings.py", "learning.py", "slicers.py"):
        a = (ADDON / "claudebridge/bridge" / name).read_bytes()
        b = (SERVER / "src/freecad_bridge" / name).read_bytes()
        assert a == b, f"{name} differs between addon and server"
    addon = (ADDON / "claudebridge/printkit/strokes.py").read_bytes()
    assert addon == (SERVER / "src/freecad_bridge/strokes.py").read_bytes(), "strokes.py differs"


def _versions():
    plugin = json.loads((ROOT / "plugin/.claude-plugin/plugin.json").read_text(encoding="utf-8"))["version"]
    pyproject = tomllib.loads((SERVER / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    server_text = (SERVER / "src/freecad_bridge/__init__.py").read_text(encoding="utf-8")
    addon_text = (ADDON / "claudebridge/__init__.py").read_text(encoding="utf-8")
    server_init = re.search(r'__version__ = "(.+?)"', server_text)[1]
    addon_init = re.search(r'__version__ = "(.+?)"', addon_text)[1]
    init_py = re.search(r'CLAUDE_BRIDGE_VERSION = "(.+?)"', (ADDON / "Init.py").read_text(encoding="utf-8"))[1]
    package_xml = re.search(r"<version>(.+?)</version>", (ROOT / "package.xml").read_text(encoding="utf-8"))[1]
    return {"plugin.json": plugin, "pyproject": pyproject, "server": server_init,
            "addon": addon_init, "Init.py": init_py, "package.xml": package_xml}


def test_versions_match():
    versions = _versions()
    assert len(set(versions.values())) == 1, versions


def test_plugin_names_match():
    market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))
    plugin = json.loads((ROOT / "plugin/.claude-plugin/plugin.json").read_text(encoding="utf-8"))
    assert market["name"] == "freecad-claude"
    assert [p["name"] for p in market["plugins"]] == [plugin["name"]] == ["freecad"]
    assert market["plugins"][0]["source"] == "./plugin"


def test_mcp_server_named_freecad():
    cfg = json.loads((ROOT / "plugin/.mcp.json").read_text(encoding="utf-8"))
    assert list(cfg["mcpServers"]) == ["freecad"]


def test_addon_has_no_third_party_imports():
    allowed = {"FreeCAD", "FreeCADGui", "PySide", "Part", "Sketcher", "Import", "ImportGui", "Mesh", "importDXF",
               "importSVG", "claudebridge", "MeshPart", "pivy"}     # pivy: Coin wrappers shipped with FreeCAD
    import sys

    stdlib = set(sys.stdlib_module_names)
    for py in ADDON.rglob("*.py"):
        for m in re.finditer(r"^\s*(?:from|import)\s+([A-Za-z_][\w]*)", py.read_text(encoding="utf-8"), re.M):
            mod = m[1]
            assert mod in stdlib or mod in allowed or mod == "__future__", f"{py}: imports {mod}"


def test_no_network_access_and_loopback_only():
    """Security checklist: no telemetry or update checks, TCP only on 127.0.0.1."""
    code = [*ADDON.rglob("*.py"), *(SERVER / "src").rglob("*.py")]
    for py in code:
        text = py.read_text(encoding="utf-8")
        assert not re.search(r"^\s*(?:import|from)\s+(?:urllib|http|requests|httpx|aiohttp)\b", text, re.M), py
        for m in re.finditer(r"\.bind\((.+?)\)\n", text):
            if m[1].lstrip().startswith(('"<', "'<")):        # a Tk event binding, not a socket
                continue
            assert "127.0.0.1" in m[1] or "path" in m[1], f"{py}: bind({m[1]})"


def test_installers_point_at_the_wizard():
    import shutil
    import subprocess

    sh = (ROOT / "install.sh").read_text(encoding="utf-8")
    ps = (ROOT / "install.ps1").read_text(encoding="utf-8")
    for text in (sh, ps):
        assert "freecad-bridge wizard" in text
        assert "archive/refs/heads/main.zip#subdirectory=plugin/server" in text
    if shutil.which("sh"):
        assert subprocess.run(["sh", "-n", str(ROOT / "install.sh")]).returncode == 0
