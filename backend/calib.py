"""Scale calibration profiles: a photo of a ruler -> px per cm.

data/calibrations/<cid>/{calib.json, original.<ext>, view.jpg}

A profile holds one photo (taken with the same camera, height and resolution as the plant photos) and one or
more measured segments. A segment is two points clicked on the ruler plus the real length between them.
  segment px        = hypot(x2 - x1, y2 - y1)              (pixel coordinates of the EXIF-rotated image, the same
                                                            pixel grid store.read_image gives the plant photos)
  segment px_per_cm = px / length_cm
  profile px_per_cm = sum(px) / sum(length_cm)             (length-weighted: long segments count more)
  spread_pct        = (max - min of the segment px_per_cm) / profile px_per_cm * 100   (lens distortion, tilt, clicks)
The scale holds only in the plane the ruler lay in. A leaf h cm above that plane, camera D cm above the plane,
looks longer by D / (D - h)  (see height_bias).
An experiment that uses a profile keeps a snapshot (store.set_scale), so deleting or editing a profile never
changes numbers that were already reported without the user choosing to re-apply it.
"""
import datetime
import hashlib
import io
import json
import math
import os
import re
import shutil
import threading
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

ROOT = Path(os.environ.get("CANOPY_DATA", Path(__file__).resolve().parent.parent / "data")) / "calibrations"
ROOT.mkdir(parents=True, exist_ok=True)
_lock = threading.RLock()
SPREAD_WARN = 2.0          # % ; above this the segments disagree more than careful clicking explains
MIN_SEGMENT_PX = 50        # a shorter segment makes a 1-px click error worth more than 2 %
EXTS = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"}

FORMULAS = {
    "segment": "每一段：px = √((x2−x1)² + (y2−y1)²)；px/cm = px ÷ 實際長度(cm)",
    "px_per_cm": "校正檔的比例尺 = 各段像素數的總和 ÷ 各段實際長度的總和（長的段權重較大）",
    "spread_pct": f"各段差異 = (各段 px/cm 的最大 − 最小) ÷ 比例尺 × 100%；超過 {SPREAD_WARN:.0f}% 會提醒（鏡頭邊緣變形、尺沒放平、點歪）",
    "convert": "長度(cm) = 像素 ÷ px/cm；面積(cm²) = 像素數 ÷ (px/cm)²",
    "height_bias": "比例尺只在尺所在的平面準確。相機離該平面 D cm、葉片高出 h cm 時，長度被放大 D ÷ (D − h) 倍，面積是它的平方",
}


def now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def _dir(cid):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", cid or ""):
        raise KeyError(cid)
    return ROOT / cid


def _write(c):
    f = _dir(c["id"]) / "calib.json"
    tmp = f.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(c, ensure_ascii=False, indent=1))
    tmp.replace(f)


def load(cid):
    f = _dir(cid) / "calib.json"
    if not f.exists():
        raise KeyError(cid)
    return json.loads(f.read_text())


def list_all():
    out = [json.loads(f.read_text()) for f in ROOT.glob("*/calib.json")]
    return sorted(out, key=lambda c: c["created"], reverse=True)


def to_view(im):
    """8-bit RGB for the browser. 16-bit / float frames (instrument bands) are stretched between their 0.5 and 99.5 percentiles."""
    if im.mode in ("I;16", "I;16B", "I;16L", "I", "F"):
        a = np.asarray(im).astype(np.float64)
        lo, hi = np.percentile(a, [0.5, 99.5])
        a = np.clip((a - lo) / max(hi - lo, 1e-9), 0, 1) * 255
        return Image.fromarray(a.astype(np.uint8)).convert("RGB"), True
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGBA", im.size, (60, 60, 60, 255))
        return Image.alpha_composite(bg, im).convert("RGB"), False
    return im.convert("RGB"), False


def create(name, filename, data, notes=""):
    name = (name or "").strip()
    if not name:
        raise ValueError("請輸入校正檔名稱 / name required")
    ext = Path(filename or "").suffix.lower()
    if ext not in EXTS:
        raise ValueError(f"不支援的檔案類型 {ext or '(無副檔名)'}；請用 PNG、JPG、TIFF、WebP 或 BMP")
    try:
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
        im.load()
    except Exception as ex:
        raise ValueError(f"無法讀取圖片 / cannot read image: {ex}")
    view, stretched = to_view(im)
    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_")[:30] or "scale"
    with _lock:
        base = cid = f"{datetime.datetime.now():%Y%m%d_%H%M%S}_{slug}"
        k = 1
        while (ROOT / cid).exists():
            k += 1
            cid = f"{base}-{k}"
        d = _dir(cid)
        d.mkdir(parents=True)
        (d / f"original{ext}").write_bytes(data)
        view.save(d / "view.jpg", format="JPEG", quality=92)
        c = dict(id=cid, name=name, notes=notes or "", created=now(), updated=now(),
                 image=dict(filename=filename, width=view.width, height=view.height, sha256=hashlib.sha256(data).hexdigest(),
                            stored=f"original{ext}", mode=im.mode, stretched_for_display=stretched),
                 camera_distance_cm=None, segments=[], px_per_cm=None, n_segments=0, spread_pct=None, warnings=[])
        _write(c)
    return c


def summarise(segments, width, height):
    """Validate the segments and compute the profile numbers. Raises ValueError with a message for the user."""
    segs = []
    for k, s in enumerate(segments or [], 1):
        try:
            x1, y1, x2, y2, cm = (float(s[q]) for q in ("x1", "y1", "x2", "y2", "length_cm"))
        except (KeyError, TypeError, ValueError):
            raise ValueError(f"第 {k} 段資料不完整 / segment {k} is incomplete")
        if not all(map(math.isfinite, (x1, y1, x2, y2, cm))):
            raise ValueError(f"第 {k} 段有不是數字的值")
        if cm <= 0:
            raise ValueError(f"第 {k} 段的實際長度要大於 0 cm")
        if not (-0.5 <= x1 <= width and -0.5 <= x2 <= width and -0.5 <= y1 <= height and -0.5 <= y2 <= height):
            raise ValueError(f"第 {k} 段的點在圖片外面")
        px = math.hypot(x2 - x1, y2 - y1)
        if px < 2:
            raise ValueError(f"第 {k} 段的兩個點幾乎在同一個位置")
        segs.append(dict(x1=round(x1, 2), y1=round(y1, 2), x2=round(x2, 2), y2=round(y2, 2), length_cm=cm,
                         px=round(px, 2), px_per_cm=round(px / cm, 4)))
    if not segs:
        return dict(segments=[], px_per_cm=None, n_segments=0, spread_pct=None, warnings=[])
    ppc = sum(s["px"] for s in segs) / sum(s["length_cm"] for s in segs)
    vals = [s["px_per_cm"] for s in segs]
    spread = (max(vals) - min(vals)) / ppc * 100 if len(segs) > 1 else None
    warn = []
    if len(segs) == 1:
        warn.append("只量了一段：無法檢查鏡頭邊緣的變形或點歪。建議在畫面中央和邊緣、橫向和直向各量一段。")
    if spread is not None and spread > SPREAD_WARN:
        warn.append(f"各段相差 {spread:.1f}%（超過 {SPREAD_WARN:.0f}%）：檢查端點有沒有點準、尺有沒有放平；如果只有邊緣的段不同，是鏡頭變形，邊緣的植株會差這麼多。")
    short = [k for k, s in enumerate(segs, 1) if s["px"] < MIN_SEGMENT_PX]
    if short:
        warn.append(f"第 {'、'.join(map(str, short))} 段不到 {MIN_SEGMENT_PX} 像素：點歪 1 個像素就差 2% 以上，請量長一點。")
    return dict(segments=segs, px_per_cm=round(ppc, 4), n_segments=len(segs),
                spread_pct=None if spread is None else round(spread, 2), warnings=warn)


def update(cid, name=None, notes=None, camera_distance_cm=None, segments=None, clear_distance=False):
    with _lock:
        c = load(cid)
        if name is not None:
            if not name.strip():
                raise ValueError("請輸入校正檔名稱 / name required")
            c["name"] = name.strip()
        if notes is not None:
            c["notes"] = notes
        if clear_distance:
            c["camera_distance_cm"] = None
        elif camera_distance_cm is not None:
            if not (math.isfinite(camera_distance_cm) and camera_distance_cm > 0):
                raise ValueError("相機距離要大於 0 cm")
            c["camera_distance_cm"] = float(camera_distance_cm)
        if segments is not None:
            c.update(summarise(segments, c["image"]["width"], c["image"]["height"]))
        c["updated"] = now()
        _write(c)
    return c


def delete(cid):
    with _lock:
        load(cid)
        shutil.rmtree(_dir(cid))


def view_path(cid):
    p = _dir(cid) / "view.jpg"
    if not p.exists():
        raise KeyError(cid)
    return p


def height_bias(distance_cm, heights=(2, 5, 10)):
    """How much longer (and larger in area) something h cm above the ruler plane looks, in %."""
    if not distance_cm:
        return []
    out = []
    for h in heights:
        if h < distance_cm:
            f = distance_cm / (distance_cm - h)
            out.append(dict(height_cm=h, length_pct=round((f - 1) * 100, 1), area_pct=round((f * f - 1) * 100, 1)))
    return out


def snapshot(c):
    """What an experiment keeps when it uses this profile."""
    if not c.get("px_per_cm"):
        raise ValueError("這個校正檔還沒有量任何一段 / this profile has no measured segment yet")
    return dict(source="calibration", calibration_id=c["id"], name=c["name"], px_per_cm=c["px_per_cm"],
                n_segments=c["n_segments"], spread_pct=c["spread_pct"], image=c["image"]["filename"],
                image_size=[c["image"]["width"], c["image"]["height"]], camera_distance_cm=c.get("camera_distance_cm"),
                calibration_updated=c["updated"], applied_at=now())
