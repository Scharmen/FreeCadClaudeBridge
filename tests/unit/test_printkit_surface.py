"""Fast questions about a triangle mesh: is a point on it, is a point inside. Used instead of the kernel's slow ones."""

import pytest

from claudebridge.printkit.surface import Surface

VERTS = [(0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 10, 0), (0, 0, 10), (10, 0, 10), (10, 10, 10), (0, 10, 10)]
TRIS = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6),
        (3, 0, 4), (3, 4, 7)]


@pytest.fixture
def box():
    return Surface(VERTS, TRIS)


@pytest.mark.parametrize(("point", "near"), [((5, 5, 10), True), ((5, 5, 10.04), True), ((5, 5, 10.2), False),
                                             ((5, 5, 5), False), ((0, 5, 5), True), ((10, 10, 10), True),
                                             ((30, 5, 5), False)])
def test_near_the_surface(box, point, near):
    assert box.near(point, 0.05) is near


@pytest.mark.parametrize(("point", "inside"), [((5, 5, 5), True), ((0.5, 0.5, 0.5), True), ((9.9, 5, 9.9), True),
                                               ((5, 5, 11), False), ((5, 5, -1), False), ((11, 5, 5), False),
                                               ((5, 5, 5.0), True), ((2, 2, 5), True)])
def test_inside(box, point, inside):
    assert box.inside(point) is inside


def test_a_hollow_part_is_not_inside_its_cavity():
    inner = [(2 + x * 0.6, 2 + y * 0.6, 2 + z * 0.6) for x, y, z in VERTS]
    tris = TRIS + [(c + 8, b + 8, a + 8) for a, b, c in TRIS]
    hollow = Surface(VERTS + inner, tris)
    assert hollow.inside((1, 1, 1)) is True and hollow.inside((5, 5, 5)) is False


def test_points_for_sampling_are_limited(box):
    assert 0 < len(box.samples(4)) <= 4


def _box(lo, hi):
    return Surface([[a + (b - a) * t / 10 for a, b, t in zip(lo, hi, v, strict=True)] for v in VERTS], TRIS)


def test_overlaps_are_told_from_the_triangles_without_the_kernel(box):
    """The kernel needs seconds for each pair of a detailed model; it is asked only for what stays unclear."""
    assert box.overlap(_box((12, 0, 0), (20, 10, 10)), 0.05) is False, "apart"
    assert box.overlap(_box((3, 3, 3), (6, 6, 6)), 0.05) is True, "inside, without touching"
    assert _box((3, 3, 3), (6, 6, 6)).overlap(box, 0.05) is True, "the same the other way round"
    assert box.overlap(_box((8, 2, 2), (15, 6, 6)), 0.05) is True, "a corner well inside"
    assert box.overlap(_box((10, 0, 0), (20, 10, 10)), 0.05) is None, "they only touch: the kernel decides"
    assert box.overlap(_box((-5, 4, 4), (15, 6, 6)), 0.05) is None, "a bar straight through has no corner inside"
    assert box.overlap(_box((10.04, 0, 0), (20, 10, 10)), 0.05) is None, "closer than the triangles are exact"


def test_a_part_in_the_cavity_of_another_does_not_overlap_it():
    inner = [(2 + x * 0.6, 2 + y * 0.6, 2 + z * 0.6) for x, y, z in VERTS]
    hollow = Surface(VERTS + inner, TRIS + [(c + 8, b + 8, a + 8) for a, b, c in TRIS])
    assert hollow.overlap(_box((4, 4, 4), (6, 6, 6)), 0.05) is False


def test_fast_queries_agree_with_the_plain_ones():
    import math
    import random

    from claudebridge.printkit.surface import _closest_on_triangle

    random.seed(5)
    n, r = 24, 5.0
    turn = [2 * math.pi * i / n for i in range(n)]
    ring = [(r * math.cos(a), r * math.sin(a), z) for z in (0.0, 8.0) for a in turn]
    tris = [t for i in range(n) for t in ((i, (i + 1) % n, n + i), ((i + 1) % n, n + (i + 1) % n, n + i))]
    tris += [(0, i + 1, i) for i in range(1, n - 1)] + [(n, n + i, n + i + 1) for i in range(1, n - 1)]
    rod = Surface(ring, tris)
    apothem = r * math.cos(math.pi / n)
    for _ in range(1500):
        p = (random.uniform(-7, 7), random.uniform(-7, 7), random.uniform(-2, 10))
        far = math.hypot(p[0], p[1])
        if far < apothem or far > r:                        # between the two the facets decide
            assert rod.inside(p) is (far < apothem and 0 < p[2] < 8), p
        tol = random.choice((0.05, 0.6, 3.0))
        nearest = min(math.dist(p, _closest_on_triangle(p, *(ring[i] for i in t))) for t in tris)
        if abs(nearest - tol) > 1e-9:
            assert rod.near(p, tol) is (nearest < tol), (p, tol, nearest)


def test_a_wide_search_on_a_small_part_stays_quick():
    """A search 3 mm around a 0.5 mm part used to walk through millions of empty cells."""
    import time

    tiny = _box((0, 0, 0), (0.5, 0.5, 0.5))
    start = time.perf_counter()
    assert not any(tiny.near((4 + i * 1e-4, 4, 4), 3.0) for i in range(300))
    assert all(tiny.near((1.5, 0.2, 0.2), 3.0) for _ in range(300))
    assert time.perf_counter() - start < 1.0
