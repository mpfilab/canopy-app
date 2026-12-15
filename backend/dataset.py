"""The data package for people who train a model on the lab's plants (v0.15).

One ZIP that can be read without the app:

  plants.csv      one row per plant per date: who it is (batch, treatment, plant number), when (date, day since
                  transplanting / sowing), what the app measured on that photo (canopy values, reflectance, indices),
                  and what became of that plant (its harvest record and the lab's grade, the same on every date)
  harvest.csv     one row per plant: the harvest record and grade alone
  columns.csv     every column of plants.csv: what it means, its unit, how it was measured
  lights.csv      one row per batch + treatment: the light conditions the lab typed in (lightrec.py), when there are any
  README.txt      what the label is and how it was decided, and what a model must not assume
  images/…        optional: every plant as a picture (the file the app measured) and its mask; with bands, the band cut-outs

The rows of one plant on different dates are repeated measurements, and the grade is the same on all of them: the
README says to split training and test data by plant (better: by batch), never by row.
"""
import csv
import io
import tempfile
import zipfile

import cv2
import numpy as np

import harvest
import indices
import lightrec
import spectral
import store
from seg_single import included_mask
from traits import TRAITS, TRAIT_DOCS, values

ID_DOCS = [
    ("image_id", "身分", "app 裡這張影像的編號", "", ""),
    ("plant_uid", "身分", "植株的代號：批次/處理/株號。同一株在不同日期的列有同一個 plant_uid", "", "切訓練／測試資料時請以它（或 batch）為單位，不要以列為單位"),
    ("batch", "身分", "批次", "", ""),
    ("treatment", "身分", "處理（光條件的名稱；app 的 Excel 裡叫 light）", "", ""),
    ("plant_no", "身分", "株號：同一個批次＋處理裡的第幾株", "", "每次拍照的順序相同，同一個株號才是同一株"),
    ("date", "時間", "拍照日期", "", ""),
    ("time", "時間", "拍照時間（有的話）", "", ""),
    ("day", "時間", "日齡：拍照日期 − 起算日，單位是天", "day", "這一批沒有設定起算日時是空白"),
    ("day0_date", "時間", "這一批的起算日", "", ""),
    ("day0_kind", "時間", "起算日是什麼：transplant（定植）或 sowing（播種）", "", ""),
    ("file", "影像", "這一株的影像在 ZIP 裡的路徑", "", "只有匯出時勾了影像才有"),
    ("mask_file", "影像", "遮罩在 ZIP 裡的路徑：255 = app 算進這一株的像素", "", "只有匯出時勾了影像才有"),
    ("n_band_files", "影像", "這一株附了幾個波段切圖", "", "只有匯出時勾了波段才有"),
    ("condition", "品質", "app「分組」步驟的條件名稱", "", ""),
    ("status", "品質", "ok = 通過；check = 有旗標而且還沒有人確認過", "", "要嚴格一點可以只用 ok 的列"),
    ("reviewed", "品質", "有旗標的影像是否已有人確認", "", ""),
    ("flags", "品質", "app 的旗標（cut_by_frame 超出畫面、touches_neighbour 和鄰株相接 …）", "", ""),
    ("area_is_lower_bound", "品質", "植株超出畫面：面積和長度是低估值", "", ""),
    ("image_source", "品質", "instrument（儀器的 Color.png）／composite（沒有 Color.png，用遮罩加 3 個波段合成）／frame_cut（從整張照片切出）", "", "composite 的顏色只是近似值：色相、飽和度、L*a*b* 不能和其他來源比；形狀不受影響"),
    ("colour_from", "品質", "bands = 整張照片沒有儀器的 Color.png，彩色照片是 app 用 630／540／450 nm 三個波段照儀器的曲線合成的", "", "和儀器自己存的彩色照片比過：平均差約 1 個灰階（0–255），最多差 5 個"),
    ("n_manual_edits", "品質", "這張影像被人工修改過幾次", "", ""),
    ("px_per_cm", "品質", "這個實驗的比例尺", "px/cm", "沒有設定時是空白，也就沒有 _cm / _cm2 的欄"),
    ("spectral_px", "光譜", "算反射率用了幾個像素", "px", ""),
    ("spectral_saturated_px", "光譜", "其中達到 16-bit 上限的像素數（最多的那個波段）", "px", ""),
    ("spectral_dropped_bands", "光譜", "這一株過曝的波段：反射率和用到它的指數留空", "", ""),
]
LABEL_DOCS = [
    ("grade", "採收（答案）", "good／not_good／空白（不知道）。這是實驗室在採收時對這一株的判斷，同一株每個日期的列都一樣", "", "怎麼判的寫在 README.txt"),
    ("grade_raw", "採收（答案）", "採收表裡評級欄的原文", "", ""),
    ("has_harvest", "採收（答案）", "這一株有沒有採收紀錄", "", ""),
]


def _safe(s):
    return "".join(c if c.isalnum() or c in "-_.+" else "-" for c in str(s))


def _rows(eid, include_excluded):
    e = store.load_exp(eid)
    recs = [r for r in store.list_imgs(eid) if r.get("traits") and (include_excluded or not r.get("excluded"))]
    h = harvest.load(eid)
    by_key, _ = harvest.resolve(eid, h)
    d0 = harvest.get_day0(e)
    ppc = e.get("px_per_cm")
    lh = lightrec.load(eid)
    out = []
    for r in sorted(recs, key=lambda r: (str((store.image_meta(r) or {}).get("batch") or ""), harvest.naming_key((store.image_meta(r) or {}).get("light") or ""),
                                         (store.image_meta(r) or {}).get("plant") or 0, str((store.image_meta(r) or {}).get("date") or ""), r["id"])):
        m = store.image_meta(r) or {}
        b, l, p = m.get("batch") or "", m.get("light"), m.get("plant")
        key = harvest.plant_key(b, l, p) if l and p is not None else None
        hr = by_key.get(key) if key else None
        sp = r.get("spectral") or {}
        row = dict(image_id=r["id"], plant_uid=f"{b}/{l}/{int(p):02d}" if key else None, batch=b or None, treatment=l, plant_no=p,
                   date=m.get("date"), time=m.get("time"), day=harvest.day_of(d0, b, m.get("date")), day0_date=d0["dates"].get(b), day0_kind=d0["kind"] if d0["dates"].get(b) else None,
                   condition=r.get("condition"), status=r["status"], reviewed=r.get("reviewed", False), flags=";".join(r.get("flags", [])),
                   area_is_lower_bound=bool(r.get("cut_included")), image_source=m.get("image_source"), colour_from=m.get("colour_from"), n_manual_edits=len(r.get("edits", [])), px_per_cm=ppc,
                   spectral_px=sp.get("n_px"), spectral_saturated_px=sp.get("saturated_px"), spectral_dropped_bands=";".join(map(str, sp.get("dropped_bands") or [])) or None,
                   **values(r, ppc))
        if include_excluded:
            row["excluded"] = bool(r.get("excluded"))
        if lightrec.has_any(lh):
            row.update(lightrec.export_row(lh, b, l))
        if h["rows"]:
            row.update(harvest.export_row(h, hr), has_harvest=bool(hr))
        out.append((r, row))
    return e, h, by_key, d0, out, lh


def _columns(rows, h, ppc, lh=None):
    """(ordered column names, [dict] for columns.csv)."""
    have = {k for _, row in rows for k, v in row.items() if v is not None and v != ""}
    always = {"image_id", "plant_uid", "batch", "treatment", "plant_no", "date", "day", "status", "grade", "has_harvest"}
    docs, order = [], []

    def add(col, group, name, unit="", meaning="", how="", formula="", caveat=""):
        if col in order or not ((col in have or col in always) and any(col in row for _, row in rows)):
            return
        order.append(col)
        docs.append(dict(column=col, group=group, name=name, unit=unit, meaning=meaning, how_measured=how, formula=formula, caveat=caveat))
    for col, group, meaning, unit, caveat in ID_DOCS:
        if group in ("身分", "時間", "影像", "品質"):
            add(col, group, col, unit, meaning, caveat=caveat)
    add("excluded", "品質", "excluded", meaning="這一株在 app 裡被標成「不算」（匯出時選了連不算的也放進來）")
    for t in TRAITS:
        d = TRAIT_DOCS[t]
        add(t, "冠層（彩色影像）", f"{d['zh']} {d['en']}", d["unit"], d["meaning"], d["how"], d["formula"], d["caveat"])
        for suf, unit in (("_cm", "cm"), ("_cm2", "cm²")):
            add(t + suf, "冠層（彩色影像）", f"{d['zh']} {d['en']}", unit, d["meaning"], d["how"], f"{t} ÷ px_per_cm{'²' if suf == '_cm2' else ''}",
                "比例尺只在尺所在的平面準確：高出那個平面的葉片會被量得偏大。" + d["caveat"])
    spec = sorted((k for k in have if k.startswith("refl_")), key=lambda k: int(k[5:]))
    sdocs = spectral.docs(sorted(int(k[5:]) for k in spec)) if spec else {}
    for k in spec + [r["key"] for r in indices.rows() if r["key"] in have]:
        d = sdocs.get(k) or {}
        add(k, "光譜", f"{d.get('zh', k)} {d.get('en', '')}".strip(), d.get("unit", ""), d.get("meaning", ""), d.get("how", ""), d.get("formula", ""), d.get("caveat", ""))
    for col, group, meaning, unit, caveat in ID_DOCS:
        if group == "光譜":
            add(col, group, col, unit, meaning, caveat=caveat)
    for name, label, unit, meaning in (lightrec.export_columns(lh) if lh else []):
        add(name, "光條件", label, unit, meaning, caveat="同一個處理名稱在不同批次可以是不同的光條件：要比光條件請用這些欄，不要只用 treatment")
    for name, c in harvest.export_columns(h):
        always.add(name)
        add(name, "採收（答案）", c["name"], c.get("unit") or "", (f"{c['note']}。" if c.get("note") else "") + f"採收表的欄位「{c['header']}」，實驗室在採收時量的；同一株每個日期的列都一樣",
            caveat="不是影像量出來的數值")
    for col, group, meaning, unit, caveat in LABEL_DOCS:
        add(col, group, col, unit, meaning, caveat=caveat)
    for k in sorted(have - set(order)):                    # anything a later version adds still gets exported
        add(k, "其他", k)
    return order, docs


def _csv(rows, cols):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, restval="", extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)
    return "﻿" + buf.getvalue()


def _readme(e, h, d0, rows, harvest_rows, n_img, n_band, version, light_rows=()):
    plants = {row["plant_uid"] for _, row in rows if row["plant_uid"]}
    dates = sorted({row["date"] for _, row in rows if row["date"]})
    g = {"good": 0, "not_good": 0, None: 0}
    seen = set()
    for _, row in rows:
        if row["plant_uid"] and row["plant_uid"] not in seen:
            seen.add(row["plant_uid"])
            g[row.get("grade")] = g.get(row.get("grade"), 0) + 1
    kind = harvest.DAY0_KINDS[d0["kind"]]
    L = [
        f"冠層徒長分析 app v{version}：給模型訓練用的資料包",
        f"實驗「{e['name']}」，{store.now()} 匯出。",
        "",
        "== 裡面有什麼 ==",
        f"plants.csv   每一株、每一個日期一列：共 {len(rows)} 列、{len(plants)} 株、{len(dates)} 個日期" + (f"（{dates[0]} 到 {dates[-1]}）" if dates else ""),
        f"harvest.csv  每一株一列的採收紀錄與評級：{len(harvest_rows)} 株" if harvest_rows else "harvest.csv  （這個實驗還沒有匯入採收紀錄，所以沒有這個檔，plants.csv 也沒有答案欄）",
        "columns.csv  plants.csv 每一欄的意思、單位、怎麼量的",
        (f"images/      每一株的影像 {n_img} 張和遮罩（<檔名>_mask.png，255 = 算進這一株的像素）" + (f"，以及波段切圖 {n_band} 個（<檔名>_L<波長>.png，16-bit，反射率(%) = 像素值 ÷ 655.2，植株以外是 0）" if n_band else ""))
        if n_img else "（這次匯出沒有附影像，只有表格）",
        "",
        "== 一株植物怎麼認 ==",
        "plant_uid = 批次/處理/株號。同一個 plant_uid 在不同日期的列是同一株植物（每次拍照的順序相同，所以株號對得上）。",
        "treatment 是處理（光條件）的名稱。每個處理只有一層架，處理和位置分不開。",
        "",
        "== 日齡 ==",
        (f"day = 拍照日期 − {kind}日，單位是天。各批的{kind}日：" + "；".join(f"{b or '（沒有批次）'} {v}" for b, v in sorted(d0["dates"].items()))) if d0["dates"]
        else "這個實驗還沒有設定起算日，所以 day 是空白。不同批次要比同一個生長階段時，請先向實驗室問定植日。",
        "",
        "== 光條件 ==",
        (f"lights.csv 每個批次＋處理一列（{len(light_rows)} 列），plants.csv 的 light_ 開頭欄位是同一份資料：實驗室填的燈具設定（各色光的光量）、光週期，"
         "以及 app 算的光合有效總光量 light_ppfd_total 和日累積光量 light_dli。"
         "treatment 只是處理（常常是層架）的名稱：同一個名稱在不同批次可以是不同的光條件，要比光條件請用 light_ 欄位。") if light_rows
        else "這個實驗沒有填光條件，所以只有處理的名稱（treatment）。同一個名稱在不同批次不一定是同一種光，合併批次前請向實驗室確認。",
        "",
        "== 答案（標籤）是什麼 ==",
    ]
    if harvest_rows:
        L += [f"grade：{harvest.rule_text(h)}。",
              f"這份資料裡：good {g['good']} 株、not_good {g['not_good']} 株、沒有評級 {g[None]} 株。",
              "grade 是採收那一天對整株的判斷，同一株每個日期的列都填同一個值：它回答的是「這一株後來長得好不好」，不是「這一天看起來好不好」。",
              "harvest_ 開頭的欄是採收時實際量的數值（欄位原名見 columns.csv），可以當迴歸的目標，也可以自己另訂好壞的標準。",
              "鮮重高不等於長得好：徒長的植株可以很重。請不要只用鮮重當答案。"]
    else:
        L += ["還沒有。請實驗室在 app 的「⑤ 採收與資料包」匯入採收紀錄後重新匯出。"]
    L += [
        "",
        "== 訓練模型前一定要知道的事 ==",
        "1. 切訓練／測試資料要以植株（plant_uid）為單位，最好以批次（batch）為單位。同一株不同日期的列高度相關，",
        "   以列隨機切會讓測試分數虛高。",
        "2. 每個處理只有一層架、每批只種一次：模型學到的可能是「哪一層架」而不是「長得好不好」。換一批資料驗證才算數。",
        "3. status = check 的列有旗標而且還沒有人確認；area_is_lower_bound = True 的列植株超出畫面，面積偏小。",
        "4. image_source = composite 的列沒有儀器的彩色影像，顏色欄位（hue、saturation、lab_*）只是近似值。",
        "5. 沒有 _cm / _cm2 欄表示這個實驗沒有設定比例尺：像素數值只能在同一台相機、同一個拍攝距離下互相比。",
        "6. 光譜欄位只有帶波段照片的植株才有；指數的算式是匯出當下 app 裡的算式（見 columns.csv）。",
        "",
        "== 怎麼讀 ==",
        "import pandas as pd",
        "df = pd.read_csv('plants.csv', encoding='utf-8-sig')",
        "train = df[df.batch != '某一批']      # 以批次切，或用 sklearn 的 GroupKFold(groups=df.plant_uid)",
    ]
    return "\n".join(L) + "\n"


def summary(eid):
    """What the package would hold right now (shown on the page before the download)."""
    e, h, by_key, d0, rows, lh = _rows(eid, False)
    uid = {row["plant_uid"] for _, row in rows if row["plant_uid"]}
    return dict(n_rows=len(rows), n_plants=len(uid), n_dates=len({row["date"] for _, row in rows if row["date"]}),
                n_with_day=sum(1 for _, row in rows if row["day"] is not None), n_with_harvest=sum(1 for _, row in rows if row.get("has_harvest")),
                n_with_grade=sum(1 for _, row in rows if row.get("grade")), n_with_spectra=sum(1 for r, _ in rows if r.get("spectral")),
                n_with_light=sum(1 for _, row in rows if any(v is not None for k, v in row.items() if k.startswith("light_") and k not in ("light_photoperiod_h",))),
                n_no_plant=sum(1 for _, row in rows if not row["plant_uid"]), n_check=sum(1 for _, row in rows if row["status"] == "check"),
                image_bytes=sum(store.original_file(eid, r).stat().st_size for r, _ in rows if store.original_file(eid, r).exists()),
                px_per_cm=e.get("px_per_cm"))


def build_zip(eid, version, images=True, bands=False, include_excluded=False):
    """Writes the package to a temporary file inside the experiment folder and returns its path (the caller removes it)."""
    e, h, by_key, d0, rows, lh = _rows(eid, include_excluded)
    if not rows:
        raise ValueError("這個實驗還沒有量好的植株")
    tmp = tempfile.NamedTemporaryFile(prefix="dataset_", suffix=".zip", dir=store.exp_dir(eid), delete=False)
    tmp.close()
    used, n_img, n_band = set(), 0, 0
    with zipfile.ZipFile(tmp.name, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
        if images:
            for r, row in rows:
                parts = [_safe(row[k]) for k in ("batch", "date", "treatment") if row.get(k)]
                name = "_".join(parts + ([f"plant-{int(row['plant_no']):02d}"] if row.get("plant_no") is not None else [r["id"]]))
                path = "/".join(["images"] + parts + [name])
                if path in used:
                    path += f"_{r['id']}"
                used.add(path)
                src = store.original_file(eid, r)
                if not src.exists():
                    continue
                row["file"] = f"{path}.{r['ext']}"
                z.write(src, row["file"], compress_type=zipfile.ZIP_STORED)
                n_img += 1
                reg = cv2.imread(str(store.img_path(eid, r["id"], "regions.png")), cv2.IMREAD_UNCHANGED)
                if reg is not None and r.get("regions"):
                    ok, png = cv2.imencode(".png", included_mask(reg.astype(np.int32), r["regions"]).astype(np.uint8) * 255)
                    if ok:
                        row["mask_file"] = f"{path}_mask.png"
                        z.writestr(row["mask_file"], png.tobytes(), compress_type=zipfile.ZIP_STORED)
                if bands:
                    crop = spectral.load_crop(eid, r["id"])
                    if crop is not None:
                        pngs, _ = spectral.band_pngs(crop)
                        for nm, data in pngs:
                            z.writestr(f"{path}_L{nm}.png", data, compress_type=zipfile.ZIP_STORED)
                        row["n_band_files"] = len(pngs)
                        n_band += len(pngs)
        plain = [row for _, row in rows]
        cols, docs = _columns(rows, h, e.get("px_per_cm"), lh)
        z.writestr("plants.csv", _csv(plain, cols))
        z.writestr("columns.csv", _csv(docs, ["column", "group", "name", "unit", "meaning", "how_measured", "formula", "caveat"]))
        hrows = []
        if h["rows"]:
            pl = harvest.plants(eid)
            for k, hr in sorted(by_key.items(), key=lambda kv: (pl[kv[0]]["batch"], harvest.naming_key(pl[kv[0]]["light"]), pl[kv[0]]["plant"])):
                p = pl[k]
                hrows.append(dict(plant_uid=f"{p['batch']}/{p['light']}/{p['plant']:02d}", batch=p["batch"] or None, treatment=p["light"], plant_no=p["plant"],
                                  n_dates=len(p["dates"]), first_date=p["dates"][0] if p["dates"] else None, last_date=p["dates"][-1] if p["dates"] else None,
                                  **harvest.export_row(h, hr)))
            if hrows:
                z.writestr("harvest.csv", _csv(hrows, list(hrows[0])))
        import export as export_mod
        mrows = export_mod.marker_sheet(eid, e.get("px_per_cm"))
        if mrows:
            cols_m = []
            for r in mrows:
                cols_m += [k for k in r if k not in cols_m]
            z.writestr("markers.csv", _csv(mrows, cols_m))
            z.writestr("markers_README.txt", export_mod.MARKER_NOTE + "\n")
        lrows = []
        if lightrec.has_any(lh):
            seen = set()
            for _, row in rows:
                k = (row["batch"] or "", row["treatment"])
                if row["treatment"] and k not in seen:
                    seen.add(k)
                    lrows.append(dict(batch=row["batch"], treatment=row["treatment"], **lightrec.export_row(lh, k[0], k[1])))
            z.writestr("lights.csv", _csv(lrows, list(lrows[0])))
        z.writestr("README.txt", _readme(e, h, d0, rows, hrows, n_img, n_band, version, lrows))
    return tmp.name
