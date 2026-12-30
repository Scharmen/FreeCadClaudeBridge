"""A chat stays with the model it is about, whatever is in front (live FreeCAD, stand-in for Claude Code)."""

import time

import pytest
from test_chat_panel import DOC, LOST, PANEL, panel, py, pytestmark, sent, wait_for  # noqa: F401 (panel: a fixture)

from freecad_bridge import client

NEVER_SAVED, MISSING = "unsaved:closed-long-ago", "/nowhere/at/all/Gone.FCStd"
CLICK = ("p._on_conversation_item(next(p.conv_list.item(i) for i in range(p.conv_list.count()) "
         "if (p.conv_list.item(i).data(QtCore.Qt.UserRole) or [''])[0] == {kind!r} "
         "and {what!r} in str(p.conv_list.item(i).data(QtCore.Qt.UserRole))))\n")


@pytest.fixture
def stray(panel):  # noqa: F811
    yield panel
    py(PANEL + f"""
for key in list(p.store.data):
    if key in ({NEVER_SAVED!r}, {MISSING!r}) or p.store.find(key, {LOST!r}):
        p.store.data.pop(key)
p.store._save()
""")
    for name in py("_result = [n for n in App.listDocuments() if n.startswith(('PanelOther', 'Unnamed'))]"):
        client.call("document", {"action": "close", "name": name, "force": True})
    client.call("document", {"action": "activate", "name": DOC})
    time.sleep(0.5)


def chats(key):
    return py(PANEL + f"_result = [c['id'] for c in p.store.items({key!r})]")


def own_key():
    return py(PANEL + f"_result = common.doc_key(App.getDocument({DOC!r}))")


def click_stray(key):
    py(PANEL + f"p.store.add({key!r}, {LOST!r}, 'Old lamp', '/tmp')\np.folds[{key!r}] = False\n"
               f"p.refresh_conversations()\nlater(lambda: None)\n" + CLICK.format(kind="conv", what=LOST))
    assert wait_for(f"p.current_key == {key!r}", 5), py(PANEL + "_result = p.current_key")


@pytest.mark.parametrize("key", [NEVER_SAVED, MISSING])
def test_a_chat_without_its_model_is_not_added_to_the_model_in_front(stray, key):
    click_stray(key)
    assert chats(own_key()) == [] and chats(key) == [LOST]
    assert "Its model is not open" in py(PANEL + "_result = p.transcript()")
    py(PANEL + "p.input.setPlainText('make it taller')\np.send()")
    time.sleep(1)
    assert not stray.exists(), "nothing is sent while it is open which model it is about"
    assert py(PANEL + "_result = p.input.toPlainText()") == "make it taller", "and the text is kept"
    py(PANEL + "p.input.clear()\np._on_link(QtCore.QUrl('alone:back'))")
    assert wait_for(f"p.current_key == {own_key()!r}", 5) and chats(own_key()) == []


def test_a_chat_without_its_model_goes_where_the_user_says(stray):
    click_stray(NEVER_SAVED)
    py(PANEL + "p._on_link(QtCore.QUrl('alone:here'))")
    assert wait_for(f"p.current_key == {own_key()!r}", 5)
    assert chats(own_key()) == [LOST] and chats(NEVER_SAVED) == []
    assert py(PANEL + "_result = p.view.open_card('nomodel') is None")


def test_a_chat_without_its_model_goes_on_in_a_new_one(stray):
    click_stray(MISSING)
    py(PANEL + "p._on_link(QtCore.QUrl('alone:new'))")
    assert wait_for(f"App.ActiveDocument.Name != {DOC!r} and p.current_key == common._doc_key()")
    assert py("_result = App.ActiveDocument.Label") == "Gone"
    assert py(PANEL + "_result = [c['id'] for c in p.store.items(p.current_key)]") == [LOST]
    assert chats(MISSING) == [] and chats(own_key()) == []


def test_a_terminal_chat_without_a_model_is_not_added_to_the_model_in_front(stray):
    py(PANEL + f"p._open_external(dict(id={LOST!r}, title='Tax return', cwd='/tmp'))")
    time.sleep(0.5)
    assert chats(own_key()) == []
    assert py(PANEL + f"_result = bool(p.store.active(p.current_key)) and p.current_key != {own_key()!r}")


def test_a_message_goes_to_the_model_of_the_chat_on_screen(stray):
    """After Claude Code ended by itself the panel can show a chat while another model is in front."""
    py(PANEL + "p.ending = True\nApp.newDocument('PanelOther')\np.ending = False")
    other = py(PANEL + "_result = common.doc_key(App.getDocument('PanelOther'))")
    time.sleep(0.5)
    py(PANEL + f"p._close_session()\nApp.setActiveDocument('PanelOther')\np.current_key = {own_key()!r}\n"
               "p.send('make the box red')")
    assert wait_for("'On it again.' in p.transcript() and not p._working()")
    assert chats(other) == [] and len(chats(own_key())) == 1
    assert f"Active document: {DOC}" in sent(stray)[0]


def test_a_chat_follows_only_into_a_model_that_is_in_front_when_claude_is_done(stray):
    """A scratch document of an earlier answer took the chat along when the user opened one of that name."""
    mine = own_key()
    py(PANEL + f"p.store.add(p.current_key, {LOST!r}, 'Lamp', '/tmp')\np.created_in_turn = {{'PanelOther'}}\n"
               "p.switch_document()")
    client.call("document", {"action": "new", "name": "PanelOther"})
    assert wait_for(f"p.current_key != {mine!r}")
    assert chats(mine) == [LOST]


def test_saving_a_new_model_does_not_collect_the_chats_of_a_closed_one(stray, tmp_path):
    """Nearly every new document is called "Unnamed"; the name of a closed one is used again."""
    py(PANEL + f"p.store.add({NEVER_SAVED!r}, {LOST!r}, 'Old lamp', '/tmp')\n"
               f"p.doc_keys['PanelOther'] = {NEVER_SAVED!r}")
    file = str(tmp_path / "New.FCStd")
    py(f"d = App.newDocument('PanelOther')\nd.saveAs({file!r})")
    time.sleep(0.5)
    assert chats(NEVER_SAVED) == [LOST] and LOST not in chats(file)
