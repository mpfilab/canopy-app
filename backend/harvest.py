"""Harvest records, good / not good, and the age of the plants (v0.15).

Why: the photos say what a plant looked like on a date; whether it "grew well" is only known at harvest (fresh weight,
stem length, ... and the lab's own judgement). To learn one from the other, every photo of a plant has to carry the
harvest record of that plant and the age of the plant on that date.

  plant       batch + treatment + plant number, the same key the comparison over time uses (growth.py)
  day 0       one date per batch (exp["day0"]): the day of transplanting or of sowing. day = date of the photo - day 0
  harvest     <experiment>/harvest.json: the rows of the lab's own table (CSV / XLSX), one per plant. Which column is
              the batch / treatment / plant number / grade is chosen by a person at import (guessed from the headers);
              every other column is kept as a measurement under its own header.
              The rows keep the names as they were written in the file. They are matched to the plants of the
              experiment every time they are read ("A1" = "a-1" = "A-01"), so photos added later, or a treatment
              renamed in the app, are picked up without importing again.
  grade       good / not_good per plant, either typed by the lab (a column of the table) or computed from thresholds
              the lab sets (every condition must hold, e.g. fresh weight >= 120 and stem length <= 3). Which one is
              in use is stored and written into every export: the grade is the lab's judgement, not a measurement.
"""
import datetime
import io
import json
import re
from pathlib import Path

import pandas as pd

import naming
import store

DAY0_KINDS = {"transplant": "定植", "sowing": "播種", "start": "實驗開始"}
OPS = {">=": lambda a, b: a >= b, "<=": lambda a, b: a <= b, ">": lambda a, b: a > b, "<": lambda a, b: a < b}
GOOD = {"好", "良", "佳", "優", "良好", "合格", "正常", "good", "pass", "ok", "y", "yes", "1", "true", "○", "o", "v", "✓", "✔"}
NOT_GOOD = {"不好", "差", "不良", "不佳", "不合格", "徒長", "bad", "poor", "fail", "ng", "n", "no", "0", "false", "x", "✕", "✗", "×", "╳"}
ROLES = ("batch", "light", "plant", "id", "grade", "measure", "skip")
MAX_ROWS, MAX_COLS = 20000, 60

# header words -> the column name used in the exports (first match wins, so the order matters)
KNOWN = [
    ("leaf_area", ("葉面積", "leaf area", "leaf_area")),
    ("root_weight", ("根", "root")),
    ("dry_weight", ("乾重", "乾物重", "dry weight", "dry_weight", "dry mass")),
    ("fresh_weight", ("鮮重", "鮮物重", "fresh weight", "fresh_weight", "fresh mass", "重量", "weight")),
    ("stem_diameter", ("莖徑", "莖粗", "stem diameter")),
    ("stem_length", ("莖長", "莖高", "stem length", "stem_length", "stalk")),
    ("plant_height", ("株高", "plant height", "plant_height", "高度", "height")),
    ("head_width", ("株寬", "展幅", "球徑", "head width", "diameter")),
    ("leaf_length", ("葉長", "leaf length")),
    ("leaf_width", ("葉寬", "leaf width")),
    ("leaf_number", ("葉數", "葉片數", "葉片", "leaf number", "leaf_number", "leaf count", "leaves")),
    ("spad", ("spad", "葉綠素")),
    ("harvest_date", ("採收日", "收穫日", "harvest date", "harvest_date")),
    ("note", ("備註", "附註", "說明", "note", "remark", "comment")),
]
TEXT_KEYS = {"note", "harvest_date"}
ROLE_WORDS = {
    "batch": ("批次", "批", "batch", "run", "trial"),
    "plant": ("株號", "植株編號", "植株", "編號", "株", "plant", "no.", "number", "序號"),
    "light": ("處理", "光照", "光質", "光源", "光", "組別", "treatment", "light", "group", "組"),
    "grade": ("評級", "評比", "評分", "好壞", "等級", "品質", "grade", "quality", "rating"),
}
TEMPLATE_COLS = ["鮮重 (g)", "莖長 (cm)", "株高 (cm)", "葉數", "評級 (好/不好)", "備註"]


# ---------------------------------------------------------------- plants of the experiment
def norm(s):
    """Spelling-proof form of a treatment / batch name: 'A-1' = 'a1' = 'A_01'."""
    s = re.sub(r"[\s_\-－–—]+", "", str(s if s is not None else "")).lower()
    return re.sub(r"\d+", lambda m: str(int(m[0])), s)


def plant_key(batch, light, plant):
    return f"{batch or ''}\t{light}\t{int(plant)}"


def plants(eid, recs=None):
    """{key: dict(batch, light, plant, dates, n)} of every numbered plant with a treatment (plants left out included)."""
    out = {}
    for r in (store.list_imgs(eid) if recs is None else recs):
        m = store.image_meta(r) or {}
        if not m.get("light") or m.get("plant") is None:
            continue
        p = out.setdefault(plant_key(m.get("batch"), m["light"], m["plant"]),
                           dict(batch=m.get("batch") or "", light=str(m["light"]), plant=int(m["plant"]), dates=set(), n=0))
        p["n"] += 1
        if m.get("date"):
            p["dates"].add(m["date"])
    for p in out.values():
        p["dates"] = sorted(p["dates"])
    return out


# ---------------------------------------------------------------- day 0 and the age of the plants
def get_day0(e):
    d = e.get("day0") or {}
    return dict(kind=d.get("kind") if d.get("kind") in DAY0_KINDS else "transplant", dates=dict(d.get("dates") or {}))


def set_day0(eid, kind=None, dates=None):
    """dates = {batch name ("" = photos without a batch): "YYYY-MM-DD" or "" to clear}."""
    with store.lock(eid):
        e = store.load_exp(eid)
        d = get_day0(e)
        if kind is not None:
            if kind not in DAY0_KINDS:
                raise ValueError("起算日的種類要是 transplant（定植）、sowing（播種）或 start（實驗開始）")
            d["kind"] = kind
        for b, v in (dates or {}).items():
            v = (v or "").strip()
            if not v:
                d["dates"].pop(b, None)
                continue
            try:
                datetime.date.fromisoformat(v)
            except ValueError:
                raise ValueError(f"日期「{v}」看不懂：請用 2026-06-02 這種寫法")
            d["dates"][b] = v
        e["day0"] = d
        store.save_exp(e)
        return d


def day_of(day0, batch, date):
    """Whole days from day 0 of the batch to the date of the photo; None when either is unknown.
    A photo date without a year ("06-08") takes the year of day 0 (the next year when that would be before day 0)."""
    start = (day0 or {}).get("dates", {}).get(batch or "")
    if not start or not date:
        return None
    try:
        d0 = datetime.date.fromisoformat(start)
        if re.fullmatch(r"\d{2}-\d{2}", date):
            d = datetime.date(d0.year, int(date[:2]), int(date[3:]))
            if d < d0:
                d = d.replace(year=d0.year + 1)
        else:
            d = datetime.date.fromisoformat(date)
    except ValueError:
        return None
    return (d - d0).days


# ---------------------------------------------------------------- the stored table
def _path(eid):
    return store.exp_dir(eid) / "harvest.json"


def load(eid):
    f = _path(eid)
    h = json.loads(f.read_text()) if f.exists() else {}
    return dict(columns=h.get("columns") or [], rows=h.get("rows") or [], grade_from=h.get("grade_from"),
                rule=h.get("rule") or [], good_values=h.get("good_values"), log=h.get("log") or [], light_alias=h.get("light_alias") or {})


def _save(eid, h):
    store._write_json(_path(eid), h)


def clear(eid):
    """Takes the harvest table out of the experiment; the file is kept beside it under another name."""
    with store.lock(eid):
        store.load_exp(eid)
        f = _path(eid)
        if f.exists():
            f.replace(f.with_name(f"harvest.removed_{datetime.datetime.now():%Y%m%d_%H%M%S}.json"))


def _num(v):
    """A number out of a cell: 152.3, '152.3', '1,520', '152.3 g'. None when it is not one."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return None if v != v else float(v)
    m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*[A-Za-z%㎝㎜公克分片株]*\s*", str(v).replace(",", ""))
    return float(m[1]) if m else None


def _text(v):
    if v is None or (isinstance(v, float) and v != v):
        return ""
    if isinstance(v, (datetime.datetime, datetime.date, pd.Timestamp)):
        return str(v)[:10]
    if isinstance(v, float) and v == int(v):
        return str(int(v))
    return str(v).strip()


def _plant_no(v):
    """3, 3.0, '03', 'plant-03', '第3株' -> 3."""
    n = _num(v)
    if n is not None:
        return int(n) if n == int(n) and 0 < n < 1000 else None
    g = re.findall(r"\d{1,3}", _text(v))
    return int(g[-1]) if g and int(g[-1]) > 0 else None


def grade_of(h, row):
    """'good' / 'not_good' / None (not known) of a stored row, by the way the lab chose."""
    src = h.get("grade_from") or ("column" if any(r.get("grade_raw") for r in h["rows"]) else None)
    if src == "rule":
        if not h.get("rule"):
            return None
        ok = True
        for c in h["rule"]:
            v = (row.get("values") or {}).get(c["key"])
            if not isinstance(v, (int, float)):
                return None                       # a value the rule needs is missing: not known, rather than a guess
            ok = ok and OPS[c["op"]](v, c["value"])
        return "good" if ok else "not_good"
    if src == "column":
        raw = (row.get("grade_raw") or "").strip()
        if not raw:
            return None
        if h.get("good_values") is not None:
            return "good" if raw in h["good_values"] else "not_good"
        return "good" if raw.lower() in GOOD else "not_good" if raw.lower() in NOT_GOOD else None
    return None


def grade_source(h):
    return h.get("grade_from") or ("column" if any(r.get("grade_raw") for r in h["rows"]) else None)


def rule_text(h):
    """One line that says how good / not good was decided (goes into every export)."""
    src = grade_source(h)
    names = {c["key"]: c["name"] for c in h["columns"]}
    if src == "rule" and h.get("rule"):
        return "由門檻計算：" + " 且 ".join(f"{names.get(c['key'], c['key'])} {c['op']} {c['value']:g}" for c in h["rule"]) + "（全部成立 = good；有一項需要的數值沒填 = 空白）"
    if src == "column":
        if h.get("good_values") is not None:
            return "實驗室在採收表裡填的評級；這些寫法算 good：" + "、".join(h["good_values"]) + "；其他有填的算 not_good"
        return "實驗室在採收表裡填的評級（好／不好 等常見寫法；看不懂的寫法留空白，原文在 grade_raw）"
    return "還沒有評級"


def set_grading(eid, grade_from=None, rule=None, good_values=None):
    with store.lock(eid):
        store.load_exp(eid)
        h = load(eid)
        if grade_from not in (None, "", "column", "rule"):
            raise ValueError("grade_from 要是 column 或 rule")
        keys = {c["key"] for c in h["columns"] if c["kind"] == "number"}
        clean = []
        for c in rule or []:
            if c.get("key") not in keys:
                raise ValueError(f"門檻用到的欄位「{c.get('key')}」不在採收表的數字欄裡")
            if c.get("op") not in OPS:
                raise ValueError("門檻的比較要是 >=、<=、> 或 <")
            v = _num(c.get("value"))
            if v is None:
                raise ValueError("門檻要填數字")
            clean.append(dict(key=c["key"], op=c["op"], value=v))
        if grade_from == "rule" and not clean:
            raise ValueError("用門檻評級至少要有一個條件")
        h["grade_from"] = grade_from or None
        if rule is not None:
            h["rule"] = clean
        h["good_values"] = None if good_values is None else [str(v).strip() for v in good_values if str(v).strip()]
        _save(eid, h)
        return h


def set_column(eid, key, new_key=None, name=None, note=None):
    """Rename a measurement column and say what it is (the table says SPAD_Mean, the meter gave CCI). The header of
    the lab's file is kept, so the same file imported again goes to the renamed column. new_key is the name in the
    exports without the harvest_ in front; the stored values and the thresholds follow it."""
    with store.lock(eid):
        store.load_exp(eid)
        h = load(eid)
        c = next((c for c in h["columns"] if c["key"] == key), None)
        if not c:
            raise KeyError(key)
        if new_key is not None and new_key != key:
            nk = re.sub(r"^harvest_(?!date$)", "", new_key.strip().lower())
            if not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", nk):
                raise ValueError("匯出欄名只能用英文小寫、數字和底線，而且要用英文字母開頭（例如 cci_mean）")
            if any(x["key"] == nk for x in h["columns"]):
                raise ValueError(f"已經有一欄叫 {nk}")
            for r in h["rows"]:
                if key in (r.get("values") or {}):
                    r["values"][nk] = r["values"].pop(key)
            for q in h["rule"]:
                if q["key"] == key:
                    q["key"] = nk
            c["key"] = nk
        if name is not None:
            c["name"] = name.strip()[:60] or c["header"]
        if note is not None:
            c["note"] = note.strip()[:300] or None
        _save(eid, h)
        return h


def set_alias(eid, alias):
    """alias = {treatment name as written in the table: treatment of the experiment, or "" to forget it}."""
    with store.lock(eid):
        store.load_exp(eid)
        h = load(eid)
        lights = {p["light"] for p in plants(eid).values()}
        for raw, l in (alias or {}).items():
            if not l:
                h["light_alias"].pop(norm(raw), None)
            elif l not in lights:
                raise ValueError(f"實驗裡沒有處理「{l}」")
            else:
                h["light_alias"][norm(raw)] = l
        _save(eid, h)
        return h


def alias_table(h, pl):
    """One row per treatment name of the table that is not a treatment of the experiment as written:
    dict(raw, n, light (chosen before), guess). The guess pairs the names of the table with the treatments of the
    experiment in their natural order when there are as many of each (Light01..Light12 <-> A-1..D-3); it is only
    shown, a person has to confirm it."""
    lights = sorted({p["light"] for p in pl.values()}, key=naming_key)
    known = {norm(l) for l in lights}
    count, first = {}, {}
    for r in h["rows"]:
        raw = _text(r.get("light_raw"))
        if raw:
            count[norm(raw)] = count.get(norm(raw), 0) + 1
            first.setdefault(norm(raw), raw)
    odd = sorted((k for k in count if k not in known), key=naming_key)
    order = sorted(count, key=naming_key)
    guess = dict(zip(order, lights)) if odd and len(order) == len(lights) else {}
    return [dict(raw=first[k], n=count[k], light=h["light_alias"].get(k) if h["light_alias"].get(k) in lights else None, guess=guess.get(k)) for k in odd], lights


# ---------------------------------------------------------------- matching the rows to the plants
def resolve(eid, h=None, recs=None):
    """(by_key, problems): by_key = {plant key: stored row} for the rows that name a plant of the experiment;
    problems = [dict(row, batch, light, plant, why)] for the rows that do not."""
    h = h or load(eid)
    pl = plants(eid, recs)
    batches = sorted({p["batch"] for p in pl.values()})
    lights = sorted({p["light"] for p in pl.values()})

    def table(names):
        t = {}
        for n in names:
            t.setdefault(norm(n), []).append(n)
        return t
    lt, bt = table(lights), table(batches)
    tail = {}
    for b in batches:                                    # "1" / "R1" / "第1批" -> the batch that ends in 1
        m = re.search(r"(\d+)\D*$", b)
        if m:
            tail.setdefault(int(m[1]), []).append(b)

    def batch_of(raw):
        raw = _text(raw)
        if not raw:
            return (batches[0], None) if len(batches) == 1 else ("", None) if "" in batches else (None, "表裡沒有批次，實驗有好幾批")
        if raw in batches:
            return raw, None
        hit = bt.get(norm(raw)) or []
        if len(hit) == 1:
            return hit[0], None
        m = re.search(r"(\d+)\D*$", raw)
        if m and len(tail.get(int(m[1]), [])) == 1:
            return tail[int(m[1])][0], None
        return None, f"實驗裡沒有批次「{raw}」"

    by_key, problems = {}, []
    for r in h["rows"]:
        why, b, l = None, None, None
        if r.get("plant") is None:
            why = "株號看不懂"
        else:
            b, why = batch_of(r.get("batch_raw"))
        if not why:
            raw = _text(r.get("light_raw"))
            named = h.get("light_alias", {}).get(norm(raw))          # "Light01" -> "A-1", chosen by a person (set_alias)
            hit = [raw] if raw in lights else [named] if named in lights else lt.get(norm(raw)) or []
            if len(hit) == 1:
                l = hit[0]
            else:
                why = f"實驗裡沒有處理「{raw}」" if not hit else f"「{raw}」同時像 {'、'.join(hit)}，請寫成一樣的名稱"
        if not why:
            k = plant_key(b, l, r["plant"])
            if k not in pl:
                why = f"{l} 沒有第 {r['plant']} 株的照片"
            elif k in by_key:
                why = "和前面的列是同一株（重複）"
            else:
                by_key[k] = r
        if why:
            problems.append(dict(row=r.get("src"), batch=_text(r.get("batch_raw")), light=_text(r.get("light_raw")), plant=r.get("plant"), why=why))
    return by_key, problems


def export_columns(h):
    """[(column name in the exports, stored column)] of the measurements."""
    return [(c["key"] if c["key"].startswith("harvest_") else f"harvest_{c['key']}", c) for c in h["columns"]]


def export_row(h, row):
    """The harvest cells of one plant for the per-plant tables (blank when the plant has no harvest row)."""
    out = {name: (row or {}).get("values", {}).get(c["key"]) for name, c in export_columns(h)}
    if h["rows"]:
        out["grade"] = grade_of(h, row) if row else None
        out["grade_raw"] = (row or {}).get("grade_raw") or None
    return out


def overview(eid):
    """Everything the page shows: day 0 per batch, the stored table matched to the plants, and the grade counts."""
    e = store.load_exp(eid)
    recs = store.list_imgs(eid)
    h, pl, d0 = load(eid), plants(eid, recs), get_day0(e)
    by_key, problems = resolve(eid, h, recs)
    batches = []
    all_b = sorted({(store.image_meta(r) or {}).get("batch") or "" for r in recs}) if recs else []
    for b in all_b:
        dates = sorted({m["date"] for r in recs for m in [store.image_meta(r) or {}] if (m.get("batch") or "") == b and m.get("date")})
        batches.append(dict(batch=b, n_plants=sum(1 for p in pl.values() if p["batch"] == b), first_date=dates[0] if dates else None,
                            last_date=dates[-1] if dates else None, n_dates=len(dates), day0=d0["dates"].get(b),
                            first_day=day_of(d0, b, dates[0]) if dates else None, last_day=day_of(d0, b, dates[-1]) if dates else None))
    rows, counts, by_light = [], dict(good=0, not_good=0, unknown=0), {}
    key_of = {id(r): k for k, r in by_key.items()}
    for r in h["rows"]:
        k = key_of.get(id(r))
        p = pl.get(k) if k else None
        g = grade_of(h, r)
        if p:
            counts[g or "unknown"] += 1
            s = by_light.setdefault((p["batch"], p["light"]), dict(batch=p["batch"], light=p["light"], n=0, good=0, not_good=0))
            s["n"] += 1
            if g:
                s[g] += 1
        rows.append(dict(batch=p["batch"] if p else _text(r.get("batch_raw")), light=p["light"] if p else _text(r.get("light_raw")), plant=r.get("plant"),
                         matched=bool(p), n_dates=len(p["dates"]) if p else 0, values=r.get("values") or {}, grade_raw=r.get("grade_raw") or "", grade=g))
    raw = {}
    for r in h["rows"]:
        if r.get("grade_raw"):
            raw[r["grade_raw"]] = raw.get(r["grade_raw"], 0) + 1
    missing = [dict(batch=p["batch"], light=p["light"], plant=p["plant"]) for k, p in sorted(pl.items(), key=lambda kv: (kv[1]["batch"], naming_key(kv[1]["light"]), kv[1]["plant"])) if k not in by_key]
    alias, lights = alias_table(h, pl)
    return dict(day0=d0, day0_kinds=DAY0_KINDS, batches=batches, alias=alias, lights=lights, has=bool(h["rows"]), columns=h["columns"], n_rows=len(h["rows"]), n_matched=len(by_key),
                n_plants=len(pl), n_unnumbered=sum(1 for r in recs if not (store.image_meta(r) or {}).get("light") or (store.image_meta(r) or {}).get("plant") is None),
                problems=problems[:200], n_problems=len(problems), missing=missing[:200] if h["rows"] else [], n_missing=len(missing) if h["rows"] else 0,
                grade=dict(source=grade_source(h), grade_from=h.get("grade_from"), rule=h["rule"], good_values=h.get("good_values"), text=rule_text(h), counts=counts,
                           raw_values=[dict(value=v, n=n, good=(v in h["good_values"]) if h.get("good_values") is not None else v.lower() in GOOD,
                                            known=h.get("good_values") is not None or v.lower() in GOOD | NOT_GOOD) for v, n in sorted(raw.items(), key=lambda kv: -kv[1])],
                           by_light=sorted(by_light.values(), key=lambda s: (s["batch"], naming_key(s["light"])))),
                rows=rows[:3000], log=h["log"][-10:])


def naming_key(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(s))]


# ---------------------------------------------------------------- reading the lab's file
def _upload_path(eid):
    hit = sorted(store.exp_dir(eid).glob("harvest_upload.*"))
    return hit[0] if hit else None


def read_table(path, sheet=None, header_row=None):
    """(sheets, sheet, header_row (1-based), headers, DataFrame of the rows under the header)."""
    ext = Path(path).suffix.lower()
    sheets = []
    if ext in (".xlsx", ".xlsm"):
        with pd.ExcelFile(path, engine="openpyxl") as x:
            sheets = list(x.sheet_names)
            if sheet not in sheets:
                sheet = _pick_sheet(x, sheets)
            raw = pd.read_excel(x, sheet_name=sheet, header=None, dtype=object)
    elif ext == ".xls":
        raise ValueError("舊的 .xls 檔讀不了：請在 Excel 另存成 .xlsx 或 .csv 再上傳")
    else:
        data, raw = Path(path).read_bytes(), None
        for enc in ("utf-8-sig", "cp950", "utf-16"):
            try:
                txt = data.decode(enc)
            except UnicodeError:
                continue
            try:
                raw = pd.read_csv(io.StringIO(txt), header=None, dtype=object, sep=None, engine="python", skip_blank_lines=False)
            except Exception as ex:
                raise ValueError(f"這個檔案讀不成表格：{ex}")
            break
        if raw is None:
            raise ValueError("這個檔案的文字編碼看不懂：請存成 .xlsx 或 UTF-8 的 .csv")
    raw = raw.iloc[:MAX_ROWS + 50, :MAX_COLS]
    if header_row is None:
        header_row = _header_row(raw)
    if not (1 <= header_row <= len(raw)):
        raise ValueError("標題列超出表格的範圍")
    heads, seen = [], {}
    for j, v in enumerate(raw.iloc[header_row - 1].tolist()):
        t = _text(v) or f"（第 {j + 1} 欄，沒有標題）"
        seen[t] = seen.get(t, 0) + 1
        heads.append(t if seen[t] == 1 else f"{t} ({seen[t]})")
    body = raw.iloc[header_row:].reset_index(drop=True)
    body.columns = heads
    body = body[[any(_text(v) for v in row) for row in body.itertuples(index=False)]]
    keep = [c for c in heads if any(_text(v) for v in body[c].tolist()) or not c.startswith("（第")]
    return sheets, sheet, header_row, keep, body[keep]


def _header_row(raw):
    """1-based: the first of the top 15 rows with at least 2 text cells."""
    for i in range(min(15, len(raw))):
        cells = [v for v in raw.iloc[i].tolist() if _text(v)]
        if len(cells) >= 2 and sum(1 for v in cells if _num(v) is None) >= 2:
            return i + 1
    return 1


def _pick_sheet(x, sheets):
    """The sheet that looks most like a harvest table: its header names a treatment and a plant number (or both in
    one column), and it has the most filled rows. A workbook often opens with a page of instructions."""
    best, best_n = sheets[0], -1
    for name in sheets[:12]:
        try:
            raw = pd.read_excel(x, sheet_name=name, header=None, dtype=object, nrows=MAX_ROWS).iloc[:, :MAX_COLS]
        except Exception:
            continue
        if not len(raw):
            continue
        hr = _header_row(raw)
        heads = [_text(v) or f"c{j}" for j, v in enumerate(raw.iloc[hr - 1].tolist())]
        heads = [h if heads.index(h) == j else f"{h} ({j})" for j, h in enumerate(heads)]
        body = raw.iloc[hr:].reset_index(drop=True)
        body.columns = heads
        roles = set(guess_roles(heads, body).values())
        if "id" in roles or {"light", "plant"} <= roles:
            filled = [h for h in heads if sum(1 for v in body[h].tolist() if _num(v) is not None) > 0]
            n = sum(1 for row in body.itertuples(index=False) if any(_text(v) for v in row)) * max(1, len(filled))
            if n > best_n:
                best, best_n = name, n
    return best


def _measure_key(header, used):
    """Name of a measurement column in the exports. A header that is already a plain name (Shoot_Fresh_Weight_g) keeps
    it, lower-cased: the people who made the table know their columns by it. A header in Chinese gets the usual
    English name (鮮重 (g) -> fresh_weight), or col<N> when it is not a known one."""
    low = header.lower()
    plain = re.sub(r"[^a-z0-9]+", "_", low.replace("%", " pct ")).strip("_")
    if re.fullmatch(r"[\x20-\x7e]+", header) and re.search(r"[a-z]", plain):
        key = plain[:40]
    else:
        key = next((k for k, words in KNOWN if any(w in low for w in words)), None)
        if not key:
            key = re.sub(r"[^a-z0-9]+", "_", re.sub(r"[\(（\[].*?[\)）\]]", "", low)).strip("_")[:30] or f"col{len(used) + 1}"
    base, n = key, 1
    while key in used:
        n += 1
        key = f"{base}_{n}"
    used.add(key)
    return key


def _is_text_key(key):
    return key in TEXT_KEYS or key in ("notes", "remark", "remarks", "comment", "comments") or key.endswith(("_date", "_id", "_file", "_flag", "_status"))


def _unit(header):
    m = re.search(r"[\(（\[]\s*([^\)）\]]{1,12}?)\s*[\)）\]]", header)
    if m:
        return m[1] if not re.search(r"好|不好|good", m[1], re.I) else None
    m = re.search(r"_(cm2|mm2|cm|mm|g|mg|kg|%)$", header.strip(), re.I)      # Plant_Height_cm, Dry_Matter_%
    return {"cm2": "cm²", "mm2": "mm²"}.get(m[1].lower(), m[1].lower()) if m else None


def guess_roles(heads, body):
    """{header: role}: batch / light / plant / id (treatment and plant number in one cell, 'A-1-3') / grade / measure."""
    out, taken = {}, set()
    for hd in heads:
        low, role = hd.lower(), "measure"
        cells = [_text(v) for v in body[hd].tolist() if _text(v)]
        if hd == "照片日期數" or not cells:                 # the helper column of the app's own blank table; a column nobody filled in
            out[hd] = "skip"
            continue
        if "id" not in taken and cells and sum(1 for c in cells if re.fullmatch(r"[A-Za-z]{1,3}-?\d{1,2}[-_ ]\d{1,3}", c)) >= 0.8 * len(cells):
            role = "id"                                   # 'A-1-3': what the cells look like wins over the header
        for r in ("batch", "plant", "light", "grade"):
            if role == "measure" and r not in taken and any(w in low for w in ROLE_WORDS[r]) and not any(w in low for k, words in KNOWN for w in words):
                role = r
        if role != "measure":
            taken.add(role)
        out[hd] = role
    return out


def preview(eid, filename, data, sheet=None, header_row=None):
    """Keep the uploaded file beside the experiment and say what is in it. Nothing is imported yet."""
    ext = Path(filename or "").suffix.lower() or ".csv"
    if ext not in (".csv", ".tsv", ".txt", ".xlsx", ".xlsm", ".xls"):
        raise ValueError("採收表請用 .xlsx 或 .csv")
    with store.lock(eid):
        if data is not None:
            for f in store.exp_dir(eid).glob("harvest_upload.*"):
                f.unlink()
            (store.exp_dir(eid) / f"harvest_upload{ext}").write_bytes(data)
            (store.exp_dir(eid) / "harvest_upload.name").write_text(Path(filename or "").name)
        path = next((f for f in sorted(store.exp_dir(eid).glob("harvest_upload.*")) if f.suffix != ".name"), None)
        if not path:
            raise ValueError("還沒有上傳採收表")
        sheets, sheet, header_row, heads, body = read_table(path, sheet, header_row)
    if not len(body):
        raise ValueError("標題列下面沒有資料")
    roles, used, cols = guess_roles(heads, body), set(), []
    for hd in heads:
        cells = [v for v in body[hd].tolist() if _text(v)]
        n_num = sum(1 for v in cells if _num(v) is not None)
        key = _measure_key(hd, used) if roles[hd] == "measure" else None
        cols.append(dict(header=hd, role=roles[hd], key=key, unit=_unit(hd), n=len(cells), n_number=n_num,
                         kind="text" if (key and _is_text_key(key)) or not cells or n_num < 0.8 * len(cells) else "number",
                         examples=[_text(v) for v in cells[:3]]))
    pl = plants(eid)
    return dict(file=(store.exp_dir(eid) / "harvest_upload.name").read_text(), sheets=sheets, sheet=sheet, header_row=header_row, n_rows=len(body), columns=cols,
                head=[[_text(v) for v in row] for row in body.head(6).itertuples(index=False)],
                batches=sorted({p["batch"] for p in pl.values()}), n_plants=len(pl))


def import_table(eid, mapping, sheet=None, header_row=None, fixed_batch=None, replace=False):
    """mapping = {header: role} (roles as in guess_roles, plus 'skip'). fixed_batch: the batch of every row when the
    table has no batch column. replace: forget the rows stored before (otherwise rows of the same plant are replaced
    and the others stay). Returns the overview."""
    with store.lock(eid):
        path = next((f for f in sorted(store.exp_dir(eid).glob("harvest_upload.*")) if f.suffix != ".name"), None)
        if not path:
            raise ValueError("還沒有上傳採收表")
        _, sheet, header_row, heads, body = read_table(path, sheet, header_row)
        roles = {hd: (mapping.get(hd) if mapping.get(hd) in ROLES else "skip") for hd in heads}
        one = {r: [hd for hd in heads if roles[hd] == r] for r in ("batch", "light", "plant", "id", "grade")}
        for r, name in (("batch", "批次"), ("light", "處理"), ("plant", "株號"), ("id", "處理＋株號"), ("grade", "評級")):
            if len(one[r]) > 1:
                raise ValueError(f"「{name}」只能選一欄（現在選了 {'、'.join(one[r])}）")
        if not one["id"] and not (one["light"] and one["plant"]):
            raise ValueError("要先指出哪一欄是處理、哪一欄是株號（或「處理＋株號」寫在同一欄的那一欄）")
        h = load(eid)
        if replace:
            h.update(columns=[], rows=[])
        by_header = {c.get("header"): c for c in h["columns"]}
        used = {c["key"] for c in h["columns"]}
        cols = []
        for hd in heads:
            if roles[hd] != "measure":
                continue
            cells = [v for v in body[hd].tolist() if _text(v)]
            c = by_header.get(hd)
            if not c:
                key = _measure_key(hd, used)
                kind = "text" if _is_text_key(key) or not cells or sum(1 for v in cells if _num(v) is not None) < 0.8 * len(cells) else "number"
                c = dict(key=key, header=hd, name=hd, unit=_unit(hd), kind=kind)
                h["columns"].append(c)
            cols.append((hd, c))
        new, bad_cells = [], []
        for i, row in enumerate(body.to_dict("records")):
            src = header_row + 1 + i
            if one["id"]:
                m = re.fullmatch(r"(.+?)[-_ ](\d{1,3})", _text(row[one["id"][0]]))
                light_raw, plant = (m[1], int(m[2])) if m else (_text(row[one["id"][0]]), None)
            else:
                light_raw, plant = _text(row[one["light"][0]]), _plant_no(row[one["plant"][0]])
            if not light_raw and plant is None:
                continue                                  # a row of totals / notes under the table
            vals = {}
            for hd, c in cols:
                if c["kind"] == "number":
                    v = _num(row[hd])
                    if v is None and _text(row[hd]):
                        bad_cells.append(dict(row=src, column=hd, value=_text(row[hd])))
                else:
                    v = _text(row[hd]) or None
                if v is not None:
                    vals[c["key"]] = v
            new.append(dict(batch_raw=_text(row[one["batch"][0]]) if one["batch"] else (fixed_batch or ""), light_raw=light_raw, plant=plant,
                            values=vals, grade_raw=_text(row[one["grade"][0]]) if one["grade"] else "", src=src))
        if not new:
            raise ValueError("表裡沒有讀到任何一株")
        ident = lambda r: (norm(r["batch_raw"]), norm(r["light_raw"]), r["plant"])
        fresh = {ident(r) for r in new}
        kept = [r for r in h["rows"] if ident(r) not in fresh]
        h["rows"] = kept + new
        name = (store.exp_dir(eid) / "harvest_upload.name").read_text() if (store.exp_dir(eid) / "harvest_upload.name").exists() else path.name
        h["log"].append(dict(t=store.now(), file=name, sheet=sheet, header_row=header_row, n_rows=len(new), kept_before=len(kept), replace=bool(replace),
                             mapping={hd: r for hd, r in roles.items() if r != "skip"}))
        _save(eid, h)
    out = overview(eid)
    out["bad_cells"] = bad_cells[:100]
    out["n_bad_cells"] = len(bad_cells)
    out["n_imported"] = len(new)
    return out


def template_xlsx(eid):
    """A table with one row per plant of the experiment, ready to fill in (holding what is stored already)."""
    h = load(eid)
    pl = plants(eid)
    by_key, _ = resolve(eid, h)
    extra = [c for c in h["columns"]]
    heads = [c["header"] for c in extra] if extra else TEMPLATE_COLS[:4] + TEMPLATE_COLS[5:]
    rows = []
    for k, p in sorted(pl.items(), key=lambda kv: (kv[1]["batch"], naming_key(kv[1]["light"]), kv[1]["plant"])):
        r = by_key.get(k) or {}
        row = {"批次": p["batch"], "處理": p["light"], "株號": p["plant"]}
        if extra:
            row.update({c["header"]: (r.get("values") or {}).get(c["key"]) for c in extra})
        else:
            row.update({hd: None for hd in heads})
        row["評級 (好/不好)"] = r.get("grade_raw") or None
        row["照片日期數"] = len(p["dates"])
        rows.append(row)
    if not rows:
        raise ValueError("這個實驗還沒有帶處理和株號的植株，列不出表")
    info = pd.DataFrame([
        dict(項目="怎麼填", 說明="每一列是一株（批次＋處理＋株號和照片對應）。把採收時量的數值填在後面的欄位，存檔後回到 app 上傳。"),
        dict(項目="欄位", 說明="欄位可以自己增加、刪掉或改名（例如 乾重 (g)、葉面積 (cm2)）；單位寫在括號裡。前三欄（批次、處理、株號）請不要改。"),
        dict(項目="評級", 說明="可以直接填 好／不好；也可以留白，回到 app 用門檻（例如 鮮重 >= 120 且 莖長 <= 3）計算。"),
        dict(項目="沒有採收的植株", 說明="整列留白或刪掉都可以。"),
        dict(項目="照片日期數", 說明="這一株有幾個日期的照片（只供參考，上傳時不會讀）。"),
    ])
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        pd.DataFrame(rows).to_excel(w, sheet_name="harvest", index=False)
        info.to_excel(w, sheet_name="說明", index=False)
        ws = w.sheets["harvest"]
        ws.freeze_panes = "D2"
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = max(10, min(24, 2 + 2 * len(str(col[0].value or ""))))
    return buf.getvalue()
