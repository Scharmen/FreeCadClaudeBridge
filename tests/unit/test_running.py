"""What the chat and the export window show about a running export."""

import pytest

from claudebridge.printkit import running


@pytest.fixture(autouse=True)
def none_running():
    running._jobs.clear()
    yield
    running._jobs.clear()


def test_the_steps_follow_the_choices():
    assert running.steps_for({"split": False}) == ["read", "clean", "whole"]
    assert "whole" not in running.steps_for({"plan_only": True})
    known = set(running.STEPS["en"])
    assert set(running.STEPS["de"]) == known and set(running.steps_for({})) <= known


def test_a_step_travels_through_the_file(tmp_path):
    path = str(tmp_path / running.FILE)
    assert running.words(running.read(path)) == "Starting" and running.share({}) == 0
    write = running.Writer(path, running.steps_for({"plan_only": True}))
    write("joints", 0, 8)
    step = running.read(path)
    assert running.words(step) == "Step 4 of 7: Finding joints (0 of 8)"
    assert "0 von 8" in running.words(step, "de") and 0.4 < running.share(step) < 0.45
    write("whole")                                   # not part of this export
    assert running.read(path) == step


def test_a_full_disk_does_not_stop_the_export(tmp_path):
    running.Writer(str(tmp_path / "missing" / "p.json"), ["read"])("read")
    running.Writer("", ["read"])("read")


def test_running_comes_before_finished_and_results_stay_only_where_wanted():
    calls = []
    a = running.begin("A", lambda: calls.append("a"), keep=True)
    a.end(True, "3 parts", "/x")
    assert running.shown() is a and a.folder == "/x" and not running.active()
    b = running.begin("B", lambda: calls.append("b"))
    assert running.shown() is b and running.active() == [b]
    b.end(True)
    assert running.shown() is None                    # its result is in the chat


def test_cancel_works_once_and_later_ends_change_nothing():
    calls = []
    a = running.begin("A", lambda: calls.append("a"))
    a.cancel()
    a.cancel()
    a.end(False, "killed")
    assert calls == ["a"] and a.state == "stopped" and running.shown() is a
    running.dismiss(a)
    assert running.shown() is None
