"""Clearance: picture labels never sit on a line or arrow, never on each other, and a word written inside a
shape (the cart in its box) stays inside it with air around it. Many shapes, angles and label lengths."""
import itertools

import board_contract as bc
import board_figures as bf


def _box(it):
    w = bf.est_w(it["text"], it["size"])
    x = it["x"]
    x0 = x - w / 2 if it["align"] == "center" else x if it["align"] == "left" else x - w
    return (x0, it["y"] - 7.0 * it["size"], x0 + w, it["y"] + 1.0 * it["size"])


def _segs(fig):
    for it in fig["items"]:
        if it["t"] in ("line", "arrow"):
            yield it["a"], it["b"]
        elif it["t"] == "poly" and not it.get("tint"):
            pts = it["pts"] + ([it["pts"][0]] if it.get("closed") else [])
            yield from zip(pts, pts[1:])


def _hits(seg, box, pad=2.0):
    (x1, y1), (x2, y2) = seg
    bx0, by0, bx1, by1 = box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad
    for k in range(41):  # sample along the segment
        t = k / 40
        x, y = x1 + (x2 - x1) * t, y1 + (y2 - y1) * t
        if bx0 <= x <= bx1 and by0 <= y <= by1:
            return True
    return False


def _overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _check(fig, name, inner=()):
    labels = [it for it in fig["items"] if it["t"] == "label"]
    boxes = [(_box(it), it) for it in labels]
    for (b, it) in boxes:
        if it["text"] in inner:
            continue
        for seg in _segs(fig):
            assert not _hits(seg, b), f"{name}: label {it['text']!r} sits on a line"
    for (b1, i1), (b2, i2) in itertools.combinations(boxes, 2):
        assert not _overlap(b1, b2), f"{name}: labels {i1['text']!r} and {i2['text']!r} overlap"


def test_force_labels_clear_arrows_and_each_other():
    labels = ["F", "F = 20 N", "friction = 12 N", "N = 49 N", "mg = 49 N", "T"]
    for incline, angs in ((0, (0, 90, 270)), (0, (0, 90, 180, 270)), (0, (30, 150, 270)), (25, (90, 270, 205))):
        for i, ls in enumerate(itertools.permutations(labels, len(angs))):
            if i > 12:
                break
            v = {"type": "forces", "object": "cart, m = 5 kg", "incline_deg": incline,
                 "forces": [{"label": l, "angle_deg": a, "size": 1} for l, a in zip(ls, angs)]}
            _check(bc.repair_visual(v, "forces on a cart", {}), f"forces {angs} {ls}", inner=("cart",))


def test_word_in_a_shape_stays_inside_with_air():
    for name in ("cart", "box", "block", "crate"):
        fig = bc.repair_visual({"type": "forces", "object": name + ", m = 2 kg", "incline_deg": 0,
                                "forces": [{"label": "F = 8 N", "angle_deg": 0, "size": 1}]}, "push", {})
        lab = next(it for it in fig["items"] if it["t"] == "label" and it["text"] == name)
        poly = next(it for it in fig["items"] if it["t"] == "poly" and it.get("tint"))
        xs, ys = [p[0] for p in poly["pts"]], [p[1] for p in poly["pts"]]
        b = _box(lab)
        assert b[0] >= min(xs) + 8 and b[2] <= max(xs) - 8, f"{name}: word touches the sides of its box"
        assert b[1] >= min(ys) + 6 and b[3] <= max(ys) - 6, f"{name}: word touches the top or bottom of its box"


def test_triangle_side_labels_clear_edges():
    for shape in ("right_triangle", "triangle"):
        for sides in (["a", "b", "c"], ["a = 3", "b = 4", "c = ?"], ["3 cm", "4 cm", "hyp = 5 cm"], ["leg = 12", "leg = 5", "c = 13"]):
            fig = bc.repair_visual({"type": "geometry", "shape": shape, "sides": sides, "vertices": [], "angles": [], "n_sides": 3}, "triangle", {})
            _check(fig, f"{shape} {sides}")
