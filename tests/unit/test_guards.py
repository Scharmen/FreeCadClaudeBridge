"""Zero-size arcs are refused before OpenCASCADE sees them; everything else reaches the real Part types."""

from types import SimpleNamespace

import pytest

from claudebridge.bridge import guards


class Arc:
    def __init__(self, *args):
        self.args = args


def v(x, y=0.0, z=0.0):
    return SimpleNamespace(x=x, y=y, z=z)


def part():
    return SimpleNamespace(Arc=Arc, ArcOfCircle=Arc, Circle=Arc)


def test_three_identical_points_are_refused_with_the_place():
    p = part()
    with guards.crash_guards(p), pytest.raises(ValueError, match=r"\(7, 0, 0\).*radius is 0"):
        p.Arc(v(7), v(7), v(7))
    with guards.crash_guards(p), pytest.raises(ValueError, match="ArcOfCircle"):
        p.ArcOfCircle(v(7), v(7), v(7 + 1e-14))


def test_other_calls_reach_the_real_type():
    p = part()
    with guards.crash_guards(p):
        assert p.Arc(v(7), v(5), v(7)).args[1].x == 5, "FreeCAD has its own error for two equal points"
        assert p.Arc("circle", 0.0, 0.0).args == ("circle", 0.0, 0.0)
        arc = p.Arc(v(0), v(1, 1), v(2))
        assert isinstance(arc, p.Arc) and type(arc) == p.Arc and p.Arc == Arc  # noqa: E721
        assert not isinstance(3, p.Arc) and p.Circle is Arc


def test_the_module_is_put_back_after_an_error_and_after_nesting():
    p = part()
    with pytest.raises(RuntimeError), guards.crash_guards(p):
        raise RuntimeError
    assert p.Arc is Arc
    with guards.crash_guards(p):
        with guards.crash_guards(p):
            assert p.Arc.real is Arc
        with pytest.raises(ValueError):
            p.Arc(v(1), v(1), v(1))
    assert p.Arc is Arc
