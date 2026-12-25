"""The conversation as data: what the new chat view shows, keeps on disk and hands to a new session."""

import json
import re

from claudebridge.panel import chatlog, look


def filled():
    log = chatlog.ChatLog()
    log.add("user", text="Make the wall 3 mm <thick>", pictures=["/p/photo.png"], files=["plan.pdf"])
    log.step_start("t1", "get_tree", "Read the model", "")
    log.step_start("t2", "run_python", "Ran FreeCAD code", "wall = 3")
    log.step_done("t1", True, 0.4)
    log.step_done("t2", True, 2.0)
    log.add("claude", md="The wall is **3 mm** now.")
    return log


def test_steps_in_a_row_become_one_group_with_a_short_headline():
    log = filled()
    assert [i["k"] for i in log.items] == ["user", "steps", "claude"]
    group = log.items[1]
    assert chatlog.headline(group) == ("Read the model, ran FreeCAD code · 2 steps · 2 s", False)
    assert chatlog.running(group) is None


def test_the_running_step_is_the_headline_and_a_failure_is_counted():
    log = chatlog.ChatLog()
    log.step_start("a", "check_print", "Checked the print", "", doing="Checking the print")
    assert chatlog.running(log.items[0])["id"] == "a"
    assert chatlog.headline(log.items[0]) == ("Checking the print…", False)
    log.step_done("a", False, 1.0, "no solid")
    text, failed = chatlog.headline(log.items[0])
    assert "1 failed" in text and failed
    assert "no solid" in log.to_text()


def test_a_step_ends_in_its_own_group_even_when_more_was_added_meanwhile():
    log = chatlog.ChatLog()
    log.step_start("a", "run_headless", "Computed in the background", "")
    log.add("note", text="Queued")
    log.step_start("b", "view", "Looked at the model", "")
    assert log.step_done("a", True, 5.0) == 0
    assert log.items[0]["rows"][0]["state"] == "ok" and log.items[2]["rows"][0]["state"] == "run"


def test_equal_steps_are_said_once_and_long_lists_are_cut():
    log = chatlog.ChatLog()
    for i, what in enumerate(["Ran FreeCAD code"] * 3 + ["Looked at the model", "Checked the model", "Exported"]):
        log.step_start(str(i), "x", what, "")
        log.step_done(str(i), True, 1)
    assert chatlog.headline(log.items[0])[0] == \
        "Ran FreeCAD code, looked at the model, checked the model and more · 6 steps · 6 s"


def test_thinking_belongs_to_the_steps_but_is_not_counted():
    log = chatlog.ChatLog()
    log.thought(12, 0)
    assert chatlog.headline(log.items[0])[0] == "Thought for 12 s"
    log.step_start("a", "view", "Looked at the model", "")
    log.step_done("a", True, 1)
    assert chatlog.headline(log.items[0])[0] == "Looked at the model · 1 step · 1 s"
    assert "think:0" in chatlog.details(log.items[0])


def test_web_addresses_stay_visible_when_the_steps_are_folded():
    log = chatlog.ChatLog()
    log.step_start("a", "WebFetch", "Read a web page", "")
    assert log.web("<div>reads <a href='https://x.org/a'>x.org/a</a></div>") == 0
    assert "https://x.org/a" in chatlog.sources_html(log.items[0]) and "reads x.org/a" in log.to_text()


def test_saved_and_loaded_it_is_the_same_and_an_older_panel_can_still_read_it():
    log = filled()
    log.add("html", html=f"<div><font color='{look.TOKENS['muted']}'>--> tricky -- <!-- text</font></div>")
    saved = log.dumps(look.theme())
    assert chatlog.loads(saved).items == log.items
    rest = re.sub(r"<!--.*?-->", "", saved, count=1, flags=re.S)
    assert "Make the wall 3 mm &lt;thick&gt;" in rest and "Ran FreeCAD code" in rest and "@muted@" not in rest


def test_chats_from_before_the_new_look_stay_readable():
    old = "<html><head><style>p { x: y }</style></head><body><p>Model a green car, 1:24</p><p>Claude: done</p></body>"
    log = chatlog.loads(old)
    assert [i["k"] for i in log.items] == ["old"] and log.to_text().strip() == "Model a green car, 1:24\nClaude: done"
    log.add("user", text="go on")
    assert [i["k"] for i in chatlog.loads(log.dumps(look.theme())).items] == ["old", "user"]
    assert chatlog.loads("").items == []


def test_a_damaged_record_shows_its_readable_part():
    saved = filled().dumps(look.theme())
    broken = saved.replace(chatlog.MARK + "[", chatlog.MARK + "{", 1)
    log = chatlog.loads(broken)
    assert [i["k"] for i in log.items] == ["old"] and "Make the wall" in log.to_text()


def test_steps_still_running_when_the_chat_was_closed_do_not_spin_forever():
    log = chatlog.ChatLog()
    log.step_start("a", "view", "Looked at the model", "")
    again = chatlog.loads(log.dumps(look.theme()))
    assert chatlog.running(again.items[0]) is None


def test_the_plain_text_has_what_a_new_session_needs():
    log = filled()
    log.add("pictures", pictures=[["Before", "/p/a.png"], ["After", "/p/b.png"]], caption="")
    log.add("card", id="r1", title="Claude wants to use Bash", html="<div>ls</div>", rows=[], done="Allowed once")
    text = log.to_text()
    for part in ("You: Make the wall 3 mm <thick>", "photo.png", "plan.pdf", "Claude: The wall is **3 mm** now.",
                 "Before", "After", "Claude wants to use Bash", "ls", "Allowed once"):
        assert part in text, part


def test_the_task_list_of_a_turn_is_updated_in_place():
    log = chatlog.ChatLog()
    log.add("user", text="go")
    assert log.todos([dict(content="A", status="pending")]) == (1, True)
    log.add("claude", md="…")
    assert log.todos([dict(content="A", status="completed")]) == (1, False)
    log.add("user", text="more")
    assert log.todos([dict(content="B", status="pending")]) == (4, True)


def test_everything_a_chat_holds_can_be_written_as_json():
    json.dumps(filled().items)


def test_tools_are_named_in_words():
    assert look.step_text("run_python") == "Ran FreeCAD code"
    assert look.step_text("check_all") == "Checked the model"
    assert look.step_text("check_print") == "Checked the print"
    assert look.step_text("something_new") == "Used something_new"


def test_no_emoji_in_the_panels_own_texts():
    from pathlib import Path

    emoji = re.compile("[\U0001F300-\U0001FAFF\u2600-\u2712\u2716\u2718-\u27BF\u23F0-\u23FF\u25D0-\u25D3\uFE0F]")
    panel = Path(look.__file__).parent
    found = [f"{p.name}:{i}" for p in panel.glob("*.py") if p.name != "prompts.py"
             for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if emoji.search(line)]
    assert found == []


def test_every_step_has_an_icon_for_its_kind_that_exists():
    from pathlib import Path

    drawn = set(re.findall(r'^    "(\w+)": \'<', Path(look.__file__).with_name("icons.py").read_text(encoding="utf-8"),
                           re.M))
    assert {look.step_icon(n) for n in [*look.STEP_TEXTS, "check_fit", "something_new", "thinking"]} <= drawn
    assert {"info", "warn", "edit", "file", "check"} <= drawn
    html = chatlog.details(filled().items[1])
    assert "icon:eye:" in html and "icon:code:" in html
    assert "icon:" not in filled().dumps(look.theme()).split("-->", 1)[1], "an older panel cannot draw them"


def test_decorating_emoji_go_and_status_emoji_become_signs():
    md = ("## 🧩 Roofs\n- 🏠 **Left** roof\n- **📐 Size** ok\n\n| 🧱 Part | Status |\n|---|---|\n"
          "| 🚪 Door | ✅ present |\n"
          "| Wall | ⚠️ thin |\n\nA sign with a 🦊 on it\n```\n🧩 = 1\n```")
    assert look.calm(md) == ("## Roofs\n- **Left** roof\n- **Size** ok\n\n| Part | Status |\n|---|---|\n"
                             "| Door | ✓ present |\n| Wall | ▲ thin |\n\nA sign with a 🦊 on it\n```\n🧩 = 1\n```")


def test_a_picture_path_from_another_computer_does_not_stop_a_chat_from_being_saved():
    log = chatlog.ChatLog()
    log.add("user", text="hi", pictures=["photo.png", "C:\\Users\\me\\photo.png", "/home/me/photo.png"])
    assert chatlog.loads(log.dumps(look.theme())).items == log.items
