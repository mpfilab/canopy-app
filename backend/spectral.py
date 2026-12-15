"""Reflectance bands of the multispectral instrument (v0.15): band photos next to a colour photo -> reflectance and
vegetation indices of every plant cut from that photo.

Files. One capture of the instrument is a set of files with the same stem:
    <capture>__Color.png            the colour photo the plants are cut from (an ordinary frame, see frames.py)
    <capture>__L405.png ... L980    one 16-bit greyscale photo per band, on the same pixel grid as the colour photo
Band photos are kept in  data/experiments/<eid>/bands/<key>/L<nm>.png  (+ info.json); key = folder + capture, so a
band photo finds its colour photo whichever is uploaded first.

Reflectance. Every band PNG carries an sBIT chunk: the number of significant bits (11 or 12) the capture program chose
for that band in that capture.
    reflectance = DN16 / 2**(16 - sBIT) / 4095          (0-1; x 100 = the "Reflectivity (%)" of the vendor's program)
Found on 2026-12-03 by reproducing the vendor's Excel export on 7 captures with different sBIT patterns (mean difference
0-3 % on plants of the same size; without sBIT the 11-bit bands are off by exactly 2). What "100 %" stands for (the
capture program's white reference) was not checked.

Plant value = mean over the plant's pixels in the frame's label map (the same pixels as the cut-out), after removing a
one-pixel rim where that keeps most of the plant: the bands sit within about half a pixel of the colour photo (L980:
one pixel), so rim pixels mix leaf and background.

A band in which more than 1 % of the plant's pixels sit at the 16-bit ceiling (an over-exposed band photo) gets no
value for that plant, and neither do the indices that use it (`dropped_bands`).

Indices are editable formulas (indices.py); the shipped list is PlantCV's spectral_index module (PI, 2026-12-03:
"use PlantCV's, so a publication has something to stand on"). They are computed per pixel from reflectance (0-1) and
averaged over the plant.

Band cut-outs. When a frame is cut, every plant also gets its 16 band cut-outs in one file,
    <image id>.bands.npz : nm, data (uint16, rows x cols x bands), mask, sbit, sat, bbox
on the same pixel grid as the colour cut-out (same box, same margin), background zero, and on ONE scale for every band:
    value / 655.2 = reflectance %          (the 11-bit bands of the instrument are halved; nothing is lost, the sensor has 12 bits)
The numbers of a plant are computed from this file, so formulas can be changed and recomputed after the big band photos
were deleted. cutouts.zip can hand the band cut-outs out as 16-bit PNG (sBIT = 12) for the collaborators' database.
"""
import hashlib
import json
import re
import struct
import zlib
from pathlib import Path

import cv2
import numpy as np

import indices
import store

BAND_NAME = re.compile(r"^(?P<cap>.+?)__L(?P<nm>\d{3,4})\.png$", re.I)
EXTRA_NAME = re.compile(r"__(L[A-Za-z][\w-]*|complete)\.png$|\.ini$", re.I)     # vendor index pictures, capture marker, settings
KNOWN = [405, 430, 450, 475, 500, 540, 600, 630, 680, 700, 730, 770, 800, 850, 900, 980]
FULL = 4095.0
UNIT = 16 * FULL              # band cut-outs: value / UNIT = reflectance 0-1 (value / 655.2 = %)
EPS = 1e-6
MAX_SATURATED = 0.01          # a band with more of the plant's pixels at the 16-bit ceiling is left out for that plant
VERSION = 3                   # goes into the signature: raise it when the numbers are computed differently


def band_key(nm):
    return f"refl_{int(nm)}"


def docs(bands=KNOWN):
    """Explanations in the shape of traits.TRAIT_DOCS (tooltips, guide page, Excel how_measured): bands, then indices."""
    out = {}
    for nm in bands:
        out[band_key(nm)] = dict(
            zh=f"反射率 {nm} nm", en=f"Reflectance {nm} nm", unit="%",
            meaning=f"這一株在 {nm} nm 反射了多少光（100% = 儀器的白色參考）。",
            how="波段照片上屬於這一株的像素（去掉最外圈一個像素），反射率取平均。",
            formula="反射率(%) = DN16 ÷ 2^(16 − sBIT) ÷ 4095 × 100；sBIT 是每個波段 PNG 檔頭記的有效位元數（11 或 12）",
            caveat="換算規則是對照廠商軟體的 Excel 找出來的（7 次拍攝，差 0–3%）；100% 對應的白色參考沒有另外查證。")
    for r in indices.rows(list(bands)):
        if r.get("error"):
            continue
        used = "、".join(f"R{w}→{b} nm" for w, b in r["uses"].items() if int(w) != b)
        out[r["key"]] = dict(zh=r["name"], en="", unit="無單位", meaning=r["meaning"], bands=sorted(set(r["uses"].values())),
                             how="每個像素先用反射率（0–1）算出指數，再對這一株的像素取平均。",
                             formula=f"{r['formula']}　（{r['source']}）" + (f"　實際用的波段：{used}" if used else ""),
                             caveat=(r["note"] + (" " if r["note"] else "") + ("" if r["available"] else "這台儀器沒有夠近的波段：" + "、".join(f"{w} nm" for w in r["missing"]) + "，所以沒有數值。")).strip())
    return out


def labels(bands=KNOWN):
    return {k: d["zh"] for k, d in docs(bands).items()}


def index_keys(bands=KNOWN):
    return [r["key"] for r in indices.rows(list(bands)) if r.get("available")]


# ---------------------------------------------------------------- files

def parse_band_name(filename):
    """(capture, nm) when the file name is a band photo of the instrument, else None."""
    m = BAND_NAME.match(Path(filename).name)
    return (m["cap"], int(m["nm"])) if m else None


def is_extra(filename):
    """Other files of an instrument folder that are neither a photo to cut nor a band (index pictures, markers)."""
    return bool(EXTRA_NAME.search(Path(filename).name))


def capture_of(relpath):
    """(folder, capture) of a frame or band path: 'A/2026-06-10_09-58-27__Color.png' -> ('A', '2026-06-10_09-58-27')."""
    p = (relpath or "").replace("\\", "/").strip("/")
    folder, _, name = p.rpartition("/")
    return folder, Path(name).stem.split("__")[0]


def _key(folder, capture):
    return hashlib.sha1(f"{folder}\n{capture}".encode()).hexdigest()[:16]


def _dir(eid, key):
    return store.exp_dir(eid) / "bands" / key


def read_sbit(data):
    """Significant bits from the PNG's sBIT chunk (first value), or None."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    pos = 8
    while pos + 8 <= len(data):
        n, kind = struct.unpack(">I4s", data[pos:pos + 8])
        if kind == b"sBIT" and n >= 1:
            return data[pos + 8]
        if kind in (b"IDAT", b"IEND"):
            return None
        pos += 12 + n
    return None


def add_band(eid, filename, data, relpath=None):
    """Keep one band photo. Returns dict(capture, nm, sbit, size). ValueError when it is not a usable band photo."""
    hit = parse_band_name(filename)
    if not hit:
        raise ValueError("檔名不是波段照片（要像 2026-06-10_09-58-27__L630.png）")
    capture, nm = hit
    sbit = read_sbit(data[:4096])
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)
    if img is None or img.ndim != 2 or img.dtype != np.uint16:
        raise ValueError("波段照片要是 16-bit 灰階 PNG")
    if sbit is None:
        raise ValueError("PNG 檔頭沒有有效位元數（sBIT），無法換算反射率：請用儀器輸出的原始檔，不要另存")
    if not (8 <= sbit <= 12):
        raise ValueError(f"PNG 檔頭的有效位元數是 {sbit}，這台儀器只會寫 11 或 12：請確認是儀器輸出的原始檔")
    folder, _ = capture_of(relpath or filename)
    with store.lock(eid):
        d = _dir(eid, _key(folder, capture))
        d.mkdir(parents=True, exist_ok=True)
        (d / f"L{nm}.png").write_bytes(data)
        f = d / "info.json"
        info = json.loads(f.read_text()) if f.exists() else dict(folder=folder, capture=capture, bands={})
        info.pop("frames_deleted", None)                      # band photos are back
        info["bands"][str(nm)] = dict(sbit=int(sbit), size=[int(img.shape[1]), int(img.shape[0])], sha1=hashlib.sha1(data).hexdigest(), added=store.now())
        store._write_json(f, info)
        _BY_CAPTURE.pop(eid, None)
    return dict(capture=capture, nm=nm, sbit=int(sbit), size=[int(img.shape[1]), int(img.shape[0])])


_BY_CAPTURE = {}      # eid -> (mtime of bands/, {capture: [key of every band folder of that capture]})


def _by_capture(eid):
    root = store.exp_dir(eid) / "bands"
    if not root.exists():
        return {}
    stamp = root.stat().st_mtime_ns
    hit = _BY_CAPTURE.get(eid)
    if hit and hit[0] == stamp:
        return hit[1]
    out = {}
    for f in root.glob("*/info.json"):
        try:
            out.setdefault(json.loads(f.read_text())["capture"], []).append(f.parent.name)
        except (ValueError, KeyError, OSError):
            continue
    _BY_CAPTURE[eid] = (stamp, out)
    return out


def band_dir(eid, relpath):
    """Folder with the band photos of the capture a frame (or band) path belongs to.

    Same folder + same capture time when there is one. Otherwise the band photos of the same capture time that came
    under another folder name, when the experiment has exactly one such set: the colour photos were uploaded from a
    copy without bands and the bands came later from the instrument's folder, whose name or depth differs. Two sets
    with the same capture time and neither under the frame's folder: no guess."""
    folder, capture = capture_of(relpath)
    d = _dir(eid, _key(folder, capture))
    if (d / "info.json").exists():
        return d
    same = _by_capture(eid).get(capture) or []
    return _dir(eid, same[0]) if len(same) == 1 and (_dir(eid, same[0]) / "info.json").exists() else d


def info_for(eid, relpath):
    """info.json of the capture a frame belongs to, or None."""
    f = band_dir(eid, relpath) / "info.json"
    return json.loads(f.read_text()) if f.exists() else None


def band_count(eid, relpath):
    """(number of bands, True when the big band photos were deleted and only the plants' cut-outs remain)."""
    i = info_for(eid, relpath)
    return (len(i["bands"]), bool(i.get("frames_deleted"))) if i else (0, False)


def signature(info):
    """Changes when a band photo of the capture is added or replaced."""
    return hashlib.sha1(json.dumps([VERSION, {k: v["sha1"] for k, v in sorted(info["bands"].items())}]).encode()).hexdigest()[:12]


def delete_for(eid, relpath):
    d = band_dir(eid, relpath)
    if d.exists():
        for f in d.iterdir():
            f.unlink()
        d.rmdir()
        _BY_CAPTURE.pop(eid, None)


# ---------------------------------------------------------------- colour photo from bands

# The instrument builds its colour photo from three bands (Color.ini: R = L630, G = L540, B = L450) and does not always
# save it: on 2026-12-12, 1,070 of 2,600 captures on the instrument computer had band photos only. The curve below is
# what the instrument's program does to reflectance (0-1) to get the 8-bit value: read off three of its own colour
# photos next to their band photos (lettuce 2026-06-02, tomato 2026-09-11, banana leaf 2026-10-08; the three agree to
# within one grey level at every point, every channel the same curve). It tops out at reflectance 0.59.
COLOUR_BANDS = dict(r=630, g=540, b=450)
_CURVE = [(0.0, 0), (0.0045, 4), (0.009, 11), (0.0125, 17), (0.0174, 21), (0.021, 26), (0.025, 30), (0.0288, 33), (0.0326, 37),
          (0.0376, 40), (0.0414, 43), (0.0452, 47), (0.0485, 49), (0.0547, 53), (0.0647, 60), (0.0749, 68), (0.0851, 73),
          (0.0952, 79), (0.1051, 84), (0.1149, 90), (0.125, 94), (0.1352, 100), (0.1453, 106), (0.1551, 109), (0.165, 115),
          (0.1749, 118), (0.1848, 123), (0.1949, 127), (0.2122, 135), (0.2374, 144), (0.2627, 155), (0.2859, 163),
          (0.3122, 172), (0.3376, 181), (0.3628, 189), (0.3869, 196), (0.4104, 204), (0.4362, 212), (0.4617, 221),
          (0.4863, 228), (0.5106, 234), (0.5365, 242), (0.5648, 250), (0.59, 255)]


def colour_from_reflectance(r, g, b):
    """Three reflectance pictures (0-1) -> 8-bit BGR picture, through the instrument's own curve."""
    xs, ys = np.array([p[0] for p in _CURVE], np.float32), np.array([p[1] for p in _CURVE], np.float32)
    return np.dstack([np.interp(c, xs, ys) for c in (b, g, r)]).round().astype(np.uint8)


def compose_colour(d, info):
    """Colour photo of a capture from its band photos in folder `d` (info = its info.json), or None when one of the
    three bands is missing or of another size."""
    need = [str(COLOUR_BANDS[c]) for c in "rgb"]
    if any(n not in info["bands"] for n in need) or len({tuple(info["bands"][n]["size"]) for n in need}) != 1:
        return None
    chans = []
    for n in need:
        dn = cv2.imread(str(d / f"L{n}.png"), cv2.IMREAD_UNCHANGED)
        if dn is None:
            return None
        chans.append(reflectance(dn, info["bands"][n]["sbit"]))
    return colour_from_reflectance(*chans)


# ---------------------------------------------------------------- numbers

def reflectance(dn, sbit):
    """16-bit values of a band photo -> reflectance 0-1 (float32)."""
    return dn.astype(np.float32) / float(2 ** (16 - int(sbit))) / FULL


def unify(dn, sbit):
    """16-bit values of a band photo -> uint16 on the common scale of the band cut-outs (value / UNIT = reflectance)."""
    return (dn >> (12 - int(sbit))) if sbit < 12 else dn


def core(mask):
    """The plant's pixels without a one-pixel rim, when that keeps at least 60 % (and 200 px) of them."""
    m = (mask > 0).astype(np.uint8)
    inner = cv2.erode(m, np.ones((3, 3), np.uint8))
    n, k = int(m.sum()), int(inner.sum())
    return (inner > 0, True) if k >= 200 and k >= 0.6 * n else (m > 0, False)


def crop_path(eid, iid):
    return store.img_path(eid, iid, "bands.npz")


def load_crop(eid, iid):
    f = crop_path(eid, iid)
    if not f.exists():
        return None
    with np.load(f) as z:
        return {k: z[k] for k in z.files}


def measure(crop):
    """Numbers of one plant from its band cut-outs (see load_crop): dict(values={refl_<nm>: %, <index>: value},
    n_px, rim_removed, saturated_px, dropped_bands, sbit, not_computed, index_sig) or None for an empty mask."""
    use, rim = core(crop["mask"])
    n = int(use.sum())
    if not n:
        return None
    nm = [int(x) for x in crop["nm"]]
    R, values, dropped, spread = {}, {}, [], {}
    for j, w in enumerate(nm):
        if int(crop["sat"][j]) > MAX_SATURATED * n:      # an over-exposed band photo: its mean would be wrong; leave it out
            dropped.append(w)
            continue
        R[w] = crop["data"][..., j][use].astype(np.float32) / UNIT
        values[band_key(w)] = round(float(R[w].mean()) * 100, 3)
        spread[band_key(w)] = [round(float(np.median(R[w])) * 100, 3), round(float(R[w].std()) * 100, 3)]
    idx, why = indices.compute(R, sorted(R), spread)
    values.update(idx)
    return dict(values=values, spread=spread, n_px=n, rim_removed=rim, saturated_px=int(crop["sat"].max()) if len(nm) else 0, dropped_bands=dropped,
                sbit={str(w): int(s) for w, s in zip(nm, crop["sbit"])}, not_computed=why, index_sig=indices.signature(sorted(R)))


def crops_for_frame(eid, relpath, labels, size, margin):
    """{plant number: band cut-outs} for every plant of a frame's label map, in the box of the colour cut-out
    (seg_frame.cut_plant: bounding box + margin). {} when the capture has no band photos (or they were deleted)."""
    info = info_for(eid, relpath)
    if not info or not info["bands"] or info.get("frames_deleted"):
        return {}
    d = band_dir(eid, relpath)
    bands = {}
    for nm, b in info["bands"].items():
        if b["size"] != list(size):
            continue
        dn = cv2.imread(str(d / f"L{nm}.png"), cv2.IMREAD_UNCHANGED)
        if dn is not None and dn.shape == labels.shape:
            bands[int(nm)] = (dn, int(b["sbit"]))
    out, mg = {}, int(margin)
    if not bands:
        return out
    order = sorted(bands)
    for k in (int(v) for v in np.unique(labels) if v):
        ys, xs = np.nonzero(labels == k)
        y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
        m = labels[y0:y1, x0:x1] == k
        use, _ = core(m)
        data = np.zeros((y1 - y0 + 2 * mg, x1 - x0 + 2 * mg, len(order)), np.uint16)
        mask = np.zeros(data.shape[:2], np.uint8)
        mask[mg:mg + (y1 - y0), mg:mg + (x1 - x0)] = m * 255
        sat = []
        for j, w in enumerate(order):
            dn, sbit = bands[w]
            part = dn[y0:y1, x0:x1]
            sat.append(int((part[use] >= 65535).sum()))
            data[mg:mg + (y1 - y0), mg:mg + (x1 - x0), j] = unify(part, sbit) * m
        out[k] = dict(nm=np.array(order, np.int16), data=data, mask=mask, sbit=np.array([bands[w][1] for w in order], np.uint8),
                      sat=np.array(sat, np.int32), bbox=np.array([x0 - mg, y0 - mg, data.shape[1], data.shape[0]], np.int32))
    return out


def attach(eid, rec, crop, bands_sig):
    """Save a plant's band cut-outs next to its image record and put the numbers in the record (not saved here)."""
    np.savez_compressed(crop_path(eid, rec["id"]), **crop)
    m = measure(crop)
    if m:
        rec["spectral"] = dict(m, bands_sig=bands_sig, at=store.now())
    return rec


def recompute(eid):
    """After a formula was added or changed: redo the numbers of the plants whose band cut-outs are stored.
    Returns dict(plants=n redone, current=n already up to date)."""
    done = same = 0
    with store.lock(eid):
        for rec in store.list_imgs(eid):
            sp = rec.get("spectral")
            if not sp:
                continue
            bands = sorted(int(k[5:]) for k in sp["values"] if k.startswith("refl_"))
            if sp.get("index_sig") == indices.signature(bands):
                same += 1
                continue
            crop = load_crop(eid, rec["id"])
            if crop is None:
                continue
            m = measure(crop)
            if m:
                rec["spectral"] = dict(m, bands_sig=sp.get("bands_sig"), at=store.now())
                rec["rev"] = rec.get("rev", 0) + 1
                store.save_img(eid, rec)
                done += 1
    return dict(plants=done, current=same)


def n_stale(recs):
    """How many plants carry numbers computed with an older list of formulas."""
    n, cache = 0, {}
    for rec in recs:
        sp = rec.get("spectral")
        if sp:
            bands = tuple(sorted(int(k[5:]) for k in sp["values"] if k.startswith("refl_")))
            if bands not in cache:
                cache[bands] = indices.signature(list(bands))
            n += sp.get("index_sig") != cache[bands]
    return n


def wavelengths(values):
    """Sorted band wavelengths present in a values dict."""
    return sorted(int(k[5:]) for k in values if k.startswith("refl_"))


# ---------------------------------------------------------------- pictures and files of a plant's band cut-outs

def _png16(img):
    """16-bit PNG with sBIT = 12, so the file says what it holds (value / 655.2 = reflectance %)."""
    png = cv2.imencode(".png", img)[1].tobytes()
    chunk = b"sBIT" + bytes([12])
    return png[:33] + struct.pack(">I", 1) + chunk + struct.pack(">I", zlib.crc32(chunk)) + png[33:]


def band_pngs(crop):
    """[(nm, png bytes)] of a plant's band cut-outs, and the mask PNG."""
    return [(int(w), _png16(np.ascontiguousarray(crop["data"][..., j]))) for j, w in enumerate(crop["nm"])], cv2.imencode(".png", crop["mask"])[1].tobytes()


def sheet(crop, values=None, tile=220):
    """One picture of all band cut-outs of a plant (4 per row), each stretched to its own brightest plant pixels and
    labelled with the wavelength and the mean reflectance: for looking, not for measuring."""
    tiles, m = [], crop["mask"] > 0
    for j, w in enumerate(crop["nm"]):
        a = crop["data"][..., j].astype(np.float32)
        hi = float(np.percentile(a[m], 99.5)) if m.any() else 1.0
        g = np.clip(a / max(hi, 1.0) * 255, 0, 255).astype(np.uint8)
        f = tile / max(g.shape)
        g = cv2.resize(g, (max(1, int(round(g.shape[1] * f))), max(1, int(round(g.shape[0] * f)))), interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_NEAREST)
        t = np.full((tile + 26, tile, 3), 24, np.uint8)
        y, x = (tile - g.shape[0]) // 2, (tile - g.shape[1]) // 2
        t[y:y + g.shape[0], x:x + g.shape[1]] = g[..., None]
        v = (values or {}).get(band_key(int(w)))
        cv2.putText(t, f"{int(w)} nm" + (f"  {v:.1f}%" if v is not None else "  --"), (6, tile + 19), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (235, 235, 235), 1, cv2.LINE_AA)
        tiles.append(t)
    while len(tiles) % 4:
        tiles.append(np.full_like(tiles[0], 24))
    return np.vstack([np.hstack(tiles[i:i + 4]) for i in range(0, len(tiles), 4)])


def delete_frame_bands(eid, relpaths):
    """Delete the big band photos of the captures in `relpaths` (frame paths); the list of bands stays in info.json.
    Returns the bytes freed."""
    freed = 0
    for rel in relpaths:
        d = band_dir(eid, rel)
        f = d / "info.json"
        if not f.exists():
            continue
        info = json.loads(f.read_text())
        for p in d.glob("L*.png"):
            freed += p.stat().st_size
            p.unlink()
        info["frames_deleted"] = store.now()
        store._write_json(f, info)
    return freed


def index_map(crop, key, lo=None, hi=None, side=640, cmap="viridis", bar=True):
    """Picture of one value over the plant (a band's reflectance in %, or an index): where on the leaves it is high or
    low. Colours run from lo to hi (default: the 2nd to 98th percentile of this plant's pixels); values outside get
    the end colours. Same idea as PlantCV's visualize.pseudocolor. bar=True adds a colour bar on the right;
    bar=False gives the picture alone, pixel for pixel on the cut-out's grid when side is None (the page draws markers
    over it). Returns (BGR image, lo, hi) or None when the value cannot be computed."""
    import display
    got = display.pixel_values(crop, key)
    if got is None:
        return None
    v, ok = got
    if not ok.any():
        return None
    lo = float(np.percentile(v[ok], 2)) if lo is None else float(lo)
    hi = float(np.percentile(v[ok], 98)) if hi is None else float(hi)
    if hi <= lo:
        hi = lo + 1e-6
    table = display.lut(cmap if cmap in display.CMAPS else "viridis")
    g = np.clip((np.where(ok, v, lo) - lo) / (hi - lo) * 255, 0, 255)
    img = table[g.astype(np.uint8)]
    img[~ok] = (28, 28, 28)
    if side:
        f = side / max(img.shape[:2])
        img = cv2.resize(img, (max(1, int(round(img.shape[1] * f))), max(1, int(round(img.shape[0] * f)))), interpolation=cv2.INTER_NEAREST if f > 1 else cv2.INTER_AREA)
    if not bar:
        return np.ascontiguousarray(img), lo, hi
    strip = table[np.tile(np.linspace(255, 0, img.shape[0]).round().astype(np.uint8)[:, None], (1, 22))]
    pad = np.full((img.shape[0], 96, 3), 28, np.uint8)
    pad[:, 10:32] = strip
    fmt = lambda x: f"{x:.1f}" if abs(x) >= 10 else f"{x:.3f}"
    for y, t in ((16, fmt(hi)), (img.shape[0] // 2 + 5, fmt((lo + hi) / 2)), (img.shape[0] - 8, fmt(lo))):
        cv2.putText(pad, t, (36, y), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (235, 235, 235), 1, cv2.LINE_AA)
    return np.hstack([img, pad]), lo, hi
