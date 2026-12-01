"""Read batch / date / light / plant number out of a folder path.

The instrument pipeline (and the lab's Greenhouse image database) writes one plant per folder:

    <light>/<capture time>/plant-NN/Color.png        e.g.  A-1/2026-06-08_13-48-07/plant-03/Color.png
    <batch>/<date>/<light>/plant-NN/Color.png        e.g.  lettuce-run1/2026-06-08/A-1/plant-03/Color.png  (this app's database)

A folder may also carry date and light together ("0608 A1", "0608_A-1", "2026-06-08 A-1").
Every folder name (and the file name) is tested on its own, so the order of the folders does not matter.
"""
import re

_LIGHT = re.compile(r"^([A-Za-z])(-?)(\d{1,2})$")
_LIGHT_PLANT = re.compile(r"^([A-Za-z]-?\d{1,2})-(\d{1,3})$")          # "L05-3", "A-1-3" = light, then plant number
_CAPTURE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[_T ](\d{2})-(\d{2})(?:-(\d{2}))?)?$")
_DATE8 = re.compile(r"^(20\d{2})(\d{2})(\d{2})$")
_MMDD = re.compile(r"^(\d{2})(\d{2})$")
_PLANT = re.compile(r"^(?:plant|p|株)[-_ ]?(\d{1,3})$", re.I)
_BATCH = re.compile(r"^(?:[A-Za-z]+[-_ ]?)?(?:run|batch|r)[-_ ]?(\d{1,2})$", re.I)
_BATCH_ZH = re.compile(r"第\s*(\d{1,2})\s*批")

SCHEMES = {
    "light": ["light"],
    "date_light": ["date", "light"],
    "batch_light": ["batch", "light"],
    "batch_date_light": ["batch", "date", "light"],
    "date": ["date"],
}
SCHEME_LABELS = {
    "auto": "自動（只有一個日期 → 光照；有多個日期 → 日期＋光照；有多個批次 → 再加批次）",
    "light": "光照（A-1）",
    "date_light": "日期＋光照（0608 A-1）",
    "batch_light": "批次＋光照（R1 A-1）",
    "batch_date_light": "批次＋日期＋光照（R1 0608 A-1）",
    "date": "日期（0608）— 同一個光照、不同天互相比較時用",
}


def _valid_md(m, d):
    return 1 <= int(m) <= 12 and 1 <= int(d) <= 31


def _norm_light(m):
    """'a1' / 'A1' / 'A-1' → 'A-1' (the database spelling); 'L05' keeps its zero-padded form."""
    letter, hyphen, digits = m[1].upper(), m[2], m[3]
    return f"{letter}-{int(digits)}" if hyphen or len(digits) == 1 else f"{letter}{digits}"


def _token(tok, out):
    """Test one name; fill `out` with whatever it encodes. Returns True when recognised."""
    m = _CAPTURE.match(tok)
    if m and _valid_md(m[2], m[3]):
        out.setdefault("date", f"{m[1]}-{m[2]}-{m[3]}")
        if m[4]:
            out.setdefault("time", f"{m[4]}:{m[5]}:{m[6] or '00'}")
        return True
    m = _DATE8.match(tok)
    if m and _valid_md(m[2], m[3]):
        out.setdefault("date", f"{m[1]}-{m[2]}-{m[3]}")
        return True
    m = _PLANT.match(tok)
    if m:
        out.setdefault("plant", int(m[1]))
        return True
    m = _BATCH.match(tok)
    if m and not _LIGHT.match(tok):
        out.setdefault("batch", tok)
        return True
    m = _BATCH_ZH.search(tok)
    if m:
        out.setdefault("batch", f"run{m[1]}")
        return True
    m = _LIGHT.match(tok)
    if m:
        out.setdefault("light", _norm_light(m))
        return True
    m = _LIGHT_PLANT.match(tok)
    if m:
        out.setdefault("light", _norm_light(_LIGHT.match(m[1])))
        out.setdefault("plant", int(m[2]))
        return True
    m = _MMDD.match(tok)
    if m and _valid_md(m[1], m[2]):
        out.setdefault("date", f"{m[1]}-{m[2]}")           # no year in the name: keep month-day only
        return True
    return False


def parse_path(relpath):
    """{'batch', 'date', 'time', 'light', 'plant'} — only the keys that were found."""
    out = {}
    parts = [p for p in (relpath or "").replace("\\", "/").split("/") if p]
    if not parts:
        return out
    stem = parts[-1].rsplit(".", 1)[0]
    for name in parts[:-1][::-1] + [stem]:                 # nearest folder first, file name last
        if _token(name.strip(), out):
            continue
        for tok in re.split(r"[\s_]+", name.strip()):      # "0608 A1", "0608_A-1", "A-1_plant-03"
            if tok:
                _token(tok, out)
    return out


def _mmdd(date):
    return (date or "").replace("-", "")[-4:] if date else None


def _short_batch(b):
    m = re.search(r"(\d{1,2})$", b or "")
    return f"R{m[1]}" if m and re.search(r"(run|batch|r)[-_ ]?\d{1,2}$", b, re.I) else b


def auto_scheme(metas):
    """Smallest label that still tells the groups apart."""
    metas = [m for m in metas if m]
    nb = len({m["batch"] for m in metas if m.get("batch")})
    nd = len({m["date"] for m in metas if m.get("date")})
    has_light = any(m.get("light") for m in metas)
    del has_light                                           # without a light code nothing is labelled automatically
    return (["batch"] if nb > 1 else []) + (["date"] if nd > 1 else []) + ["light"]


def make_label(meta, parts):
    """Condition label for one image, e.g. 'A-1' or '0608 A-1'. None when a needed part is missing."""
    if not meta:
        return None
    vals = []
    for k in parts:
        v = meta.get(k)
        if not v:
            if k == "light":
                return None                                 # no light code: cannot label
            continue
        vals.append(_mmdd(v) if k == "date" else _short_batch(v) if k == "batch" else str(v))
    return " ".join(vals) or None


def resolve_scheme(scheme, metas):
    if scheme in SCHEMES:
        return SCHEMES[scheme]
    return auto_scheme(metas)
