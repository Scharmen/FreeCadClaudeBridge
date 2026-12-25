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


class RealMesh:
    kind = "mesh"

    def __init__(self, *args):
        self.args = args


def vec(x, y, z):
    return v(x, y, z)


def test_mesh_points_that_are_plain_numbers_become_vectors():
    m = SimpleNamespace(Mesh=RealMesh)
    with guards.crash_guards(part(), m, vec):
        points, facets = m.Mesh(([(0, 0, 0), [1, 0, 0], v(0, 1)], [(0, 1, 2)])).args[0]
        assert [(p.x, p.y, p.z) for p in points] == [(0, 0, 0), (1, 0, 0), (0, 1, 0)] and facets == [(0, 1, 2)]
        for bad in (([], [(0, 1, 2)]), ([(0, 0)], [(0, 0, 0)]), (["abc"], [(0, 0, 0)])):
            with pytest.raises(ValueError, match="crash"):
                m.Mesh(bad)
    assert m.Mesh is RealMesh


def test_other_mesh_calls_are_left_alone():
    m = SimpleNamespace(Mesh=RealMesh)
    with guards.crash_guards(part(), m, vec):
        flat = [[(0, 0, 0), (1, 0, 0), (0, 1, 0)]]
        assert m.Mesh().args == () and m.Mesh(flat).args == (flat,) and m.Mesh("a.stl").args == ("a.stl",)
        made = m.Mesh()
        assert isinstance(made, m.Mesh) and type(made) is RealMesh and m.Mesh == RealMesh and m.Mesh.kind == "mesh"


def test_numpy_arrays_make_a_mesh():
    class Array:                                    # numpy is not needed for this
        def __init__(self, rows):
            self.rows = rows

        def tolist(self):
            return self.rows

    m = SimpleNamespace(Mesh=RealMesh)
    with guards.crash_guards(part(), m, vec):
        points, facets = m.Mesh((Array([[0.0, 0.0, 0.0]]), Array([[0, 0, 0]]))).args[0]
    assert points[0].x == 0 and facets == [[0, 0, 0]]
