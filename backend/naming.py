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
_BATCH_ZH = re.compile(r"第\s*(\d{1,2}|[一二三四五六七八九十])\s*批")
_ZH_NUM = {c: k + 1 for k, c in enumerate("一二三四五六七八九十")}
_VISIT = re.compile(r"^(?:day|d|das|dat)[-_ ]?\d{1,3}$|^第\s*\d{1,3}\s*[天次]$", re.I)   # "day3", "第3次": the visit, not a treatment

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
        out.setdefault("batch", f"run{_ZH_NUM.get(m[1], m[1])}")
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


# ---------------- treatment from any folder name (v0.14) ----------------
# The patterns above only know light codes (A-1, L05). People name folders in other ways ("0610_lettuce_5A", "紅光",
# "control"), so the whole set of folders of an experiment is looked at together:
#   1. a folder name is cut into words at spaces and underscores; "5A" is cut into "5" and "A"
#   2. words that are a date, a capture time, a batch or a plant number are taken out
#   3. words that every folder has ("lettuce") say nothing about the treatment and are taken out
#   4. numbers that only change with the date (the 5th, 16th visit) are taken out
#   5. what is left is the treatment group ("A"); nothing left -> the last word that is not a date
# It is a guess: the page shows it per folder and a person can change it.
_NUM_LETTERS = re.compile(r"^(\d+)([A-Za-z]{1,3})$")
_BAD_CHARS = re.compile(r"[^\w .:+-]")


def clean_name(s):
    """A treatment / batch name that fits the stored fields: letters, digits, space . : + - _ ; at most 40 characters."""
    return _BAD_CHARS.sub("-", (s or "").strip())[:40].strip() or None


def _folder_words(folder):
    """(words, date, batch) of one folder path; `words` are the ones that are not a date, batch or plant number."""
    words, found = [], {}
    for part in [p for p in (folder or "").replace("\\", "/").split("/") if p]:
        one = {}
        if _VISIT.match(part.strip()):
            continue
        if _token(part.strip(), one) and not one.get("light"):      # the whole folder name is a date / batch / plant
            for k, v in one.items():
                found.setdefault(k, v)
            continue
        for tok in re.split(r"[\s_]+", part.strip()):
            if not tok:
                continue
            m = _NUM_LETTERS.match(tok)
            for t in ([m[1], m[2]] if m else [tok]):
                one = {}
                if (_CAPTURE.match(t) or _DATE8.match(t) or _MMDD.match(t) or _PLANT.match(t) or _BATCH.match(t) or _BATCH_ZH.search(t)) \
                        and _token(t, one) and not one.get("light"):
                    for k, v in one.items():
                        found.setdefault(k, v)
                elif not _VISIT.match(t):
                    words.append(t)
    return words, found.get("date"), found.get("batch")


def guess_groups(folders):
    """{folder: dict(group, date, batch)} for all folders of an experiment. group is None when the name holds no word
    that could be a treatment (a folder that is only a date, or photos without a folder)."""
    info = {f: _folder_words(f) for f in folders}
    named = [f for f in folders if info[f][0]]
    common = set.intersection(*(set(info[f][0]) for f in named)) if len(named) > 1 else set()
    by_date = {}
    for f in named:
        by_date.setdefault(info[f][1], []).append(frozenset(w for w in info[f][0] if w.isdigit()))
    # numbers are "the visit number" when every folder of one date has the same numbers and there are numbers at all
    visit_numbers = len(named) > 1 and all(len(set(v)) == 1 for v in by_date.values())
    out = {}
    for f in folders:
        words, date, batch = info[f]
        rest = [w for w in words if w not in common and not (visit_numbers and w.isdigit())]
        if not rest:
            rest = [w for w in words if not w.isdigit()][-1:] or words[-1:]
        group = None
        if rest:
            m = _LIGHT.match(rest[0]) if len(rest) == 1 else None
            group = _norm_light(m) if m else clean_name("-".join(rest))
        out[f] = dict(group=group, date=date, batch=batch)
    return out
