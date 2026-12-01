"""Treatment of whole photos from the folders they came in (v0.14).

People keep one folder per treatment, or one folder per group of treatments ("0610_lettuce_5A" holds A-1, A-2, A-3).
This module turns that into the `light` field of every frame (the app's name for "treatment") without anyone typing
per photo:

  unit        the frames of one folder on one date, in capture order (date, time, path)
  group       the treatment name read from the folder name (naming.guess_groups) or typed by a person, kept per folder
              in exp["frame_folders"]
  rule        exp["frame_rule"] = dict(plants_each, names)
              plants_each = 0  -> every frame of the unit gets the group as its treatment
              plants_each = N  -> the unit is cut into treatments of N plants each, in capture order: a frame belongs to
                                  treatment number floor((plants before it + half of its own plants) / N).
                                  They are named names[k] when given, otherwise "<group>-<k+1>" ("A-1", "A-2", ...).
  by hand     a unit whose borders or names a person changed (assign) is remembered in exp["frame_manual"]. A later
              change of the rule leaves it alone; typing another group for its folder keeps its borders and only renames
              its treatments in order. "keep_manual=False" puts it back under the rule.
  numbering   frames with the same batch + date + treatment are numbered one after the other in capture order,
              starting at 1 (6 plants -> 1-6, the next frame 7-12), so plant 3 is the same plant on every date as long
              as the trays are photographed in the same order.

The split counts the plants the app found in each photo. A photo with a wrong count moves every later border of its
unit, which is why table() reports the plants per treatment next to the expected number.
"""
import frames
import naming
import store

MAX_EACH = 200


def folder_of(rec):
    return rec["relpath"].rsplit("/", 1)[0] if "/" in rec["relpath"] else ""


def _order(rec):
    return (rec["meta"].get("date") or "", rec["meta"].get("time") or "", rec["relpath"])


def n_found(rec):
    """Plants the app found in the photo (the ones a cut would make)."""
    return len([p for p in (rec.get("result") or {}).get("plants", []) if p["area"]])


def _n_numbers(rec):
    """Plant numbers in use on the photo (what the numbering of the next photo has to skip)."""
    return len({x["plant"] for x in rec["seeds"] + rec.get("regions", []) if x["plant"] > 0})


def _units(recs):
    units = {}
    for r in recs:
        units.setdefault((folder_of(r), r["meta"].get("date") or ""), []).append(r)
    for rs in units.values():
        rs.sort(key=_order)
    return dict(sorted(units.items(), key=lambda kv: (kv[0][1], kv[0][0])))


def expected_starts(recs, key_of=None, only=None):
    """{frame id: start number} when the photos of every batch + date + treatment are numbered one after the other.
    key_of(rec) -> (batch, date, treatment); only = just these keys. Photos without a treatment are left out."""
    key_of = key_of or (lambda r: (r["meta"].get("batch") or "", r["meta"].get("date") or "", r["meta"].get("light") or ""))
    by_key = {}
    for r in recs:
        k = key_of(r)
        if k[2] and (only is None or k in only):
            by_key.setdefault(k, []).append(r)
    out = {}
    for k, rs in by_key.items():
        nxt = 1
        for r in sorted(rs, key=_order):
            n = _n_numbers(r)
            if nxt + max(n, 1) - 1 > MAX_EACH:
                raise ValueError(f"「{k[2]}」的株號編到超過 {MAX_EACH}（{r['filename']}）：每個處理的株數是不是填太大，或很多照片被分到同一個處理？")
            out[r["id"]] = nxt
            nxt += n
    return out


def get_rule(e):
    r = e.get("frame_rule") or {}
    return dict(plants_each=int(r.get("plants_each") or 0), names=list(r.get("names") or []))


def _groups(e, recs):
    """{folder: dict(group, source)}: what a person typed wins over the guess from the names."""
    guess = naming.guess_groups(sorted({folder_of(r) for r in recs}))
    kept = e.get("frame_folders") or {}
    out = {}
    for f, g in guess.items():
        if f in kept and kept[f].get("group"):
            out[f] = dict(group=kept[f]["group"], source=kept[f].get("source", "typed"), date=g["date"], batch=g["batch"])
        else:
            out[f] = dict(group=g["group"], source="guess" if g["group"] else None, date=g["date"], batch=g["batch"])
    return out


def unit_key(folder, date):
    return f"{folder}\t{date or ''}"


def auto_name(rule, group, k, n):
    """Name of treatment number k (from 0) of a unit that holds n treatments."""
    if k < len(rule["names"]):
        return rule["names"][k]
    if n == 1 and not rule["plants_each"]:
        return group
    return f"{group}-{k + 1}" if group else f"T{k + 1}"


def split(counts, plants_each):
    """Treatment index of each photo of a unit. counts = plants per photo in capture order."""
    out, before = [], 0
    for n in counts:
        out.append(int((before + n / 2) // plants_each) if plants_each else 0)
        before += n
    return out


def table(eid):
    """What the page shows: the rule, and one row per unit with its photos and the plants per treatment."""
    e = store.load_exp(eid)
    recs = frames.list_frames(eid)
    rule = get_rule(e)
    groups = _groups(e, recs)
    manual = set(e.get("frame_manual") or [])
    rows = []
    try:
        starts = expected_starts(recs)
    except ValueError:
        starts = {}
    for (folder, date), rs in _units(recs).items():
        per = {}
        for r in rs:
            k = r["meta"].get("light") or ""
            per.setdefault(k, dict(light=k or None, n_frames=0, n_plants=0))
            per[k]["n_frames"] += 1
            per[k]["n_plants"] += n_found(r)
        for v in per.values():
            v["ok"] = bool(v["light"]) and (not rule["plants_each"] or v["n_plants"] == rule["plants_each"])
        g = groups[folder]
        rows.append(dict(folder=folder, date=date or None, group=g["group"], group_source=g["source"], manual=unit_key(folder, date) in manual,
                         n_frames=len(rs), n_plants=sum(n_found(r) for r in rs), lights=list(per.values()),
                         frames=[dict(id=r["id"], rev=r["rev"], time=r["meta"].get("time"), filename=r["filename"],
                                      light=r["meta"].get("light"), n=n_found(r), start=int(r["meta"].get("start_number") or 1),
                                      start_ok=r["meta"].get("source") == "database" or starts.get(r["id"], int(r["meta"].get("start_number") or 1)) == int(r["meta"].get("start_number") or 1),
                                      source=r["meta"].get("source"), hold=bool(r.get("hold")), error=bool(r.get("error")),
                                      cut=bool(r.get("cut")), stale=bool(r.get("cut")) and r["cut"]["rev"] != r["rev"]) for r in rs]))
    batches = sorted({r["meta"]["batch"] for r in recs if r["meta"].get("batch")})
    n_renumber = sum(1 for row in rows for f in row["frames"] if not f["start_ok"])
    return dict(rule=rule, n_renumber=n_renumber, batch=e.get("batch") or (batches[0] if len(batches) == 1 else None), batches=batches, rows=rows,
                n_frames=len(recs), n_blank=sum(1 for r in recs if not r["meta"].get("light")))


def _apply(eid, recs, want, renumber_all=False, also=()):
    """want = {frame id: dict(light=..., batch=...)} (only the keys to change). Sets them, then renumbers every
    batch + date + treatment that gained or lost a photo. Returns the summaries of the frames that changed."""
    by_id = {r["id"]: r for r in recs}
    meta = {i: dict(batch=r["meta"].get("batch"), date=r["meta"].get("date"), light=r["meta"].get("light")) for i, r in by_id.items()}
    key = lambda i: (meta[i]["batch"] or "", meta[i]["date"] or "", meta[i]["light"] or "")
    touched = set()
    for i, w in want.items():
        new = dict(meta[i], **{k: v for k, v in w.items() if k in ("batch", "light")})
        if new != meta[i]:
            touched.add(key(i))
            meta[i] = new
            touched.add(key(i))
    touched |= {key(i) for i in also}                 # photos whose numbers were never continued (a fresh upload)
    starts = expected_starts(recs, lambda r: key(r["id"]), None if renumber_all else touched)
    changed = []
    for i, r in by_id.items():
        m = {k: meta[i][k] for k in ("batch", "light") if (meta[i][k] or None) != (r["meta"].get(k) or None)}
        if i in starts and starts[i] != int(r["meta"].get("start_number") or 1):
            m["start_number"] = starts[i]
        if m:
            changed.append(frames.summary(frames.update(eid, i, meta=m), eid))
    return changed


def apply_rule(eid, plants_each=None, names=None, batch=None, groups=None, folders=None, only_blank=False, keep_manual=True):
    """Save the rule / batch / folder groups that are given (None = keep) and label the photos with them.
    folders: only these folders (None = all). only_blank: only units in which no photo has a treatment yet
    (what the page does by itself after an upload, so nothing a person or the database filled in is overwritten).
    keep_manual: units a person arranged by hand keep their borders (a group typed now only renames their treatments
    in order); False = they follow the rule again."""
    with store.lock(eid):
        e = store.load_exp(eid)
        rule = get_rule(e)
        if plants_each is not None:
            if not (0 <= int(plants_each) <= MAX_EACH):
                raise ValueError(f"每個處理的株數要在 0–{MAX_EACH} 之間（0 = 一個資料夾就是一個處理）")
            rule["plants_each"] = int(plants_each)
        if names is not None:
            rule["names"] = [n for n in (naming.clean_name(x) for x in names) if n][:60]
        e["frame_rule"] = rule
        if batch is not None:
            e["batch"] = naming.clean_name(batch)
        kept = dict(e.get("frame_folders") or {})
        for f, g in (groups or {}).items():
            g = naming.clean_name(g)
            if g:
                kept[f] = dict(group=g, source="typed")
            else:
                kept.pop(f, None)
        e["frame_folders"] = kept
        manual = set(e.get("frame_manual") or [])
        recs = frames.list_frames(eid)
        grp = _groups(dict(e, frame_folders=kept), recs)
        want = {}
        for (folder, date), rs in _units(recs).items():
            if folders is not None and folder not in folders:
                continue
            keep = only_blank and any(r["meta"].get("light") for r in rs)      # already labelled: only the batch may be filled in
            g = grp[folder]["group"]
            by_hand = unit_key(folder, date) in manual and not keep
            if by_hand and not keep_manual:
                manual.discard(unit_key(folder, date))
                by_hand = False
            if by_hand:                             # borders stay; a group typed now renames the treatments in order
                order = list(dict.fromkeys(r["meta"].get("light") for r in rs if r["meta"].get("light")))
                rename = {l: auto_name(rule, g, k, len(order)) for k, l in enumerate(order)} if folder in (groups or {}) else {}
                idx = None
            else:
                idx = split([n_found(r) for r in rs], rule["plants_each"])
                n_treat = max(idx) + 1 if idx else 1
            for j, r in enumerate(rs):
                w = {}
                if keep:
                    pass
                elif by_hand:
                    if rename.get(r["meta"].get("light")):
                        w["light"] = rename[r["meta"]["light"]]
                elif rule["plants_each"] or g:
                    name = auto_name(rule, g, idx[j], n_treat) if rule["plants_each"] else g
                    if name:
                        w["light"] = name
                b = e.get("batch") or grp[folder]["batch"]
                if b and (batch is not None or not r["meta"].get("batch")):
                    w["batch"] = b
                if w:
                    want[r["id"]] = w
        e["frame_manual"] = sorted(manual)
        store.save_exp(e)
        fresh = [r["id"] for r in recs if only_blank and r["meta"].get("source") == "name" and r["meta"].get("light")]
        return dict(changed=_apply(eid, recs, want, also=fresh), table=table(eid))


def assign(eid, items):
    """items = [dict(ids=[frame ids], light=name)]: the treatment a person chose for these photos (moving a border,
    renaming a treatment). Numbers are continued again inside every treatment that changed."""
    with store.lock(eid):
        recs = frames.list_frames(eid)
        known = {r["id"] for r in recs}
        want = {}
        for it in items:
            light = naming.clean_name(it.get("light"))
            if not light:
                raise ValueError("處理名稱不能留白")
            for i in it.get("ids") or []:
                if i not in known:
                    raise KeyError(i)
                want[i] = dict(light=light)
        if not want:
            raise ValueError("沒有選取照片")
        e = store.load_exp(eid)
        by_id = {r["id"]: r for r in recs}
        e["frame_manual"] = sorted(set(e.get("frame_manual") or []) | {unit_key(folder_of(by_id[i]), by_id[i]["meta"].get("date")) for i in want})
        store.save_exp(e)
        return dict(changed=_apply(eid, recs, want), table=table(eid))


def renumber(eid):
    """Number the plants of every treatment one after the other again (after plants were added or removed in a photo)."""
    with store.lock(eid):
        recs = frames.list_frames(eid)
        return dict(changed=_apply(eid, recs, {}, renumber_all=True), table=table(eid))
