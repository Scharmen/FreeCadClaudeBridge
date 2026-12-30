"""The chat list: which model a chat belongs to, which models are open, which chats are sub chats."""

import json

from claudebridge.panel import chat_tree
from claudebridge.panel import conversations as conv

LAMP, STAND, CAR = "/m/Lamp/Lamp.FCStd", "/m/Stand/Stand.FCStd", "/m/Car/Car.FCStd"


def _store(tmp_path):
    store = conv.Store(tmp_path)
    for key, sid, title, at in ((CAR, "c1", "An old car", 100), (STAND, "s1", "A phone stand", 200),
                                (LAMP, "l1", "Build a lamp", 300)):
        store.add(key, sid, title, "/h")
        store.touch(key, sid, at)
    return store


def _rows(store, folds=None, others=None, current=LAMP, gone=False):
    return chat_tree.rows(store, current, lambda k: k in (STAND, current) and not gone,
                          lambda t: f"t{t:g}", folds, others)


def test_models_are_sorted_into_current_open_and_closed(tmp_path):
    got = [(r.kind, r.text) for r in _rows(_store(tmp_path))]
    assert got == [("section", "Current model"), ("model", "Lamp"), ("chat", "Build a lamp"),
                   ("section", "Other open models"), ("model", "Stand"), ("chat", "A phone stand"),
                   ("section", "Closed models"), ("model", "Car")], "a closed model is one line"


def test_a_model_can_be_folded_and_unfolded(tmp_path):
    rows = _rows(_store(tmp_path), {CAR: False, STAND: True})
    text = [r.text for r in rows]
    assert "An old car" in text and "A phone stand" not in text
    stand = next(r for r in rows if r.text == "Stand")
    assert stand.folded and stand.sub == "t200", "a folded model shows when it was last worked on"


def test_sub_chats_stand_under_their_main_chat_and_say_what_they_are_about(tmp_path):
    store = _store(tmp_path)
    store.add(LAMP, "l2", "", "/h", parent="l1", part={"name": "Rim", "label": "Rim"})
    store.add(LAMP, "l3", "Which filament?", "/h", parent="l1", part=conv.WHOLE)
    store.add(LAMP, "l4", "Colours", "/h")
    store.start_sub(LAMP, "l1", conv.WHOLE)
    rows = _rows(store)
    at = next(i for i, r in enumerate(rows) if r.text == "Build a lamp")
    subs = rows[at + 1:at + 4]
    assert [r.kind for r in subs] == ["sub"] * 3 and [r.last for r in subs] == [False, False, True]
    assert "3 sub chats" in rows[at].sub
    by = {r.text: r for r in subs}
    assert by["Rim"].part and by["Rim"].sub.startswith("Part")
    assert not by["Which filament?"].part and by["Which filament?"].sub.startswith("Whole model")
    assert by["New sub chat"].current and by["New sub chat"].sub == "Not started yet"
    assert [r.text for r in rows if r.current and r.kind != "model"] == ["New sub chat"], "one row is the open one"


def test_a_model_without_a_chat_shows_where_the_first_one_starts(tmp_path):
    rows = _rows(_store(tmp_path), current="unsaved:abc")
    assert [r.kind for r in rows[:3]] == ["section", "model", "chat"]
    assert rows[2].text == "New conversation" and rows[2].current


def test_two_models_with_the_same_name_say_where_they_are(tmp_path):
    store = _store(tmp_path)
    store.add("/m/Old/Lamp.FCStd", "x1", "Older lamp", "/h")
    store.add("unsaved:u1", "x2", "Lamp again", "/h")
    store.set_label("unsaved:u1", "Lamp")
    names = [r.text for r in _rows(store) if r.kind == "model"]
    assert "Lamp" in names and "Lamp (Old)" in names and "Lamp (never saved)" in names


def test_chats_from_elsewhere_come_last(tmp_path):
    other = {"id": "x", "title": "From the terminal", "source": "terminal", "updated": 5}
    rows = _rows(_store(tmp_path), others=[other])
    assert rows[-2].text == chat_tree.FOLDER and rows[-1].data == ("ext", other)


def test_a_file_is_named_after_itself_not_after_another_model(tmp_path):
    store = _store(tmp_path)
    store.set_label(LAMP, "Stand")                   # older versions could store the label of the model in front
    assert store.label(LAMP) == "Lamp"


def test_a_chat_named_after_the_compact_command_gets_its_real_name_back(tmp_path):
    bad = "/compact Keep: the user's wishes and preferences, every part"
    data = {LAMP: {"active": "a", "items": [{"id": "a", "title": "Build a lamp", "cwd": "/h", "created": 1}]},
            STAND: {"active": "a", "items": [{"id": "a", "title": bad, "cwd": "/h", "created": 2}]},
            CAR: {"active": "b", "items": [{"id": "b", "title": bad, "cwd": "/h", "created": 3}]}}
    (tmp_path / conv.FILE).write_text(json.dumps(data), encoding="utf-8")
    store = conv.Store(tmp_path)
    assert store.find(STAND, "a")["title"] == "Build a lamp"
    assert store.find(CAR, "b")["title"] == "Conversation"


def test_a_chat_shown_without_its_model_says_so(tmp_path):
    rows = _rows(_store(tmp_path), gone=True)
    assert [r.text for r in rows[:3]] == [chat_tree.MISSING, "Lamp", "Build a lamp"]
    assert chat_tree.CURRENT not in [r.text for r in rows] and chat_tree.MISSING in rows[1].tip
