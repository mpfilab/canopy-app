"""Light conditions of every treatment, typed in by the lab (v0.15).

The app knows a treatment only by its name (often the name of a shelf). What the lamps were set to is typed here, one
row per batch + treatment, because the same shelf can carry another recipe in the next batch.

  channels      the columns of the grid; the lab chooses them. A new experiment starts with W, R, G, B, FR
                (umol m-2 s-1) and a free-text recipe code. A channel either counts towards the photosynthetic total
                (W, R, G, B) or not (far-red).
  values        <experiment>/light.json: {"<batch>\\t<treatment>": {channel key: number or text}}; a blank cell stays blank
  photoperiod   hours of light per day, one number per batch
  derived       ppfd_total = sum of the channels that count (blank = 0; no value when all of them are blank)
                dli        = ppfd_total x photoperiod x 0.0036   (mol m-2 d-1)

Nothing here is shipped with the app: the grid of an experiment holds only what its people typed.
"""
import json
import re

import harvest
import store

DEFAULT_CHANNELS = [
    dict(key="recipe", name="配方代號", unit="", kind="text", par=False, note="這個配方在實驗設計裡的代號或備註"),
    dict(key="w", name="W 白光", unit="µmol m⁻² s⁻¹", kind="number", par=True, note=""),
    dict(key="r", name="R 紅光", unit="µmol m⁻² s⁻¹", kind="number", par=True, note=""),
    dict(key="g", name="G 綠光", unit="µmol m⁻² s⁻¹", kind="number", par=True, note=""),
    dict(key="b", name="B 藍光", unit="µmol m⁻² s⁻¹", kind="number", par=True, note=""),
    dict(key="fr", name="FR 遠紅光", unit="µmol m⁻² s⁻¹", kind="number", par=False, note="不算進光合有效的總光量"),
]
MAX_CHANNELS = 24


def _path(eid):
    return store.exp_dir(eid) / "light.json"


def load(eid):
    f = _path(eid)
    h = json.loads(f.read_text()) if f.exists() else {}
    return dict(channels=h.get("channels") or [dict(c) for c in DEFAULT_CHANNELS], values=h.get("values") or {}, photoperiod=h.get("photoperiod") or {})


def pair_key(batch, light):
    return f"{batch or ''}\t{light}"


def _clean_channels(channels):
    out, used = [], set()
    for c in channels[:MAX_CHANNELS]:
        name = str(c.get("name") or "").strip()[:40]
        key = re.sub(r"[^a-z0-9]+", "_", str(c.get("key") or name).lower()).strip("_")[:30]
        if not name:
            raise ValueError("每一欄都要有名稱")
        if not re.fullmatch(r"[a-z][a-z0-9_]*", key or ""):
            raise ValueError(f"「{name}」的匯出欄名要用英文字母開頭，只能有英文小寫、數字和底線（例如 uv_a）")
        if key in used or key in ("ppfd_total", "photoperiod_h", "dli"):
            raise ValueError(f"欄名 {key} 重複了，或是 app 自己要用的名稱")
        used.add(key)
        kind = "text" if c.get("kind") == "text" else "number"
        out.append(dict(key=key, name=name, unit=str(c.get("unit") or "").strip()[:24], kind=kind, par=bool(c.get("par")) and kind == "number",
                        note=str(c.get("note") or "").strip()[:200]))
    return out


def save(eid, channels=None, values=None, photoperiod=None):
    """channels / photoperiod: what is given replaces what was stored (None = keep). values = {"batch\\ttreatment":
    {key: cell}}: the rows given replace the stored rows of the same treatment, other rows stay; cells are numbers
    for number channels ("" or None = blank). photoperiod = {batch: hours or ""}."""
    with store.lock(eid):
        store.load_exp(eid)
        h = load(eid)
        if channels is not None:
            h["channels"] = _clean_channels(channels)
        kinds = {c["key"]: c["kind"] for c in h["channels"]}
        h["values"] = {k: {ck: v for ck, v in cells.items() if ck in kinds} for k, cells in h["values"].items()}      # a removed channel takes its cells with it
        if values is not None:                             # the rows that are given replace the stored ones; the others stay
            clean = dict(h["values"])
            for k, cells in values.items():
                clean.pop(k, None)
                row = {}
                for ck, v in (cells or {}).items():
                    if ck not in kinds or v is None or str(v).strip() == "":
                        continue
                    if kinds[ck] == "number":
                        n = harvest._num(v)
                        if n is None or n < 0:
                            raise ValueError(f"「{k.replace(chr(9), ' ')}」的 {ck} 要填 0 以上的數字（現在是「{v}」）")
                        row[ck] = n
                    else:
                        row[ck] = str(v).strip()[:80]
                if row:
                    clean[k] = row
            h["values"] = clean
        h["values"] = {k: v for k, v in h["values"].items() if v}
        if photoperiod is not None:
            pp = {}
            for b, v in photoperiod.items():
                if v is None or str(v).strip() == "":
                    continue
                n = harvest._num(v)
                if n is None or not (0 < n <= 24):
                    raise ValueError("光週期要填每天照光的小時數（大於 0，最多 24）")
                pp[b] = n
            h["photoperiod"] = pp
        store._write_json(_path(eid), h)
        return h


def derived(h, batch, cells):
    """(ppfd_total, photoperiod_h, dli) of one row; None where it cannot be worked out."""
    par = [cells.get(c["key"]) for c in h["channels"] if c["par"]]
    total = sum(v for v in par if isinstance(v, (int, float))) if any(isinstance(v, (int, float)) for v in par) else None
    hours = h["photoperiod"].get(batch or "")
    return total, hours, round(total * hours * 0.0036, 3) if total is not None and hours else None


def export_columns(h):
    """[(column in the exports, name, unit, meaning)] - the channels, then the derived values."""
    par = " + ".join(c["name"] for c in h["channels"] if c["par"]) or "（沒有欄位算進總光量）"
    out = [(f"light_{c['key']}", c["name"], c["unit"], (c["note"] + "。" if c["note"] else "") + "實驗室填的燈具設定，同一個批次＋處理的每一列都一樣") for c in h["channels"]]
    return out + [("light_ppfd_total", "光合有效總光量", "µmol m⁻² s⁻¹", f"app 算的：{par}（空格當 0）"),
                  ("light_photoperiod_h", "光週期", "h d⁻¹", "實驗室填的每天照光小時數（每批一個）"),
                  ("light_dli", "日累積光量 DLI", "mol m⁻² d⁻¹", "app 算的：light_ppfd_total × light_photoperiod_h × 0.0036")]


def has_any(h):
    return bool(h["values"] or h["photoperiod"])


def export_row(h, batch, light):
    """The light cells of one plant row for the per-plant tables (blank when nothing was typed for its treatment)."""
    cells = h["values"].get(pair_key(batch, light), {}) if light else {}
    total, hours, dli = derived(h, batch, cells)
    out = {f"light_{c['key']}": cells.get(c["key"]) for c in h["channels"]}
    out.update(light_ppfd_total=total, light_photoperiod_h=hours, light_dli=dli)
    return out


def overview(eid):
    """The grid the page shows: one row per batch + treatment that has plants, the channels, the photoperiods."""
    recs = store.list_imgs(eid)
    h = load(eid)
    n = {}
    for r in recs:
        m = store.image_meta(r) or {}
        if m.get("light"):
            k = (m.get("batch") or "", str(m["light"]))
            n.setdefault(k, set()).add(m.get("plant"))
    rows = []
    for (b, l), plants in sorted(n.items(), key=lambda kv: (kv[0][0], harvest.naming_key(kv[0][1]))):
        cells = h["values"].get(pair_key(b, l), {})
        total, hours, dli = derived(h, b, cells)
        rows.append(dict(key=pair_key(b, l), batch=b, light=l, n_plants=len(plants), values=cells, ppfd_total=total, dli=dli))
    known = {r["key"] for r in rows}
    return dict(channels=h["channels"], rows=rows, batches=sorted({b for b, _ in n}), photoperiod=h["photoperiod"],
                n_filled=sum(1 for r in rows if r["values"]), orphans=sorted(k.replace("\t", " ") for k in h["values"] if k not in known))
