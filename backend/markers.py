"""Markers on a plant (v0.16): a point, a circle, a rectangle or a hand-drawn outline (for instance one leaf), and what
the plant looks like inside it - area, reflectance of every band, every index (mean and SD of the pixels).

A marker is stored with the plant's record, in pixels of the plant's own picture (the cut-out at native size, which is
also the grid of its band cut-outs):
    point     x, y                 the pixel and the ring around it (3 x 3 = 9 pixels)
    circle    x, y, r              centre and radius
    rect      x, y, w, h           centre, width, height
    polygon   points [[x, y] ...]  corners in order
plus id, name (markers with the same name on different plants are meant to be compared), kind ('region' | 'leaf').
Only the plant's own pixels inside the shape count: the black cloth inside a circle is left out, and so is a
neighbour's leaf. The shape's own size is kept beside it, so the same size can be placed on another plant.
PlantCV has the same idea as roi.circle / roi.rectangle / roi.custom; they are drawn here with OpenCV because those
functions need PlantCV's global image state.
"""
import math

import cv2
import numpy as np

import indices
import spectral
import store

SHAPES = ("point", "circle", "rect", "polygon")
KINDS = ("region", "leaf")
MAX_MARKERS = 80
VERSION = 2


def clean(m, w, h):
    """A marker as it is stored (ValueError when it makes no sense). Geometry is kept to 0.1 px."""
    shape = m.get("shape")
    if shape not in SHAPES:
        raise ValueError("標記的形狀要是 point、circle、rect 或 polygon")
    name = str(m.get("name") or "").strip()[:40]
    if not name:
        raise ValueError("標記要有名稱")
    out = dict(id=str(m.get("id") or "")[:24], name=name, shape=shape, kind=m.get("kind") if m.get("kind") in KINDS else "region")
    f = lambda v: round(float(v), 1)
    try:
        if shape == "polygon":
            pts = [[f(p[0]), f(p[1])] for p in (m.get("points") or [])]
            if not (3 <= len(pts) <= 400):
                raise ValueError("外框要有 3 到 400 個角")
            out["points"] = pts
            nums = [v for p in pts for v in p]
        else:
            out.update(x=f(m["x"]), y=f(m["y"]))
            if shape == "circle":
                out["r"] = f(m["r"])
                if not (1 <= out["r"] <= 4 * max(w, h)):
                    raise ValueError("圓的半徑太小或太大")
            if shape == "rect":
                out.update(w=f(m["w"]), h=f(m["h"]))
                if not (1 <= out["w"] <= 4 * w and 1 <= out["h"] <= 4 * h):
                    raise ValueError("方框的寬高太小或太大")
            nums = [v for v in out.values() if isinstance(v, float)]
    except (KeyError, TypeError, IndexError):
        raise ValueError("標記少了座標或大小")
    if not np.isfinite(nums).all():
        raise ValueError("標記的座標不是數字")
    return out


def shape_mask(m, w, h):
    """bool picture (h, w) of the pixels inside the marker. A pixel is inside when its centre is."""
    if m["shape"] == "polygon":
        out = np.zeros((h, w), np.uint8)
        cv2.fillPoly(out, [np.round(np.array(m["points"], np.float64) - 0.5).astype(np.int32)], 1)
        return out > 0
    yy, xx = np.ogrid[:h, :w]
    cx, cy = m["x"] - 0.5, m["y"] - 0.5                      # x, y are positions on the picture; pixel k covers k .. k+1
    if m["shape"] == "rect":
        dx, dy = xx - cx, yy - cy                             # half-open, so a 40 x 20 box holds 800 pixels wherever it sits
        return (dx >= -m["w"] / 2) & (dx < m["w"] / 2) & (dy >= -m["h"] / 2) & (dy < m["h"] / 2)
    r = 1.5 if m["shape"] == "point" else m["r"]
    return (xx - cx) ** 2 + (yy - cy) ** 2 <= r * r


def shape_size(m):
    """Size of the shape itself: dict(area_shape_px, and r | w, h | n_points) - what 'the same size' means."""
    if m["shape"] == "point":
        return dict(area_shape_px=9.0)
    if m["shape"] == "circle":
        return dict(area_shape_px=round(math.pi * m["r"] ** 2, 1), r=m["r"])
    if m["shape"] == "rect":
        return dict(area_shape_px=round(m["w"] * m["h"], 1), w=m["w"], h=m["h"])
    p = np.array(m["points"])
    x, y = p[:, 0], p[:, 1]
    return dict(area_shape_px=round(float(abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))) / 2), 1), n_points=len(p))


def plant_mask(eid, rec):
    """The pixels the app counts as this plant (the included regions of step 2), or None when it has no outline."""
    f = store.img_path(eid, rec["id"], "regions.png")
    if not f.exists() or not rec.get("regions"):
        return None
    regions = cv2.imread(str(f), cv2.IMREAD_UNCHANGED)
    return store.included_mask(regions.astype(np.int32), rec["regions"]) if regions is not None else None


def size_of(eid, rec):
    """[w, h] of the plant's picture, the grid markers are drawn on. (An image record keeps its size as [h, w].)"""
    h, w = rec["size"][:2]
    return [int(w), int(h)]


def measure(m, plant, crop=None, dropped=()):
    """Numbers of one marker. plant = bool mask of the plant; crop = its band cut-outs (same grid) or None.
        px            the plant's pixels inside the shape (the marker's area on the plant)
        cover         px / pixels of the shape that lie on the picture: 1 = the shape is all plant
        n_px          pixels used for reflectance (inside the plant's band cut-out, without the plant's one-pixel rim)
        values        {refl_<nm>: mean %, <index>: mean}; sd: the same keys, SD of the pixels
    An index is computed for every pixel first and then averaged, as for the whole plant."""
    h, w = plant.shape
    inside = shape_mask(m, w, h)
    on = inside & plant
    out = dict(shape_size(m), px=int(on.sum()), cover=round(float(on.sum() / max(1, inside.sum())), 3), n_px=0, values={}, sd={})
    if crop is None or crop["mask"].shape != plant.shape:
        return out
    use = on & (crop["mask"] > 0)
    n = int(use.sum())
    out["n_px"] = n
    if not n:
        return out
    R, spread = {}, {}
    for j, nm in enumerate(int(x) for x in crop["nm"]):
        if nm in dropped:                                     # over-exposed for this plant: left out, as for the plant itself
            continue
        R[nm] = crop["data"][..., j][use].astype(np.float32) / spectral.UNIT
        out["values"][spectral.band_key(nm)] = round(float(R[nm].mean()) * 100, 3)
        out["sd"][spectral.band_key(nm)] = round(float(R[nm].std()) * 100, 3)
    with np.errstate(all="ignore"):
        idx, _ = indices.compute(R, sorted(R), spread)
    out["values"].update(idx)
    out["sd"].update({k: v[1] for k, v in spread.items() if k in idx})
    return out


def _sig(rec):
    return [VERSION, rec.get("rev"), (rec.get("spectral") or {}).get("index_sig"), (rec.get("spectral") or {}).get("bands_sig")]


def _measure_all(eid, rec, marks):
    plant = plant_mask(eid, rec)
    if plant is None:
        raise ValueError("這一株還沒有圈選結果，不能放標記")
    crop = spectral.load_crop(eid, rec["id"]) if rec.get("spectral") else None
    if crop is not None:                                      # as for the whole plant: its one-pixel rim (mixed with cloth) is left out
        crop = dict(crop, mask=spectral.core(crop["mask"])[0])
    dropped = set((rec.get("spectral") or {}).get("dropped_bands") or [])
    return [dict(m, stats=measure(m, plant, crop, dropped)) for m in marks]


def get(eid, iid):
    """The plant's markers with their numbers (measured again when the outline or the index formulas changed)."""
    with store.lock(eid):
        rec = store.load_img(eid, iid)
        marks = rec.get("markers") or []
        if marks and rec.get("markers_sig") != _sig(rec):
            rec["markers"] = marks = _measure_all(eid, rec, [{k: v for k, v in m.items() if k != "stats"} for m in marks])
            rec["markers_sig"] = _sig(rec)
            store.save_img(eid, rec)
        return marks


def put(eid, iid, marks):
    """Replace the plant's markers. Returns them with their numbers."""
    with store.lock(eid):
        rec = store.load_img(eid, iid)
        w, h = size_of(eid, rec)
        if len(marks) > MAX_MARKERS:
            raise ValueError(f"一株最多 {MAX_MARKERS} 個標記")
        out, used = [], set()
        given = {str(x.get("id")) for x in marks if x.get("id")}
        for m in marks:
            c = clean(m, w, h)
            if not c["id"] or c["id"] in used:
                c["id"] = next(f"m{k}" for k in range(1, 10 * MAX_MARKERS) if f"m{k}" not in used and f"m{k}" not in given)
            used.add(c["id"])
            out.append(c)
        rec["markers"] = _measure_all(eid, rec, out) if out else []
        rec["markers_sig"] = _sig(rec)
        rec.setdefault("edits", []).append(dict(t=store.now(), action="markers", n=len(out)))
        store.save_img(eid, rec)
        return rec["markers"]


def table(eid, ppc=None):
    """Every marker of the experiment, one row each: the plant it is on, its name, size and numbers."""
    rows = []
    for rec in store.list_imgs(eid):
        if not rec.get("markers"):
            continue
        meta = store.image_meta(rec)
        for m in get(eid, rec["id"]):
            s = m["stats"]
            row = dict(image_id=rec["id"], filename=rec["filename"], condition=rec.get("condition"), batch=meta.get("batch"), date=meta.get("date"),
                       light=meta.get("light"), plant_no=meta.get("plant"), excluded=bool(rec.get("excluded")),
                       marker_id=m["id"], name=m["name"], kind=m["kind"], shape=m["shape"], x=m.get("x"), y=m.get("y"),
                       r=m.get("r"), w=m.get("w"), h=m.get("h"), n_points=s.get("n_points"),
                       area_shape_px=s["area_shape_px"], area_px=s["px"], cover=s["cover"], n_px=s["n_px"])
            if ppc:
                row["area_cm2"] = round(s["px"] / ppc ** 2, 4)
                row["area_shape_cm2"] = round(s["area_shape_px"] / ppc ** 2, 4)
            row["values"], row["sd"] = s["values"], s["sd"]
            rows.append(row)
    return rows


def size_text(m):
    if m["shape"] == "circle":
        return f"圓 r={m['r']:g}"
    if m["shape"] == "rect":
        return f"方框 {m['w']:g}×{m['h']:g}"
    if m["shape"] == "point":
        return "點"
    return f"外框 {len(m['points'])} 角"


def templates(eid):
    """Sizes already used in the experiment, to place again on another plant: one per (name, shape, size), with the
    number of plants it is on. Polygons carry their corners relative to their centroid."""
    seen = {}
    for rec in store.list_imgs(eid):
        for m in rec.get("markers") or []:
            if m["shape"] == "point":
                continue
            key = (m["name"], m["shape"], m.get("r"), m.get("w"), m.get("h"), str(m.get("points")) if m["shape"] == "polygon" else None)
            t = seen.get(key)
            if t is None:
                t = seen[key] = dict(name=m["name"], kind=m["kind"], shape=m["shape"], size=size_text(m), plants=0,
                                     **{k: m[k] for k in ("r", "w", "h") if k in m})
                if m["shape"] == "polygon":
                    p = np.array(m["points"])
                    t["points"] = np.round(p - p.mean(axis=0), 1).tolist()
            t["plants"] += 1
    return sorted(seen.values(), key=lambda t: (t["name"], t["shape"], t["size"]))


def summary(rows, key):
    """Per marker name and condition: n, mean, SD of one value over the markers; and whether the name always has the
    same size (outlines and points have no fixed size). rows = table()."""
    by = {}
    for r in rows:
        if not r["excluded"]:
            by.setdefault(r["name"], []).append(r)
    out = []
    for name, rs in sorted(by.items()):
        sizes = sorted({(r["shape"], r["r"], r["w"], r["h"]) for r in rs if r["shape"] in ("circle", "rect")}, key=str)
        groups = {}
        for r in rs:
            v = r.get(key) if key in ("area_px", "area_cm2") else r["values"].get(key)
            if v is not None:
                groups.setdefault(r["condition"] or "未分組", []).append(float(v))
        out.append(dict(name=name, n=len(rs), kinds=sorted({r["kind"] for r in rs}), shapes=sorted({r["shape"] for r in rs}),
                        same_size=len(sizes) <= 1, sizes=[size_text(dict(shape=s[0], r=s[1], w=s[2], h=s[3])) for s in sizes],
                        groups=[dict(condition=c, n=len(v), mean=round(float(np.mean(v)), 5), sd=round(float(np.std(v, ddof=1)), 5) if len(v) > 1 else None)
                                for c, v in sorted(groups.items())]))
    return out
