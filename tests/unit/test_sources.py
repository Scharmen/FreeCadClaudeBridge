"""What the chat shows while Claude compares pictures or reads the web, so the user can see it is the right thing."""

import base64
import json
import os

from claudebridge.panel import activity, look, sources, stream

T = look.theme()
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


def result(content, tid="t1"):
    return stream.StreamParser().feed((json.dumps({"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": tid, "content": content}]}}) + "\n").encode())[0]


def test_the_pictures_claude_gets_come_out_of_the_stream():
    ev = result([{"type": "text", "text": "{}"},
                 {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                              "data": base64.b64encode(PNG).decode()}}])
    assert ev["images"] == [("image/png", base64.b64encode(PNG).decode())] and ev["content"] == "{}"
    assert "images" not in result("plain text")


def test_a_picture_is_saved_once_and_old_ones_go(tmp_path):
    data = base64.b64encode(PNG).decode()
    path = sources.save_picture(str(tmp_path), "image/png", data)
    assert path and open(path, "rb").read() == PNG and sources.save_picture(str(tmp_path), "image/png", data) == path
    assert sources.save_picture(str(tmp_path), "image/svg+xml", data) is None, "only plain picture formats"
    assert sources.save_picture(str(tmp_path), "image/png", "%%%") is None
    for i in range(5):
        old = tmp_path / f"{i}.png"
        old.write_bytes(b"x")
        os.utime(old, (i + 1, i + 1))
    sources.prune(str(tmp_path), keep=3)
    assert len(list(tmp_path.iterdir())) == 3 and os.path.exists(path)


def test_a_comparison_says_which_picture_which_view_and_where_the_picture_came_from():
    came = sources.downloads("cd refs && curl -sL -o 'front view.jpg' https://www.audi.com/a/front.jpg?x=1")
    assert came == {"front view.jpg": "https://www.audi.com/a/front.jpg?x=1"}
    labels = sources.captions("compare_to_picture", {"path": "/m/refs/front view.jpg", "views": ["front", "left"],
                                                     "crop": [0, 0, 1, 0.5]}, 2, came)
    assert labels == ["front view.jpg (detail, from www.audi.com) ↔ model, front",
                      "front view.jpg (detail, from www.audi.com) ↔ model, left"]
    assert sources.captions("Read", {"file_path": "/x/my.png"}, 1, came) == ["Claude looks at my.png"]
    study = "study_picture"
    assert sources.captions(study, {"path": "/x/my.png"}, 1, came) == ["Claude looks at my.png"]
    assert sources.captions(study, {"path": "/x/my.png", "tile": "B2"}, 1, came) == [
        "Claude reads the details of my.png (B2): picture, brightened, detail"]
    assert "height guess" in sources.captions(study, {"path": "a.png", "crop": [0, 0, 1, 1], "light": "top"}, 1, {})[0]
    assert "height guess" in sources.captions(study, {"path": "a.png", "tile": "A1", "known": {"shape": "raised"}}, 1,
                                              {})[0]
    assert sources.doing(study, {"path": "/x/my.png"}) == "Looking at my.png"
    assert sources.is_wide(study, {"tile": "B2"}) and not sources.is_wide(study, {})
    assert sources.is_wide("compare_to_picture", {}) and not sources.is_wide("view", {})
    assert sources.captions("inspect_views", {}, 1, {}) == ["Claude looks at the model"]
    assert sources.is_comparison("compare_to_picture") and not sources.is_comparison("view")


def test_downloads_are_only_claimed_when_the_command_says_so():
    assert sources.downloads("wget -O a.png https://x.org/1") == {"a.png": "https://x.org/1"}
    assert sources.downloads("curl https://x.org/pic.jpg -O") == {"pic.jpg": "https://x.org/pic.jpg"}
    assert sources.downloads("curl --output b.png --url https://x.org/2; echo done") == {"b.png": "https://x.org/2"}
    assert sources.downloads('curl -o "$f" https://x.org/1') == {}
    assert sources.downloads("echo 'unbalanced") == {} and sources.downloads("ls -o x") == {}


def test_web_pages_and_downloads_are_links_and_secrets_in_the_query_stay_hidden():
    page = sources.web_start("WebFetch", {"url": "https://www.audi.com/rs5?token=abc", "prompt": "length <b>"}, T)
    assert "href='https://www.audi.com/rs5?token=abc'" in page and ">www.audi.com/rs5</a>" in page
    assert "length &lt;b&gt;" in page
    load = sources.web_start("Bash", {"command": "curl -o a.jpg https://x.org/a.jpg && open a.jpg"}, T)
    assert "x.org/a.jpg</a>" in load
    assert sources.web_start("Bash", {"command": "ls"}, T) == ""
    assert sources.web_start("Write", {"content": "see https://x.org"}, T) == "", "writing a link loads nothing"
    assert sources.web_start("WebFetch", {"url": "javascript:alert(1)"}, T) == ""


def test_the_site_shown_is_the_site_that_opens():
    assert sources.host("https://audi.com@evil.org/x") == "evil.org"
    assert sources.host("https://Audi.com:8443/x?y") == "audi.com" and sources.host("ftp://a.b") == ""


def test_search_hits_are_listed_with_their_site():
    text = ('Web search results for query: "rs5"\n\nLinks: [{"title":"RS 5 <2027>","url":"https://audi.com/rs5"},'
            '{"title":"bad","url":"file:///etc/passwd"}]\n\nSummary')
    assert sources.search_hits(text) == [("RS 5 <2027>", "https://audi.com/rs5")]
    shown = sources.web_found("WebSearch", text, T)
    assert "RS 5 &lt;2027&gt;" in shown and "audi.com" in shown and "passwd" not in shown
    many = "Links: " + json.dumps([{"title": str(i), "url": f"https://x.org/{i}"} for i in range(9)])
    assert "3 more" in sources.web_found("WebSearch", many, T)
    assert sources.web_found("WebSearch", "Links: [broken", T) == "" and sources.web_found("Bash", text, T) == ""


def test_the_status_line_says_what_is_compared_or_read():
    a = activity.Activity()
    a.start(0)
    a.on_event({"kind": "tool_use", "id": "1", "name": "mcp__plugin_freecad_freecad__compare_to_picture",
                "input": {"path": "/a/front.jpg"}}, 1)
    assert a.describe(3).startswith("Comparing the model with front.jpg · 0:02")
    a.on_event({"kind": "tool_use", "id": "2", "name": "WebFetch", "input": {"url": "https://audi.com/x"}}, 3)
    assert a.describe(4).startswith("Reading audi.com and 1 more")
    a.on_event({"kind": "tool_result", "id": "2"}, 4)
    a.on_event({"kind": "tool_result", "id": "1"}, 4)
    a.on_event({"kind": "tool_use", "id": "3", "name": "Bash", "input": {"command": "ls"}}, 5)
    assert a.describe(6).startswith("Running Bash")
