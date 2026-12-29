# ruff: noqa: E501
"""What the print export decides before any geometry: printers, colours, moving parts, layout, order, texts.

Standard library only, so it can be tested without FreeCAD.
"""

from __future__ import annotations

import colorsys
import math
from collections.abc import Callable
from functools import lru_cache
from itertools import permutations
from typing import Any

PRINTERS: dict[str, dict[str, Any]] = {
    "Anycubic Kobra S1": {"bed": [250, 250, 250], "nozzle": 0.4, "slots": 4, "process": "fdm"},
    "Bambu Lab A1 mini": {"bed": [180, 180, 180], "nozzle": 0.4, "slots": 4, "process": "fdm"},
    "Bambu Lab P1S / X1C": {"bed": [256, 256, 256], "nozzle": 0.4, "slots": 4, "process": "fdm"},
    "Prusa MK4": {"bed": [250, 210, 220], "nozzle": 0.4, "slots": 1, "process": "fdm"},
    "Creality Ender 3": {"bed": [220, 220, 250], "nozzle": 0.4, "slots": 1, "process": "fdm"},
    "Elegoo Mars (resin)": {"bed": [143, 89, 175], "nozzle": 0.05, "slots": 1, "process": "resin"},
}
CUSTOM = "custom"
HINTS = ("wheel", "tyre", "tire", "rim", "rad", "reifen", "felge", "roller", "rolle", "pulley", "gear", "zahnrad",
         "knob", "knopf", "drehknopf", "fan", "propeller", "rotor")
NAMED = [("#000000", "Schwarz", "Black"), ("#ffffff", "Weiss", "White"), ("#808080", "Grau", "Grey"),
         ("#b4b6ba", "Silber", "Silver"), ("#c8141a", "Rot", "Red"), ("#6e0a0e", "Dunkelrot", "Dark red"),
         ("#0a5a2b", "Gruen", "Green"), ("#22b14c", "Hellgruen", "Light green"), ("#1450c8", "Blau", "Blue"),
         ("#7ec8f0", "Hellblau", "Light blue"), ("#f0d214", "Gelb", "Yellow"), ("#f07814", "Orange", "Orange"),
         ("#8c5a28", "Braun", "Brown"), ("#d264c8", "Pink", "Pink"), ("#6e28b4", "Lila", "Purple")]
NEUTRAL = [*NAMED[:4], ("#3c3f44", "Dunkelgrau", "Dark grey")]
SAME_COLOR = 40.0
MARGIN = 5.0       # mm kept free around the bed


def limits(printer: dict[str, Any]) -> dict[str, float]:
    """Sizes that depend on the process: fits are wider on a filament printer than on resin."""
    if printer.get("process") == "resin":
        return {"dowel_d": 2.0, "hole_gap": 0.1, "free_gap": 0.2, "press_gap": 0.03, "axle_d": 2.5, "min_thick": 0.5,
                "dowel_depth": 3.0, "wall": 0.6}
    nozzle = float(printer.get("nozzle", 0.4))
    return {"dowel_d": max(2.0, 5 * nozzle), "hole_gap": 0.2, "free_gap": 0.4, "press_gap": 0.1,
            "axle_d": max(3.0, 7.5 * nozzle), "min_thick": 2 * nozzle, "dowel_depth": 3.0, "wall": 2 * nozzle}


def _rgb(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _distance(a: str, b: str) -> float:
    return math.dist(_rgb(a), _rgb(b))


def color_name(color: str, lang: str = "de") -> str:
    rgb = _rgb(color)
    tint = max(rgb) - min(rgb)
    hardly_tinted = tint < 40 and tint <= 0.45 * max(rgb)         # by distance alone, tinted glass was "green"
    best = min(NEUTRAL if hardly_tinted else NAMED, key=lambda row: _distance(row[0], color))
    return best[1] if lang == "de" else best[2]


def group_colors(colors: dict[str, str]) -> dict[str, str]:
    """Object to colour group. Colours closer than a filament difference are one group."""
    groups: list[str] = []
    out = {}
    for name, color in colors.items():
        hit = next((g for g in groups if _distance(g, color) < SAME_COLOR), None)
        if hit is None:
            groups.append(color)
            hit = color
        out[name] = hit
    return out


def assign_slots(colors: dict[str, str], slots: int) -> dict[str, int]:
    """Object to filament number from 1. With more colours than slots the closest colours share one."""
    groups = group_colors(colors)
    clusters = [[c] for c in dict.fromkeys(groups.values())]
    while len(clusters) > max(1, slots):
        pairs = [(min(_distance(a, b) for a in clusters[i] for b in clusters[j]), i, j)
                 for i in range(len(clusters)) for j in range(i + 1, len(clusters))]
        _, i, j = min(pairs)
        clusters[i] += clusters.pop(j)
    number = {c: i + 1 for i, cl in enumerate(clusters) for c in cl}
    return {name: number[g] for name, g in groups.items()}


def slot_colors(colors: dict[str, str], slots: dict[str, int]) -> list[str]:
    """The colour of each filament: the first one that uses it."""
    out: dict[int, str] = {}
    for name, number in slots.items():
        out.setdefault(number, colors[name])
    return [out[i] for i in sorted(out)]


def _round_axis(o: dict[str, Any]) -> tuple[str, float, float, float, float] | None:
    """(axis, first centre, second centre, diameter, length) when the bounding box is round about one axis."""
    size = [h - a for a, h in zip(o["lo"], o["hi"], strict=True)]
    mid = [(a + h) / 2 for a, h in zip(o["lo"], o["hi"], strict=True)]
    for i, axis in enumerate("xyz"):
        a, b = [k for k in range(3) if k != i]
        if size[a] > 0 and abs(size[a] - size[b]) <= 0.04 * max(size[a], size[b]):
            return axis, mid[a], mid[b], size[a], size[i]
    return None


def _along(o: dict[str, Any], axis: str) -> tuple[float, float]:
    i = "xyz".index(axis)
    return o["lo"][i], o["hi"][i]


def detect_moving(objects: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Things that should turn: round parts that share an axis, named like a wheel or a knob, or found in pairs."""
    extent = max((max(h - a for a, h in zip(o["lo"], o["hi"], strict=True)) for o in objects), default=0.0)
    round_parts = [(o, r) for o in objects if (r := _round_axis(o)) and r[3] < 0.6 * extent]
    lines: list[list[tuple[dict[str, Any], tuple]]] = []
    for item in sorted(round_parts, key=lambda it: -it[1][3]):
        for line in lines:
            big = line[0][1]
            if big[0] == item[1][0] and math.hypot(big[1] - item[1][1], big[2] - item[1][2]) <= 0.05 * big[3]:
                line.append(item)
                break
        else:
            lines.append([item])
    found = []
    for line in lines:
        axis = line[0][1][0]
        biggest = line[0][1][3]
        axles = [o for o, r in line if r[3] < 0.35 * biggest and r[4] > 1.5 * biggest]
        rotors: list[list[dict[str, Any]]] = []
        for o, r in line:
            if o in axles or r[3] < 0.2 * biggest:
                continue
            lo, hi = _along(o, axis)
            for group in rotors:
                glo, ghi = _along(group[0], axis)
                if lo < ghi and glo < hi:
                    group.append(o)
                    break
            else:
                rotors.append([o])
        for group in rotors:
            named = any(h in o["label"].lower() for o in group for h in HINTS)
            size = max(_round_axis(o)[3] for o in group)
            paired = any(g is not group and abs(max(_round_axis(o)[3] for o in g) - size) <= 0.15 * size for g in rotors)
            if named or paired:
                found.append({"objects": [o["name"] for o in group], "axis": axis,
                              "axle": axles[0]["name"] if axles else None, "checked": named})
    return found


def layout(items: list[tuple[str, float, float, float]], bed: list[float],
           margin: float = MARGIN) -> tuple[dict[str, dict[str, float]], list[str]]:
    """Shelf packing, biggest first, on the first plate with room: name to {plate, x, y, turned}; and what never fits."""
    placed: dict[str, dict[str, float]] = {}
    too_big = []
    width, depth = bed[0] - 2 * margin, bed[1] - 2 * margin
    plates: list[dict[str, float]] = []
    for name, a, b, h in sorted(items, key=lambda it: -max(it[1], it[2])):
        sx, sy = (max(a, b), min(a, b)) if max(a, b) <= width else (a, b)
        if sx > width or sy > depth or h > bed[2]:
            too_big.append(name)
            continue
        for number, p in enumerate([*plates, None]):
            if p is None:
                p = {"x": 0.0, "y": 0.0, "shelf": 0.0}
                plates.append(p)
            x, y, shelf = p["x"], p["y"], p["shelf"]
            if x + sx > width:
                x, y, shelf = 0.0, y + shelf + margin, 0.0
            if y + sy <= depth:
                placed[name] = {"plate": number + 1, "x": x + margin, "y": y + margin, "turned": sx != a}
                p.update(x=x + sx + margin, y=y, shelf=max(shelf, sy))
                break
    return placed, too_big


def assembly_order(pieces: list[dict[str, Any]], joints: list[dict[str, Any]]) -> list[str]:
    """Biggest piece first, then always the biggest piece that touches what is already built."""
    volume = {p["id"]: p["volume"] for p in pieces}
    near: dict[str, set[str]] = {p["id"]: set() for p in pieces}
    for j in joints:
        near[j["a"]].add(j["b"])
        near[j["b"]].add(j["a"])
    left = set(volume)
    order: list[str] = []
    while left:
        ready = [p for p in left if near[p] & set(order)] or list(left)
        pick = max(ready, key=lambda p: (volume[p], p))
        order.append(pick)
        left.remove(pick)
    return order


def _fits(lo: list[float], hi: list[float], bed: list[float]) -> bool:
    return all(s <= e for s, e in zip(sorted(h - a for a, h in zip(lo, hi, strict=True)), sorted(bed), strict=True))


PART_MIN = 25.0        # minutes of printing one plugged part is worth avoiding: printed in one piece is best
FIDDLY_MIN = 40.0      # the same for a part under SMALL_PART
NO_JOINT_MIN = 240.0   # and for one that has no room for a plug joint, or is too thin to print alone

Saving = Callable[[str], float]
Allowed = Callable[[list[str], list[str], str], bool]


def axis_cost(group: list[dict[str, Any]], axis: str) -> float:
    """Minutes lost to filament changes when the bodies print together with this axis upright."""
    i = "xyz".index(axis)
    return color_layers([(b["color"], b["lo"][i], b["hi"][i]) for b in group])["minutes"]


def _batches(pool: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Which bodies of one colour are worth weighing together: those that share layers cost the change only once."""
    out: dict[tuple[str, ...], list[dict[str, Any]]] = {}
    for i in range(3):
        run: list[dict[str, Any]] = []
        top = -math.inf
        for b in sorted(pool, key=lambda b: (b["lo"][i], b["id"])):
            if run and b["lo"][i] >= top - 0.05:
                out.setdefault(tuple(sorted(r["id"] for r in run)), run)
                run = []
            run = [*run, b]
            top = b["hi"][i] if len(run) == 1 else max(top, b["hi"][i])
        if run:
            out.setdefault(tuple(sorted(r["id"] for r in run)), run)
    for batch in ([pool], [[b] for b in pool]):
        for g in batch:
            out.setdefault(tuple(sorted(r["id"] for r in g)), g)
    return list(out.values())


def group_prints(bodies: list[dict[str, Any]], touching: list[tuple[str, str]], slots: int, bed: list[float],
                 up: str = "xyz", allowed: Allowed | None = None, saving: Saving | None = None) -> list[list[str]]:
    """Which bodies print together: ids, the biggest body first in each print.

    For every colour next to a print the two ways are weighed: print it in, which costs filament changes on every
    layer the colours share (counted like a slicer does, see color_layers), or make it a part that plugs in, which
    costs handling (`saving(id)`, in minutes). Details on the same layers are weighed together, since they share the
    changes. `allowed(group, new, axis)` lets the geometry refuse a way to stand (overhangs)."""
    by_id = {b["id"]: b for b in bodies}
    worth = saving or (lambda _i: PART_MIN)
    near: dict[str, set[str]] = {b["id"]: set() for b in bodies}
    for a, b in touching:
        if a in near and b in near:
            near[a].add(b)
            near[b].add(a)
    left = sorted(by_id, key=lambda i: (-by_id[i]["volume"], i))
    memo: dict[tuple[tuple[str, ...], str], float] = {}

    def cost(ids: list[str], axis: str) -> float:
        key = (tuple(sorted(ids)), axis)
        if key not in memo:
            memo[key] = axis_cost([by_id[i] for i in ids], axis)
        return memo[key]

    def fits(ids: list[str]) -> bool:
        return _fits([min(by_id[i]["lo"][k] for i in ids) for k in range(3)],
                     [max(by_id[i]["hi"][k] for i in ids) for k in range(3)], bed)

    prints: list[list[str]] = []
    while left:
        group = [left.pop(0)]
        refused: set[tuple[str, ...]] = set()
        while True:
            colours = {by_id[i]["color"] for i in group}
            reach = [i for i in left if near[i] & set(group)]
            same = next((i for i in reach if by_id[i]["color"] in colours and len(colours) == 1 and fits([*group, i])), None)
            if same is not None:
                group.append(same)
                left.remove(same)
                continue
            now = min(cost(group, a) for a in up)
            ways = []
            for colour in dict.fromkeys(by_id[i]["color"] for i in reach):
                if len(colours | {colour}) > max(1, slots):
                    continue
                for batch in _batches([by_id[i] for i in reach if by_id[i]["color"] == colour]):
                    ids = [b["id"] for b in batch]
                    if tuple(sorted(ids)) in refused or not fits([*group, *ids]):
                        continue
                    gain = sum(worth(i) for i in ids)
                    for axis in up:
                        net = gain - (cost([*group, *ids], axis) - now)
                        if net > 0:
                            ways.append((net, axis == "z", ids, axis))
            ways.sort(key=lambda w: (-w[0], not w[1], w[2]))
            take = next((w[2] for w in ways if allowed is None or allowed(group, w[2], w[3])), None)
            if take is None:
                break
            group += take
            left = [i for i in left if i not in take]
        prints.append(group)
    return prints


def plate_groups(colours: dict[str, list[str]], slots: int) -> list[list[str]]:
    """Prints that may share a plate: the same main colour, or every layer would change filament between them."""
    groups: list[tuple[str, set[str], list[str]]] = []
    for pid, own in colours.items():
        for main, have, members in groups:
            if main == own[0] and len(have | set(own)) <= max(1, slots):
                have |= set(own)
                members.append(pid)
                break
        else:
            groups.append((own[0], set(own), [pid]))
    return [members for _, _, members in groups]


CHANGE_S = 100.0       # seconds per change on a printer with one nozzle
NOZZLE_MM3 = 107.0     # what is in the nozzle and has to come out at every change
TOWER_MM3 = 45.0       # what the prime tower takes on top
PLA = 1.24e-3          # g per mm³
GRAM_MIN = 1.0         # minutes one gram of flushed filament counts for


def flush_mm3(old: str, new: str) -> float:
    """Filament flushed when a printer changes from one colour to another, by the rule slicers use (OrcaSlicer,
    Bambu Studio): brighter after darker takes much, darker after brighter little, and a far hue more."""
    try:
        a, b = [tuple(v / 255 for v in _rgb(c)) for c in (old, new)]
    except ValueError:
        return 300.0
    light_a, light_b = (0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2] for c in (a, b))
    (ha, sa, va), (hb, sb, vb) = colorsys.rgb_to_hsv(*a), colorsys.rgb_to_hsv(*b)
    hue = min(1.2, math.hypot(math.cos(math.tau * ha) * sa * va - math.cos(math.tau * hb) * sb * vb,
                              math.sin(math.tau * ha) * sa * va - math.sin(math.tau * hb) * sb * vb))
    if light_b >= light_a:
        light = (light_b - light_a) ** 0.7 * 560
    else:
        light = (light_a - light_b) * 80
        hue = min(hue, 0.67 * vb + 0.33 * va)
    hue *= 230
    return max(60.0, math.sqrt(hue * hue + light * light + hue * light)) + NOZZLE_MM3


Way = tuple[float, int, float]                                       # minutes, changes, mm³
NONE: Way = (0.0, 0, 0.0)


def _plus(a: Way, b: Way) -> Way:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _change(old: str, new: str) -> Way:
    if old == new:
        return NONE
    volume = flush_mm3(old, new) + TOWER_MM3
    return (CHANGE_S / 60 + volume * PLA * GRAM_MIN, 1, volume)


def _then(first: dict[tuple[str, str], Way], second: dict[tuple[str, str], Way]) -> dict[tuple[str, str], Way]:
    """Two stretches of layers after each other: the cheapest way for every first and last colour."""
    out: dict[tuple[str, str], Way] = {}
    for (a, b), one in first.items():
        for (c, d), two in second.items():
            way = _plus(_plus(one, _change(b, c)), two)
            if (a, d) not in out or way < out[a, d]:
                out[a, d] = way
    return out


def _one_layer(colours: tuple[str, ...]) -> dict[tuple[str, str], Way]:
    out: dict[tuple[str, str], Way] = {}
    orders = permutations(colours) if len(colours) <= 5 else [colours, colours[::-1]]
    for order in orders:
        way = NONE
        for a, b in zip(order, order[1:], strict=False):
            way = _plus(way, _change(a, b))
        key = (order[0], order[-1])
        if key not in out or way < out[key]:
            out[key] = way
    return out


@lru_cache(maxsize=4096)
def _stretch(colours: tuple[str, ...], layers: int) -> dict[tuple[str, str], Way]:
    """The same colours on so many layers."""
    if layers == 1:
        return _one_layer(colours)
    half = _stretch(colours, layers // 2)
    out = _then(half, half)
    return _then(out, _one_layer(colours)) if layers % 2 else out


def color_layers(parts: list[tuple[str, float, float]], layer: float = 0.2) -> dict[str, Any]:
    """What the colours cost, printed layer by layer: layers with more than one colour, filament changes, grams
    flushed and minutes lost.

    parts: (colour, lowest z, highest z) of each body as it lies on the bed. Like a slicer, a layer begins with the
    colour the last one ended on where it can, and the order within a layer is the one that flushes least."""
    if not parts:
        return {"layers": 0, "mixed_layers": 0, "changes": 0, "purge_g": 0.0, "minutes": 0.0}
    base = min(p[1] for p in parts)
    count = max(1, round((max(p[2] for p in parts) - base) / layer))
    runs: list[list[Any]] = []
    for k in range(count):
        z = base + (k + 0.5) * layer
        here = tuple(sorted({c for c, z0, z1 in parts if z0 <= z <= z1}))
        if runs and (here == runs[-1][0] or not here):
            runs[-1][1] += 1
        elif here:
            runs.append([here, 1])
    if not runs:
        return {"layers": count, "mixed_layers": 0, "changes": 0, "purge_g": 0.0, "minutes": 0.0}
    way = _stretch(*runs[0])
    for run in runs[1:]:
        way = _then(way, _stretch(*run))
    best = min(way.values())
    return {"layers": count, "mixed_layers": sum(n for c, n in runs if len(c) > 1), "changes": best[1],
            "purge_g": round(best[2] * PLA, 1), "minutes": round(best[0], 1)}


def change_cost(changes: int, purge_g: float = 0.0) -> dict[str, Any]:
    """What the filament changes of a job cost, for the guide."""
    return {"changes": changes, "purge_g": round(purge_g), "hours": round(changes * CHANGE_S / 3600, 1)}


def join_tree(volume: dict[str, float], edges: list[tuple[str, str, bool]],
              start: str | None = None) -> tuple[list[str], list[int], list[str]]:
    """Which contacts become joints: every print is joined once, with as few glued joints as the contacts allow.

    edges: (print, print, glued). Grows from `start` (default: the biggest print): the next print is one that can
    be plugged onto what is built, the biggest first; a glued one only when nothing can be plugged. Returns the
    assembly order, the indexes of the chosen edges, and the prints that touch nothing built (loose)."""
    left = set(volume)
    order: list[str] = []
    chosen: list[int] = []
    loose: list[str] = []
    while left:
        first = start if start in left and not order else max(left, key=lambda i: (volume[i], i))
        if order:
            loose.append(first)
        order.append(first)
        left.remove(first)
        built = {first}
        while True:
            best = None
            for index, (a, b, glued) in enumerate(edges):
                new = b if a in built and b in left else a if b in built and a in left else None
                if new is None:
                    continue
                rank = (not glued, volume[new], new, volume[a if new == b else b])     # of two hosts, the bigger
                if best is None or rank > best[0]:
                    best = (rank, index, new)
            if best is None:
                break
            chosen.append(best[1])
            order.append(best[2])
            built.add(best[2])
            left.remove(best[2])
    return order, chosen, loose


SMALL_PART = 8.0   # mm: a loose part smaller than this is hard to handle and easy to lose


def kit_summary(report: dict[str, Any]) -> dict[str, Any]:
    """The kit in a few numbers: what is printed, how it joins, and what is still glued, small or painted."""
    prints = report.get("prints") or []
    joints = report.get("joints") or []
    kinds: dict[str, int] = {}
    for j in joints:
        kinds[j["type"]] = kinds.get(j["type"], 0) + 1
    out: dict[str, Any] = {
        "prints": len(prints), "bodies": len(report.get("pieces") or []), "colours": report.get("colors", 0),
        "one_print": report.get("one_print") or {}, "recommended": report.get("recommended", ""),
        "joints": kinds, "cost": report.get("cost") or change_cost(0),
        "glue": [{"part": j["b"], "on": j["a"], "why": j.get("why", "")} for j in joints if j["type"] == "glue"][:12],
        "no_way_in": [j["b"] for j in joints if j["type"] == "check"][:12],
        "small_loose_parts": [p["id"] for p in prints if len(prints) > 1 and max(p["size_mm"]) < SMALL_PART][:12],
        "colour_change_layers": sum(p.get("mixed_layers", 0) for p in prints),
        "painted": list(report.get("painted") or [])[:12],
        "needs_support": [p["id"] for p in prints if p.get("support")][:12],
        "print_list": [{"print": p["id"], "bodies": len(p["pieces"]), "colours": p["color_names"],
                        "size_mm": p["size_mm"]} for p in prints[:12]],
    }
    if len(prints) > 12:
        out["more_prints"] = len(prints) - 12
    if report.get("merged_colors"):
        out["merged_colours"] = report["merged_colors"]
    return out


def one_print_or_kit(one: dict[str, Any], kit_minutes: float, prints: int, possible: bool) -> str:
    """What makes most sense: "one" (nothing to put together) unless its filament changes cost more than the changes
    left in the kit and the handling of its parts, or it cannot be done at all."""
    return "one" if possible and one["minutes"] <= kit_minutes + PART_MIN * (prints - 1) else "kit"


KIT_FROM = 60          # filament changes (about 1.5 hours and 30 g) from which a kit beats the one print


def split_needed(colors: int, slots: int, fits: bool, changes: int = 0) -> bool:
    """A kit is the default when one print cannot do the job, or spends hours on changing filament."""
    return colors > slots or not fits or changes > KIT_FROM


def print_count(report: dict[str, Any]) -> int:
    """How many things the user has to print: the split parts, or else the one print and its moving parts."""
    if report.get("prints"):
        return len(report["prints"])
    if report.get("pieces"):
        return len(report["pieces"])
    together = report.get("together")
    return 1 + len(together["moving"]) if together else 1


def together_lines(t: dict[str, str], moving: list[dict[str, Any]]) -> list[str]:
    """All the assembly the one print needs: mounting what moves."""
    out: list[str] = []
    seen: set[str] = set()
    for m in moving:
        name = " / ".join(m["objects"])
        if m["type"] == "stub":
            out.append(t["add_stub"].format(a=name, host=m.get("host", "")))
        elif m["type"] == "through":
            axle = m.get("axle", "")
            if axle not in seen:
                seen.add(axle)
                out.append(t["axle_in"].format(axle=axle))
            out.append(t["axle_on" if m.get("bored") else "add_axle"].format(a=name, axle=axle))
    return out


def step_lines(t: dict[str, str], piece: str, joints: list[dict[str, Any]], built: set[str], name: dict[str, str],
               moving: dict[str, dict[str, Any]], axles_done: set[str]) -> list[str]:
    """What the guide says for adding one piece. Only the hub of a moving part goes on the axle; nothing that
    moves is ever glued to stay in place."""
    out: list[str] = []
    spin = moving.get(piece)
    parts = [p for p in (spin or {}).get("pieces", ()) if p in name]
    if spin and len(parts) > 1 and spin.get("hub"):                  # rim and tyre first, then the wheel goes on
        if not set(parts) & built:
            return [t["wheel_start"].format(a=name[piece])]
        out += _joint_lines(t, piece, joints, built, name)
        if set(parts) - built - {piece}:
            return out or [t["add_turning"].format(b=name[piece])]
        piece = next((h for h in spin["hub"] if h in name), piece)
        joints = []
    if spin and (piece in spin.get("hub", ()) or not spin.get("hub")):
        if spin["type"] == "through":
            axle = spin.get("axle", "")
            if axle not in axles_done:
                axles_done.add(axle)
                out.append(t["axle_in"].format(axle=axle))
            pressed = spin.get("hub") and not spin.get("bored")
            out.append(t["add_axle" if pressed else "axle_on"].format(a=name[piece], axle=axle))
        elif spin["type"] == "stub":
            out.append(t["add_stub"].format(a=name[piece], host=spin.get("host", "")))
    out += _joint_lines(t, piece, joints, built, name)
    return out or [t["add_turning" if spin else "add_loose"].format(b=name[piece])]


def _joint_lines(t: dict[str, str], piece: str, joints: list[dict[str, Any]], built: set[str],
                 name: dict[str, str]) -> list[str]:
    out = []
    for j in joints:
        if j["type"] == "loose":
            continue
        other = j["a"] if j["b"] == piece else j["b"] if j["a"] == piece else None
        if other is None or other not in built:
            continue
        out.append(t["add_" + j["type"]].format(n=j.get("count", 1), a=name[other], b=name[piece]))
    return out


TEXT: dict[str, dict[str, str]] = {
    "de": {"summary": "{n} Teile · {c} Farben · {x} × {y} × {z} mm", "specs": "{bed} mm · Düse {nozzle} mm · {slots} · {process}",
           "slots_n": "{n} Farben gleichzeitig", "slots_1": "eine Farbe",
           "make": "Was entsteht", "whole_t": "Ganzes Modell", "whole_h": "Alles in einer Datei, als ein Druck.",
           "split_t": "Bausatz", "split_h": "Aufgeteilt nur dort, wo es Farbwechsel spart oder nötig ist.",
           "join_h": "Stecken: mit Zapfen, Taschen und Stiften. Kleben: nur glatte Flächen.", "pins_s": "Stecken", "glue_s": "Kleben",
           "moving_h": "Werden extra gedruckt und so angesteckt, dass sie sich drehen. Tippe ab, was fest bleiben soll.",
           "more": "Weitere Optionen", "merge_t": "Ähnliche Farben zusammenlegen", "merge_h": "Bis die Farbplätze des Druckers reichen.",
           "folder_t": "Speichern in", "choose": "Wählen…", "close": "Schließen", "pick_one": "Wähle das ganze Modell, den Bausatz oder beides.",
           "failed_t": "Der Export hat nicht geklappt.", "stopped": "Abgebrochen.", "other": "Es läuft noch ein anderer Export.",
           "guide_lang": "Sprache der Dateien", "support": "Schalte im Slicer Stützstrukturen ein für: {list}.", "filament": "Filament", "title": "3D-Druck: {name}", "dialog": "3D-Druck-Export", "printer": "Drucker", "custom": "Eigener Drucker",
           "bed": "Bauraum X × Y × Z (mm)", "nozzle": "Düse (mm)", "slots": "Farben gleichzeitig",
           "process": "Verfahren", "whole": "Ganzes Modell als ein Druck", "split": "Als Bausatz zum Stecken: nur aufteilen, wo es Farbwechsel spart oder nötig ist", "merge": "Ähnliche Farben zusammenlegen, bis die Farbplätze des Druckers reichen",
           "join": "Zusammenbau", "pins": "Stecken: Zapfen, Taschen und Stifte mitmodellieren",
           "glue": "Kleben: nur Klebeflächen, keine Zapfen", "moving": "Bewegliche Teile", "none_moving": "Keine erkannt",
           "folder": "Ordner", "start": "Erstellen", "working": "Wird erstellt, das kann einige Minuten dauern…",
           "done": "Fertig: {n} Teile. Anleitung und Dateien liegen in {path}", "failed": "Export fehlgeschlagen: {why}",
           "no_objects": "Im aktiven Dokument ist nichts Sichtbares zum Drucken.", "open": "Ordner öffnen",
           "guide": "Anleitung", "overview": "Übersicht", "contents": "Was gedruckt wird", "print_tips": "Druckhinweise",
           "whole_tip": "Das ganze Modell als ein Druck: {file}, {x} × {y} × {z} mm, {n} Farben.",
           "too_big_whole": "Achtung: Das ganze Modell passt nicht in den Bauraum. Verwende die aufgeteilten Dateien oder skaliere es.",
           "piece": "Teil", "color": "Farbe", "file": "Datei", "plate": "Platte", "size": "Größe (mm)", "count": "Stück",
           "step": "Schritt {n}", "start_with": "Beginne mit {piece} ({color}).",
           "add_dowel": "Stecke {n} Stift(e) in {a} und drücke {b} darauf, bis kein Spalt mehr bleibt.",
           "add_hook": "Hänge {b} in {a} ein; das Teil bringt seinen Halt selbst mit.",
           "add_check": "Setze {b} in {a} ein. Achtung: Es wurde kein gerader Weg hinein gefunden; prüfe vor dem Druck, ob es sich hineinkippen lässt.",
           "add_rest": "Lege {b} auf {a}; es liegt auf und lässt sich wieder abnehmen.",
           "add_tongue": "Drücke {b} mit der Feder in die Nut in {a}.",
           "add_glue": "Klebe {b} an {a}.", "add_peg": "Drücke {b} mit dem Zapfen in {a}; er passt nur in einer Lage und klemmt.",
           "add_pocket": "Drücke {b} in die Tasche in {a}.", "add_seat": "Setze {b} in den Sitz in {a}; die Form hält es.", "add_loose": "Stelle {b} an seinen Platz; es steht frei.",
           "add_axle": "Drücke {a} stramm auf das Ende von {axle}. Die Achse dreht sich mit, das Rad läuft frei. Nicht kleben.",
           "axle_on": "Stecke {a} auf das Ende von {axle}. Nicht kleben: Das Teil muss sich drehen.",
           "wheel_start": "Lege {a} bereit; das Rad wird zuerst für sich zusammengesteckt.",
           "advice_one": "Empfehlung: Drucke alles als einen Druck. Die Farbwechsel kosten weniger als das Zusammenstecken.",
           "advice_kit": "Empfehlung: Drucke den Bausatz und stecke ihn zusammen. Als ein Druck wären es {one} statt {kit} Farbwechsel.",
           "advice_must": "Empfehlung: Drucke den Bausatz. Als ein Druck hat das Modell zu viele Farben für den Drucker oder ist zu groß.",
           "add_turning": "Setze {b} so an seinen Platz, dass es sich drehen kann. Nicht kleben.",
           "axle_in": "Schiebe {axle} durch die Bohrungen; sie soll sich frei drehen.",
           "dry_fit": "Der Bausatz wird gesteckt. Stecke zuerst alles lose zusammen und drücke es erst dann ganz hinein.",
           "add_stub": "Stecke die Steckachse durch {a} in {host}. Sie sitzt stramm, das Teil dreht sich frei. Nicht kleben.",
           "dowels": "Verbindungsstifte", "axles": "Achsen", "lines": "Düse {nozzle} mm: Übliche Profile legen auf der ersten Schicht {first_layer} mm breite Linien, darüber {above} mm. Wo Schrift oder Linien dafür zu schmal sind, schaltet die 3MF variable Linienbreite ein (Wandgenerator Arachne). In den STL-Dateien steht keine Einstellung.", "fine": "Feine Schrift auf der ersten Schicht: {list}. Für saubere Kanten stelle im Slicer für die erste Schicht ein: Linienbreite (Line width, First layer) {line} mm, Geschwindigkeit (First layer speed und First layer infill) 25 mm/s. Das gilt für den ganzen Druck und lässt sich nicht in die 3MF schreiben. Eine glatte Druckplatte gibt schärfere Kanten als eine strukturierte.", "tips_fdm": "Drucke jede Platte mit den angegebenen Farben. Stützstrukturen nur, wo der Slicer sie verlangt. Stifte und Achsen liegend drucken.",
           "tips_resin": "Drucke jede Platte, wasche und härte die Teile, bevor du sie zusammensetzt.",
           "painted": "Zu dünn für einen eigenen Druck, deshalb im Nachbarteil enthalten; am besten bemalen: {list}",
           "warnings": "Bitte beachten", "fit_test": "Tipp: Drucke zuerst ein kleines Teil mit Zapfen oder einen Stift, um die Passung zu prüfen. Klemmt es, Loch vorsichtig aufbohren; ist es locker, im Slicer die Lochkorrektur (X-Y-Kompensation) um 0,05 mm verkleinern.",
           "no_split": "Die Aufteilung wurde nicht gewählt.",
           "kit_title": "Der Bausatz", "kit_line": "{prints} Drucke. {plugged} Verbindungen werden gesteckt.", "kit_glue": "{glue} Teile lassen sich nicht stecken und brauchen Kleber: {list}.",
           "cost": "Farbwechsel: {n}, etwa {g} g Filament und {h} Stunden zusätzlich (grobe Schätzung).", "cost_none": "Keine Farbwechsel während des Drucks.",
           "changes": "Farbwechsel-Schichten", "changes_tip": "Farbwechsel-Schichten: Schichten, in denen der Drucker die Farbe wechselt. Wenige kosten kaum Zeit und Material, viele machen den Druck lang.",
           "tight": "Ein Teil sitzt ohne Spiel in seinem Sitz. Klemmt es, die Kanten leicht anschleifen.",
           "together_title": "Am wenigsten Zusammenbau",
           "together_tip": "Alles Feste als ein Druck: {file}, {x} × {y} × {z} mm, {n} Farben. Die beweglichen Teile druckst du extra und steckst sie nur noch an:",
           "whole_fixed": "Im Gesamtmodell oben sitzen die beweglichen Teile fest, es ist also eher ein Standmodell."},
    "en": {"summary": "{n} parts · {c} colours · {x} × {y} × {z} mm", "specs": "{bed} mm · {nozzle} mm nozzle · {slots} · {process}",
           "slots_n": "{n} colours at once", "slots_1": "one colour",
           "make": "What to make", "whole_t": "Whole model", "whole_h": "Everything in one file, as one print.",
           "split_t": "Kit", "split_h": "Split only where it saves filament changes or has to be.",
           "join_h": "Plug: with pegs, pockets and pins. Glue: plain faces only.", "pins_s": "Plug", "glue_s": "Glue",
           "moving_h": "Printed apart and plugged on so that they turn. Click off what should stay fixed.",
           "more": "More options", "merge_t": "Merge similar colours", "merge_h": "Until the printer's colour slots are enough.",
           "folder_t": "Save to", "choose": "Choose…", "close": "Close", "pick_one": "Choose the whole model, the kit or both.",
           "failed_t": "The export did not work.", "stopped": "Stopped.", "other": "Another export is still running.",
           "guide_lang": "Language of the files", "support": "Turn on supports in the slicer for: {list}.", "filament": "Filament", "title": "3D print: {name}", "dialog": "3D print export", "printer": "Printer", "custom": "Own printer",
           "bed": "Build volume X × Y × Z (mm)", "nozzle": "Nozzle (mm)", "slots": "Colours at once",
           "process": "Process", "whole": "Whole model as one print", "split": "As a kit that plugs together: split only where it saves filament changes or has to be", "merge": "Merge similar colours until the printer's colour slots are enough",
           "join": "Assembly", "pins": "Plug together: model pegs, pockets and pins",
           "glue": "Glue: gluing faces only, no pegs", "moving": "Moving parts", "none_moving": "None found",
           "folder": "Folder", "start": "Create", "working": "Working, this can take a few minutes…",
           "done": "Done: {n} parts. Guide and files are in {path}", "failed": "Export failed: {why}",
           "no_objects": "The active document shows nothing to print.", "open": "Open folder",
           "guide": "Assembly guide", "overview": "Overview", "contents": "What gets printed", "print_tips": "Printing tips",
           "whole_tip": "The whole model as one print: {file}, {x} × {y} × {z} mm, {n} colours.",
           "too_big_whole": "Note: the whole model does not fit the build volume. Use the split files or scale it.",
           "piece": "Part", "color": "Colour", "file": "File", "plate": "Plate", "size": "Size (mm)", "count": "Count",
           "step": "Step {n}", "start_with": "Start with {piece} ({color}).",
           "add_dowel": "Put {n} pin(s) into {a} and press {b} onto them until the gap is closed.",
           "add_hook": "Hook {b} into {a}; the part brings its own hold.",
           "add_check": "Put {b} into {a}. Careful: no straight way in was found; check before printing that it can be tilted in.",
           "add_rest": "Lay {b} on {a}; it rests there and comes off again.",
           "add_tongue": "Press the tongue of {b} into the groove in {a}.",
           "add_glue": "Glue {b} to {a}.", "add_peg": "Press {b} with its peg into {a}; it fits one way only and holds by friction.",
           "add_pocket": "Press {b} into its pocket in {a}.", "add_seat": "Put {b} into its seat in {a}; the shape holds it.", "add_loose": "Put {b} in its place; it stands free.",
           "add_axle": "Press {a} firmly onto the end of {axle}. The axle turns with it, the wheel runs freely. Do not glue.",
           "axle_on": "Put {a} onto the end of {axle}. Do not glue it: it has to turn.",
           "wheel_start": "Take {a}; the wheel is put together on its own first.",
           "advice_one": "Advice: print everything as one print. The filament changes cost less than putting parts together.",
           "advice_kit": "Advice: print the kit and plug it together. As one print it would be {one} filament changes instead of {kit}.",
           "advice_must": "Advice: print the kit. As one print the model has too many colours for the printer or is too big.",
           "add_turning": "Put {b} in its place so that it can turn. Do not glue it.",
           "axle_in": "Slide {axle} through the bores; it should turn freely.",
           "dry_fit": "The kit plugs together. Put everything together loosely first, then press it home.",
           "add_stub": "Push the axle pin through {a} into {host}. It sits tight, the part turns freely. Do not glue.",
           "dowels": "Connector pins", "axles": "Axles", "lines": "{nozzle} mm nozzle: the usual profiles lay lines {first_layer} mm wide on the first layer and {above} mm above. Where letters or lines are too narrow for that, the 3MF switches on variable line width (wall generator Arachne). STL files carry no settings.", "fine": "Fine lettering on the first layer: {list}. For clean edges set in the slicer for the first layer: line width {line} mm, speed and infill speed 25 mm/s. This holds for the whole print and cannot be written into the 3MF. A smooth plate gives sharper edges than a textured one.", "tips_fdm": "Print each plate with the colours given. Use supports only where the slicer asks for them. Print pins and axles lying down.",
           "tips_resin": "Print each plate, wash and cure the parts before you assemble them.",
           "painted": "Too thin for a print of their own, so they are part of the neighbouring piece; best painted: {list}",
           "warnings": "Please note", "fit_test": "Tip: print one small part with a peg, or one pin, first to test the fit. If it binds, carefully drill the hole; if it is loose, reduce the hole compensation (X-Y) in the slicer by 0.05 mm.",
           "no_split": "Splitting was not chosen.",
           "kit_title": "The kit", "kit_line": "{prints} prints. {plugged} joints plug together.", "kit_glue": "{glue} parts cannot be plugged and need glue: {list}.",
           "cost": "Filament changes: {n}, about {g} g of filament and {h} hours extra (a rough estimate).", "cost_none": "No filament changes during the print.",
           "changes": "Colour-change layers", "changes_tip": "Colour-change layers: layers in which the printer changes colour. A few cost little time and material, many make the print long.",
           "tight": "One part sits in its seat without play. If it binds, sand its edges lightly.",
           "together_title": "Least assembly",
           "together_tip": "Everything fixed as one print: {file}, {x} × {y} × {z} mm, {n} colours. Print the moving parts apart and just plug them on:",
           "whole_fixed": "In the whole model above the moving parts are fixed, so it is more of a display model."},
}
