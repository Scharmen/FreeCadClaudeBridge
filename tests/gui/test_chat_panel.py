"""The chat panel in a live FreeCAD, with a small stand-in for Claude Code (no login, no tokens)."""

import json
import os
import re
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
if "--resume" in sys.argv and sys.argv[sys.argv.index("--resume") + 1] != {fresh!r}:
    sid = sys.argv[sys.argv.index("--resume") + 1]
    text = "No conversation found with session ID: " + sid
    print(text, file=sys.stderr)
    say(type="result", subtype="error_during_execution", is_error=True, num_turns=0, session_id=sid, errors=[text])
    sys.exit(1)
import os
LOGIN = {got!r} + ".loggedout"
if sys.argv[1:3] == ["auth", "login"]:
    print("Opening browser to sign in\\nIf the browser didn't open, visit:\\n"
          "https://claude.ai/oauth/authorize?state=test\\nPaste code here if prompted > ", flush=True)
    if sys.stdin.readline().strip() != "good-code":
        print("Login failed: Invalid code")
        sys.exit(1)
    os.unlink(LOGIN)
    print("Login successful.")
    sys.exit(0)
for line in sys.stdin:
    msg = json.loads(line)
    if msg["type"] == "user" and os.path.exists(LOGIN):
        text = ("Failed to authenticate: this login reached its time limit and cannot be renewed. "
                "Run `claude auth login` to sign in again")
        say(type="system", subtype="init", session_id={fresh!r}, tools=[], mcp_servers=[], model="fake")
        say(type="assistant", error="authentication_failed",
            message=dict(role="assistant", content=[dict(type="text", text=text)]))
        say(type="result", subtype="success", is_error=True, num_turns=1, result=text, session_id={fresh!r})
        continue
    if msg["type"] == "user" and os.path.exists({got!r} + ".offline"):
        say(type="system", subtype="init", session_id={fresh!r}, tools=[], mcp_servers=[], model="fake")
        say(type="result", subtype="success", is_error=True, num_turns=1, session_id={fresh!r},
            result="API Error: Connection error.")
        continue
    if msg["type"] == "user" and os.path.exists({got!r} + ".limit"):
        with open({got!r} + ".limit") as f:
            steps, reset = json.load(f)
        info = dict(status="rejected", resetsAt=reset, rateLimitType="five_hour")
        text = "You've hit your session limit \u00b7 resets 1pm"
        say(type="system", subtype="init", session_id={fresh!r}, tools=[], mcp_servers=[], model="fake")
        for i in range(steps):
            say(type="assistant", message=dict(role="assistant", content=[
                dict(type="tool_use", id="s" + str(i), name="Read", input=dict(file_path="a"))]))
            say(type="user", message=dict(role="user", content=[
                dict(type="tool_result", tool_use_id="s" + str(i), content="ok")]))
        say(type="rate_limit_event", rate_limit_info=info)
        say(type="assistant", error="rate_limit", api_error="usage_limit_reached",
            api_error_params=dict(rate_limit_info=info),
            message=dict(role="assistant", content=[dict(type="text", text=text)]))
        say(type="result", subtype="success", is_error=True, num_turns=1, result=text, session_id={fresh!r},
            api_error="usage_limit_reached")
        continue
    if msg["type"] == "control_request":
        say(type="control_response", response=dict(subtype="success", request_id=msg["request_id"], response=dict()))
    elif msg["type"] == "user":
        with open({got!r}, "a") as f:
            f.write(json.dumps(msg["message"]["content"]) + "\\n")
        say(type="system", subtype="init", session_id={fresh!r}, tools=[], mcp_servers=[], model="fake")
        if "compare with " in json.dumps(msg):
            import base64
            text = "".join(b.get("text", "") for b in msg["message"]["content"]) if isinstance(
                msg["message"]["content"], list) else msg["message"]["content"]
            shot = text.split("compare with ")[1].split("|")[0]
            data = base64.b64encode(open(shot, "rb").read()).decode()
            picture = dict(type="image", source=dict(type="base64", media_type="image/png", data=data))
            url = "https://www.example.com/rs5/front.png"
            hits = "Links: " + json.dumps([dict(title="RS 5 press pictures", url="https://www.example.com/press")])
            for i, (name, inp, answer) in enumerate([
                    ("WebSearch", dict(query="audi rs5 2027 front"), hits),
                    ("WebFetch", dict(url="https://www.example.com/press", prompt="Length and width"), "4.9 m"),
                    ("Bash", dict(command="curl -sL -o refs/front.png " + url), "ok"),
                    ("mcp__plugin_freecad_freecad__compare_to_picture", dict(path="refs/front.png", views=["front"]),
                     [dict(type="text", text="ok"), picture])]):
                say(type="assistant", message=dict(role="assistant", content=[
                    dict(type="tool_use", id="t" + str(i), name=name, input=inp)]))
                say(type="user", message=dict(role="user", content=[
                    dict(type="tool_result", tool_use_id="t" + str(i), content=answer)]))
        say(type="assistant", message=dict(role="assistant", content=[dict(type="text", text="On it again.")]))
        say(type="result", subtype="success", is_error=False, num_turns=1, result="On it again.", session_id={fresh!r})
"""


def py(code):
    return client.call("run_python", {"code": code, "doc": DOC, "recompute": False}, timeout_s=30).result["result"]


PANEL = ("from claudebridge.panel import claude_process, common, dock\np = dock.ensure_panel()\n"
         "from PySide import QtCore\ndef later(f): QtCore.QTimer.singleShot(0, f)  # like a click\n")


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
p._forget_parked({FRESH!r})
p.lost_sessions.discard({LOST!r})           # or a second run would not try to resume it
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


def test_the_chat_shows_what_is_compared_and_what_comes_from_the_web(panel, tmp_path):
    from PIL import Image, ImageDraw

    shot = tmp_path / "pair.png"
    im = Image.new("RGB", (1000, 400), "white")
    ImageDraw.Draw(im).rectangle((40, 80, 460, 340), fill="steelblue")
    ImageDraw.Draw(im).rectangle((540, 80, 960, 340), fill="orange")
    im.save(shot)
    py(PANEL + f"p.send('compare with {shot}|')")
    assert wait_for("'On it again.' in p.transcript() and not p._working()"), py(PANEL + "_result = p.transcript()")
    text = py(PANEL + "_result = p.transcript()")
    assert "front.png (from www.example.com) ↔ model, front" in text
    kinds = py(PANEL + "_result = [i['k'] for i in p.view.log.items if i['k'] != 'note']")
    assert kinds[:4] == ["user", "steps", "pictures", "claude"], "four steps are one line"
    assert "Searched the web, read a web page, ran a command and more · 4 steps" in text
    assert "RS 5 press pictures" in text and "reads www.example.com/press" in text and "Length and width" in text
    assert py(PANEL + "import re\nh = p.view.toHtml()\n_result = [len(re.findall(r'<img src=.[^>]*/img/seen/', h)), "
                      "'https://www.example.com/rs5/front.png' in h]") == [1, True]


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


ROWS = ("from claudebridge.panel.widgets import ROW_ROLE\n"
        "_result = [[p.conv_list.item(i).data(ROW_ROLE)[0], p.conv_list.item(i).text()] "
        "for i in range(p.conv_list.count())]")


def test_a_running_chat_stays_with_its_model_when_another_one_is_in_front(panel):
    """The panel compacts a long chat by itself; that used to list the chat under the model in front as well."""
    py(PANEL + "p.send('build a lamp')")
    assert wait_for("'On it again.' in p.transcript() and not p._working()")
    try:
        other = py(PANEL + "p.ending = True\nd = App.newDocument('PanelOther')\n"     # in front, and the panel has
                           "p.ending = False\n"             # not switched yet, though FreeCAD handled events meanwhile
                           "assert p.session.running()\np.send('/compact Keep: all', echo=False)\n"
                           "_result = common.doc_key(d)")
        time.sleep(1.5)
        assert py(PANEL + f"_result = [c['title'] for c in p.store.items({other!r})]") == []
        titles = py(PANEL + f"_result = [c['title'] for c in p.store.items(common.doc_key(App.getDocument({DOC!r})))]")
        assert titles == ["build a lamp"]
    finally:
        client.call("document", {"action": "close", "name": "PanelOther", "force": True})


def test_the_list_folds_a_model_with_a_click(panel):
    py(PANEL + f"p.store.add(p.current_key, {LOST!r}, 'Lamp', {str(panel.parent)!r})\np._render_active()")
    assert ["chat", "Lamp"] in py(PANEL + ROWS)
    click = ("p._on_conversation_item(next(p.conv_list.item(i) for i in range(p.conv_list.count()) "
             "if p.conv_list.item(i).data(QtCore.Qt.UserRole) == ('model', p.current_key)))\n")
    assert ["chat", "Lamp"] not in py(PANEL + click + ROWS)
    assert ["chat", "Lamp"] in py(PANEL + click + ROWS)


def test_plus_for_a_new_model_opens_an_empty_file_with_its_own_chat(panel):
    py(PANEL + "p.send('build a lamp')")
    assert wait_for("'On it again.' in p.transcript() and not p._working()")
    before = py("_result = sorted(App.listDocuments())")
    look = PANEL + ("_result = dict(doc=App.ActiveDocument.Name, gui=Gui.ActiveDocument.Document.Name, "
                    "objects=len(App.ActiveDocument.Objects), text=p.transcript(), "
                    "active=p.store.active(p.current_key), key=p.current_key == common._doc_key(), "
                    "rows=[p.conv_list.item(i).text() for i in range(p.conv_list.count())], "
                    "docs=sorted(App.listDocuments()))")
    made = None
    try:
        py(PANEL + "later(p.new_model_btn.click)")
        assert wait_for(f"App.ActiveDocument.Name != {DOC!r}")
        time.sleep(0.5)
        got = py(look)
        made = got["doc"]
        assert made not in before and got["gui"] == made and got["objects"] == 0
        assert got["active"] is None and got["key"] and "build a lamp" not in got["text"]
        assert "build a lamp" in got["rows"], "the other model's chat stays in the list"
        assert "New conversation" in got["rows"]
        py(PANEL + "later(p.new_model_btn.click)")
        time.sleep(0.5)
        assert py(look)["docs"] == got["docs"], "an empty new model is used, not piled up"
    finally:
        if made and made not in before:
            client.call("document", {"action": "close", "name": made, "force": True})
        client.call("document", {"action": "activate", "name": DOC})
        time.sleep(0.3)


def test_plus_for_a_sub_chat_lists_it_under_the_models_chat(panel):
    py(PANEL + "later(p.new_sub_btn.click)")
    assert wait_for("'first message' in p.transcript()"), "nothing to go on from yet"
    py(PANEL + f"p.store.add(p.current_key, {LOST!r}, 'Lamp', {str(panel.parent)!r})\np._render_active()\n"
               "later(p.new_sub_btn.click)")
    assert wait_for("p.store.pending_sub(p.current_key)")
    rows = py(PANEL + ROWS)
    assert rows[rows.index(["chat", "Lamp"]) + 1] == ["sub", "New sub chat"]
    py(PANEL + "p.send('which filament fits?')")
    assert wait_for("'On it again.' in p.transcript() and not p._working()"), py(PANEL + "_result = p.transcript()")
    item = py(PANEL + "_result = p.store.active(p.current_key)")
    assert item["parent"] == LOST and item["title"] == "which filament fits?"
    assert "change only this part" not in sent(panel)[0], "it may work on the whole model"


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


def test_a_lost_login_opens_a_popup_and_the_message_is_sent_afterwards(panel):
    login = panel.with_name(panel.name + ".loggedout")
    login.write_text("")
    py(PANEL + "p.send('make the roof flatter')")
    assert wait_for("p.signin is not None and p.signin.isVisible() and not p._working()")
    text = py(PANEL + "_result = p.transcript()")
    assert "Failed to authenticate" not in text and "claude auth login" not in text and "kept" in text
    assert "1." in py(PANEL + "_result = p.signin.steps.text()")
    assert not panel.exists()
    py(PANEL + "p.signin.start()")
    assert wait_for("p.signin.link")
    py(PANEL + "p.signin.code.setText('wrong')\np.signin.send_code()")
    assert wait_for("p.signin.start_btn.isEnabled() and 'Invalid code' in p.signin.state.text()")
    assert "copy" in py(PANEL + "_result = p.signin.state.text()"), "a way on when the window does not work"
    py(PANEL + "p.signin.start()")
    assert wait_for("p.signin.link")
    py(PANEL + "p.signin.code.setText('good-code')\np.signin.send_code()")
    assert wait_for("'On it again.' in p.transcript() and not p._working()"), py(PANEL + "_result = p.transcript()")
    assert not login.exists() and py(PANEL + "_result = p.signin is None")
    messages = sent(panel)
    assert len(messages) == 1 and "make the roof flatter" in messages[0]


def test_a_kept_message_is_not_sent_twice_after_a_login_elsewhere(panel):
    login = panel.with_name(panel.name + ".loggedout")
    login.write_text("")
    py(PANEL + "p.send('make the roof flatter')")
    assert wait_for("p.signin is not None and len(p.unsent) == 1 and not p._working()")
    py(PANEL + "p.signin.reject()")
    login.unlink()                                 # `claude auth login` in a terminal
    py(PANEL + "p.send('make the roof flatter')")
    assert wait_for("'On it again.' in p.transcript() and not p._working()")
    assert py(PANEL + "_result = len(p.unsent)") == 0 and len(sent(panel)) == 1


def test_a_refused_model_check_opens_the_popup_once(panel):
    ev = dict(kind="control_response", ok=False, error="Unable to validate model: OAuth refresh token is no longer "
                                                       "valid; run /login to re-authenticate")
    py(PANEL + f"p._on_event({ev!r})\nfirst = p.signin\np._on_event({ev!r})\nassert p.signin is first")
    text = py(PANEL + "_result = p.transcript()")
    assert "Claude Code refused" not in text and text.count("sign-in has expired") == 1
    py(PANEL + "p.signin.reject()")
    assert wait_for("p.signin is None")


def use_up(panel, steps=0, reset=None):
    """The plan is used up: the stand-in refuses after so many steps, as recorded from Claude Code."""
    file = panel.with_name(panel.name + ".limit")
    file.write_text(json.dumps([steps, int(reset or time.time() + 3600)]))
    return file


PARKED = f"p.parked.get({FRESH!r})"


def test_a_used_up_plan_offers_to_go_on_and_does_so_after_the_reset(panel):
    limit = use_up(panel)
    py(PANEL + "p.send('make the roof flatter')")
    assert wait_for(f"{PARKED} and not p._working()")
    text = py(PANEL + "_result = p.transcript()")
    assert "5-hour limit" in text and "Continue automatically" in text and "hit your session limit" not in text
    assert not py(PANEL + f"_result = {PARKED}['auto']") and not panel.exists()
    py(PANEL + f"p.view.open_link('resume:auto:{FRESH}')")
    assert wait_for(f"{PARKED}['auto'] and 'continues' in p.status.text()")
    limit.unlink()                                 # the plan is reset; the clock reaches the time
    py(PANEL + f"{PARKED}['resets_at'] = 1.0\n{PARKED}['at'] = 1.0")
    assert wait_for("'On it again.' in p.transcript() and not p._working()"), py(PANEL + "_result = p.transcript()")
    messages = sent(panel)
    assert len(messages) == 1 and "make the roof flatter" in messages[0]
    assert py(PANEL + f"_result = {PARKED} is None and p.status.text() == ''")


def test_a_limit_in_the_middle_of_an_answer_continues_it(panel):
    limit = use_up(panel, steps=2)
    py(PANEL + "p.send('make the roof flatter')")
    assert wait_for(f"{PARKED} and not p._working()")
    limit.unlink()
    py(PANEL + f"p.view.open_link('resume:now:{FRESH}')")
    assert wait_for("'On it again.' in p.transcript() and not p._working()")
    messages = sent(panel)
    assert len(messages) == 1 and "where you stopped" in messages[0] and "make the roof flatter" in messages[0]


def test_going_on_too_early_waits_again_with_the_same_message(panel):
    limit = use_up(panel)
    py(PANEL + "p.send('make the roof flatter')")
    assert wait_for(f"{PARKED} and not p._working()")
    py(PANEL + f"p.view.open_link('resume:auto:{FRESH}')")
    py(PANEL + f"{PARKED}['resets_at'] = 1.0\n{PARKED}['at'] = 1.0")
    assert wait_for(f"{PARKED} and {PARKED}['tries'] == 1 and not p._working()")
    assert py(PANEL + f"_result = {PARKED}['auto'] and len({PARKED}['messages'])") == 1
    limit.unlink()
    py(PANEL + "p.send('and add a door')")         # the user goes on: nothing is sent a second time
    assert wait_for("'On it again.' in p.transcript() and not p._working()")
    assert py(PANEL + f"_result = {PARKED} is None") and len(sent(panel)) == 1


def test_a_waiting_chat_can_be_dropped(panel):
    use_up(panel)
    py(PANEL + "p.send('make the roof flatter')")
    assert wait_for(f"{PARKED} and not p._working()")
    py(PANEL + f"p.view.open_link('resume:drop:{FRESH}')")
    assert wait_for(f"{PARKED} is None")
    assert py(PANEL + f"_result = p.view.open_card('limit:{FRESH}') is None"), "no buttons any more"


def test_no_network_right_after_waking_up_does_not_lose_the_message(panel):
    limit = use_up(panel)
    py(PANEL + "p.send('make the roof flatter')")
    assert wait_for(f"{PARKED} and not p._working()")
    limit.unlink()
    offline = panel.with_name(panel.name + ".offline")
    offline.write_text("")
    py(PANEL + f"{PARKED}.update(auto=True, resets_at=1.0, at=1.0)")
    assert wait_for(f"{PARKED} and {PARKED}['tries'] == 1 and not p._working()")
    assert py(PANEL + f"_result = {PARKED}['auto'] and {PARKED}['resets_at'] == 1.0")
    offline.unlink()
    py(PANEL + f"{PARKED}['at'] = 1.0")
    assert wait_for("'On it again.' in p.transcript() and not p._working()")
    messages = sent(panel)
    assert len(messages) == 1 and "make the roof flatter" in messages[0]


def test_a_limit_while_a_sub_chat_is_prepared_keeps_its_first_message(panel):
    limit = use_up(panel)
    py(PANEL + "p.compacting = True\np._after_compact = ('add a chimney', [])\np.send('/compact Keep it', echo=False)")
    assert wait_for(f"{PARKED} and not p._working()")
    limit.unlink()
    py(PANEL + f"p.view.open_link('resume:now:{FRESH}')")
    assert wait_for("'On it again.' in p.transcript() and not p._working()")
    messages = sent(panel)
    assert len(messages) == 1 and "add a chimney" in messages[0] and "/compact" not in messages[0]


def test_a_waiting_chat_does_not_start_while_another_model_is_in_front(panel):
    limit = use_up(panel)
    py(PANEL + "p.send('make the roof flatter')")
    assert wait_for(f"{PARKED} and not p._working()")
    py(PANEL + f"p.view.open_link('resume:auto:{FRESH}')")
    limit.unlink()
    client.call("document", {"action": "new", "name": "PanelOther"})
    try:
        assert wait_for("p.current_key == dock._doc_key() and 'PanelOther' == dock.App.ActiveDocument.Name")
        py(PANEL + f"{PARKED}['resets_at'] = 1.0\n{PARKED}['at'] = 1.0")
        assert wait_for("'usage limit has been reset' in p.transcript()")
        time.sleep(1.5)
        assert not panel.exists() and py(PANEL + f"_result = {PARKED} is not None")
    finally:
        client.call("document", {"action": "close", "name": "PanelOther", "force": True})
    assert wait_for("'On it again.' in p.transcript() and not p._working()"), "it goes on once its model is in front"


def test_before_and_after_pictures_and_buttons(panel):
    py("doc.addObject('Part::Box', 'Cube')\ndoc.recompute()\nv = Gui.activeDocument().activeView()\n"
       "v.setAnimationEnabled(False)\nv.viewIsometric()\nv.fitAll()")

    def camera():
        text = py("_result = Gui.activeDocument().activeView().getCamera()")
        lines = re.findall(r"^\s*(?:position|orientation|height) (.+)$", text, re.M)
        return [float(x) for line in lines for x in line.split()]

    own = camera()
    py(PANEL + "p._picture_before()\nh = doc.addObject('Part::Cylinder', 'Knob')\nh.Radius = 2\nh.Height = 14\n"
               "h.Placement.Base = Vector(5, 5, 0)\ndoc.recompute()\n"
               "p.last_summary = dict(created=['Knob'], changed=[], deleted=[], documents=[doc.Name])\n"
               "p._picture_after()\np._quick_buttons()")
    state = py(PANEL + "_result = dict(text=p.transcript(), html=p.view.toHtml(), pair=p.last_pair)")
    assert "Before" in state["text"] and "After" in state["text"] and "Export 3MF" in state["text"]
    before, after = state["pair"]
    assert os.path.getsize(before) > 500 and os.path.getsize(after) > 500
    marked = py(f"from PySide import QtGui\ni = QtGui.QImage({after!r})\n"
                "_result = sum(i.pixelColor(x, y).name() == '#d97757' for x in range(i.width()) for y in "
                "range(i.height()))")
    assert marked > 100, "the changed place is outlined"
    assert camera() == pytest.approx(own, abs=1e-3), "the user's view stays as it is"
    os.unlink(before)
    os.unlink(after)


def test_export_without_claude(panel, tmp_path):
    path = str(tmp_path / "Toy" / "Toy.FCStd")
    os.makedirs(os.path.dirname(path))
    py(f"a = doc.addObject('Part::Box', 'Cube')\nb = doc.addObject('Part::Box', 'Lid')\nb.Placement.Base.x = 30\n"
       f"doc.recompute()\ndoc.saveAs({path!r})")
    py(PANEL + "later(lambda n=doc.Name: p._quick('3mf', n))")
    assert time.sleep(0.5) is None and wait_for("not p.quick_job", 60)
    whole = tmp_path / "Toy" / "exports" / "Toy.3mf"
    assert whole.is_file(), py(PANEL + "_result = p.transcript()")
    py(PANEL + "Gui.Selection.clearSelection()\nlater(lambda n=doc.Name: p._quick('part', n))")
    time.sleep(0.5)
    assert "Select the part" in py(PANEL + "_result = p.transcript()")
    py(PANEL + "Gui.Selection.addSelection(doc.Name, 'Lid')\nlater(lambda n=doc.Name: p._quick('part', n))")
    assert time.sleep(0.5) is None and wait_for("not p.quick_job", 60)
    part = tmp_path / "Toy" / "exports" / "Lid.3mf"
    assert part.is_file() and part.stat().st_size < whole.stat().st_size
    py(PANEL + "later(lambda n=doc.Name: p._quick('check', n))")
    assert time.sleep(0.5) is None and wait_for("not p.quick_job", 90)
    text = py(PANEL + "_result = p.transcript()")
    assert "Ready to print" in text or "\u26a0" in text, text
    assert not panel.exists(), "nothing was sent to Claude"
    names = py(PANEL + "p.show_files()\n_result = [p.files_dialog.list.item(i).text() "
                       "for i in range(p.files_dialog.list.count())]\np.files_dialog.close()")
    assert any("Toy.3mf" in n for n in names) and any("Lid.3mf" in n for n in names)


def test_the_chat_always_links_the_files_of_its_model(panel, tmp_path):
    strip = PANEL + ("_result = dict(shown=not p.files_strip.isHidden(), model=p.model_link.whole, "
                     "state=p.model_state.text(), can=p.model_link.isEnabled(), "
                     "exports=not p.export_row_box.isHidden(), export=p.export_link.whole, note=p.export_note.text())")
    assert wait_for("p.model_state.text() == 'Not saved yet'")
    new = py(strip)
    assert new["shown"] and not new["can"] and not new["exports"], new
    folder = tmp_path / "Toy"
    (folder / "exports").mkdir(parents=True)
    py(f"doc.addObject('Part::Box', 'Cube')\ndoc.recompute()\ndoc.saveAs({str(folder / 'Toy.FCStd')!r})")
    assert wait_for("p.model_link.whole == 'Toy.FCStd' and p.model_link.isEnabled()")
    assert not py(strip)["exports"]
    for name in ("Lid.3mf", "Base.3mf"):
        (folder / "exports" / name).write_text("x", encoding="utf-8")
    assert wait_for("p.export_link.whole + p.export_link.more == 'Base.3mf  +1'"), py(strip)
    old = time.time() - 3600
    for name in ("Lid.3mf", "Base.3mf"):
        os.utime(folder / "exports" / name, (old, old))
    assert wait_for("'older than the model' in p.export_note.text()"), py(strip)
    shown = py(PANEL + """
from claudebridge.panel import files_strip
real, opened = files_strip.reveal, []
files_strip.reveal = opened.append
p.model_link.click()
p._file_clicked(p.shown_exports[:1])
names = [a.text() for a in p._files_menu(p.shown_exports).actions()]
files_strip.reveal = real
_result = [opened, names]
""")
    assert shown == [[str(folder / "Toy.FCStd"), str(folder / "exports" / "Base.3mf")], ["Base.3mf", "Lid.3mf"]]
    py("doc.Cube.Length = 20\ndoc.recompute()\nGui.getDocument(doc.Name).Modified = True")
    assert wait_for("p.model_state.text() == 'Unsaved changes'"), py(strip)
    (folder / "exports" / "Lid.3mf").unlink()
    (folder / "exports" / "Base.3mf").unlink()
    assert wait_for("p.export_row_box.isHidden()"), "a deleted file is not linked any more"


def test_one_button_sends_and_stops(panel):
    look = PANEL + "_result = [p.send_btn.accessibleName(), p.send_btn.property('idle')]"
    assert py(PANEL + "p.input.clear()\n" + look) == ["Send", "true"]
    assert py(PANEL + "p._busy(True)\n" + look) == ["Stop", "false"]
    assert py(PANEL + "p.input.setPlainText('and a door')\n" + look) == ["Send", "false"], "it is queued"
    assert py(PANEL + "p.input.clear()\np._busy(False)\n" + look) == ["Send", "true"]


def test_the_title_row_always_shows_the_version(panel):
    got = py(PANEL + """
import claudebridge
label, own = p.version_label, claudebridge.__version__
waiting = p.update_available
_result = {"own": own, "start": [label.text(), label.isHidden(), label.toolTip()]}
p._show_update_state("99.0.0")
_result["newer"] = [label.text(), label.isHidden(), label.toolTip()]
p._show_update_state(own)
_result["current"] = [label.text(), label.isHidden(), label.toolTip()]
p.update_available = waiting
""")
    for state in ("start", "current"):
        text, hidden, tip = got[state]
        assert text == f"v{got['own']}" and not hidden and got["own"] in tip
    text, hidden, tip = got["newer"]
    assert "Update to 99.0.0" in text and not hidden and got["own"] in tip


def test_model_effort_and_permissions_are_chosen_in_the_chips(panel):
    old = py(PANEL + "P = common._params()\n_result = [P.GetString('Model', 'default'), P.GetString('Effort', '')]")
    try:
        texts = py(PANEL + "m = p.model_chip.menu()\np._fill_model_menu(m)\n_result = [a.text() for a in m.actions()]")
        assert "Model" in texts and "high" in texts
        assert py(PANEL + "p._fill_model_menu(p.model_chip.menu())\n"
                  "next(a for a in p.model_chip.menu().actions() if a.text() == 'high').trigger()\n"
                  "_result = [common._params().GetString('Effort', ''), p.model_chip.text()]")[0] == "high"
        assert "high" in py(PANEL + "_result = p.model_chip.text()")
        for _ in range(2):                                    # the Auto entry survives a refill
            assert "Auto: allow" in py(PANEL + "p._fill_mode_menu(p.mode_chip.menu())\n"
                                               "_result = p.mode_chip.menu().actions()[-1].text()")
    finally:
        py(PANEL + f"p._select_quiet(p.model_box, {old[0]!r})\np._select_quiet(p.effort_box, {old[1]!r})")


def test_the_model_chip_and_menu_name_the_exact_version(panel):
    """Not just "Opus": a list without versions, and the one before Claude Code has sent any."""
    got = py(PANEL + "P = common._params()\nold, info = P.GetString('Model', 'default'), p.info\n"
             "def seen():\n"
             "    m = p.model_chip.menu(); p._fill_model_menu(m)\n"
             "    texts = [a.text() for a in m.actions()]\n"
             "    return [p.model_chip.text().split(' · ')[0], texts, p.model_chip.toolTip()]\n"
             "try:\n"
             "    P.SetString('Model', 'opus')\n"
             "    p._apply_info(dict(models=[\n"
             "        dict(value='default', displayName='Default', resolvedModel='claude-opus-5-6'),\n"
             "        dict(value='opus', displayName='Opus', resolvedModel='claude-opus-5-5')]))\n"
             "    listed = seen()\n"
             "    P.SetString('Model', 'default'); p._apply_info({})\n"
             "    p._select(p.model_box, 'opus 5.6'); first = seen()\n"
             "    chosen = P.GetString('Model', '')\n"
             "finally:\n"
             "    P.SetString('Model', old); p._apply_info(info)\n"
             "_result = [listed, first, chosen]")
    listed, first, chosen = got
    assert listed[0] == "Opus 5.5" and "Default · Opus 5.6" in listed[1] and "claude-opus-5-5" in listed[2]
    assert first[0] == "Opus 5.6" and "Opus" not in first[1] and "Sonnet 5.6" in first[1]
    assert chosen == "claude-opus-5-6"


def test_default_starts_opus_by_its_id(panel):
    got = py(PANEL + "P = common._params()\nold, info = P.GetString('Model', 'default'), p.info\n"
             "asked, was = [], dock.ClaudeSession\n"
             "class Stop(Exception): pass\n"
             "def session(*a, **k):\n"
             "    asked.append(k.get('model')); raise Stop\n"
             "before, p.session = p.session, None\n"
             "try:\n"
             "    dock.ClaudeSession = session\n"
             "    p.info = dict(models=dock.usage.with_current([\n"
             "        dict(value='default', displayName='Default (recommended)', resolvedModel='claude-opus-5-5'),\n"
             "        dict(value='opus', displayName='Opus 5.5', resolvedModel='claude-opus-5-5')]))\n"
             "    P.SetString('Model', 'default'); p._apply_info(p.info)\n"
             "    try: p._ensure_session()\n"
             "    except Stop: pass\n"
             "    asked.append(p.model_chip.text().split(' · ')[0])\n"
             "finally:\n"
             "    dock.ClaudeSession, p.session, p.info = was, before, info\n"
             "    P.SetString('Model', old); p._apply_info(info)\n"
             "_result = asked")
    assert got == ["claude-opus-5-6", "Opus 5.6"]


def test_a_permission_request_is_a_card_that_keeps_the_answer(panel):
    ev = dict(kind="permission_request", request_id="r1", tool="Bash", input=dict(command="ls <x>"),
              summary="Bash: ls <x>", suggestions=[])
    state = py(PANEL + f"""
sent = []
class Session:
    busy = False
    session_id = None
    def answer_permission(self, *a): sent.append(a[:2])
    def running(self): return False
    def close(self): pass
    def blockSignals(self, on): pass
was, p.session = p.session, Session()
auto = p.auto_btn.isChecked()
p.auto_btn.blockSignals(True); p.auto_btn.setChecked(False); p.auto_btn.blockSignals(False)
try:
    p._permission_card({ev!r})
    card = dict(p.view.log.items[-1])
    p.view.open_link("perm:allow:r1")
finally:
    p.session = was
    p.auto_btn.blockSignals(True); p.auto_btn.setChecked(auto); p.auto_btn.blockSignals(False)
_result = dict(card=card, sent=sent, after=p.view.log.items[-1], text=p.transcript())
""")
    assert state["card"]["title"] == "Claude wants to use Bash" and "ls &lt;x&gt;" in state["card"]["html"]
    assert state["sent"] == [["r1", "allow"]] and state["after"]["done"].startswith("✓ Allowed once")
    assert "ls <x>" in state["text"]


def test_a_long_chat_opens_fast_and_older_messages_come_on_request(panel):
    state = py(PANEL + """
import time
from claudebridge.panel import chatlog, chat_view
log = chatlog.ChatLog()
for i in range(400):
    log.add("user", text=f"question {i}")
    log.step_start(str(i), "view", "Looked at the model", ""); log.step_done(str(i), True, 1.0)
    log.add("claude", md="Some **text** with a list\\n\\n- one\\n- two\\n\\n| a | b |\\n|---|---|\\n| 1 | 2 |")
t0 = time.time()
saved = log.dumps(p.colors)
p.view.setHtml(saved)
opened = time.time() - t0
few = len(p.view.entries)
p.view._show_earlier()
more = len(p.view.entries)
for i in range(130):
    p.view.add("note", text="x")
p.view.add("user", text="last")
_result = dict(opened=opened, few=few, more=more, after=len(p.view.entries), all=len(p.view.log.items),
               same=p.view.log.items[0]["text"])
p.view.clear()
""")
    assert state["few"] == 60 and state["more"] == 120 and state["after"] <= 61
    assert state["all"] == 1331 and state["same"] == "question 0"
    assert state["opened"] < 3, state


def test_the_chat_follows_freecads_light_and_dark(panel):
    state = py(PANEL + """
from PySide import QtGui
def base(color):
    pal = p.probe.palette()
    pal.setColor(QtGui.QPalette.Base, QtGui.QColor(color))
    p.probe.setPalette(pal)
    p._follow_theme()
    return [p.dark, p.view.theme["page"], p.grab().toImage().pixelColor(p.width() - 30, p.height() // 2).lightness()]
old = p.probe.palette()
css = p.probe.styleSheet()
p.view.clear()
_result = []
for c in ("#ffffff", "#202020"):
    p.probe.setStyleSheet("QTextBrowser { background-color: " + c + "; }")
    _result.append(base(c))
p.probe.setStyleSheet(css)
p.probe.setPalette(old)
p._follow_theme()
""")
    assert state[0][0] is False and state[1][0] is True and state[0][1] != state[1][1]
    assert state[0][2] > 200 and state[1][2] < 80


def test_answers_are_set_like_a_document_and_leave_freecads_report_alone(panel):
    """Warnings from drawing the chat open FreeCAD's notification bubble, and that can lock FreeCAD up."""
    state = py(PANEL + """
from PySide import QtGui, QtWidgets
report = Gui.getMainWindow().findChild(QtWidgets.QTextEdit, "Report view")
before = report.toPlainText() if report else ""
p.view.clear()
p.view.step_start("1", "run_python", "Ran FreeCAD code", "a = 1", ""); p.view.step_done("1", True, 1.0, "")
p.view.web("<div>reads <a href='https://example.com'>example.com</a></div>")
p.view.entries[0]._toggle()
p.view.write("## \U0001F9E9 Parts\\n\\n| Part | Size | Status |\\n|---|---|---|\\n| Wall | 2 mm | \u2705 ok |\\n"
             "| Rib | 4.5 mm | thin |"
             "\\n\\n```\\na = 1\\n\\nb = 2\\n```\\n\\nEnd")
p.view.end_writing()
p.grab()
text = p.view.entries[1].findChild(QtWidgets.QTextBrowser)
doc = text.document()
frames = doc.rootFrame().childFrames()
table = next(f for f in frames if isinstance(f, QtGui.QTextTable))
align = [int(table.cellAt(1, c).firstCursorPosition().blockFormat().alignment().value) & 2 for c in range(3)]
_result = dict(plain=doc.toPlainText(), frames=len(frames), align=align,
               new=(report.toPlainText() if report else "")[len(before):],
               icon=text.loadResource(2, __import__("PySide").QtCore.QUrl("icon:check:#ff0000")).width())
p.view.clear()
""")
    assert state["new"].strip() == "", state["new"][:400]
    assert state["plain"].startswith("Parts") and "✓ ok" in state["plain"] and "End" in state["plain"]
    assert state["frames"] == 2 and state["align"] == [0, 2, 0], "a table and one box of code; numbers on the right"
    assert state["icon"] >= 15


CHANGE = ("o = doc.getObject('Cube') or doc.addObject('Part::Box', 'Cube')\no.Length = {n}\ndoc.recompute()\n")
STEP = ("import json\np._save_step(json.dumps(dict(document=doc.Name, changes=dict(changed=['Cube']))))\n"
        "_result = Gui.getDocument(doc.Name).Modified")


def test_the_model_is_saved_after_each_step_and_the_backup_is_from_before_the_answer(panel, tmp_path):
    import zipfile

    def length(path):
        xml = zipfile.ZipFile(path).read("Document.xml").decode()
        return float(re.search(r'name="Length".*?<Float value="([0-9.]+)"', xml, re.S).group(1))

    file = tmp_path / "cube.FCStd"
    try:
        client.call("run_python", {"code": CHANGE.format(n=1) + f"doc.saveAs({str(file)!r})", "doc": DOC})
        py(PANEL + "p.saved_models = {}")
        for n in (2, 3, 4):
            client.call("run_python", {"code": CHANGE.format(n=n), "doc": DOC})
            time.sleep(1)                                   # a step takes longer than saving a cube
            assert py(PANEL + STEP) is False
            assert length(file) == n
        backups = list(tmp_path.glob("cube*.FCBak"))
        assert len(backups) == 1 and length(backups[0]) == 1, "the model from before the answer"
        assert py("_result = App.ParamGet('User parameter:BaseApp/Preferences/Document')"
                  ".GetBool('CreateBackupFiles', True)") is True
        client.call("run_python", {"code": CHANGE.format(n=5), "doc": DOC})
        py(PANEL + "p.saved_models = {doc.Name: (__import__('time').monotonic(), 30.0)}\n" + STEP)
        assert length(file) == 4, "a model that takes long to save is not saved at every step"
        text = py(PANEL + "p.last_summary = dict(documents=[doc.Name])\np._autosave()\n_result = p.transcript()")
        assert length(file) == 5 and "Saved cube.FCStd" in text, "but always when the answer is done"
    finally:
        py(PANEL + "p.saved_models = {}\np.last_summary = None")


def test_a_model_is_saved_when_claude_code_ends_in_the_middle_of_an_answer(panel, tmp_path):
    file = tmp_path / "half.FCStd"
    client.call("run_python", {"code": CHANGE.format(n=1) + f"doc.saveAs({str(file)!r})\no.Length = 7", "doc": DOC})
    state = py(PANEL + """
import json
p.saved_models = {}
p.turn_results = [json.dumps(dict(document=doc.Name, changes=dict(changed=["Cube"])))]
before = Gui.getDocument(doc.Name).Modified
p.in_turn = []
p._on_exited(1)
idle = Gui.getDocument(doc.Name).Modified
p.in_turn = [("x", None)]
p._on_exited(1)
p.in_turn = []
p.turn_results = []
_result = [before, idle, Gui.getDocument(doc.Name).Modified]
""")
    assert state == [True, True, False], "only the work of an answer is saved, not what the user does between them"


def test_mesh_points_as_plain_numbers_do_not_end_freecad(panel):
    made = py("""
import Mesh
P = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)]
T = [(0, 2, 1), (0, 1, 3), (1, 2, 3), (2, 0, 3)]
m = Mesh.Mesh((P, T))
o = doc.addObject("Mesh::Feature", "Tetra")
o.Mesh = m
_result = [m.CountPoints, m.CountFacets, m.isSolid(), isinstance(m, Mesh.Mesh)]
""")
    assert made == [4, 4, True, True]


def test_a_model_saved_by_claude_counts_as_saved_in_freecad(panel, tmp_path):
    changed = "_result = Gui.getDocument(doc.Name).Modified"
    client.call("run_python", {"code": CHANGE.format(n=1), "doc": DOC})
    assert py(changed) is True
    client.call("document", {"action": "save_as", "name": DOC, "path": str(tmp_path / "m.FCStd")})
    assert py(changed) is False
    client.call("run_python", {"code": CHANGE.format(n=2), "doc": DOC})
    assert py(changed) is True
    client.call("document", {"action": "save", "name": DOC})
    assert py(changed) is False


def test_the_menus_look_like_the_chat_and_are_sorted(panel):
    look = PANEL + ("m = p.menu_btn.menu()\nm.aboutToShow.emit()\n"
                    "_result = dict(sheet=m.styleSheet(), "
                    "on={a.text(): a.isEnabled() for a in m.actions() if a.text()}, "
                    "account=[a.text() for a in p.account_menu.actions() if a.text()])")
    got = py(look)
    assert py(PANEL + "_result = p.colors['card']") in got["sheet"], "the colours of the chat, not the system's"
    assert not got["on"]["Rename…"] and not got["on"]["Delete…"], "there is no conversation yet"
    assert got["on"]["Settings…"] and "Remove stored API key" in got["account"]
    assert len(got["on"]) <= 14, "account questions have a menu of their own"
    py(PANEL + f"p.store.add(p.current_key, {LOST!r}, 'Lamp', '/tmp')")
    assert py(look)["on"]["Rename…"]
