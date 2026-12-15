"""Raw frames of an experiment (one photo, several plants) and the cut-outs made from them.

data/experiments/<eid>/frames/<fid>.{json, orig.<ext>, view.jpg, overlay.jpg, labels.png}

A frame record keeps the photo, where it came from (date / time from the file name; batch, light and plant numbers
from the lab database when it knows that capture time, otherwise typed by the user), the seeds (one or more points
per plant), the parameters, and the result of the last assignment. `cut` adds one RGBA cut-out per plant to the
experiment as an ordinary single-plant image (store.add_image, trust_mask=True), with meta that points back to the
frame: frame_id, frame_file, frame_bbox (position of the cut-out in the photo), frame_touches, frame_contacts.
Cutting a frame again replaces the cut-outs made from it before (their review marks and labels go with them).
"""
import hashlib
import json
import re
from pathlib import Path

import cv2
import numpy as np

import library
import naming
import planttypes
import seg_frame
import spectral
import store

_STAMP = re.compile(r"(\d{4})-(\d{2})-(\d{2})[_T ](\d{2})-(\d{2})-(\d{2})")
MAX_SEEDS = 200


def _dir(eid):
    d = store.exp_dir(eid) / "frames"
    d.mkdir(exist_ok=True)
    return d


def path(eid, fid, kind):
    return _dir(eid) / f"{store._safe_id(fid)}.{kind}"


def load(eid, fid):
    f = path(eid, fid, "json")
    if not f.exists():
        raise KeyError(fid)
    return json.loads(f.read_text())


def _save(eid, rec):
    store._write_json(path(eid, rec["id"], "json"), rec)


def list_frames(eid):
    return [json.loads(f.read_text()) for f in sorted(_dir(eid).glob("*.json"))]


def summary(rec, eid=None):
    res = rec.get("result") or {}
    cut = rec.get("cut")
    if cut and eid:                  # cut-outs that were deleted from the experiment afterwards do not count
        cut = dict(cut, images={k: i for k, i in cut["images"].items() if store.img_path(eid, i, "json").exists()})
    return dict(id=rec["id"], filename=rec["filename"], relpath=rec["relpath"], size=rec["size"], rev=rec["rev"],
                meta=rec["meta"], error=rec.get("error"), hold=bool(rec.get("hold")), seeds_auto=bool(rec.get("seeds_auto")),
                composed=rec.get("composed") or None,
                n_regions=len(rec.get("regions") or []), n_bands=spectral.band_count(eid, rec["relpath"])[0] if eid else 0, bands_deleted=spectral.band_count(eid, rec["relpath"])[1] if eid else False,
                plants=[p["plant"] for p in res.get("plants", []) if p["area"]],
                n_contacts=len(res.get("contacts", [])), unassigned_px=res.get("unassigned_px", 0),
                cut=None if not cut else dict(at=cut["at"], n=len(cut["images"]), stale=cut["rev"] != rec["rev"]))


def original_file(eid, rec):
    return path(eid, rec["id"], "orig." + rec["ext"])


def read_bgr(eid, rec):
    img = store.read_image(original_file(eid, rec))
    return np.ascontiguousarray(img[..., :3])


def guess_meta(filename, relpath):
    """date / time from a capture stamp in the file name; batch, light and plant numbers from the lab database."""
    meta = dict(batch=None, date=None, time=None, light=None, start_number=1, n_expected=None, source="name")
    m = _STAMP.search(Path(filename).name) or _STAMP.search(relpath or "")
    if m:
        meta["date"] = f"{m[1]}-{m[2]}-{m[3]}"
        meta["time"] = f"{m[4]}:{m[5]}:{m[6]}"
    named = naming.parse_path(relpath or filename)
    for k in ("batch", "light"):
        if named.get(k):
            meta[k] = named[k]
    meta["date"] = meta["date"] or named.get("date")
    hit = library.frame_lookup(meta["date"], meta["time"])
    if hit:
        meta.update(batch=hit["batch"], light=hit["light"], start_number=min(hit["plants"]),
                    n_expected=len(hit["plants"]), source="database")
    return meta


def _number(points, start, how=None):
    """Plant numbers in the chosen order (seg_frame.ORDERS), starting at `start`."""
    order = seg_frame.reading_order(points, how or seg_frame.DEFAULT_ORDER)
    out = [0] * len(points)
    for rank, i in enumerate(order):
        out[i] = start + rank
    return out


def _run(eid, rec, bgr=None, auto=False):
    """(Re)assign the plant pixels with the record's seeds (auto=True: propose the seeds first) and redraw."""
    bgr = read_bgr(eid, rec) if bgr is None else bgr
    params = dict(seg_frame.DEFAULTS, **planttypes.frame_params(store.load_exp(eid)))        # the experiment's plant type, then the frame's own settings
    params.update(rec.get("params", {}))
    try:
        mask = seg_frame.plant_pixels(bgr, params)
        if auto:
            start = int(rec["meta"].get("start_number") or 1)
            pts = seg_frame.propose_seeds(mask, params["n_plants"], params)
            rec["seeds"] = [dict(x=x, y=y, plant=n) for (x, y), n in zip(pts, _number(pts, start, rec["meta"].get("order")))]
            rec["seeds_auto"] = True
        labels, info = seg_frame.assign(bgr, mask, rec["seeds"], params, rec.get("regions"))
        rec.update(result=info, used_params=params, error=None)
        cv2.imwrite(str(path(eid, rec["id"], "labels.png")), labels)
        cv2.imwrite(str(path(eid, rec["id"], "overlay.jpg")), seg_frame.draw_overlay(bgr, mask, labels), [cv2.IMWRITE_JPEG_QUALITY, 85])
        path(eid, rec["id"], "thumb.jpg").unlink(missing_ok=True)          # redrawn on request (ensure_thumb)
    except Exception as ex:
        rec.update(error=f"{type(ex).__name__}: {ex}", result=None)
    rec["rev"] = rec.get("rev", 0) + 1
    _save(eid, rec)
    return rec


def ensure_thumb(eid, rec):
    """Small overlay with the plant numbers on it, for the overview grid."""
    p = path(eid, rec["id"], "thumb.jpg")
    if not p.exists():
        ov = cv2.imread(str(path(eid, rec["id"], "overlay.jpg")), cv2.IMREAD_COLOR)
        if ov is None:
            return p
        f = 520 / ov.shape[1]
        th = cv2.resize(ov, (520, int(round(ov.shape[0] * f))), interpolation=cv2.INTER_AREA)
        g = 520 / rec["size"][0]
        for pl in (rec.get("result") or {}).get("plants", []):
            if pl["area"]:
                t = str(pl["plant"])
                (tw, thh), _ = cv2.getTextSize(t, cv2.FONT_HERSHEY_SIMPLEX, 0.8, 2)
                org = (int(pl["cx"] * g - tw / 2), int(pl["cy"] * g + thh / 2))
                cv2.putText(th, t, org, cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 5, cv2.LINE_AA)
                cv2.putText(th, t, org, cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2, cv2.LINE_AA)
        cv2.imwrite(str(p), th, [cv2.IMWRITE_JPEG_QUALITY, 80])
    return p


def get_layout(e):
    """The experiment's arrangement: plants per photo (0 = automatic) and numbering order. Used for new uploads."""
    lay = e.get("frame_layout") or {}
    return dict(n_plants=int(lay.get("n_plants") or 0), order=lay.get("order") if lay.get("order") in seg_frame.ORDERS else seg_frame.DEFAULT_ORDER)


def set_layout(eid, n_plants, order, apply="uncut"):
    """Save the arrangement for the experiment and apply it to its frames: apply = 'none' | 'uncut' (frames not cut yet
    or changed since) | 'all'. A frame whose seeds a person edited (or with hand-drawn regions) keeps its seeds and is
    only renumbered; the others get new automatic seeds. The plant count from the lab database wins over n_plants = 0."""
    if order not in seg_frame.ORDERS:
        raise ValueError("不認得的編號順序")
    if not (0 <= int(n_plants) <= 60):
        raise ValueError("株數要在 0–60 之間")
    if apply not in ("none", "uncut", "all"):
        raise ValueError("apply 要是 none / uncut / all")
    with store.lock(eid):
        e = store.load_exp(eid)
        e["frame_layout"] = dict(n_plants=int(n_plants), order=order, set_at=store.now())
        store.save_exp(e)
        out = []
        for rec in list_frames(eid) if apply != "none" else []:
            cut = rec.get("cut")
            if apply == "uncut" and cut and cut["rev"] == rec["rev"]:
                continue
            if rec.get("error") and not rec.get("size"):
                continue
            n = int(n_plants) or int(rec["meta"].get("n_expected") or 0)
            rec["meta"]["order"] = order
            rec.setdefault("params", {})["n_plants"] = n
            _save(eid, rec)
            edited = not rec.get("seeds_auto") or bool(rec.get("regions"))
            out.append(summary(update(eid, rec["id"], renumber=edited, auto=not edited), eid))
        return dict(layout=get_layout(e), changed=out)


def add(eid, filename, data, relpath=None, composed=None):
    """composed = dict(r, g, b) when the photo was put together from band photos (compose_missing), else None."""
    sha1 = hashlib.sha1(data).hexdigest()
    with store.lock(eid):
        for r in list_frames(eid):
            if r["sha1"] == sha1:
                return dict(r, duplicate=True)
        if not composed:                          # the instrument's own colour photo arrived after one was composed for that capture
            rel_new = (relpath or "").replace("\\", "/").strip("/") or Path(filename).name
            for r in list_frames(eid):
                if r.get("composed") and not r.get("cut") and spectral.capture_of(r["relpath"]) == spectral.capture_of(rel_new):
                    for f in _dir(eid).glob(f"{store._safe_id(r['id'])}.*"):
                        f.unlink()
        e = store.load_exp(eid)
        fid = f"f{e.get('next_frame', 1):04d}"
        e["next_frame"] = e.get("next_frame", 1) + 1
        store.save_exp(e)
        ext = (Path(filename).suffix.lower().lstrip(".") or "img")[:5]
        rel = (relpath or "").replace("\\", "/").strip("/") or Path(filename).name
        rec = dict(id=fid, filename=Path(filename).name, relpath=rel, ext=ext, sha1=sha1, added=store.now(),
                   meta=guess_meta(filename, rel), params={}, seeds=[], regions=[], seeds_auto=True, rev=0, cut=None, edits=[])
        if composed:
            rec["composed"] = dict(composed)
        path(eid, fid, "orig." + ext).write_bytes(data)
        try:
            bgr = read_bgr(eid, rec)
        except Exception as ex:
            path(eid, fid, "orig." + ext).unlink(missing_ok=True)
            raise ValueError(f"無法讀取圖片 / cannot read image: {ex}")
        h, w = bgr.shape[:2]
        rec["size"] = [w, h]
        f = min(1.0, 1600 / max(h, w))
        view = cv2.resize(bgr, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else bgr
        cv2.imwrite(str(path(eid, fid, "view.jpg")), view, [cv2.IMWRITE_JPEG_QUALITY, 85])
        lay = get_layout(e)
        rec["meta"]["order"] = lay["order"]
        n = lay["n_plants"] or rec["meta"].get("n_expected")
        if n:
            rec["params"]["n_plants"] = int(n)
        return _run(eid, rec, bgr, auto=True)


def compose_missing(eid):
    """Captures that came with band photos but without a colour photo (the instrument does not always save one): put a
    colour photo together from three bands (spectral.compose_colour) and add it as a frame, marked `composed`.
    Returns dict(made=[frame ids], short=[captures without the three bands])."""
    root = store.exp_dir(eid) / "bands"
    made, short = [], []
    if not root.exists():
        return dict(made=made, short=short)
    with store.lock(eid):
        have = {spectral.band_dir(eid, r["relpath"]).name for r in list_frames(eid)}
        todo = [(json.loads(f.read_text()), f.parent) for f in root.glob("*/info.json") if f.parent.name not in have]
        for info, d in sorted(todo, key=lambda t: (t[0].get("folder") or "", t[0]["capture"])):          # in capture order, like an upload
            if info.get("frames_deleted"):
                continue
            bgr = spectral.compose_colour(d, info)
            if bgr is None:
                short.append(info["capture"])
                continue
            name = f"{info['capture']}__Color.png"
            rec = add(eid, name, cv2.imencode(".png", bgr)[1].tobytes(), f"{info['folder']}/{name}" if info.get("folder") else name,
                      composed={k: int(v) for k, v in spectral.COLOUR_BANDS.items()})
            made.append(rec["id"])
    return dict(made=made, short=short)


def retype(eid):
    """The experiment's plant type changed: find the plants again in the photos nobody has worked on (not cut, or
    changed since the cut; seeds still the automatic ones; no hand-drawn regions). Returns the number of photos redone."""
    n = 0
    with store.lock(eid):
        for rec in list_frames(eid):
            cut_ = rec.get("cut")
            if (cut_ and cut_["rev"] == rec["rev"]) or not rec.get("seeds_auto") or rec.get("regions") or not rec.get("size"):
                continue
            update(eid, rec["id"], auto=True)
            n += 1
    return n


def restress(eid):
    """The experiment's stress option was switched: find the plant pixels of every photo again with the new rule. The
    seeds, hand-drawn regions and plant numbers stay as they are. A photo in which no pixel moved keeps its revision,
    so its cut-outs stay valid; the others show as "changed since the cut" and are cut again by the user.
    Returns dict(frames=n looked at, changed=n whose plants changed, recut=n of those that had cut-outs)."""
    n = changed = recut = 0
    with store.lock(eid):
        for rec in list_frames(eid):
            if not rec.get("size") or not rec.get("result"):
                continue
            f = path(eid, rec["id"], "labels.png")
            old = cv2.imread(str(f), cv2.IMREAD_UNCHANGED) if f.exists() else None
            rev, cut_ = rec.get("rev", 0), rec.get("cut")
            rec = _run(eid, rec)
            n += 1
            new = cv2.imread(str(f), cv2.IMREAD_UNCHANGED) if not rec.get("error") else None
            if old is not None and new is not None and old.shape == new.shape and np.array_equal(old, new):
                rec["rev"] = rev
                _save(eid, rec)
            else:
                changed += 1
                recut += bool(cut_ and cut_["rev"] == rev)
    return dict(frames=n, changed=changed, recut=recut)


def _clean_seeds(seeds, w, h):
    if len(seeds) > MAX_SEEDS:
        raise ValueError(f"中心點太多（上限 {MAX_SEEDS}）")
    out = []
    for k, s in enumerate(seeds, 1):
        try:
            x, y, plant = float(s["x"]), float(s["y"]), int(s["plant"])
        except (KeyError, TypeError, ValueError):
            raise ValueError(f"第 {k} 個中心點資料不完整")
        if not (0 <= x < w and 0 <= y < h):
            raise ValueError(f"第 {k} 個中心點在照片外面")
        if not (0 <= plant <= 250):
            raise ValueError("株號要在 1–250 之間（0 = 不是植株）")
        out.append(dict(x=int(round(x)), y=int(round(y)), plant=plant))
    return out


def _clean_regions(regions, w, h):
    if len(regions) > 60:
        raise ValueError("手動圈選太多（上限 60 個）")
    out = []
    for k, r in enumerate(regions, 1):
        try:
            plant = int(r["plant"])
            pts = [[int(round(float(x))), int(round(float(y)))] for x, y in r["points"]]
        except (KeyError, TypeError, ValueError):
            raise ValueError(f"第 {k} 個手動圈選資料不完整")
        if not (3 <= len(pts) <= 400):
            raise ValueError(f"第 {k} 個手動圈選要有 3–400 個點")
        if not (0 <= plant <= 250):
            raise ValueError("株號要在 1–250 之間（0 = 不是植株）")
        out.append(dict(plant=plant, points=[[min(max(x, 0), w - 1), min(max(y, 0), h - 1)] for x, y in pts]))
    return out


def update(eid, fid, seeds=None, params=None, meta=None, auto=False, renumber=False, regions=None, hold=None):
    """seeds: replace the seeds. params: threshold, n_plants, ... meta: batch, date, light, start_number.
    auto: propose the seeds again. renumber: number the plants in reading order from meta.start_number.
    regions: replace the hand-drawn polygons [dict(plant, points)]."""
    with store.lock(eid):
        rec = load(eid, fid)
        w, h = rec["size"]
        numbers_changed = False                   # start number or numbering order changed: the labels must be redrawn
        if hold is not None:                      # "has a problem, do not cut yet": skipped by cut-all; nothing is recomputed
            rec["hold"] = bool(hold)
            if seeds is None and params is None and not meta and not auto and not renumber and regions is None:
                _save(eid, rec)
                return rec
        if meta and "order" in meta:              # numbering order of this photo; the plants are renumbered right away
            if meta["order"] not in seg_frame.ORDERS:
                raise ValueError("不認得的編號順序")
            if meta["order"] != rec["meta"].get("order"):
                rec["meta"]["order"] = meta["order"]
                renumber = renumber or not auto
                numbers_changed = True
        if meta:
            old_start = int(rec["meta"].get("start_number") or 1)
            for k in ("batch", "date", "time", "light"):
                if k in meta:
                    v = (str(meta[k]).strip() if meta[k] is not None else "") or None
                    if v and not re.fullmatch(r"[\w .:+-]{1,40}", v):
                        raise ValueError(f"{k} 只能用字母、數字、空白和 . : + - _")
                    rec["meta"][k] = v
            if "start_number" in meta:
                n = int(meta["start_number"])
                if not (1 <= n <= 200):
                    raise ValueError("起始株號要在 1–200 之間")
                rec["meta"]["start_number"] = n
                numbers_changed = numbers_changed or n != old_start
                if not (auto or renumber or seeds is not None):          # keep the user's seeds, shift their numbers
                    for s in rec["seeds"] + rec.get("regions", []):
                        if s["plant"] > 0:
                            s["plant"] = min(250, max(1, s["plant"] + n - old_start))
            if set(meta) & {"batch", "date", "time", "light", "start_number"}:
                rec["meta"]["source"] = "manual" if rec["meta"].get("source") != "database" else "database, edited"
        if params is not None:
            clean = {}
            for k, v in params.items():
                if k in seg_frame.DEFAULTS and isinstance(v, (int, float)) and not isinstance(v, bool):
                    clean[k] = v
            p = dict(rec.get("params", {}), **clean)
            if not (0 <= p.get("threshold", 115) <= 255) or not (0 <= p.get("n_plants", 0) <= 60):
                raise ValueError("閾值要在 0–255、株數要在 0–60 之間")
            if not (0.2 <= p.get("work_scale", 0.5) <= 1):
                raise ValueError("work_scale 要在 0.2–1 之間")
            rec["params"] = p
        if seeds is not None:
            rec["seeds"] = _clean_seeds(seeds, w, h)
            rec["seeds_auto"] = False
        if regions is not None:
            rec["regions"] = _clean_regions(regions, w, h)
        if renumber and not auto:
            plants = sorted({s["plant"] for s in rec["seeds"] if s["plant"] > 0})
            first = [next(s for s in rec["seeds"] if s["plant"] == p) for p in plants]
            new = dict(zip(plants, _number([(s["x"], s["y"]) for s in first], int(rec["meta"].get("start_number") or 1), rec["meta"].get("order"))))
            for s in rec["seeds"] + rec.get("regions", []):
                if s["plant"] in new:
                    s["plant"] = new[s["plant"]]
        rec["edits"].append(dict(t=store.now(), action="auto_seeds" if auto else "update",
                                 n_seeds=len(rec["seeds"]), n_regions=len(rec.get("regions", [])), params=rec.get("params")))
        rec["edits"] = rec["edits"][-200:]
        if seeds is None and params is None and regions is None and not (auto or renumber or numbers_changed):
            # only batch / date / light changed: no pixel moves, so nothing is recomputed. rev still goes up, which
            # marks cut-outs made before as out of date (their folder and group label come from these fields).
            rec["rev"] = rec.get("rev", 0) + 1
            _save(eid, rec)
            return rec
        return _run(eid, rec, auto=auto)


def set_meta_many(eid, ids, batch=None, date=None, light=None, numbering="keep", start_number=1):
    """The same batch / date / light for many frames at once (the overview's "fill in once").
    batch, date, light: None or "" = leave that field as it is on each frame.
    numbering: "keep" = plant numbers stay as they are | "continue" = the chosen frames that end up with the same
    batch + date + light are numbered one after the other in capture order (date, time, path): the first starts at
    start_number, the next goes on where the one before ended (4 plants -> 1-4, then 5-8, ...).
    Returns dict(changed=[frame summaries], unchanged=n). Frames that already have these values are not touched,
    so their cut-outs do not become out of date."""
    if numbering not in ("keep", "continue"):
        raise ValueError("numbering 要是 keep / continue")
    fields = {k: v.strip() for k, v in (("batch", batch), ("date", date), ("light", light)) if v is not None and str(v).strip()}
    if not fields and numbering == "keep":
        raise ValueError("沒有要改的內容：至少填一個欄位，或勾選株號接續")
    if not ids:
        raise ValueError("沒有選取照片")
    if not (1 <= int(start_number) <= 200):
        raise ValueError("起始株號要在 1–200 之間")
    with store.lock(eid):
        recs = [load(eid, i) for i in dict.fromkeys(ids)]            # KeyError = unknown frame
        recs.sort(key=lambda r: (r["meta"].get("date") or "", r["meta"].get("time") or "", r["relpath"]))
        nxt, changed, same = {}, [], 0
        for rec in recs:
            meta = {k: v for k, v in fields.items() if (rec["meta"].get(k) or "") != v}
            if numbering == "continue":
                key = tuple(fields.get(k) or rec["meta"].get(k) or "" for k in ("batch", "date", "light"))
                start = nxt.get(key, int(start_number))
                n = len({x["plant"] for x in rec["seeds"] + rec.get("regions", []) if x["plant"] > 0})
                if start + max(n, 1) - 1 > 200:
                    raise ValueError(f"株號接續編到超過 200（{rec['filename']}）：請分批選取")
                nxt[key] = start + n
                if start != int(rec["meta"].get("start_number") or 1):
                    meta["start_number"] = start
            if not meta:
                same += 1
                continue
            changed.append(summary(update(eid, rec["id"], meta=meta), eid))
        return dict(changed=changed, unchanged=same)


def cut(eid, fid):
    """One cut-out per plant -> single-plant images of the experiment. Returns (frame record, [image records])."""
    with store.lock(eid):
        rec = load(eid, fid)
        if rec.get("error") or not rec.get("result"):
            raise ValueError("這張影像還沒有成功分割 / the frame has no assignment yet")
        plants = [p for p in rec["result"]["plants"] if p["area"]]
        if not plants:
            raise ValueError("沒有可以切出的植株：先放中心點 / nothing to cut: place seeds first")
        bgr = read_bgr(eid, rec)
        labels = cv2.imread(str(path(eid, fid, "labels.png")), cv2.IMREAD_UNCHANGED)
        params = rec["used_params"]
        for iid in ((rec.get("cut") or {}).get("images") or {}).values():      # replace the earlier cut-outs
            store.delete_image(eid, iid)
        m = rec["meta"]
        stem = Path(rec["filename"]).stem
        touching = {}
        for c in rec["result"].get("contacts", []):
            a, b = c["plants"]
            touching.setdefault(a, []).append(b)
            touching.setdefault(b, []).append(a)
        made, images = [], {}
        crops = spectral.crops_for_frame(eid, rec["relpath"], labels, rec["size"], params["margin"])      # {} when there are no band photos
        info = spectral.info_for(eid, rec["relpath"])
        sig = spectral.signature(info) if crops else None
        for p in plants:
            k = p["plant"]
            img, bbox = seg_frame.cut_plant(bgr, labels, k, params["margin"])
            ok, buf = cv2.imencode(".png", img)
            if not ok:
                raise ValueError(f"第 {k} 株無法存成 PNG")
            name = f"{stem}__plant-{k:02d}.png"
            folder = "/".join(x for x in (m.get("batch"), m.get("date"), m.get("light")) if x) or "frames"
            rel = f"{folder}/plant-{k:02d}/{name}"
            meta = dict(batch=m.get("batch"), date=m.get("date"), time=m.get("time"), light=m.get("light"), plant=k,
                        image_source="frame_cut", colour_from="bands" if rec.get("composed") else None,
                        frame_id=fid, frame_file=rec["relpath"], frame_bbox=bbox,
                        frame_touches=p["touches"], frame_contacts=sorted(touching.get(k, [])), frame_rev=rec["rev"])
            meta = {a: b for a, b in meta.items() if b not in (None, "")}
            r = store.add_image(eid, name, buf.tobytes(), rel, meta=meta, params=dict(trust_mask=True), allow_duplicate=True)
            if k in crops:
                store.save_img(eid, spectral.attach(eid, r, crops[k], sig))
            images[str(k)] = r["id"]
            made.append(r)
        rec["cut"] = dict(at=store.now(), rev=rec["rev"], images=images)
        rec["hold"] = False                       # it was cut on purpose: the "do not cut yet" mark is done with
        rec["edits"].append(dict(t=store.now(), action="cut", plants=[p["plant"] for p in plants]))
        _save(eid, rec)
        return rec, made


def refresh_spectral(eid, only=None):
    """Band photos can arrive after the plants were cut: make the band cut-outs and numbers of the plants whose frame
    is still as it was when cut. only = frame ids (None = every frame).
    Returns dict(frames=n frames done, plants=n cut-outs updated, waiting=n frames with bands that must be cut again)."""
    done = plants = waiting = 0
    with store.lock(eid):
        for rec in list_frames(eid):
            if only is not None and rec["id"] not in only:
                continue
            info = spectral.info_for(eid, rec["relpath"])
            cut_ = rec.get("cut")
            if not info or not info["bands"] or info.get("frames_deleted") or not cut_:
                continue
            if cut_["rev"] != rec["rev"]:
                waiting += 1
                continue
            sig, todo = spectral.signature(info), []
            for k, iid in cut_["images"].items():
                try:
                    r = store.load_img(eid, iid)
                except KeyError:
                    continue
                if (r.get("spectral") or {}).get("bands_sig") != sig or not spectral.crop_path(eid, iid).exists():
                    todo.append((int(k), r))
            if not todo:
                continue
            labels = cv2.imread(str(path(eid, rec["id"], "labels.png")), cv2.IMREAD_UNCHANGED)
            crops = spectral.crops_for_frame(eid, rec["relpath"], labels, rec["size"], rec["used_params"]["margin"])
            for k, r in todo:
                if k in crops:
                    spectral.attach(eid, r, crops[k], sig)
                    r["rev"] = r.get("rev", 0) + 1
                    store.save_img(eid, r)
                    plants += 1
            done += 1
    return dict(frames=done, plants=plants, waiting=waiting)


def band_storage(eid):
    """What the band photos take on disk and what can be freed: frames whose plants all have their band cut-outs."""
    total = safe_bytes = 0
    safe, kept = [], 0
    for rec in list_frames(eid):
        info = spectral.info_for(eid, rec["relpath"])
        if not info or not info["bands"] or info.get("frames_deleted"):
            continue
        d = spectral.band_dir(eid, rec["relpath"])
        size = sum(p.stat().st_size for p in d.glob("L*.png"))
        total += size
        cut_ = rec.get("cut")
        ok = bool(cut_) and cut_["rev"] == rec["rev"] and bool(cut_["images"]) and all(spectral.crop_path(eid, i).exists() for i in cut_["images"].values()
                                                                                         if store.img_path(eid, i, "json").exists())
        if ok:
            safe.append(rec["relpath"])
            safe_bytes += size
        else:
            kept += 1
    return dict(bytes=total, deletable_bytes=safe_bytes, deletable_frames=len(safe), not_ready_frames=kept, _safe=safe)


def delete_band_photos(eid):
    """One click: delete the big band photos of every frame whose plants already have their band cut-outs.
    The plants keep reflectance, indices and band cut-outs; cutting such a frame again needs the band photos uploaded again."""
    with store.lock(eid):
        st = band_storage(eid)
        freed = spectral.delete_frame_bands(eid, st["_safe"])
    return dict(frames=len(st["_safe"]), freed_bytes=freed, not_ready_frames=st["not_ready_frames"])


def delete(eid, fid, with_images=False):
    with store.lock(eid):
        rec = load(eid, fid)
        if not any(r["id"] != fid and spectral.band_dir(eid, r["relpath"]) == spectral.band_dir(eid, rec["relpath"]) for r in list_frames(eid)):
            spectral.delete_for(eid, rec["relpath"])
        if with_images:
            for iid in ((rec.get("cut") or {}).get("images") or {}).values():
                store.delete_image(eid, iid)
        for f in _dir(eid).glob(f"{store._safe_id(fid)}.*"):
            f.unlink()
