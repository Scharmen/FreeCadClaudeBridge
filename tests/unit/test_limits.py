"""A used-up plan: how Claude Code reports it (lines recorded on 2026-11-03), and when and how a chat goes on."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "plugin" / "addon" / "ClaudeBridge"))

from claudebridge.panel import limits, stream  # noqa: E402

RESET = 1793739600
INFO = {"status": "rejected", "resetsAt": RESET, "rateLimitType": "five_hour", "overageStatus": "rejected",
        "overageDisabledReason": "org_level_disabled", "isUsingOverage": False}
WINDOWS = {"five_hour": {"utilization": 1, "resetsAt": RESET, "status": "rejected", "surpassedThreshold": 1},
           "seven_day": {"utilization": 0.56, "resetsAt": 1794146400, "status": "allowed"}}
TEXT = "You've hit your session limit · resets 1pm (America/Los_Angeles)"
EVENT = {"type": "rate_limit_event", "rate_limit_info": {**INFO, "unifiedWindows": WINDOWS}}
ANSWER = {"type": "assistant", "message": {"content": [{"type": "text", "text": TEXT}]}, "error": "rate_limit",
          "is_api_error_message": True, "api_error_status": 429, "api_error": "usage_limit_reached",
          "api_error_params": {"rate_limit_info": INFO}}
RESULT = {"type": "result", "subtype": "success", "is_error": True, "num_turns": 1, "api_error_status": 429,
          "api_error": "usage_limit_reached", "result": TEXT}


def feed(*events):
    parser = stream.StreamParser()
    return parser.feed("".join(json.dumps(e) + "\n" for e in events).encode())


def test_the_recorded_limit_is_recognised_with_its_reset_time():
    events = feed(EVENT, ANSWER, RESULT)
    assert [e["kind"] for e in events] == ["rate_limit", "result"], "the refusal is no answer of Claude"
    assert events[-1]["limit"] == {"type": "five_hour", "resets_at": RESET}


def test_the_later_reset_counts_when_two_windows_are_used_up():
    both = {**WINDOWS, "seven_day": {"utilization": 1, "resetsAt": RESET + 90000, "status": "rejected"}}
    events = feed({**EVENT, "rate_limit_info": {**INFO, "unifiedWindows": both}}, ANSWER, RESULT)
    assert events[-1]["limit"]["resets_at"] == RESET + 90000


@pytest.mark.parametrize("text", [TEXT, "You've reached your Opus limit", "Claude AI usage limit reached|1793739600",
                                  "You're out of extra usage"])
def test_an_older_claude_code_is_understood_by_its_words(text):
    got = feed({"type": "result", "is_error": True, "result": text})[-1]
    assert "limit" in got
    assert got["limit"]["resets_at"] == (RESET if "|" in text else None)


@pytest.mark.parametrize("result", [
    {"is_error": False, "result": "The label now says: You've hit your session limit."},
    {"is_error": True, "result": "API Error: 529 overloaded"},
    {"is_error": True, "result": "API Error: Request rejected (429) · too many requests", "api_error_status": 429},
])
def test_other_results_are_no_used_up_plan(result):
    assert "limit" not in feed({"type": "result", **result})[-1]


def test_a_limit_counts_for_its_own_turn_only():
    events = feed(EVENT, ANSWER, RESULT, {"type": "result", "is_error": True, "result": "API Error: 500"})
    assert "limit" not in events[-1]


def entry(**kw):
    return limits.entry([["make the roof flatter", None]], {"type": "five_hour", "resets_at": 1000.0}, now=100.0, **kw)


def test_it_goes_on_a_little_after_the_reset():
    e = entry(auto=True)
    assert not limits.due(e, 1000) and limits.due(e, 1000 + limits.MARGIN)
    assert not limits.due(entry(), 5000), "only when the user asked for it"


def test_without_a_reset_time_nothing_is_promised():
    e = limits.entry([["x", None]], {"type": None, "resets_at": None}, now=100.0, auto=True)
    assert not e["auto"] and not limits.due(e, 1e12)
    title, text, buttons = limits.card(e, "s1", 200.0)
    assert [b[1] for b in buttons] == ["resume:now:s1", "resume:drop:s1"]


def test_a_reset_that_did_not_help_is_tried_later_and_not_forever():
    e = limits.entry([["x", None]], {"type": "five_hour", "resets_at": 1000.0}, now=1100.0, auto=True, tries=1)
    assert limits.due_at(e) >= 1100 + limits.RETRY, "a reset time in the past is no reason to ask at once"
    e = limits.entry([["x", None]], {"type": "five_hour", "resets_at": 9000.0}, now=1100.0, auto=True,
                     tries=limits.MAX_TRIES)
    assert not e["auto"]


def test_what_was_not_answered_is_sent_again_as_it_was():
    picture = [{"type": "image"}]
    e = limits.entry([["one", picture], ["two", None]], {"type": None, "resets_at": 5.0}, now=1.0)
    assert limits.to_send(e) == [("one", picture), ("two", None)]


def test_a_half_done_answer_is_continued_not_started_again():
    e = limits.entry([["one", [{"type": "image", "n": 1}]], ["two", [{"type": "image", "n": 2}]]],
                     {"type": None, "resets_at": 5.0}, now=1.0, progress=True)
    (prompt, blocks), = limits.to_send(e)
    assert "where you stopped" in prompt and "one" in prompt and "two" in prompt
    assert blocks == [{"type": "image", "n": 2}], "Claude has the first message's pictures already"


def test_the_card_follows_the_state():
    e = entry()
    title, text, buttons = limits.card(e, "s1", 200.0)
    assert "5-hour limit" in title and buttons[0][1] == "resume:auto:s1" and "automatically" in buttons[0][0]
    e["auto"] = True
    assert [b[1] for b in limits.card(e, "s1", 200.0)[2]] == ["resume:off:s1", "resume:now:s1"]
    e["auto"] = False
    title, _, buttons = limits.card(e, "s1", 2000.0)
    assert "reset" in title and buttons[0][1] == "resume:now:s1"
    assert len({limits.state(entry(), 200.0), limits.state(entry(auto=True), 200.0), limits.state(e, 2000.0)}) == 3


def test_waiting_chats_survive_a_restart_of_freecad(tmp_path):
    path = tmp_path / "resume.json"
    now = 1000.0
    limits.save(path, {"soon": {**entry(auto=True), "resets_at": 5000.0, "at": now},
                       "passed": {**entry(auto=True), "resets_at": 500.0, "at": 400.0},
                       "old": {**entry(), "at": now - 30 * 86400}})
    got = limits.load(path, now)
    assert set(got) == {"soon", "passed"}
    assert got["soon"]["auto"] and not got["passed"]["auto"], "a reset missed while closed is offered, not run"
    path.write_text("{broken")
    assert limits.load(path, now) == {}
