"""Experiments on disk: data/experiments/<eid>/{exp.json, images/<iid>.*}.

Each image keeps its original file, a 16-bit region label map, cached overlays and a JSON
record with parameters, regions (included or not), traits, flags and a log of manual edits.
"""
import datetime
import hashlib
import io
import json
import os
import re
import threading
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

from seg_single import DEFAULTS, segment_single, included_mask, draw_overlay
from traits import traits_from_mask, draw_measure, NEW_V015
import naming

ROOT = Path(os.environ.get("CANOPY_DATA", Path(__file__).resolve().parent.parent / "data")) / "experiments"
ROOT.mkdir(parents=True, exist_ok=True)
REVIEW_FLAGS = {"cut_by_frame", "neighbour_split_off", "ambiguous_target", "no_plant", "detached_piece", "touches_neighbour"}
_locks = {}
_glock = threading.Lock()


def now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def lock(eid):
    with _glock:
        return _locks.setdefault(eid, threading.RLock())


def _write_json(path, obj):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1))
    tmp.replace(path)


def _safe_id(s):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", s or ""):
        raise KeyError(s)
    return s


# ---------- experiments ----------
def exp_dir(eid):
    return ROOT / _safe_id(eid)


def list_exps():
    out = []
    for d in sorted(ROOT.iterdir()):
        f = d / "exp.json"
        if f.exists():
            e = _read_exp(f)
            e["n_images"] = len(list((d / "images").glob("*.json")))
            e["n_frames"] = len(list((d / "frames").glob("*.json"))) if (d / "frames").exists() else 0
            out.append(e)
    return sorted(out, key=lambda e: e["created"], reverse=True)


def new_exp(name, notes="", plant_type=None, stress=False):
    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_")[:30] or "exp"
    eid = f"{datetime.datetime.now():%Y%m%d_%H%M%S}_{slug}"
    d = exp_dir(eid)
    (d / "images").mkdir(parents=True)
    e = dict(id=eid, name=name, notes=notes, created=now(), px_per_cm=None, scale=None, control=None,
             defaults=dict(DEFAULTS), next_img=1)
    if plant_type:
        e["plant_type"] = plant_type
    if stress:                                    # v0.16: yellow / brown tissue counts as plant (seg_frame.yellow_brown)
        e["stress"] = True
    _write_json(d / "exp.json", e)
    return e


def _read_exp(f):
    e = json.loads(f.read_text())
    if "px_per_cm" not in e:                 # experiments made before v0.6 stored px per mm, typed by hand
        mm = e.pop("px_per_mm", None)
        e["px_per_cm"] = round(mm * 10, 4) if mm else None
        e["scale"] = dict(source="manual", px_per_cm=e["px_per_cm"], note="converted from px_per_mm (before v0.6)") if mm else None
    return e


def load_exp(eid):
    f = exp_dir(eid) / "exp.json"
    if not f.exists():
        raise KeyError(eid)
    return _read_exp(f)


def set_scale(eid, px_per_cm, scale):
    """px_per_cm = None clears the scale. `scale` records where the number came from (calib.snapshot or manual)."""
    with lock(eid):
        e = load_exp(eid)
        e["px_per_cm"], e["scale"] = (float(px_per_cm), scale) if px_per_cm else (None, None)
        save_exp(e)
        return e


def save_exp(e):
    _write_json(exp_dir(e["id"]) / "exp.json", e)


def update_exp(eid, **kw):
    with lock(eid):
        e = load_exp(eid)
        if kw.get("label_scheme") in ("auto", *naming.SCHEMES):
            e["label_scheme"] = kw["label_scheme"]
        for k in ("name", "notes", "control", "control_light"):
            if k in kw and kw[k] is not None:
                e[k] = kw[k] if kw[k] != "" else None
        if kw.get("plant_type"):                  # checked by the caller against planttypes.TYPES
            e["plant_type"] = kw["plant_type"]
        if kw.get("stress") is not None:
            e["stress"] = bool(kw["stress"])
        if kw.get("defaults"):
            e["defaults"].update({k: v for k, v in kw["defaults"].items() if k in DEFAULTS})
        save_exp(e)
        return e


# ---------- images ----------
def img_path(eid, iid, kind):
    return exp_dir(eid) / "images" / f"{_safe_id(iid)}.{kind}"


def load_img(eid, iid):
    f = img_path(eid, iid, "json")
    if not f.exists():
        raise KeyError(iid)
    return json.loads(f.read_text())


def save_img(eid, rec):
    _write_json(img_path(eid, rec["id"], "json"), rec)


def list_imgs(eid):
    d = exp_dir(eid) / "images"
    return [json.loads(f.read_text()) for f in sorted(d.glob("*.json"))]


def read_image(path):
    """BGR or BGRA uint8, EXIF orientation applied, alpha kept when present."""
    im = ImageOps.exif_transpose(Image.open(path))
    has_a = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
    im = im.convert("RGBA" if has_a else "RGB")
    a = np.array(im)
    return cv2.cvtColor(a, cv2.COLOR_RGBA2BGRA if has_a else cv2.COLOR_RGB2BGR)


def status_of(rec):
    if rec.get("excluded"):
        return "excluded"
    if rec.get("error"):
        return "error"
    if "no_plant" in rec.get("flags", []) and not rec.get("reviewed"):
        return "check"
    if REVIEW_FLAGS & set(rec.get("flags", [])) and not rec.get("reviewed"):
        return "check"
    return "ok"


def summary(rec):
    t = rec.get("traits") or {}
    return dict(id=rec["id"], filename=rec["filename"], relpath=rec.get("relpath", rec["filename"]),
                folders=rec.get("folders", []), parts=t.get("parts"), condition=rec.get("condition"),
                meta=rec.get("meta") or {}, condition_source=rec.get("condition_source"),
                status=rec["status"], flags=rec.get("flags", []), excluded=rec.get("excluded", False),
                reviewed=rec.get("reviewed", False), rev=rec.get("rev", 0),
                area=t.get("area"), solidity=t.get("solidity"), n_edits=len(rec.get("edits", [])))


_sha_index = {}          # eid -> {sha1: image id}; built once per experiment, so big imports stay fast


def _shas(eid):
    with lock(eid):
        if eid not in _sha_index:
            _sha_index[eid] = {r["sha1"]: r["id"] for r in list_imgs(eid) if r.get("sha1")}
        return _sha_index[eid]


def find_duplicate(eid, sha1):
    iid = _shas(eid).get(sha1)
    if iid:
        try:
            return load_img(eid, iid)
        except KeyError:                 # deleted since the index was built
            _shas(eid).pop(sha1, None)
    return None


def add_image(eid, filename, data, relpath=None, meta=None, params=None, allow_duplicate=False):
    """relpath = the browser's webkitRelativePath when a folder was uploaded (kept for grouping).
    meta = batch/date/light/plant; read from the folder naming when not given (see naming.py).
    params = this image's own segmentation overrides (the frame mode passes trust_mask).
    allow_duplicate: keep the image even when the same bytes are already there (two cut-outs of a frame are two
    plants even if they happen to be identical)."""
    sha1 = hashlib.sha1(data).hexdigest()
    with lock(eid):
        dup = None if allow_duplicate else find_duplicate(eid, sha1)
        if dup:
            dup["duplicate"] = True
            return dup
        e = load_exp(eid)
        iid = f"i{e['next_img']:05d}"
        e["next_img"] += 1
        save_exp(e)
        _shas(eid)[sha1] = iid
    ext = (Path(filename).suffix.lower().lstrip(".") or "img")[:5]
    orig = img_path(eid, iid, "orig." + ext)
    orig.write_bytes(data)
    rel = (relpath or "").replace("\\", "/").strip("/")
    folders = rel.split("/")[:-1] if rel else []
    rec = dict(id=iid, filename=Path(filename).name, relpath=rel or Path(filename).name, folders=folders,
               meta=meta if meta is not None else naming.parse_path(rel),
               ext=ext, uploaded=now(), sha1=sha1, params={k: v for k, v in (params or {}).items() if k in DEFAULTS},
               condition=None, excluded=False,
               reviewed=False, edits=[], rev=0)
    return process(eid, rec)


def original_file(eid, rec):
    return img_path(eid, rec["id"], "orig." + rec["ext"])


def draw_crop(img, regions, info, size=280):
    """Close-up of the plant (included regions) with the same outline colours — used in the
    grouping and comparison galleries, where a small plant in a big frame would be a dot."""
    m = included_mask(regions, info)
    if not m.any():
        return draw_overlay(img, regions, info, max_side=size, labels=False)
    ys, xs = np.nonzero(m)
    h, w = m.shape
    pad = int(0.08 * max(ys.max() - ys.min(), xs.max() - xs.min())) + 8
    y0, y1 = max(0, ys.min() - pad), min(h, ys.max() + pad + 1)
    x0, x1 = max(0, xs.min() - pad), min(w, xs.max() + pad + 1)
    return draw_overlay(img[y0:y1, x0:x1], regions[y0:y1, x0:x1], info, max_side=size, labels=False)


def _render(eid, rec, img, regions, info):
    cv2.imwrite(str(img_path(eid, rec["id"], "crop.jpg")), draw_crop(img, regions, info), [cv2.IMWRITE_JPEG_QUALITY, 82])
    th = draw_overlay(img, regions, info, max_side=360, labels=False)
    cv2.imwrite(str(img_path(eid, rec["id"], "thumb.jpg")), th, [cv2.IMWRITE_JPEG_QUALITY, 80])
    vw = draw_overlay(img, regions, info, max_side=1400, labels=True)
    cv2.imwrite(str(img_path(eid, rec["id"], "view.jpg")), vw, [cv2.IMWRITE_JPEG_QUALITY, 85])
    ms = draw_measure(img, included_mask(regions, info), max_side=1400)
    cv2.imwrite(str(img_path(eid, rec["id"], MEASURE_FILE)), ms, [cv2.IMWRITE_JPEG_QUALITY, 85])
    img_path(eid, rec["id"], "measure.jpg").unlink(missing_ok=True)          # picture of an older version


# The measurement picture gained the ellipse and the longest path in v0.15: a new file name, so pictures drawn by
# older versions are drawn again on first request (the old file is removed then).
MEASURE_FILE = "measure2.jpg"
MEASURE_KINDS = ("measure.jpg", MEASURE_FILE)


def ensure_derived(eid, rec, kind):
    """Pictures that older records lack (measure before v0.2 and its v0.15 form, crop.jpg before v0.3): draw on first request."""
    if kind in MEASURE_KINDS:
        kind = MEASURE_FILE
    p = img_path(eid, rec["id"], kind)
    if not p.exists() and rec.get("regions"):
        img = read_image(original_file(eid, rec))
        regions = cv2.imread(str(img_path(eid, rec["id"], "regions.png")), cv2.IMREAD_UNCHANGED).astype(np.int32)
        if kind == MEASURE_FILE:
            out = draw_measure(img, included_mask(regions, rec["regions"]), max_side=1400)
            img_path(eid, rec["id"], "measure.jpg").unlink(missing_ok=True)
        else:
            out = draw_crop(img, regions, rec["regions"])
        cv2.imwrite(str(p), out, [cv2.IMWRITE_JPEG_QUALITY, 85])
    return p


def _measure(rec, img, regions, info):
    m = included_mask(regions, info)
    rec["traits"] = traits_from_mask(img[..., :3], m)
    rec["cut_included"] = bool(any(r["included"] and r.get("cut") for r in info))


def needs_upgrade(rec):
    """Measured by an older version: has traits but lacks the values added later."""
    t = rec.get("traits")
    return bool(t) and any(k not in t for k in NEW_V015)


def upgrade_traits(eid):
    """Fill in the values added in a newer version for plants measured before, from the stored outline (the plant is
    not segmented again, so nothing a person confirmed or edited changes). Returns the number of plants measured."""
    n = 0
    with lock(eid):
        for rec in list_imgs(eid):
            if not needs_upgrade(rec):
                continue
            try:
                img = read_image(original_file(eid, rec))
                regions = cv2.imread(str(img_path(eid, rec["id"], "regions.png")), cv2.IMREAD_UNCHANGED)
                if regions is None:
                    continue
                old = rec["traits"]
                _measure(rec, img, regions.astype(np.int32), rec["regions"])
                if rec["traits"]:
                    rec["traits"] = dict(rec["traits"], **{k: old[k] for k in old if k not in NEW_V015 and k in rec["traits"] and old[k] is not None})
                else:
                    rec["traits"] = old
                rec["cut_included"] = rec.get("cut_included") or bool((rec.get("meta") or {}).get("frame_touches"))
                rec["rev"] = rec.get("rev", 0) + 1
                save_img(eid, rec)
                n += 1
            except Exception:
                continue
    return n


def process(eid, rec):
    """(Re)segment with experiment defaults + this image's own overrides."""
    e = load_exp(eid)
    params = dict(e["defaults"], **rec.get("params", {}))
    try:
        img = read_image(original_file(eid, rec))
        res = segment_single(img, params)
        flags = list(res["flags"])
        # a cut-out from the frame mode knows whether the plant ran out of the photo, however the edge looks
        frame_cut = bool((rec.get("meta") or {}).get("frame_touches"))
        if frame_cut and "cut_by_frame" not in flags:
            flags.append("cut_by_frame")
        if (rec.get("meta") or {}).get("frame_contacts") and "no_plant" not in flags:
            flags.append("touches_neighbour")
        rec.update(size=list(img.shape[:2]), source=res["source"], specks=res["specks"],
                   flags=flags, regions=res["info"], used_params=res["params"], error=None)
        cv2.imwrite(str(img_path(eid, rec["id"], "regions.png")), res["regions"].astype(np.uint16))
        _measure(rec, img, res["regions"], res["info"])
        rec["cut_included"] = rec["cut_included"] or frame_cut
        _render(eid, rec, img, res["regions"], res["info"])
    except Exception as ex:  # keep the record; show the error on its tile
        rec.update(error=f"{type(ex).__name__}: {ex}", traits=None, flags=["error"], regions=[])
    rec["rev"] = rec.get("rev", 0) + 1
    rec["status"] = status_of(rec)
    save_img(eid, rec)
    return rec


def toggle_region(eid, iid, x, y, radius=25):
    with lock(eid):
        rec = load_img(eid, iid)
        regions = cv2.imread(str(img_path(eid, iid, "regions.png")), cv2.IMREAD_UNCHANGED).astype(np.int32)
        h, w = regions.shape
        x, y = int(round(x)), int(round(y))
        if not (0 <= x < w and 0 <= y < h):
            raise ValueError("click outside the image")
        rid = int(regions[y, x])
        if rid == 0:  # clicked just beside a thin leaf: take the nearest region within `radius`
            y0, y1, x0, x1 = max(0, y - radius), min(h, y + radius + 1), max(0, x - radius), min(w, x + radius + 1)
            win = regions[y0:y1, x0:x1]
            ys, xs = np.nonzero(win)
            if len(xs):
                d = (ys + y0 - y) ** 2 + (xs + x0 - x) ** 2
                k = int(np.argmin(d))
                rid = int(win[ys[k], xs[k]])
        if rid == 0:
            return rec, None
        for r in rec["regions"]:
            if r["id"] == rid:
                r["included"] = not r["included"]
                rec["edits"].append(dict(t=now(), action="include" if r["included"] else "exclude",
                                         region=rid, role=r["role"], area=r["area"]))
        rec["reviewed"] = True
        img = read_image(original_file(eid, rec))
        _measure(rec, img, regions, rec["regions"])
        _render(eid, rec, img, regions, rec["regions"])
        rec["rev"] += 1
        rec["status"] = status_of(rec)
        save_img(eid, rec)
        return rec, rid


def set_fields(eid, iid, **kw):
    with lock(eid):
        rec = load_img(eid, iid)
        for k in ("condition", "excluded", "reviewed", "rep"):
            if k in kw:
                old = rec.get(k)
                rec[k] = kw[k]
                if old != kw[k]:
                    rec["edits"].append(dict(t=now(), action=f"set_{k}", value=kw[k],
                                             **({"by": kw["condition_source"]} if k == "condition" and kw.get("condition_source") else {})))
        if "condition" in kw:            # auto = from the folder naming; anything else was a person's choice
            rec["condition_source"] = kw.get("condition_source") or "manual"
        rec["status"] = status_of(rec)
        save_img(eid, rec)
        return rec


def set_params(eid, iid, params):
    with lock(eid):
        rec = load_img(eid, iid)
        clean = {k: v for k, v in (params or {}).items() if k in DEFAULTS}
        rec["params"] = clean
        rec["edits"].append(dict(t=now(), action="params", value=clean))
        return process(eid, rec)


def delete_image(eid, iid):
    with lock(eid):
        for f in (exp_dir(eid) / "images").glob(f"{_safe_id(iid)}.*"):
            f.unlink()
        _sha_index.pop(eid, None)


def trash_image(eid, iid, why="deleted by user"):
    """A person removed this image from the experiment: its files move to <experiment>/trash/ (not erased) and a line
    goes to trash/deleted.jsonl, which the Excel export lists. Re-cutting a frame uses delete_image instead."""
    with lock(eid):
        rec = load_img(eid, iid)
        t = exp_dir(eid) / "trash"
        t.mkdir(exist_ok=True)
        for f in (exp_dir(eid) / "images").glob(f"{_safe_id(iid)}.*"):
            f.replace(t / f.name)
        tr = rec.get("traits") or {}
        with open(t / "deleted.jsonl", "a") as fh:
            fh.write(json.dumps(dict(t=now(), image_id=iid, filename=rec["filename"], relpath=rec.get("relpath"), condition=rec.get("condition"),
                                     status=rec.get("status"), flags=rec.get("flags", []), area=tr.get("area"), why=why), ensure_ascii=False) + "\n")
        _sha_index.pop(eid, None)


def deleted_log(eid):
    f = exp_dir(eid) / "trash" / "deleted.jsonl"
    return [json.loads(l) for l in f.read_text().splitlines() if l.strip()] if f.exists() else []


def trash_exp(eid):
    """Move the whole experiment to data/trash/experiments/<eid>__<time> (kept on disk; gone from the app)."""
    with lock(eid):
        load_exp(eid)
        t = ROOT.parent / "trash" / "experiments"
        t.mkdir(parents=True, exist_ok=True)
        dest = t / f"{eid}__{datetime.datetime.now():%Y%m%d_%H%M%S}"
        exp_dir(eid).replace(dest)
        _sha_index.pop(eid, None)
    return dest


def image_meta(rec):
    """Naming info of a record; older records (before v0.4) get it from their stored path."""
    return rec["meta"] if "meta" in rec else naming.parse_path(rec.get("relpath", ""))


def autolabel(eid, scheme=None, apply=False, overwrite=False):
    """Label images from their folder naming (light / date / batch).
    Without `overwrite`, conditions a person chose by hand are left alone."""
    with lock(eid):
        e = load_exp(eid)
        scheme = scheme or e.get("label_scheme") or "auto"
        recs = list_imgs(eid)
        metas = {r["id"]: image_meta(r) for r in recs}
        parts = naming.resolve_scheme(scheme, [m for r in recs if not r.get("excluded") for m in [metas[r["id"]]]])
        rows = []
        for r in recs:
            new = naming.make_label(metas[r["id"]], parts)
            hand = r.get("condition") and r.get("condition_source") != "auto"
            rows.append(dict(id=r["id"], filename=r["filename"], relpath=r.get("relpath", r["filename"]),
                             old=r.get("condition"), new=new, kept_manual=bool(new and hand and not overwrite)))
            if apply and new and (overwrite or not hand) and new != r.get("condition"):
                r["condition"] = new
                r["condition_source"] = "auto"
                r.setdefault("meta", metas[r["id"]])
                r["edits"].append(dict(t=now(), action="set_condition", value=new, by="auto"))
                save_img(eid, r)
        if apply and scheme != e.get("label_scheme"):
            e["label_scheme"] = scheme
            save_exp(e)
        dims = {k: sorted({m[k] for m in metas.values() if m.get(k)}, key=str) for k in ("batch", "date", "light")}
        return dict(n_matched=sum(1 for x in rows if x["new"]), n_total=len(rows), rows=rows, applied=apply,
                    scheme=scheme, parts=parts, dims=dims)
