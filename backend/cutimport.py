"""Analysis without cutting (v0.15): take in plants that were already cut by this app.

The files are the ones cutouts.zip hands out (app.cutouts_zip with bands): per plant
    <name>.png            RGBA cut-out, alpha = the plant
    <name>_mask.png       the same mask as a picture (not needed here)
    <name>_L<nm>.png      one 16-bit band cut-out per band, value / 655.2 = reflectance %, sBIT = 12
and manifest.csv with one row per plant. <name> ends in _plant-<number>. A plant becomes an ordinary single-plant image
of the experiment (its outline is the alpha channel), with batch / date / treatment / plant number from the manifest,
else from the folders (<batch>/<date>/<treatment>/), else from the name. Band cut-outs are only accepted on the app's
common scale: a file without sBIT = 12 may be an instrument file with another scale and is refused with the reason.
"""
import csv
import hashlib
import io
import json
import re
import zipfile
from pathlib import Path

import cv2
import numpy as np

import spectral
import store

NAME = re.compile(r"^(?P<stem>.+_plant-(?P<no>\d{1,3}))(?:_(?P<kind>mask|L\d{3,4}))?\.png$", re.I)
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_FIELD = re.compile(r"[\w .:+-]{1,40}")


def parse_name(filename):
    """(stem, plant number, kind) of a file of the package; kind = None (the colour cut-out), 'mask' or 'L630'. None when it is not one."""
    m = NAME.match(Path(filename).name)
    return (m["stem"], int(m["no"]), (m["kind"] or None) and (m["kind"].lower() if m["kind"].lower() == "mask" else "L" + m["kind"][1:])) if m else None


def _manifest_file(eid):
    return store.exp_dir(eid) / "cut_import_manifest.json"


def set_manifest(eid, text):
    """Keep the rows of a manifest.csv (by file name) for the plants that are uploaded next. Returns the number of rows."""
    rows = {}
    for r in csv.DictReader(io.StringIO(text.lstrip("﻿"))):
        if r.get("file"):
            rows[Path(r["file"]).name] = {k: v for k, v in r.items() if v not in (None, "")}
    store._write_json(_manifest_file(eid), rows)
    return len(rows)


def _manifest(eid):
    f = _manifest_file(eid)
    return json.loads(f.read_text()) if f.exists() else {}


def _meta(stem, plant, relpath, row):
    """batch / date / treatment / plant number: manifest row, else the three folders above the file, else the name."""
    clean = lambda v: (str(v).strip() if v is not None and _FIELD.fullmatch(str(v).strip()) else None)
    if row:
        m = dict(batch=clean(row.get("batch")), date=clean(row.get("date")), time=clean(row.get("time")), light=clean(row.get("light")))
    else:
        parts = (relpath or "").replace("\\", "/").strip("/").split("/")[:-1]
        d = next((k for k, p in enumerate(parts) if _DATE.fullmatch(p)), None)
        if d is not None and d + 1 < len(parts):
            m = dict(batch=clean(parts[d - 1]) if d > 0 else None, date=parts[d], light=clean(parts[d + 1]))
        else:
            body = stem[: stem.lower().rfind("_plant-")]
            hit = _DATE.search(body)
            if hit:
                m = dict(batch=clean(body[: hit.start()].strip("_")), date=hit[0], light=clean(body[hit.end():].strip("_")))
            else:
                m = dict(batch=None, date=None, light=clean(body))
    m.update(plant=int((row or {}).get("plant") or plant), image_source="cut_import")
    if row:
        if row.get("frame_file"):
            m["frame_file"] = row["frame_file"]
        if row.get("runs_out_of_photo"):
            m["frame_touches"] = [x for x in row["runs_out_of_photo"].split(";") if x]
        if row.get("touches_plants"):
            m["frame_contacts"] = [int(x) for x in row["touches_plants"].split(";") if x.isdigit()]
    return {k: v for k, v in m.items() if v not in (None, "", [])}


def known(eid):
    """{(sha1, batch, date, treatment, plant number): image id} of the experiment: the same cut-out of the same plant is
    not taken in twice. (Two different plants may have identical pictures, so the bytes alone do not decide.)"""
    out = {}
    for r in store.list_imgs(eid):
        m = store.image_meta(r) or {}
        out[(r.get("sha1"), m.get("batch"), m.get("date"), m.get("light"), m.get("plant"))] = r["id"]
    return out


def add_plant(eid, stem, plant, files, relpath=None, row=None, seen=None):
    """files: {None: colour PNG bytes, 'L630': bytes, ...}. seen = known(eid), kept up to date by the caller's loop.
    Returns dict(id, name, duplicate, n_bands, problems)."""
    name = stem + ".png"
    if None not in files:
        return dict(name=name, skipped="沒有彩色切圖（少了 " + name + "）")
    col = cv2.imdecode(np.frombuffer(files[None], np.uint8), cv2.IMREAD_UNCHANGED)
    if col is None or col.ndim != 3 or col.shape[2] != 4:
        return dict(name=name, skipped="彩色切圖要是透明背景的 PNG（RGBA）")
    mask = col[..., 3] > 0
    if not mask.any():
        return dict(name=name, skipped="彩色切圖裡沒有植株（整張都是透明的）")
    rel = (relpath or name).replace("\\", "/").strip("/")
    meta = _meta(stem, plant, rel, row)
    seen = known(eid) if seen is None else seen
    key = (hashlib.sha1(files[None]).hexdigest(), meta.get("batch"), meta.get("date"), meta.get("light"), meta.get("plant"))
    if key in seen:
        rec, dup = store.load_img(eid, seen[key]), True
    else:
        rec, dup = store.add_image(eid, name, files[None], rel, meta=meta, params=dict(trust_mask=True), allow_duplicate=True), False
        seen[key] = rec["id"]
    out = dict(id=rec["id"], name=name, duplicate=dup, n_bands=0, problems=[])
    bands = {}
    for kind, data in files.items():
        if not kind or kind == "mask":
            continue
        img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)
        if img is None or img.ndim != 2 or img.dtype != np.uint16:
            out["problems"].append(f"{kind}：不是 16-bit 灰階 PNG")
        elif spectral.read_sbit(data[:4096]) != 12:
            out["problems"].append(f"{kind}：不是這個 app 匯出的波段切圖（檔頭 sBIT 不是 12），刻度不明，沒有使用")
        elif img.shape != mask.shape:
            out["problems"].append(f"{kind}：大小和彩色切圖不同")
        else:
            bands[int(kind[1:])] = img
    if bands and (not rec.get("spectral") or not spectral.crop_path(eid, rec["id"]).exists()):
        order = sorted(bands)
        use, _ = spectral.core(mask)
        dropped = {int(x) for x in str((row or {}).get("dropped_bands") or "").split(";") if x.isdigit()}
        crop = dict(nm=np.array(order, np.int16), data=np.dstack([bands[w] * mask for w in order]).astype(np.uint16), mask=(mask * 255).astype(np.uint8),
                    sbit=np.full(len(order), 12, np.uint8),
                    sat=np.array([int(use.sum()) if w in dropped else int((bands[w][use] >= 65535).sum()) for w in order], np.int32),
                    bbox=np.array([int(float((row or {}).get(k) or 0)) for k in ("frame_x", "frame_y")] + [mask.shape[1], mask.shape[0]], np.int32))
        rec = store.load_img(eid, rec["id"])
        store.save_img(eid, spectral.attach(eid, rec, crop, "import"))
    out["n_bands"] = len(bands)
    return out


def add_files(eid, items, seen=None):
    """items: [(filename, relpath, bytes)] of one or more plants (any order). Returns one result per plant, and the files that are not part of a package."""
    seen = known(eid) if seen is None else seen
    groups, other = {}, []
    for filename, relpath, data in items:
        hit = parse_name(filename)
        if not hit:
            other.append(filename)
            continue
        stem, plant, kind = hit
        folder = (relpath or "").replace("\\", "/").rpartition("/")[0]
        g = groups.setdefault((folder, stem), dict(plant=plant, files={}, rel=None))
        g["files"][kind] = data
        if kind is None:
            g["rel"] = relpath
    man = _manifest(eid)
    out = [add_plant(eid, stem, g["plant"], g["files"], g["rel"] or f"{folder}/{stem}.png".strip("/"), man.get(stem + ".png"), seen) for (folder, stem), g in sorted(groups.items())]
    return out, other


def add_zip(eid, path):
    """A cutouts.zip as downloaded from the app. Returns dict(plants, added, duplicate, with_bands, skipped=[...], problems=[...])."""
    res = dict(plants=0, added=0, duplicate=0, with_bands=0, skipped=[], problems=[])
    with zipfile.ZipFile(path) as z:
        names = [n for n in z.namelist() if not n.endswith("/") and "__MACOSX" not in n]
        man = next((n for n in names if Path(n).name == "manifest.csv"), None)
        if man:
            set_manifest(eid, z.read(man).decode("utf-8-sig", "replace"))
        groups = {}
        for n in names:
            hit = parse_name(n)
            if hit:
                groups.setdefault((n.rpartition("/")[0], hit[0]), []).append(n)
        if not groups:
            raise ValueError("ZIP 裡沒有切好的單株檔案（檔名要以 _plant-<株號>.png 結尾）：請用這個 app「下載切好的影像」得到的 ZIP")
        seen = known(eid)
        for key in sorted(groups):
            r, _ = add_files(eid, [(Path(n).name, n, z.read(n)) for n in groups[key]], seen)
            for x in r:
                res["plants"] += 1
                if x.get("skipped"):
                    res["skipped"].append(f"{x['name']}：{x['skipped']}")
                    continue
                res["duplicate" if x["duplicate"] else "added"] += 1
                res["with_bands"] += bool(x["n_bands"])
                res["problems"] += [f"{x['name']} {p}" for p in x["problems"]][:3]
    res["problems"] = res["problems"][:20]
    return res
