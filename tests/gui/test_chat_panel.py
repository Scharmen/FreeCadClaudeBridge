"""The chat panel in a live FreeCAD, with a small stand-in for Claude Code (no login, no tokens)."""

import json
import os
import sys
import time

import pytest

from freecad_bridge import client

pytestmark = [
    pytest.mark.skipif(not client.list_instances(), reason="no running FreeCAD with ClaudeBridge"),
    pytest.mark.skipif(os.name == "nt", reason="the stand-in is a script with a shebang line"),
]

DOC = "PanelITest"
LOST = "00000000-dead-4000-8000-000000000001"
FRESH = "00000000-beef-4000-8000-000000000002"

FAKE = """#!{python}
import json, sys
def say(**ev):
    print(json.dumps(ev), flush=True)
if "--resume" in sys.argv:
    sid = sys.argv[sys.argv.index("--resume") + 1]
    text = "No conversation found with session ID: " + sid
    print(text, file=sys.stderr)
    say(type="result", subtype="error_during_execution", is_error=True, num_turns=0, session_id=sid, errors=[text])
    sys.exit(1)
for line in sys.stdin:
    msg = json.loads(line)
    if msg["type"] == "control_request":
        say(type="control_response", response=dict(subtype="success", request_id=msg["request_id"], response=dict()))
    elif msg["type"] == "user":
        with open({got!r}, "a") as f:
            f.write(json.dumps(msg["message"]["content"]) + "\\n")
        say(type="system", subtype="init", session_id={fresh!r}, tools=[], mcp_servers=[], model="fake")
        say(type="assistant", message=dict(role="assistant", content=[dict(type="text", text="On it again.")]))
        say(type="result", subtype="success", is_error=False, num_turns=1, result="On it again.", session_id={fresh!r})
"""


def py(code):
    return client.call("run_python", {"code": code, "doc": DOC, "recompute": False}, timeout_s=30).result["result"]


PANEL = "from claudebridge.panel import claude_process, common, dock\np = dock.ensure_panel()\n"


@pytest.fixture
def panel(tmp_path):
    fake, got = tmp_path / "claude", tmp_path / "got.jsonl"
    fake.write_text(FAKE.format(python=sys.executable, got=str(got), fresh=FRESH), encoding="utf-8")
    fake.chmod(0o755)
    client.call("document", {"action": "new", "name": DOC})
    py(PANEL + f"""
claude_process._real_find = claude_process.find_claude
claude_process.find_claude = lambda: {str(fake)!r}
p.switch_document()
p._close_session()
p.current_key = dock._doc_key()
""")
    info = py(PANEL + "import os\nf = common._info_path()\n_result = open(f, encoding='utf-8').read() "
                      "if os.path.exists(f) else ''")
    yield got
    py(PANEL + f"""
claude_process.find_claude = claude_process._real_find
p._close_session()
import os
for sid in ({LOST!r}, {FRESH!r}, "sub-of-it"):
    p.store.remove(p.current_key, sid)
    if os.path.exists(common._history_path("session:" + sid)):
        os.unlink(common._history_path("session:" + sid))
if {info!r}:                                   # the stand-in offers no models: give the panel its list back
    with open(common._info_path(), "w", encoding="utf-8") as f:
        f.write({info!r})
    p.info = common._load_info()
    p._apply_info(p.info)
""")
    client.call("document", {"action": "close", "name": DOC, "force": True})


def wait_for(code, seconds=15):
    end = time.time() + seconds
    while time.time() < end:
        if py(PANEL + "_result = bool(" + code + ")"):
            return True
        time.sleep(0.2)
    return False


def sent(path):
    lines = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
    return [x if isinstance(x, str) else "".join(b.get("text", "") for b in x) for x in lines]


def test_a_chat_whose_session_is_gone_goes_on_by_itself(panel):
    py(PANEL + f"""
p.store.add(p.current_key, {LOST!r}, "Audi", {str(panel.parent)!r})
p.store.add(p.current_key, "sub-of-it", "", {str(panel.parent)!r}, parent={LOST!r}, part=dict(name="Rim", label="Rim"))
p.store.set_active(p.current_key, {LOST!r})
common._save_history("session:" + {LOST!r}, "<p>Model a green car, 1:24</p><p>Claude: 52 parts exported</p>")
p.send("try to improve the model")
""")
    assert wait_for("'On it again.' in p.transcript() and not p._working()"), py(PANEL + "_result = p.transcript()")
    messages = sent(panel)
    assert len(messages) == 1                                        # once, not twice
    assert "try to improve the model" in messages[0]
    assert "Model a green car, 1:24" in messages[0] and "52 parts exported" in messages[0]
    state = py(PANEL + "_result = dict(active=p.store.active(p.current_key), text=p.transcript(), "
                       "sub=p.store.find(p.current_key, 'sub-of-it')['parent'])")
    assert state["active"]["id"] == FRESH and state["active"]["title"] == "Audi" and state["sub"] == FRESH
    assert "no longer has the session" in state["text"] and "ended unexpectedly" not in state["text"]
    py(PANEL + "p.send('and now the wheels')")
    assert wait_for("p.transcript().count('On it again.') == 2 and not p._working()")
    assert "earlier_chat" not in sent(panel)[1]                      # the old text goes along only once


def test_the_panel_opens_when_claude_code_offered_nothing(panel):
    assert py(PANEL + "p._apply_info(dict(commands=None, models=None, account=None, agents=None))\n"
                      "_result = p.model_box.count() > 0")


def test_a_sub_chat_of_a_lost_main_chat_starts(panel):
    py(PANEL + f"""
doc.addObject("Part::Box", "Rim")
p.store.add(p.current_key, {LOST!r}, "Audi", {str(panel.parent)!r})
common._save_history("session:" + {LOST!r}, "<p>Model a green car, 1:24</p>")
p.store.start_sub(p.current_key, {LOST!r}, dict(name="Rim", label="Rim"))
p.send("make the rim finer")
""")
    assert wait_for("'On it again.' in p.transcript() and not p._working()"), py(PANEL + "_result = p.transcript()")
    messages = sent(panel)
    assert len(messages) == 1 and "make the rim finer" in messages[0] and "Model a green car" in messages[0]
    assert py(PANEL + "_result = p.store.active(p.current_key)['parent']") == LOST


def test_a_model_from_the_chat_list_comes_to_the_front(panel):
    client.call("document", {"action": "new", "name": "PanelOther"})
    try:
        front = "_result = [App.ActiveDocument.Name, Gui.ActiveDocument.Document.Name]"
        assert py("App.setActiveDocument('PanelOther')\nGui.setActiveDocument('PanelOther')\n" + front) \
            == ["PanelOther", "PanelOther"]
        py(PANEL + f"p._bring_up(App.getDocument({DOC!r}))")
        time.sleep(0.3)
        assert py(front + f"\n_result.append(Gui.getMainWindow().getActiveWindow() == "
                          f"Gui.getDocument({DOC!r}).ActiveView)")[:2] == [DOC, DOC]
    finally:
        client.call("document", {"action": "close", "name": "PanelOther", "force": True})
