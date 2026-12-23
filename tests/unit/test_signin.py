"""Signing in again from the chat panel: which errors ask for it, and what `claude auth login` prints."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "plugin" / "addon" / "ClaudeBridge"))

from claudebridge.panel import stream  # noqa: E402


@pytest.mark.parametrize("ev", [
    {"kind": "control_response", "ok": False, "error": "Unable to validate model: OAuth refresh token is no longer "
                                                       "valid; run /login to re-authenticate"},
    {"kind": "result", "is_error": True, "text": "Not logged in · Please run /login", "errors": []},
    {"kind": "result", "is_error": True, "text": "Failed to authenticate: this login reached its time limit and cannot "
                                                 "be renewed. Run `claude auth login` to sign in again, or use "
                                                 "`claude setup-token`", "errors": []},
    {"kind": "result", "is_error": True, "text": "", "errors": ["OAuth token has expired"]},
    {"kind": "result", "is_error": True, "text": "Invalid API key · Fix external API key", "errors": []},
    {"kind": "result", "is_error": True, "text": 'API Error: 401 {"type":"error","error":{"type":'
                                                 '"authentication_error"}}', "errors": []},
])
def test_a_lost_login_is_recognised(ev):
    assert stream.sign_in_needed(ev)


@pytest.mark.parametrize("ev", [
    {"kind": "result", "is_error": False, "text": "I added the /login page sign. Not logged in is its label.",
     "errors": []},
    {"kind": "result", "is_error": True, "text": "API Error: 529 overloaded", "errors": []},
    {"kind": "control_response", "ok": True, "error": None},
    {"kind": "control_response", "ok": False, "error": "Unknown model"},
    {"kind": "text", "text": "Not logged in · Please run /login"},
])
def test_other_events_do_not_ask_for_a_login(ev):
    assert not stream.sign_in_needed(ev)


def test_the_login_answer_is_not_shown_as_words_of_claude():
    parser = stream.StreamParser()
    line = (b'{"type":"assistant","error":"authentication_failed","message":{"role":"assistant","content":'
            b'[{"type":"text","text":"Not logged in \xc2\xb7 Please run /login"}]}}\n')
    assert parser.feed(line) == []


def test_claude_codes_own_mark_counts_whatever_the_words_are():
    parser = stream.StreamParser()
    failed = (b'{"type":"assistant","error":"authentication_failed","message":{"role":"assistant","content":'
              b'[{"type":"text","text":"Some new wording"}]}}\n')
    result = b'{"type":"result","subtype":"success","is_error":true,"result":"Some new wording"}\n'
    assert parser.feed(failed) == []
    assert stream.sign_in_needed(parser.feed(result)[0])
    assert not stream.sign_in_needed(parser.feed(result)[0]), "the mark counts for its own turn only"


def test_the_sign_in_page_is_found_in_the_output():
    out = ("Opening browser to sign in\u2026\nIf the browser didn't open, visit:\n"
           "https://claude.ai/oauth/authorize?code=true&state=abc\nPaste code here if prompted > ")
    assert stream.sign_in_link(out) == "https://claude.ai/oauth/authorize?code=true&state=abc"
    assert stream.sign_in_link("Opening browser") == ""
    assert stream.sign_in_link("https://example.com/oauth/authorize?x=1") == "", "only Anthropic's own pages"
