"""Canopy app v0.1 — tray mode + single-plant mode. One port: API under /api, built
front end (frontend/dist) at /. Run: uvicorn app:app --host 0.0.0.0 --port 8700"""
import re
from pathlib import Path
from typing import List, Optional

import cv2
import numpy as np
from fastapi import FastAPI, File, Form, HTTPException, UploadFile, Query
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import store
import calib
import library
import naming
import frames
import folders
import growth
import seg_frame
import update
from export import evaluate, export_xlsx, versions, APP_VERSION
from seg_single import DEFAULTS, FORMULAS_SINGLE, FLAG_DOCS, SEG_STEPS
from seg_tray import analyze_tray
from traits import TRAITS, TRAIT_LABELS, FORMULAS, TRAIT_DOCS, COMPARE_TRAITS
from stats import TESTS, PSEUDOREP_NOTE

app = FastAPI(title="Canopy app", version=APP_VERSION)
IMG_EXT = {"png", "jpg", "jpeg", "webp", "tif", "tiff", "bmp"}


def _404(fn):
    try:
        return fn()
    except KeyError as ex:
        raise HTTPException(404, f"not found: {ex}")


@app.get("/api/health")
def health():
    return {"ok": True, **versions()}


@app.get("/api/update")
def update_status(refresh: bool = False):
    """Local edition only: is a newer version on GitHub, and how far a running update is (backend/update.py)."""
    return update.status(refresh)


@app.post("/api/update/apply")
def update_apply():
    try:
        return update.apply()
    except PermissionError as ex:
        raise HTTPException(404, str(ex))
    except ValueError as ex:
        raise HTTPException(400, str(ex))


@app.get("/api/meta")
def meta():
    return dict(traits=TRAITS, compare_traits=COMPARE_TRAITS, labels=TRAIT_LABELS, trait_docs=TRAIT_DOCS,
                formulas={**FORMULAS, **FORMULAS_SINGLE}, flag_docs=FLAG_DOCS, seg_steps=SEG_STEPS,
                params_docs=FORMULAS_SINGLE, tests=TESTS, note=PSEUDOREP_NOTE, defaults=DEFAULTS, version=APP_VERSION,
                label_schemes=naming.SCHEME_LABELS, library=library.available(),
                frame_defaults=seg_frame.DEFAULTS, frame_formulas=seg_frame.FORMULAS_FRAME, frame_orders=seg_frame.ORDERS,
                frame_palette=["#%02x%02x%02x" % (c[2], c[1], c[0]) for c in seg_frame.PALETTE])


# ---------------- tray mode (unchanged algorithm) ----------------
@app.post("/api/tray/analyze")
async def tray_analyze(file: UploadFile = File(...), threshold: int = Form(115), min_area: int = Form(1500),
                       merge_px: int = Form(15), leaf: str = Form("green")):
    img = cv2.imdecode(np.frombuffer(await file.read(), np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise HTTPException(400, "無法讀取圖片 / cannot decode image")
    try:
        return analyze_tray(img, threshold, min_area, merge_px, leaf, file.filename)
    except ValueError as ex:
        raise HTTPException(400, str(ex))


# ---------------- single-plant experiments ----------------
class ExpIn(BaseModel):
    name: str
    notes: str = ""


class ExpPatch(BaseModel):
    name: Optional[str] = None
    notes: Optional[str] = None
    px_per_cm: Optional[float] = None        # typed by hand; null clears the scale
    px_per_mm: Optional[float] = None        # accepted from clients written before v0.6
    calibration_id: Optional[str] = None     # use a calibration profile (keeps a snapshot in the experiment)
    control: Optional[str] = None
    control_light: Optional[str] = None      # the control treatment (same on every date); "" clears it
    defaults: Optional[dict] = None
    label_scheme: Optional[str] = None


class Click(BaseModel):
    x: float
    y: float


class Batch(BaseModel):
    ids: List[str]
    action: str                      # assign | exclude | include | review | unreview | reprocess | delete
    condition: Optional[str] = None
    params: Optional[dict] = None


class Pattern(BaseModel):
    field: str = "filename"          # filename (regex on the file name) | folder (folder name at `level`)
    regex: str = ""
    group: int = 1
    level: int = 0
    apply: bool = False
    only_unassigned: bool = False


@app.get("/api/exps")
def exps():
    return store.list_exps()


@app.post("/api/exps")
def exp_new(body: ExpIn):
    if not body.name.strip():
        raise HTTPException(400, "請輸入實驗名稱 / name required")
    return store.new_exp(body.name.strip(), body.notes)


def scale_status(e):
    """Whether the calibration profile an experiment used still says the same thing."""
    sc = e.get("scale") or {}
    if sc.get("source") != "calibration":
        return None
    try:
        c = calib.load(sc["calibration_id"])
    except KeyError:
        return dict(state="deleted")
    if c.get("px_per_cm") != sc.get("px_per_cm"):
        return dict(state="changed", px_per_cm=c.get("px_per_cm"))
    return dict(state="current")


@app.get("/api/exps/{eid}")
def exp_get(eid: str):
    e = _404(lambda: store.load_exp(eid))
    imgs = [store.summary(r) for r in store.list_imgs(eid)]
    conds = sorted({i["condition"] for i in imgs if i["condition"]})
    return dict(exp=e, images=imgs, conditions=conds, scale_status=scale_status(e))


@app.patch("/api/exps/{eid}")
def exp_patch(eid: str, body: ExpPatch):
    _404(lambda: store.load_exp(eid))
    sent = body.model_fields_set
    if body.calibration_id:
        try:
            snap = calib.snapshot(_404(lambda: calib.load(body.calibration_id)))
        except ValueError as ex:
            raise HTTPException(400, str(ex))
        store.set_scale(eid, snap["px_per_cm"], snap)
    elif sent & {"px_per_cm", "px_per_mm", "calibration_id"}:
        v = body.px_per_cm if "px_per_cm" in sent else (body.px_per_mm * 10 if body.px_per_mm else None)
        if v is not None and not (0 < v < 1e5):
            raise HTTPException(400, "比例尺要大於 0 / the scale must be positive")
        store.set_scale(eid, v, dict(source="manual", px_per_cm=v, applied_at=store.now()) if v else None)
    return store.update_exp(eid, **body.model_dump(exclude={"px_per_cm", "px_per_mm", "calibration_id"}))


# ---------------- scale calibration (ruler photo -> px per cm) ----------------
@app.delete("/api/exps/{eid}")
def exp_delete(eid: str):
    """Removes the experiment from the app. Its folder is moved to data/trash/experiments/, not erased."""
    dest = _404(lambda: store.trash_exp(eid))
    return dict(ok=True, moved_to=str(dest))


class Segment(BaseModel):
    x1: float
    y1: float
    x2: float
    y2: float
    length_cm: float


class CalibPatch(BaseModel):
    name: Optional[str] = None
    notes: Optional[str] = None
    camera_distance_cm: Optional[float] = None      # null clears it
    segments: Optional[List[Segment]] = None


def calib_out(c):
    return dict(c, height_bias=calib.height_bias(c.get("camera_distance_cm")),
                used_by=[dict(id=e["id"], name=e["name"], px_per_cm=e.get("px_per_cm")) for e in store.list_exps()
                         if (e.get("scale") or {}).get("calibration_id") == c["id"]])


@app.get("/api/calibs")
def calibs():
    return dict(calibs=[calib_out(c) for c in calib.list_all()], formulas=calib.FORMULAS,
                spread_warn=calib.SPREAD_WARN, min_segment_px=calib.MIN_SEGMENT_PX)


@app.post("/api/calibs")
async def calib_new(file: UploadFile = File(...), name: str = Form(...), notes: str = Form("")):
    try:
        return calib_out(calib.create(name, file.filename, await file.read(), notes))
    except ValueError as ex:
        raise HTTPException(400, str(ex))


@app.get("/api/calibs/{cid}")
def calib_get(cid: str):
    return calib_out(_404(lambda: calib.load(cid)))


@app.get("/api/calibs/{cid}/image")
def calib_image(cid: str):
    return FileResponse(_404(lambda: calib.view_path(cid)), media_type="image/jpeg")


@app.patch("/api/calibs/{cid}")
def calib_patch(cid: str, body: CalibPatch):
    _404(lambda: calib.load(cid))
    sent = body.model_fields_set
    try:
        return calib_out(calib.update(
            cid, name=body.name, notes=body.notes, camera_distance_cm=body.camera_distance_cm,
            clear_distance="camera_distance_cm" in sent and body.camera_distance_cm is None,
            segments=None if body.segments is None else [s.model_dump() for s in body.segments]))
    except ValueError as ex:
        raise HTTPException(400, str(ex))


@app.delete("/api/calibs/{cid}")
def calib_delete(cid: str):
    _404(lambda: calib.delete(cid))
    return dict(deleted=cid)


@app.post("/api/exps/{eid}/images")
async def exp_upload(eid: str, files: List[UploadFile] = File(...), paths: List[str] = Form(default=[])):
    """`paths` (optional, same order as files) = folder-relative paths, kept for grouping by folder."""
    _404(lambda: store.load_exp(eid))
    out = []
    for k, f in enumerate(files):
        ext = Path(f.filename or "").suffix.lower().lstrip(".")
        if ext not in IMG_EXT:
            out.append(dict(filename=f.filename, skipped="not an image"))
            continue
        rel = paths[k] if k < len(paths) else None
        rec = store.add_image(eid, f.filename, await f.read(), rel)
        out.append(dict(store.summary(rec), duplicate=bool(rec.get("duplicate"))))
    return out


@app.get("/api/exps/{eid}/images/{iid}")
def img_get(eid: str, iid: str):
    rec = _404(lambda: store.load_img(eid, iid))
    rec["summary"] = store.summary(rec)
    return rec


@app.get("/api/exps/{eid}/images/{iid}/{kind}")
def img_file(eid: str, iid: str, kind: str):
    rec = _404(lambda: store.load_img(eid, iid))
    if kind == "original":
        return FileResponse(store.original_file(eid, rec), filename=rec["filename"])
    if kind not in ("thumb.jpg", "view.jpg", "measure.jpg", "crop.jpg"):
        raise HTTPException(404, kind)
    p = store.ensure_derived(eid, rec, kind) if kind in ("measure.jpg", "crop.jpg") else store.img_path(eid, iid, kind)
    if not p.exists():
        raise HTTPException(404, "no overlay (processing error?)")
    return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "max-age=31536000"})


@app.post("/api/exps/{eid}/images/{iid}/toggle")
def img_toggle(eid: str, iid: str, c: Click):
    try:
        rec, rid = store.toggle_region(eid, iid, c.x, c.y)
    except KeyError as ex:
        raise HTTPException(404, str(ex))
    except ValueError as ex:
        raise HTTPException(400, str(ex))
    rec["summary"] = store.summary(rec)
    rec["toggled"] = rid
    return rec


@app.post("/api/exps/{eid}/images/{iid}/params")
def img_params(eid: str, iid: str, params: dict):
    rec = _404(lambda: store.set_params(eid, iid, params))
    rec["summary"] = store.summary(rec)
    return rec


@app.post("/api/exps/{eid}/batch")
def batch(eid: str, b: Batch):
    _404(lambda: store.load_exp(eid))
    out = []
    for iid in b.ids:
        try:
            if b.action == "assign":
                cond = (b.condition or "").strip() or None
                rec = store.set_fields(eid, iid, condition=cond, condition_source="manual")
            elif b.action in ("exclude", "include"):
                rec = store.set_fields(eid, iid, excluded=b.action == "exclude")
            elif b.action in ("review", "unreview"):
                rec = store.set_fields(eid, iid, reviewed=b.action == "review")
            elif b.action == "reprocess":
                rec = store.set_params(eid, iid, b.params or {})
            elif b.action == "delete":
                store.trash_image(eid, iid)
                out.append(dict(id=iid, deleted=True))
                continue
            else:
                raise HTTPException(400, f"unknown action {b.action}")
            out.append(store.summary(rec))
        except KeyError:
            out.append(dict(id=iid, error="not found"))
    return out


@app.post("/api/exps/{eid}/pattern")
def pattern(eid: str, p: Pattern):
    _404(lambda: store.load_exp(eid))
    if p.field not in ("filename", "folder"):
        raise HTTPException(400, "field must be filename or folder")
    rx = None
    if p.field == "filename":
        try:
            rx = re.compile(p.regex)
        except re.error as ex:
            raise HTTPException(400, f"regex: {ex}")
    res = []
    for r in store.list_imgs(eid):
        cond = None
        if rx is not None:
            m = rx.search(Path(r["filename"]).stem)
            if m:
                try:
                    cond = m.group(p.group)
                except IndexError:
                    raise HTTPException(400, f"regex has no group {p.group}")
        else:
            fs = r.get("folders") or []
            cond = fs[p.level] if 0 <= p.level < len(fs) else None
        res.append(dict(id=r["id"], filename=r["filename"], relpath=r.get("relpath", r["filename"]),
                        old=r.get("condition"), new=cond))
        if p.apply and cond and not (p.only_unassigned and r.get("condition")):
            store.set_fields(eid, r["id"], condition=cond, condition_source=p.field)
    return dict(n_matched=sum(1 for x in res if x["new"]), n_total=len(res), rows=res, applied=p.apply)


class AutoLabel(BaseModel):
    scheme: Optional[str] = None     # auto | light | date_light | batch_light | batch_date_light | date
    apply: bool = False
    only_unassigned: bool = True     # True = keep conditions a person chose by hand


@app.post("/api/exps/{eid}/autolabel")
def autolabel(eid: str, a: AutoLabel):
    """Label images from the folder naming (<light>/<capture time>/plant-NN/…). Same reply shape as /pattern."""
    _404(lambda: store.load_exp(eid))
    if a.scheme and a.scheme != "auto" and a.scheme not in naming.SCHEMES:
        raise HTTPException(400, f"unknown scheme {a.scheme}")
    return store.autolabel(eid, a.scheme, a.apply, overwrite=not a.only_unassigned)


# ---------------- frame mode: one photo, several plants -> one cut-out per plant ----------------
class FramePatch(BaseModel):
    seeds: Optional[List[dict]] = None
    params: Optional[dict] = None
    meta: Optional[dict] = None
    auto: bool = False
    renumber: bool = False
    regions: Optional[List[dict]] = None
    hold: Optional[bool] = None


class FrameMetaMany(BaseModel):
    ids: List[str]
    batch: Optional[str] = None      # None or "" = leave as it is
    date: Optional[str] = None
    light: Optional[str] = None
    numbering: str = "keep"          # keep | continue (see frames.set_meta_many)
    start_number: int = 1


class FrameLayout(BaseModel):
    n_plants: int = 0
    order: str = seg_frame.DEFAULT_ORDER
    apply: str = "uncut"             # none | uncut | all


def _frame_out(eid, rec):
    out = dict(rec, summary=frames.summary(rec, eid))
    out.pop("edits", None)
    cut = rec.get("cut")
    if cut:                                   # the cut-outs as they are now (deleted ones dropped)
        imgs = []
        for k, iid in cut["images"].items():
            try:
                imgs.append(dict(store.summary(store.load_img(eid, iid)), plant=int(k)))
            except KeyError:
                pass
        out["cut_images"] = imgs
    return out


@app.get("/api/exps/{eid}/frames")
def frame_list(eid: str):
    _404(lambda: store.load_exp(eid))
    return [frames.summary(r, eid) for r in frames.list_frames(eid)]


@app.get("/api/exps/{eid}/frames/layout")
def frame_layout_get(eid: str):
    return dict(layout=frames.get_layout(_404(lambda: store.load_exp(eid))), orders=seg_frame.ORDERS)


@app.post("/api/exps/{eid}/frames/layout")
def frame_layout_set(eid: str, body: FrameLayout):
    try:
        return _404(lambda: frames.set_layout(eid, body.n_plants, body.order, body.apply))
    except ValueError as ex:
        raise HTTPException(400, str(ex))


class FolderRule(BaseModel):
    plants_each: Optional[int] = None        # None = keep; 0 = one folder is one treatment
    names: Optional[List[str]] = None        # treatment names in capture order (optional)
    batch: Optional[str] = None
    groups: Optional[dict] = None            # {folder: treatment group typed by a person}
    folders: Optional[List[str]] = None      # only these folders (None = all)
    only_blank: bool = False
    keep_manual: bool = True                 # False: units arranged by hand follow the rule again


class FolderAssign(BaseModel):
    items: List[dict]                        # [{ids: [frame ids], light: name}]


@app.get("/api/exps/{eid}/frames/folders")
def frame_folders(eid: str):
    """One row per folder and date: the treatment read from the folder name and the plants per treatment."""
    return _404(lambda: folders.table(eid))


@app.post("/api/exps/{eid}/frames/folders")
def frame_folders_apply(eid: str, body: FolderRule):
    try:
        return _404(lambda: folders.apply_rule(eid, body.plants_each, body.names, body.batch, body.groups, body.folders, body.only_blank, body.keep_manual))
    except (ValueError, TypeError) as ex:
        raise HTTPException(400, str(ex))


@app.post("/api/exps/{eid}/frames/renumber")
def frame_renumber(eid: str):
    try:
        return _404(lambda: folders.renumber(eid))
    except ValueError as ex:
        raise HTTPException(400, str(ex))


@app.post("/api/exps/{eid}/frames/assign")
def frame_assign(eid: str, body: FolderAssign):
    try:
        return _404(lambda: folders.assign(eid, body.items))
    except (ValueError, TypeError) as ex:
        raise HTTPException(400, str(ex))


@app.post("/api/exps/{eid}/frames/meta")
def frame_meta_many(eid: str, body: FrameMetaMany):
    """Batch / date / light (and, optionally, running plant numbers) for many frames at once."""
    try:
        return _404(lambda: frames.set_meta_many(eid, body.ids, body.batch, body.date, body.light, body.numbering, body.start_number))
    except (ValueError, TypeError) as ex:
        raise HTTPException(400, str(ex))


@app.post("/api/exps/{eid}/frames")
async def frame_upload(eid: str, files: List[UploadFile] = File(...), paths: List[str] = Form(default=[])):
    _404(lambda: store.load_exp(eid))
    out = []
    for k, f in enumerate(files):
        if Path(f.filename or "").suffix.lower().lstrip(".") not in IMG_EXT:
            out.append(dict(filename=f.filename, skipped="not an image"))
            continue
        try:
            rec = frames.add(eid, f.filename, await f.read(), paths[k] if k < len(paths) else None)
            out.append(dict(frames.summary(rec, eid), duplicate=bool(rec.get("duplicate"))))
        except ValueError as ex:
            out.append(dict(filename=f.filename, skipped=str(ex)))
    return out


@app.get("/api/exps/{eid}/cutouts.zip")
def cutouts_zip(eid: str, frame: str = "", include_excluded: bool = False):
    """The cut-outs of the frame mode as files: <batch>/<date>/<light>/<batch>_<date>_<light>_plant-NN.png
    (RGBA, native size, alpha = the plant) + manifest.csv + README.txt. frame = one frame id, or all."""
    import csv, io, tempfile, zipfile
    from starlette.background import BackgroundTask
    e = _404(lambda: store.load_exp(eid))
    recs = [r for r in store.list_imgs(eid) if (r.get("meta") or {}).get("image_source") == "frame_cut"
            and (not frame or r["meta"].get("frame_id") == frame) and (include_excluded or not r.get("excluded"))]
    if not recs:
        raise HTTPException(404, "還沒有切出的植株 / no cut-outs yet")
    ppc = e.get("px_per_cm")
    tmp = tempfile.NamedTemporaryFile(prefix="cutouts_", suffix=".zip", dir=store.exp_dir(eid), delete=False)
    tmp.close()
    rows, used = [], set()
    with zipfile.ZipFile(tmp.name, "w", zipfile.ZIP_STORED) as z:
        for r in sorted(recs, key=lambda r: (str(r["meta"].get("date")), str(r["meta"].get("light")), r["meta"].get("plant", 0), r["id"])):
            m = r["meta"]
            parts = [str(m[k]) for k in ("batch", "date", "light") if m.get(k)]
            name = "_".join(parts + [f"plant-{int(m.get('plant', 0)):02d}"])
            path = "/".join(parts + [name + ".png"])
            if path in used:                                  # same light / date / number twice: keep both, tell them apart
                path = path[:-4] + f"_{r['id']}.png"
            used.add(path)
            z.write(store.original_file(eid, r), path)
            t = r.get("traits") or {}
            bx = m.get("frame_bbox") or [None] * 4
            rows.append(dict(file=path, image_id=r["id"], batch=m.get("batch"), date=m.get("date"), time=m.get("time"), light=m.get("light"),
                             plant=m.get("plant"), condition=r.get("condition"), status=r.get("status"), flags=";".join(r.get("flags", [])),
                             reviewed=r.get("reviewed", False), excluded=r.get("excluded", False), frame_file=m.get("frame_file"),
                             frame_x=bx[0], frame_y=bx[1], width_px=bx[2], height_px=bx[3], area_px=t.get("area"),
                             area_cm2=round(t["area"] / ppc / ppc, 4) if ppc and t.get("area") else None, px_per_cm=ppc,
                             runs_out_of_photo=";".join(m.get("frame_touches") or []), touches_plants=";".join(map(str, m.get("frame_contacts") or []))))
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
        z.writestr("manifest.csv", "\ufeff" + buf.getvalue())
        z.writestr("README.txt", "\n".join([
            f"冠層徒長分析 app v{APP_VERSION}：整張切株切出的單株影像（實驗 {e['name']}，{store.now()} 匯出，共 {len(rows)} 株）",
            "",
            "每個 PNG = 一株，RGBA：不透明的像素就是這一株，透明的是背景。",
            "大小和原始照片相同（原尺寸、不縮放），四周各有 30 px 的透明邊。",
            "資料夾：<批次>/<日期>/<光照>/<批次>_<日期>_<光照>_plant-<株號>.png",
            "manifest.csv：每一株的來源照片（frame_file）、在原始照片裡的位置（frame_x, frame_y = 左上角；width_px, height_px），",
            "  面積 area_px、狀態 status（ok 通過／check 待確認）、旗標 flags、",
            "  runs_out_of_photo = 植株超出照片的哪一邊（面積是低估值）、touches_plants = 和哪幾株相接（分界是估計的或手動畫的）。",
            f"比例尺：{ppc} px/cm（area_cm2 = area_px ÷ px/cm²）。" if ppc else "比例尺：這個實驗還沒設定，所以只有像素。影像是原尺寸，之後量到 px/cm 就能換算：面積 cm² = 像素數 ÷ (px/cm)²。",
            "area_px 是 app 量測用的面積（去掉小碎點、補上小洞之後），可能和 PNG 裡不透明的像素數差一點。",
        ]))
    stem = f"cutouts_{eid}" + (f"_{frame}" if frame else "")
    return FileResponse(tmp.name, media_type="application/zip", filename=f"{stem}.zip", background=BackgroundTask(lambda: Path(tmp.name).unlink(missing_ok=True)))


@app.get("/api/exps/{eid}/frames/{fid}")
def frame_get(eid: str, fid: str):
    return _frame_out(eid, _404(lambda: frames.load(eid, fid)))


@app.get("/api/exps/{eid}/frames/{fid}/{kind}")
def frame_file(eid: str, fid: str, kind: str):
    rec = _404(lambda: frames.load(eid, fid))
    if kind == "original":
        return FileResponse(frames.original_file(eid, rec), filename=rec["filename"])
    if kind not in ("view.jpg", "overlay.jpg", "thumb.jpg", "labels.png"):
        raise HTTPException(404, kind)
    if kind == "labels.png":         # the plant number of every pixel of the photo (0 = none, 255 = "not a plant"): what a cut is made from
        return FileResponse(frames.path(eid, fid, kind), media_type="image/png", filename=f"{Path(rec['filename']).stem}__labels.png")
    p = frames.ensure_thumb(eid, rec) if kind == "thumb.jpg" else frames.path(eid, fid, kind)
    if not p.exists():
        raise HTTPException(404, "not drawn (processing error?)")
    return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "max-age=31536000"})


@app.patch("/api/exps/{eid}/frames/{fid}")
def frame_patch(eid: str, fid: str, body: FramePatch):
    try:
        return _frame_out(eid, _404(lambda: frames.update(eid, fid, body.seeds, body.params, body.meta, body.auto, body.renumber, body.regions, body.hold)))
    except (ValueError, TypeError) as ex:
        raise HTTPException(400, str(ex))


@app.post("/api/exps/{eid}/frames/{fid}/cut")
def frame_cut(eid: str, fid: str):
    try:
        rec, made = _404(lambda: frames.cut(eid, fid))
    except ValueError as ex:
        raise HTTPException(400, str(ex))
    store.autolabel(eid, apply=True)          # light / date / batch of the frame -> condition labels
    return _frame_out(eid, rec)


@app.delete("/api/exps/{eid}/frames/{fid}")
def frame_delete(eid: str, fid: str, images: bool = False):
    _404(lambda: frames.delete(eid, fid, with_images=images))
    return {"ok": True}


# ---------------- image database (read-only) ----------------
class LibImport(BaseModel):
    ids: List[int]


def _list(s):
    return [x for x in (s or "").split(",") if x]


@app.get("/api/library")
def lib_overview():
    return library.overview()


@app.get("/api/library/plants")
def lib_plants(batch: str = "", dates: str = "", lights: str = "", plant: int = 0, limit: int = Query(1500, le=6000)):
    if not library.available():
        raise HTTPException(404, "image database not found on this host")
    return library.query(batch or None, _list(dates), _list(lights), plant or None, limit=limit)


@app.get("/api/library/ids")
def lib_ids(batch: str = "", dates: str = "", lights: str = "", plant: int = 0):
    """Ids of the records with a colour image that match the filter (what an import would take)."""
    if not library.available():
        raise HTTPException(404, "image database not found on this host")
    return library.ids(batch or None, _list(dates), _list(lights), plant or None)


@app.get("/api/library/img/{pid}")
def lib_img(pid: int, size: int = 160):
    """size = longest side of the thumbnail; size=0 → the original PNG."""
    try:
        if size <= 0:
            row = library.get(pid)
            return FileResponse(library.file_of(row), media_type="image/png", filename=library.relpath_of(row).replace("/", "_"))
        return FileResponse(library.thumb(pid, min(max(size, 32), 1600)), media_type="image/png",
                            headers={"Cache-Control": "max-age=86400"})
    except KeyError as ex:
        raise HTTPException(404, f"not found: {ex}")


@app.post("/api/exps/{eid}/import_library")
def lib_import(eid: str, body: LibImport):
    """Copy the chosen database plants into the experiment (segmented on the way in, naming kept)."""
    _404(lambda: store.load_exp(eid))
    if len(body.ids) > 60:
        raise HTTPException(400, "at most 60 per request")

    def one(pid):
        try:
            row = library.get(pid)
            data = library.file_of(row).read_bytes()
        except KeyError as ex:
            return dict(library_id=pid, skipped=f"no colour image ({ex})")
        rel = library.relpath_of(row)
        rec = store.add_image(eid, rel.rsplit("/", 1)[-1], data, rel, meta=library.meta_of(row))
        return dict(store.summary(rec), duplicate=bool(rec.get("duplicate")), library_id=pid)

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(4) as ex:
        return list(ex.map(one, body.ids))


def _conds(s):
    return [c for c in (s or "").split(",") if c] or None


@app.get("/api/exps/{eid}/evaluate")
def exp_eval(eid: str, trait: str = "solidity", conditions: str = "", control: str = "",
             include_unreviewed: bool = True):
    _404(lambda: store.load_exp(eid))
    return evaluate(eid, _conds(conditions), control or None, trait, include_unreviewed)


@app.get("/api/exps/{eid}/growth")
def exp_growth(eid: str, trait: str = "solidity", batch: str = "", lights: str = "", d0: str = "", d1: str = "", control: str = "",
               include_unreviewed: bool = True):
    """Growth curves per treatment, one line per plant, and the paired change between two dates (backend/growth.py)."""
    e = _404(lambda: store.load_exp(eid))
    return growth.growth(eid, trait, batch or None, _conds(lights), d0 or None, d1 or None, control or e.get("control_light"), include_unreviewed)


@app.get("/api/exps/{eid}/export.xlsx")
def exp_export(eid: str, conditions: str = "", control: str = "", include_unreviewed: bool = True):
    e = _404(lambda: store.load_exp(eid))
    data = export_xlsx(eid, _conds(conditions), control or None, include_unreviewed)
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="canopy_{e["id"]}.xlsx"'})


# ---------------- built front end ----------------
DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if DIST.exists():
    app.mount("/", StaticFiles(directory=DIST, html=True), name="ui")
