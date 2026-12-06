"""Spectral indices as editable formulas (v0.15).

Every index is one row: key, name, formula, source, note, tolerance. The formula is written with reflectance at nominal
wavelengths (R800 = reflectance, 0-1, at 800 nm) and + - * / ** ( ) numbers and abs sqrt log log10 exp min max.
A nominal wavelength is served by the instrument's nearest band when that band is within `tolerance` nm (default 10);
otherwise the index is not available for that plant - it is never computed from a band that is far away.

The rows shipped with the app (indices_default.json) are the definitions of PlantCV 4.11.3 `plantcv.spectral_index`
(a test recomputes each of them with PlantCV's own function) plus two lab additions. A computer keeps its own changes
(add, edit, delete) in data/indices.json; they survive app updates. To give a change to everybody, the edited list is
exported and becomes the next indices_default.json.
"""
import ast
import json
import re
from pathlib import Path

import numpy as np

import store

DEFAULT_FILE = Path(__file__).with_name("indices_default.json")
LOCAL_FILE = store.ROOT.parent / "indices.json"
DEFAULT_TOLERANCE = 10
KEY = re.compile(r"^[a-z][a-z0-9_]{0,23}$")
BAND = re.compile(r"^[Rr](\d{3,4})$")
FUNCS = {"abs": np.abs, "sqrt": np.sqrt, "log": np.log, "log10": np.log10, "exp": np.exp, "min": np.minimum, "max": np.maximum}
_OPS = {ast.Add: np.add, ast.Sub: np.subtract, ast.Mult: np.multiply, ast.Div: np.divide, ast.Pow: np.power}
RESERVED = ("refl_", "area", "hull_area", "solidity", "spread", "perimeter", "width", "height", "hue", "parts")


def _tidy(formula):
    s = str(formula or "").strip()
    for a, b in (("×", "*"), ("÷", "/"), ("−", "-"), ("–", "-"), ("^", "**"), ("（", "("), ("）", ")"), ("，", ",")):
        s = s.replace(a, b)
    return s


def parse(formula):
    """(ast tree, sorted nominal wavelengths). ValueError with a message for the person who typed it."""
    s = _tidy(formula)
    if not s:
        raise ValueError("算式是空的")
    if len(s) > 300:
        raise ValueError("算式太長（上限 300 個字元）")
    try:
        tree = ast.parse(s, mode="eval")
    except SyntaxError as ex:
        raise ValueError(f"算式看不懂（第 {ex.offset or '?'} 個字元附近）：檢查括號和運算符號")
    wl = set()

    def check(n, depth=0):
        if depth > 40:
            raise ValueError("算式的括號太多層")
        if isinstance(n, ast.Expression):
            return check(n.body, depth + 1)
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            return check(n.left, depth + 1), check(n.right, depth + 1)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            return check(n.operand, depth + 1)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return None
        if isinstance(n, ast.Name):
            m = BAND.match(n.id)
            if not m:
                raise ValueError(f"不認得「{n.id}」：波段要寫成 R 加波長，例如 R800")
            wl.add(int(m[1]))
            return None
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and not n.keywords:
            if n.func.id not in FUNCS:
                raise ValueError(f"不認得函式「{n.func.id}」：可以用 {', '.join(FUNCS)}")
            if len(n.args) != (2 if n.func.id in ("min", "max") else 1):
                raise ValueError(f"{n.func.id}() 的參數個數不對")
            return [check(a, depth + 1) for a in n.args]
        raise ValueError("算式只能用 R<波長>、數字、+ - * / **、括號，以及 " + ", ".join(FUNCS))

    check(tree)
    if not wl:
        raise ValueError("算式裡沒有任何波段（例如 R800）")
    return tree, sorted(wl)


def resolve(wavelengths, bands, tolerance=DEFAULT_TOLERANCE):
    """({nominal: band}, [nominal wavelengths with no band within tolerance])."""
    use, missing = {}, []
    for w in wavelengths:
        b = min(bands, key=lambda x: (abs(x - w), x)) if bands else None
        if b is None or abs(b - w) > tolerance:
            missing.append(w)
        else:
            use[w] = b
    return use, missing


def evaluate(tree, R):
    """R: {nominal wavelength: array or number}. Returns an array (inf / nan where the formula is undefined)."""
    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.BinOp):
            return _OPS[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp):
            v = ev(n.operand)
            return -v if isinstance(n.op, ast.USub) else v
        if isinstance(n, ast.Constant):
            return float(n.value)
        if isinstance(n, ast.Name):
            return R[int(BAND.match(n.id)[1])]
        return FUNCS[n.func.id](*[ev(a) for a in n.args])
    with np.errstate(all="ignore"):
        return np.asarray(ev(tree), dtype=np.float64)


# ---------------------------------------------------------------- the list

def _defaults():
    return json.loads(DEFAULT_FILE.read_text(encoding="utf-8"))["items"]


def _local():
    if LOCAL_FILE.exists():
        try:
            return json.loads(LOCAL_FILE.read_text(encoding="utf-8")).get("items", {})
        except (ValueError, OSError):
            return {}
    return {}


def _clean(key, row):
    """A validated row, ready to save."""
    key = str(key or "").strip().lower()
    if not KEY.match(key):
        raise ValueError("代號要用小寫英文字母開頭，只含小寫英文、數字、底線，最多 24 個字元（例如 ndvi_770）")
    if key.startswith(RESERVED[0]) or key in RESERVED or key.endswith(("_cm", "_cm2")):
        raise ValueError(f"「{key}」是 app 內建數值的名稱，請換一個代號")
    _, wl = parse(row.get("formula"))
    tol = row.get("tolerance", DEFAULT_TOLERANCE)
    if not isinstance(tol, (int, float)) or isinstance(tol, bool) or not (0 <= tol <= 50):
        raise ValueError("容許的波長差要在 0–50 nm 之間")
    txt = lambda k, n: str(row.get(k) or "").strip()[:n]
    name = txt("name", 60) or key.upper()
    return key, dict(name=name, formula=_tidy(row["formula"]), source=txt("source", 80) or "自訂", meaning=txt("meaning", 300),
                     note=txt("note", 300), tolerance=int(tol), wavelengths=wl)


def rows(bands=None):
    """The list in use on this computer: shipped rows with local edits, plus local additions; deleted rows left out.
    Each row: key, name, formula, source, meaning, note, tolerance, wavelengths, origin ('default' | 'edited' | 'custom').
    With bands: uses = {nominal: band}, missing = [nominal wavelengths without a band], available."""
    d, loc, out = _defaults(), _local(), []
    for key in list(d) + [k for k in loc if k not in d]:
        l = loc.get(key)
        if l and l.get("deleted"):
            continue
        base = l or d[key]
        try:
            _, wl = parse(base["formula"])
        except ValueError as ex:
            out.append(dict(key=key, **{k: base.get(k) for k in ("name", "formula", "source", "meaning", "note")}, tolerance=DEFAULT_TOLERANCE,
                            wavelengths=[], origin="custom" if key not in d else "edited", error=str(ex), available=False))
            continue
        r = dict(key=key, name=base.get("name") or key.upper(), formula=base["formula"], source=base.get("source") or "", meaning=base.get("meaning") or "",
                 note=base.get("note") or "", tolerance=int(base.get("tolerance", DEFAULT_TOLERANCE)), wavelengths=wl,
                 origin="default" if not l else ("edited" if key in d else "custom"))
        if bands is not None:
            use, missing = resolve(wl, list(bands), r["tolerance"])
            r.update(uses={str(k): v for k, v in use.items()}, missing=missing, available=not missing)
        out.append(r)
    return out


def n_hidden():
    """How many shipped rows this computer has deleted."""
    d, loc = _defaults(), _local()
    return sum(1 for k, v in loc.items() if k in d and v.get("deleted"))


def _write(loc):
    store._write_json(LOCAL_FILE, dict(version=1, saved=store.now(), items=loc))


def save(key, row):
    """Add or change one row on this computer."""
    key, clean = _clean(key, row)
    loc, d = _local(), _defaults()
    same = key in d and all((d[key].get(k) or "") == (clean.get(k) or "") for k in ("name", "formula", "source", "meaning", "note")) \
        and int(d[key].get("tolerance", DEFAULT_TOLERANCE)) == clean["tolerance"]
    if same:
        loc.pop(key, None)                    # back to what the app ships: no local copy needed
    else:
        loc[key] = dict(clean, edited=store.now())
    _write(loc)
    return next(r for r in rows() if r["key"] == key)


def delete(key):
    """Remove a row here: a custom row is gone, a shipped row is hidden (restore() brings it back)."""
    loc, d = _local(), _defaults()
    if key not in d and key not in loc:
        raise KeyError(key)
    if key in d:
        loc[key] = dict(deleted=True, edited=store.now())
    else:
        loc.pop(key)
    _write(loc)


def restore(key=None):
    """Back to the shipped definition: one row, or (key=None) every shipped row; custom rows are kept."""
    loc, d = _local(), _defaults()
    for k in ([key] if key else list(loc)):
        if k in d:
            loc.pop(k, None)
    _write(loc)


def signature(bands):
    """Changes when a formula in use (or the band it resolves to) changes: plants measured before must be redone."""
    import hashlib
    return hashlib.sha1(json.dumps(["v2: mean, median, SD", [[r["key"], r["formula"], r.get("uses")] for r in rows(bands) if r.get("available")]], sort_keys=True).encode()).hexdigest()[:12]


def export_file():
    """The list in use here, in the shape of indices_default.json (to ship to everybody)."""
    return dict(version=1, exported=store.now(), items={r["key"]: {k: r[k] for k in ("name", "formula", "source", "meaning", "note", "tolerance")} for r in rows() if not r.get("error")})


def pixel_values(row, R):
    """The index of every pixel: row = one of rows(bands) that is available, R = {band nm: array}."""
    tree, _ = parse(row["formula"])
    return evaluate(tree, {int(w): R[b] for w, b in row["uses"].items()})


def compute(R, bands, spread=None):
    """R: {band nm: 1-D array of reflectance 0-1 of the plant's pixels}. Returns ({key: mean}, {key: reason not computed}).
    spread: a dict that receives {key: [median, SD]} of the pixels (how even the index is within the plant)."""
    values, skipped = {}, {}
    for r in rows(bands):
        if r.get("error"):
            skipped[r["key"]] = r["error"]
            continue
        if not r["available"]:
            skipped[r["key"]] = "沒有夠近的波段：" + ", ".join(f"{w} nm" for w in r["missing"])
            continue
        tree, _ = parse(r["formula"])
        x = evaluate(tree, {int(w): R[b] for w, b in r["uses"].items()})
        x = x[np.isfinite(x)] if x.ndim else (x.reshape(1) if np.isfinite(x) else x.reshape(1)[:0])
        if len(x):
            values[r["key"]] = round(float(x.mean()), 5)
            if spread is not None:
                spread[r["key"]] = [round(float(np.median(x)), 5), round(float(x.std()), 5)]
        else:
            skipped[r["key"]] = "算不出數值（除以 0）"
    return values, skipped
