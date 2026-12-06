"""Change over time (v0.14): growth curves per treatment, one line per plant, and the paired change of every plant.

A plant is known by batch + treatment + plant number (the cut-outs of whole photos, instrument folders and the lab
database all carry them). The same number on another date is the same plant, as long as the trays are photographed in
the same order every time - the app cannot check that; the PI confirmed it for the lab's experiments (2026-12-02).

Why not the ANOVA of the compare step across dates: the dates are repeated measurements of the same plants, not
independent samples. What is tested here instead:
  within one treatment   paired t-test of the change of every plant between two dates (d1 - d0) against 0;
                         the p-values of the treatments shown are Holm-corrected
  between treatments     the changes (one number per plant) are compared like any other trait: one-way ANOVA,
                         Tukey letters, Dunnett against the control (stats.compare)
The warning of the compare step still holds: with one shelf per treatment the plants are not independent replicates.
"""
import re
import warnings
from collections import Counter

import numpy as np
from scipy import stats as ss

import store
from stats import compare, describe, _clean
from traits import values
import spectral
import harvest

REPEATED_NOTE = (
    "同一批植株在不同日期重複量測，各日期之間不是獨立樣本，所以這裡不做「日期之間」的 ANOVA。"
    "比的是每一株的變化量（後面的日期 − 前面的日期）：同一個處理內用配對 t 檢定看變化是不是 0（各處理的 p 用 Holm 校正），"
    "處理之間用變化量做 ANOVA、Tukey 分群和 Dunnett。"
    "株號要每次都對到同一株才成立：每次拍照的順序要一樣。"
    " / Dates are repeated measures of the same plants, so no ANOVA across dates. Per-plant change (later − earlier): "
    "paired t-test within a treatment (Holm-corrected), ANOVA / Tukey / Dunnett on the changes between treatments.")


def natural(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(s))]


def plant_rows(eid, trait, include_unreviewed=True):
    """(rows, skipped): one row per measured plant that has a treatment and a date."""
    exp = store.load_exp(eid)
    rows, skipped = [], Counter()
    for r in store.list_imgs(eid):
        m = store.image_meta(r) or {}
        why = ("excluded" if r.get("excluded") else "no treatment" if not m.get("light") else "no date" if not m.get("date")
               else "no plant / error" if not r.get("traits") else "flagged, not reviewed" if r["status"] == "check" and not include_unreviewed else None)
        v = None if why else values(r, exp.get("px_per_cm")).get(trait)
        if not why and v is None:
            why = "no value"
        if why:
            skipped[why] += 1
            continue
        rows.append(dict(id=r["id"], rev=r.get("rev", 0), batch=m.get("batch") or "", date=m["date"], light=str(m["light"]),
                         plant=m.get("plant"), value=float(v), flagged=r["status"] == "check", lower_bound=bool(r.get("cut_included"))))
    return rows, dict(skipped)


def holm(ps):
    """Holm-corrected p-values, None kept as None."""
    idx = sorted((i for i, p in enumerate(ps) if p is not None), key=lambda i: ps[i])
    out, m, top = [None] * len(ps), len(idx), 0.0
    for rank, i in enumerate(idx):
        top = max(top, min(1.0, (m - rank) * ps[i]))
        out[i] = top
    return out


def growth(eid, trait="solidity", batch=None, lights=None, d0=None, d1=None, control=None, include_unreviewed=True):
    """batch: one batch, "*" = all batches together, None = the first one. lights: the treatments to compare (None = all).
    d0, d1: the two dates of the change (None = first and last)."""
    rows, skipped = plant_rows(eid, trait, include_unreviewed)
    batches = sorted({r["batch"] for r in rows}, key=natural)
    if batch is None or (batch != "*" and batch not in batches):
        batch = batches[0] if batches else ""
    use = rows if batch == "*" else [r for r in rows if r["batch"] == batch]
    dates = sorted({r["date"] for r in use})
    all_lights = sorted({r["light"] for r in use}, key=natural)
    chosen = [l for l in (lights or all_lights) if l in all_lights]

    series = []
    for l in all_lights:
        pts = []
        for d in dates:
            v = [r["value"] for r in use if r["light"] == l and r["date"] == d]
            if v:
                s = describe(v)
                pts.append(dict(date=d, n=s["n"], mean=_clean(s["mean"]), sd=_clean(s["sd"]), se=_clean(s["se"])))
        series.append(dict(light=l, points=pts))

    # plants: the same batch + treatment + number on several dates. A number used twice on one date cannot be followed.
    by_plant, twice = {}, set()
    for r in use:
        if r["plant"] is None:
            continue
        k = (r["batch"], r["light"], r["plant"])
        p = by_plant.setdefault(k, dict(batch=r["batch"], light=r["light"], plant=r["plant"], values={}, ids={}, revs={}, flagged=[]))
        if r["date"] in p["values"]:
            twice.add(k)
        p["values"][r["date"]] = r["value"]
        p["ids"][r["date"]] = r["id"]
        p["revs"][r["date"]] = r["rev"]
        if r["flagged"] or r["lower_bound"]:
            p["flagged"].append(r["date"])
    plants = [p for k, p in sorted(by_plant.items(), key=lambda kv: (natural(kv[0][1]), natural(kv[0][0]), kv[0][2])) if k not in twice]

    change = None
    if len(dates) >= 2:
        d0 = d0 if d0 in dates else dates[0]
        d1 = d1 if d1 in dates else dates[-1]
        if d0 > d1:
            d0, d1 = d1, d0
        if d0 != d1:
            deltas, out = {}, []
            for l in chosen:
                pairs = [(p["values"][d0], p["values"][d1]) for p in plants if p["light"] == l and d0 in p["values"] and d1 in p["values"]]
                dl = [b - a for a, b in pairs]
                deltas[l] = dl
                pct = [100 * (b - a) / a for a, b in pairs if a]
                p_raw = None
                if len(dl) >= 2 and np.std(dl, ddof=1) > 1e-12 * max(1.0, abs(float(np.mean(dl)))):      # every plant changed by the same amount: no spread to test against
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore")
                        p_raw = _clean(float(ss.ttest_1samp(dl, 0.0).pvalue))
                s = describe(dl)
                out.append(dict(light=l, n_pairs=len(dl), n_d0=sum(1 for r in use if r["light"] == l and r["date"] == d0),
                                n_d1=sum(1 for r in use if r["light"] == l and r["date"] == d1),
                                mean_d0=_clean(float(np.mean([a for a, _ in pairs]))) if pairs else None,
                                mean_d1=_clean(float(np.mean([b for _, b in pairs]))) if pairs else None,
                                mean_change=_clean(s["mean"]), sd_change=_clean(s["sd"]),
                                mean_pct=_clean(float(np.mean(pct))) if pct else None, p_paired_raw=p_raw))
            for row, p in zip(out, holm([r["p_paired_raw"] for r in out])):
                row["p_paired"] = _clean(p) if p is not None else None
            ctl = control if control in chosen else None
            cmp_ = compare(deltas, ctl)
            for row, c in zip(out, cmp_["rows"]):
                row.update(letters=c["letters"], p_dunnett=c["p_dunnett"], is_control=c["is_control"])
            cm = next((r["mean_change"] for r in out if r["light"] == ctl), None)
            for row in out:
                row["vs_control"] = None if cm is None or row["mean_change"] is None or row["light"] == ctl else _clean(row["mean_change"] - cm)
            change = dict(d0=d0, d1=d1, rows=out, omnibus=cmp_["omnibus"], control=ctl)

    # age of the plants on every date (harvest.py): only when one batch is shown, since each batch has its own day 0
    day0 = harvest.get_day0(store.load_exp(eid))
    days = {} if batch == "*" else {d: n for d in dates for n in [harvest.day_of(day0, batch, d)] if n is not None}
    return dict(trait=trait, batch=batch, batches=batches, dates=dates, days=days, day0_kind=day0["kind"], lights=all_lights, chosen=chosen, series=series,
                plants=plants, change=change, n_plants=len(plants), n_twice=len(twice),
                n_no_number=sum(1 for r in use if r["plant"] is None), n_rows=len(use), skipped=skipped, note=REPEATED_NOTE)


def spectrum(eid, batch=None, date=None, lights=None, include_unreviewed=True):
    """Mean reflectance curve of every treatment: {wavelengths, batches, dates, lights, series[{light, n, points[{nm, mean, sd, n}]}]}.
    batch: one batch, "*" = all, None = the first that has spectra. date: one date, None = the last date that has spectra."""
    rows, skipped = [], Counter()
    for r in store.list_imgs(eid):
        m = store.image_meta(r) or {}
        v = (r.get("spectral") or {}).get("values")
        why = ("excluded" if r.get("excluded") else "no band photos" if not v else "no treatment" if not m.get("light") else
               "flagged, not reviewed" if r["status"] == "check" and not include_unreviewed else None)
        if why:
            skipped[why] += 1
            continue
        rows.append(dict(batch=m.get("batch") or "", date=m.get("date") or "", light=str(m["light"]), values=v, dropped=r["spectral"].get("dropped_bands")))
    batches = sorted({r["batch"] for r in rows}, key=natural)
    if batch is None or (batch != "*" and batch not in batches):
        batch = batches[0] if batches else ""
    use = rows if batch == "*" else [r for r in rows if r["batch"] == batch]
    dates = sorted({r["date"] for r in use})
    if date not in dates:
        date = dates[-1] if dates else ""
    use = [r for r in use if r["date"] == date]
    all_lights = sorted({r["light"] for r in use}, key=natural)
    chosen = [l for l in (lights or all_lights) if l in all_lights]
    wl = sorted({nm for r in use for nm in spectral.wavelengths(r["values"])})
    series = []
    for l in all_lights:
        pts = []
        for nm in wl:
            v = [r["values"][spectral.band_key(nm)] for r in use if r["light"] == l and spectral.band_key(nm) in r["values"]]
            if v:
                s = describe(v)
                pts.append(dict(nm=nm, n=s["n"], mean=_clean(s["mean"]), sd=_clean(s["sd"])))
        series.append(dict(light=l, n=sum(1 for r in use if r["light"] == l), points=pts))
    over = Counter(nm for r in use for nm in (r.get("dropped") or []))
    return dict(batch=batch, batches=batches, date=date, dates=dates, lights=all_lights, chosen=chosen, wavelengths=wl,
                series=series, n_rows=len(use), skipped=dict(skipped), overexposed={str(k): v for k, v in sorted(over.items())})
