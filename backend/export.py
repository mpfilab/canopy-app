"""Excel export for one experiment: per-plant table, condition summaries, tests, parameters."""
import io
import platform

import pandas as pd

import store
import calib
from stats import compare, TESTS, PSEUDOREP_NOTE
import markers
import planttypes
from traits import TRAITS, FORMULAS, TRAIT_DOCS, scaled, values
import indices
import spectral
from seg_single import FORMULAS_SINGLE, FLAG_DOCS, SEG_STEPS
from seg_frame import FORMULAS_FRAME
import frames
import harvest
import lightrec

APP_VERSION = "0.16.0"


def versions():
    import cv2, numpy, scipy
    from plantcv import plantcv as pcv
    return {"app": APP_VERSION, "plantcv": pcv.__version__, "opencv": cv2.__version__,
            "numpy": numpy.__version__, "scipy": scipy.__version__, "pandas": pd.__version__,
            "python": platform.python_version()}


def scale_text(exp):
    """One sentence for the Excel README: which scale the cm columns use and what it does not cover."""
    ppc, sc = exp.get("px_per_cm"), exp.get("scale") or {}
    if not ppc:
        return "px（沒有設定比例尺，所以沒有 _cm / _cm2 欄）"
    if sc.get("source") == "calibration":
        src = (f"校正檔「{sc.get('name')}」（照片 {sc.get('image')}，量了 {sc.get('n_segments')} 段"
               + (f"，各段相差 {sc['spread_pct']}%" if sc.get("spread_pct") is not None else "") + "）")
    else:
        src = "手動輸入的數值"
    txt = f"px；另有 _cm / _cm2 欄，比例尺 {ppc} px/cm，來自{src}。比例尺只在尺所在的平面準確：高出那個平面的葉片會被量得偏大。"
    bias = calib.height_bias(sc.get("camera_distance_cm"), heights=(5,))
    if bias:
        txt += f"相機距離 {sc['camera_distance_cm']} cm 時，高出 5 cm 的葉片長度偏大 {bias[0]['length_pct']}%、面積偏大 {bias[0]['area_pct']}%。"
    return txt


def usable_records(eid, conditions=None, include_unreviewed=True):
    recs = store.list_imgs(eid)
    out, skipped = [], []
    for r in recs:
        why = None
        if r.get("excluded"):
            why = "excluded"
        elif not r.get("condition"):
            why = "no condition"
        elif conditions and r["condition"] not in conditions:
            why = "condition not selected"
        elif not r.get("traits"):
            why = "no plant / error"
        elif r["status"] == "check" and not include_unreviewed:
            why = "flagged, not reviewed"
        (skipped if why else out).append((r, why))
    return out, skipped


def _naming_cols(r):
    """batch / date / light / plant number read from the folder naming (blank when the path had none)."""
    m = store.image_meta(r)
    return dict(batch=m.get("batch"), date=m.get("date"), light=m.get("light"), plant_no=m.get("plant"),
                image_source=m.get("image_source"),      # instrument (Color.png) / composite (mask + 3 bands) / frame_cut
                colour_from=m.get("colour_from"),        # "bands": the whole photo had no Color.png and was put together from three bands
                frame_file=m.get("frame_file"),          # frame_cut: the raw photo, and where the cut-out sits in it [x, y, w, h]
                frame_bbox=str(m["frame_bbox"]) if m.get("frame_bbox") else None,
                touches_plants=",".join(map(str, m.get("frame_contacts") or [])) or None,
                condition_from=r.get("condition_source") or ("manual" if r.get("condition") else None))


def per_plant_frame(eid, exp, recs):
    rows = []
    h, d0 = harvest.load(eid), harvest.get_day0(exp)
    by_key = harvest.resolve(eid, h)[0] if h["rows"] else {}
    lh = lightrec.load(eid)
    for r, _ in recs:
        t = values(r, exp.get("px_per_cm"))
        m = store.image_meta(r) or {}
        if d0["dates"]:                                   # age of the plant on the date of the photo
            t = dict(day=harvest.day_of(d0, m.get("batch"), m.get("date")), **t)
        if lightrec.has_any(lh):                          # the light conditions typed in for this batch + treatment
            t.update(lightrec.export_row(lh, m.get("batch"), m.get("light")))
        if h["rows"]:                                     # what became of this plant: harvest record and the lab's grade
            hr = by_key.get(harvest.plant_key(m.get("batch"), m["light"], m["plant"])) if m.get("light") and m.get("plant") is not None else None
            t.update(harvest.export_row(h, hr))
        rows.append(dict(image_id=r["id"], filename=r["filename"], path=r.get("relpath", r["filename"]),
                         condition=r.get("condition"), **_naming_cols(r),
                         status=r["status"], reviewed=r.get("reviewed", False),
                         flags=";".join(r.get("flags", [])),
                         area_is_lower_bound=bool(r.get("cut_included")),
                         n_manual_edits=len(r.get("edits", [])), source=r.get("source"),
                         spectral_px=(r.get("spectral") or {}).get("n_px"), spectral_saturated_px=(r.get("spectral") or {}).get("saturated_px"),
                         spectral_dropped_bands=",".join(map(str, (r.get("spectral") or {}).get("dropped_bands") or [])) or None, **t))
    return pd.DataFrame(rows)


def by_date_tables(pp, traits):
    """(per_treatment_date, per_plant_change) from the per-plant table: mean per batch + treatment + date, and the
    change of every plant between its first and last date. Empty lists when the plants carry no treatment / date."""
    if not len(pp) or "light" not in pp or "date" not in pp:
        return [], []
    d = pp[pp["light"].notna() & pp["date"].notna()].copy()
    if not len(d):
        return [], []
    d["batch"] = d["batch"].fillna("")
    by_date, change = [], []
    for (b, l, day), g in d.groupby(["batch", "light", "date"], sort=True):
        for tr in traits:
            v = g[tr].dropna()
            if len(v):
                by_date.append(dict(batch=b or None, light=l, date=day, trait=tr, n=len(v), mean=float(v.mean()),
                                    sd=float(v.std(ddof=1)) if len(v) > 1 else None))
    numbered = d[d["plant_no"].notna()]
    for (b, l, k), g in numbered.groupby(["batch", "light", "plant_no"], sort=True):
        if g["date"].duplicated().any() or g["date"].nunique() < 2:      # a number used twice on one date cannot be followed
            continue
        g = g.sort_values("date")
        first, last = g.iloc[0], g.iloc[-1]
        for tr in traits:
            a, z = first[tr], last[tr]
            if pd.notna(a) and pd.notna(z):
                change.append(dict(batch=b or None, light=l, plant_no=int(k), trait=tr, first_date=first["date"], last_date=last["date"],
                                   n_dates=int(g["date"].nunique()), first=float(a), last=float(z), change=float(z - a),
                                   change_pct=float(100 * (z - a) / a) if a else None))
    return by_date, change


def evaluate(eid, conditions=None, control=None, trait="solidity", include_unreviewed=True, posthoc=True):
    exp = store.load_exp(eid)
    recs, skipped = usable_records(eid, conditions, include_unreviewed)
    order = conditions or sorted({r["condition"] for r, _ in recs})
    groups = {c: [] for c in order}
    points = []
    for r, _ in recs:
        t = values(r, exp.get("px_per_cm"))
        v = t.get(trait)
        if v is None:
            continue
        groups.setdefault(r["condition"], []).append(v)
        points.append(dict(id=r["id"], filename=r["filename"], path=r.get("relpath", r["filename"]), condition=r["condition"], value=v,
                           flagged=r["status"] == "check", lower_bound=bool(r.get("cut_included"))))
    res = compare(groups, control or exp.get("control"), posthoc)
    res.update(trait=trait, points=points,
               skipped=[dict(id=r["id"], filename=r["filename"], reason=w) for r, w in skipped],
               n_unreviewed=sum(1 for p in points if p["flagged"]),
               n_lower_bound=sum(1 for p in points if p["lower_bound"]))
    used = {p["id"] for p in points}
    n_comp = sum(1 for r, _ in recs if r["id"] in used and store.image_meta(r).get("image_source") == "composite")
    res["n_composite"] = n_comp
    if n_comp and trait == "hue":
        res["composite_note"] = (f"這次比較用到 {n_comp} 張合成影像（來源沒有 Color.png，用遮罩加 3 個波段合成）。"
                                 "合成影像的顏色只是近似值，色相不能和儀器的 Color.png 互相比較；形狀指標不受影響。")
    return res


MARKER_NOTE = ("在植株上放的標記（點、圓、方框、手畫外框），一個標記一列。只算形狀裡屬於這一株的像素：area_px = 那些像素的數目，"
               "area_shape_px = 形狀本身的大小（圓 πr²、方框 寬×高），cover = 兩者的比例。x、y、r、w、h 的單位是這一株影像的像素。"
               "各波段是平均反射率 %，指數是每個像素先算再平均；sd_ 開頭的欄是標記內像素的標準差。同一個名稱的標記是用來互相比較的；"
               "kind = leaf 是沿著一片葉子外緣畫的外框。標記裡的像素不是獨立的重複，統計要以植株為單位。")


def marker_sheet(eid, ppc=None):
    """One row per marker for the Excel file / data package ([] when the experiment has none)."""
    out = []
    for r in markers.table(eid, ppc):
        row = {k: v for k, v in r.items() if k not in ("values", "sd")}
        row.update(r["values"])
        row.update({f"sd_{k}": v for k, v in r["sd"].items()})
        out.append(row)
    return out


def export_xlsx(eid, conditions=None, control=None, include_unreviewed=True):
    exp = store.load_exp(eid)
    control = control or exp.get("control")
    recs, skipped = usable_records(eid, conditions, include_unreviewed)
    pp = per_plant_frame(eid, exp, recs)
    traits = [c for c in pp.columns if c in TRAITS or (not c.startswith(("harvest_", "light_")) and (c.endswith("_cm") or c.endswith("_cm2")))] if len(pp) else []
    idx_keys = {r["key"] for r in indices.rows()}
    spec_cols = [c for c in pp.columns if c.startswith("refl_") or c in idx_keys] if len(pp) else []
    spec_cols = [c for c in spec_cols if pp[c].notna().any()]
    traits += spec_cols
    summ, omni, tukey = [], [], []
    for tr in traits:
        res = evaluate(eid, conditions, control, tr, include_unreviewed, posthoc=not tr.startswith("refl_"))    # single bands: ANOVA only (speed)
        for r in res["rows"]:
            summ.append(dict(trait=tr, **r))
        an, om = res["omnibus"].get("anova", {}), res["omnibus"]
        omni.append(dict(trait=tr, n_groups=an.get("n_groups"), n=an.get("n"), ss_between=an.get("ss_between"), df_between=an.get("df_between"),
                         ms_between=an.get("ms_between"), ss_within=an.get("ss_within"), df_within=an.get("df_within"), ms_within=an.get("ms_within"),
                         anova_F=an.get("F"), anova_p=an.get("p"), eta2=an.get("eta2"),
                         levene_p=om.get("levene", {}).get("p"), shapiro_resid_p=om.get("shapiro", {}).get("p"),
                         kruskal_H=om.get("kruskal", {}).get("H"), kruskal_p=om.get("kruskal", {}).get("p"),
                         tukey_pairs=om.get("tukey", {}).get("n_pairs"), tukey_significant=om.get("tukey", {}).get("n_significant"),
                         note=om.get("tukey_skipped") or om.get("tukey", {}).get("error")))
        tukey += [dict(trait=tr, **q) for q in om.get("tukey", {}).get("pairs", [])]
    within = [dict(image_id=r["id"], condition=r.get("condition"), light=store.image_meta(r).get("light"), date=store.image_meta(r).get("date"), plant_no=store.image_meta(r).get("plant"),
                   value=k, mean=r["spectral"]["values"].get(k), median=v[0], sd=v[1])
              for r, _ in recs if r.get("spectral") for k, v in (r["spectral"].get("spread") or {}).items()]
    params = [dict(item=f"exp:{k}", value=str(exp.get(k))) for k in ("id", "name", "notes", "created", "px_per_cm")]
    params += [dict(item=f"scale:{k}", value=str(v)) for k, v in (exp.get("scale") or {}).items()]
    params += [dict(item="exp:plant_type", value=f"{planttypes.key_of(exp)} ({planttypes.TYPES[planttypes.key_of(exp)]['zh']})")]
    params += [dict(item="exp:stress", value=f"{bool(exp.get('stress'))} ({planttypes.STRESS['on' if exp.get('stress') else 'off']['zh']})")]
    if exp.get("stress"):
        params += [dict(item="stress:rule", value=planttypes.STRESS["rule"]), dict(item="stress:limits", value=planttypes.STRESS["limits"])]
    params += [dict(item="control", value=str(control)), dict(item="conditions", value=", ".join(conditions or [])),
               dict(item="include_unreviewed", value=str(include_unreviewed))]
    params += [dict(item=f"day0:{b or '(no batch)'}", value=f"{v} ({harvest.get_day0(exp)['kind']})") for b, v in sorted(harvest.get_day0(exp)["dates"].items())]
    params += [dict(item=f"default:{k}", value=str(v)) for k, v in exp["defaults"].items()]
    params += [dict(item=f"version:{k}", value=v) for k, v in versions().items()]
    how = [dict(column=k, name=f"{d['zh']} {d['en']}", unit=d["unit"], meaning=d["meaning"], how_measured=d["how"],
                formula=d["formula"], caveat=d["caveat"]) for k, d in planttypes.trait_docs(planttypes.key_of(exp)).items()]
    if spec_cols:
        how += [dict(column=k, name=f"{d['zh']} {d['en']}", unit=d["unit"], meaning=d["meaning"], how_measured=d["how"], formula=d["formula"], caveat=d["caveat"])
                for k, d in spectral.docs(sorted(int(c[5:]) for c in spec_cols if c.startswith("refl_"))).items() if k in spec_cols]
        how += [dict(column="spectral_px / spectral_saturated_px", name="光譜用了幾個像素", how_measured="spectral_px = 算反射率用的像素數（植株去掉最外圈一個像素）；"
                     "spectral_saturated_px = 其中在某個波段達到 16-bit 上限的像素數（最多的那個波段）；"
                     "spectral_dropped_bands = 這一株有超過 1% 的像素達到上限的波段（波段照片過曝）：該波段的反射率和用到它的指數留空")]
    how += [dict(column=k, name="統計 statistics", how_measured=v) for k, v in TESTS.items()]
    how += [dict(column="*_cm / *_cm2", name="單位換算", how_measured=FORMULAS["*_cm / *_cm2"])]
    how += [dict(column=f"比例尺 {k}", name="比例尺校正 scale calibration", how_measured=v) for k, v in calib.FORMULAS.items()]
    forms = [dict(item=k, formula=v) for k, v in FORMULAS_SINGLE.items()]
    forms += [dict(item=f"step {i}: {t}", formula=d) for i, (t, d) in enumerate(SEG_STEPS, 1)]
    forms += [dict(item=f"flag:{k}", formula=f"{d['title']}：{d['meaning']} → {d['action']}") for k, d in FLAG_DOCS.items()]
    frs = frames.list_frames(eid)
    if frs:                                    # cut-outs made from raw photos: how, and with which seeds
        forms += [dict(item=f"frame:{k}", formula=v) for k, v in FORMULAS_FRAME.items()]
    frame_rows = [dict(frame_id=f["id"], file=f["relpath"], width=f["size"][0], height=f["size"][1], **{f"meta_{k}": v for k, v in f["meta"].items()},
                       seeds=str([(s["x"], s["y"], s["plant"]) for s in f["seeds"]]), seeds_auto=f.get("seeds_auto"),
                       params=str(f.get("used_params")), plants=str([(p["plant"], p["area"]) for p in (f.get("result") or {}).get("plants", [])]),
                       contacts=str([(c["plants"], c["length_px"]) for c in (f.get("result") or {}).get("contacts", [])]),
                       unassigned_px=(f.get("result") or {}).get("unassigned_px"),
                       cut_at=(f.get("cut") or {}).get("at"), cut_is_current=bool(f.get("cut")) and f["cut"]["rev"] == f["rev"],
                       cut_images=str((f.get("cut") or {}).get("images"))) for f in frs]
    edits = [dict(image_id=r["id"], filename=r["filename"], **e) for r in store.list_imgs(eid) for e in r.get("edits", [])]
    per_img_params = [dict(image_id=r["id"], filename=r["filename"], overrides=str(r.get("params") or {}),
                           used=str(r.get("used_params") or {})) for r in store.list_imgs(eid)]
    readme = pd.DataFrame([
        dict(item="說明 note", text=PSEUDOREP_NOTE),
        dict(item="單位 units", text=scale_text(exp)),
        dict(item="每個數值怎麼量", text="見 how_measured 分頁；電腦怎麼找植株見 segmentation 分頁"),
        dict(item="area_is_lower_bound", text="植株碰到畫面裁切線：實際面積比表中大 / plant cut by the frame; true area is larger"),
        *([dict(item="逆境選項 stress", text="這個實驗開了「逆境（黃化、褐化也算）」：" + planttypes.STRESS["rule"] + " 面積、形狀、顏色和光譜指數都是把黃褐部分算在內的整株數值，不另外分成綠色和黃褐。" + planttypes.STRESS["limits"])] if exp.get("stress") else []),
        dict(item="reviewed", text="有黃框旗標的照片是否已有人確認過 / whether a flagged image was checked by a person"),
        dict(item="image_source = frame_cut", text="從整張原始照片切出的植株（原尺寸，不縮放）：每張照片的中心點、參數、相接的植株見 frames 分頁；"
                                                   "touches_plants = 和哪幾株相接（分界是估計的）；frame_bbox = 切出的影像在原始照片裡的位置 [x, y, 寬, 高]"),
        dict(item="per_treatment_date / per_plant_change", text="有處理和日期的植株才有這兩頁。per_treatment_date：每個批次 × 處理 × 日期的 n、平均、SD（生長曲線的數字）。"
                                                                "per_plant_change：同一個批次＋處理＋株號在第一個和最後一個日期的數值與變化量；同一天同一個株號出現兩次的不列。"
                                                                "各日期是同一批植株的重複量測，不是獨立樣本。"),
        dict(item="refl_<波長> / 光譜指數", text="整張切株時，同一次拍攝有波段照片（<拍攝>__L630.png …）的植株才有。refl_<nm> = 該波段的反射率(%)；"
                                              "指數的算式預設是 PlantCV spectral_index 的定義（不是儀器廠商的公式檔），每個像素先算再對整株取平均；算式、出處、實際用的波段見 how_measured 分頁。"
                                              "各波段反射率在這個檔裡只有平均和 ANOVA，沒有兩兩比較與 Dunnett（要看請在 app 選那個波段）；光譜指數有完整的檢定。指數的算式可以在 app 裡修改，這個檔用的是匯出當下的算式（見 how_measured）。"),
        dict(item="spectral_within_plant", text="每一株、每個波段和指數在植株像素之間的平均、中位數、標準差（一列一個數值）。標準差大 = 這一株裡面不均勻（例如只有部分葉片變色）。"),
        dict(item="day / harvest_… / grade", text="設定了起算日的批次才有 day（拍照日期 − 定植或播種日，單位天；起算日在 parameters 分頁）。匯入採收表之後，per_plant 每一列後面接這一株的採收數值"
                                                   "（harvest_ 開頭）和評級 grade（good / not_good / 空白 = 不知道；grade_raw = 採收表裡的原文）；同一株每個日期的列都一樣。"
                                                   f"評級怎麼來的：{harvest.rule_text(harvest.load(eid))}。這些欄不做統計檢定；要拿去訓練模型請用「⑤ 採收與資料包」的資料包。"),
        dict(item="light_…", text="在「⑤ 採收與資料包」填了光條件的實驗才有：每個批次＋處理的燈具設定（各色光的光量）、光週期 light_photoperiod_h，以及 app 算的 light_ppfd_total（算進總光量的各欄相加）"
                                  "和 light_dli（= 總光量 × 光週期 × 0.0036，mol m-2 d-1）。同一個處理名稱在不同批次可以是不同的光條件。這些欄不做檢定。"),
        dict(item="skipped", text=f"{len(skipped)} 張未納入（見 skipped 分頁）"),
    ])
    marker_rows = marker_sheet(eid, exp.get("px_per_cm"))
    if marker_rows:
        readme = pd.concat([readme, pd.DataFrame([dict(item="markers", text=MARKER_NOTE)])], ignore_index=True)
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        readme.to_excel(w, sheet_name="README", index=False)
        pp.to_excel(w, sheet_name="per_plant", index=False)
        if within:
            pd.DataFrame(within).to_excel(w, sheet_name="spectral_within_plant", index=False)
        if marker_rows:
            pd.DataFrame(marker_rows).to_excel(w, sheet_name="markers", index=False)
        pd.DataFrame(summ).to_excel(w, sheet_name="per_condition", index=False)
        by_date, change = by_date_tables(pp, traits)
        if by_date:                            # batch + treatment + date: the numbers behind the growth curves
            pd.DataFrame(by_date).to_excel(w, sheet_name="per_treatment_date", index=False)
        if change:                             # every plant followed from its first to its last date
            pd.DataFrame(change).to_excel(w, sheet_name="per_plant_change", index=False)
        pd.DataFrame(omni).to_excel(w, sheet_name="omnibus_tests", index=False)
        if tukey:                              # every pair of conditions, every trait (Tukey HSD)
            pd.DataFrame(tukey).to_excel(w, sheet_name="tukey_pairs", index=False)
        pd.DataFrame(params).to_excel(w, sheet_name="parameters", index=False)
        pd.DataFrame(per_img_params).to_excel(w, sheet_name="image_parameters", index=False)
        if frame_rows:
            pd.DataFrame(frame_rows).to_excel(w, sheet_name="frames", index=False)
        gone = store.deleted_log(eid)
        if gone:                               # images a person deleted from the experiment (files kept in its trash folder)
            pd.DataFrame([dict(g, flags=";".join(g.get("flags") or [])) for g in gone]).to_excel(w, sheet_name="deleted", index=False)
        pd.DataFrame(how).to_excel(w, sheet_name="how_measured", index=False)
        pd.DataFrame(forms).to_excel(w, sheet_name="segmentation", index=False)
        pd.DataFrame(edits or [dict(note="no manual edits")]).to_excel(w, sheet_name="manual_edits", index=False)
        pd.DataFrame([dict(image_id=r["id"], filename=r["filename"], reason=why) for r, why in skipped]
                     or [dict(note="none")]).to_excel(w, sheet_name="skipped", index=False)
    return buf.getvalue()
