"""Treatment from folders (backend/folders.py, naming.guess_groups): no lab database is involved, the photos carry
dates the database does not know."""
import os
import sys
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
os.environ.setdefault("CANOPY_DATA", tempfile.mkdtemp(prefix="canopy_test_"))
sys.path.insert(0, str(HERE.parent))

from fastapi.testclient import TestClient  # noqa: E402
import app as appmod  # noqa: E402
import folders  # noqa: E402
import naming  # noqa: E402

client = TestClient(appmod.app)
GREEN = (60, 200, 90)


def photo(k):
    """900 x 600, six separate green plants; a 3 px dot makes every file different."""
    import cv2
    img = np.zeros((600, 900, 3), np.uint8)
    for cx in (150, 450, 750):
        for cy in (150, 450):
            cv2.circle(img, (cx, cy), 90, GREEN, -1)
    cv2.circle(img, (10 + 7 * (k % 100), 10 + 7 * (k // 100)), 3, GREEN, -1)
    return cv2.imencode(".png", img)[1].tobytes()


def upload(eid, paths):
    ids = {}
    for k, p in enumerate(paths):
        up = client.post(f"/api/exps/{eid}/frames", files=[("files", (p.split("/")[-1], photo(k + 1000 * (len(eid) % 7)), "image/png"))], data={"paths": p}).json()
        assert "id" in up[0], up
        ids[p] = up[0]["id"]
    return ids


def frame(eid, fid):
    return client.get(f"/api/exps/{eid}/frames/{fid}").json()


def new_exp(name):
    e = client.post("/api/exps", json={"name": name}).json()
    client.post(f"/api/exps/{e['id']}/frames/layout", json={"n_plants": 6, "order": "rows", "apply": "none"})
    return e["id"]


def test_guess_groups_reads_the_treatment_out_of_many_naming_styles():
    g = lambda fs: {f: v["group"] for f, v in naming.guess_groups(fs).items()}
    # the lab's own folders: date, crop, visit number, group letter (with and without an underscore)
    assert g(["0602_lettuce_1A", "0602_lettuce_1B", "0614_lettuce_7_A", "0630_lettuce_16_B"]) == {
        "0602_lettuce_1A": "A", "0602_lettuce_1B": "B", "0614_lettuce_7_A": "A", "0630_lettuce_16_B": "B"}
    assert g(["A-1", "a2", "L05"]) == {"A-1": "A-1", "a2": "A-2", "L05": "L05"}                 # light codes keep their spelling
    assert g(["紅光", "藍光", "control"]) == {"紅光": "紅光", "藍光": "藍光", "control": "control"}
    assert g(["T1 高光", "T2 低光"]) == {"T1 高光": "T1-高光", "T2 低光": "T2-低光"}          # nothing is dropped from the name
    assert g(["0602 A", "0604 A"]) == {"0602 A": "A", "0604 A": "A"}                           # the same treatment on two dates
    assert g(["exp3/day1/red", "exp3/day2/red", "exp3/day1/blue"]) == {"exp3/day1/red": "red", "exp3/day2/red": "red", "exp3/day1/blue": "blue"}
    assert g(["0602", "0604", ""]) == {"0602": None, "0604": None, "": None}                   # only a date: no treatment in the name
    assert g(["0610_lettuce_5A"]) == {"0610_lettuce_5A": "lettuce-5-A"}                        # one folder: nothing to compare with
    one = naming.guess_groups(["第二批/0602 A-1"])["第二批/0602 A-1"]
    assert one == dict(group="A-1", date="06-02", batch="run2")
    assert naming.clean_name(" A/1? ") == "A-1-" and naming.clean_name("  ") is None


def test_split_by_plants_per_treatment_survives_a_miscount():
    assert folders.split([6, 6, 6, 6, 6, 6], 12) == [0, 0, 1, 1, 2, 2]
    assert folders.split([5, 6, 6, 6, 6, 6], 12) == [0, 0, 1, 1, 2, 2]             # one plant missed in the first photo
    assert folders.split([6, 6, 6, 7, 6, 6], 12) == [0, 0, 1, 1, 2, 2]             # one plant too many
    assert folders.split([2, 2, 2, 4, 2, 4, 4, 4], 12) == [0, 0, 0, 0, 0, 1, 1, 1]  # a late date: more photos per treatment
    assert folders.split([6, 6, 6], 0) == [0, 0, 0]                                # no rule: one treatment


def test_folder_rule_labels_numbers_and_keeps_what_was_filled():
    eid = new_exp("folders")
    A = [f"0105_crop_1A/2031-01-05_10-0{k}-00__Color.png" for k in range(4)]
    B = [f"0105_crop_1B/2031-01-05_10-1{k}-00__Color.png" for k in range(2)]
    A2 = [f"0107_crop_2A/2031-01-07_09-0{k}-00__Color.png" for k in range(2)]
    ids = upload(eid, A + B + A2)
    t = client.get(f"/api/exps/{eid}/frames/folders").json()
    assert [(r["folder"], r["date"], r["group"], r["group_source"], r["n_frames"], r["n_plants"]) for r in t["rows"]] == [
        ("0105_crop_1A", "2031-01-05", "A", "guess", 4, 24), ("0105_crop_1B", "2031-01-05", "B", "guess", 2, 12),
        ("0107_crop_2A", "2031-01-07", "A", "guess", 2, 12)]
    assert t["n_blank"] == 8 and t["rule"] == dict(plants_each=0, names=[])

    # 12 plants per treatment: A -> A-1, A-2; plants numbered 1-6, 7-12 inside each treatment; batch filled once
    r = client.post(f"/api/exps/{eid}/frames/folders", json={"plants_each": 12, "batch": "run9", "only_blank": True}).json()
    assert len(r["changed"]) == 8
    got = lambda ps: [(frame(eid, ids[p])["meta"]["light"], frame(eid, ids[p])["meta"]["start_number"]) for p in ps]
    assert got(A) == [("A-1", 1), ("A-1", 7), ("A-2", 1), ("A-2", 7)]
    assert got(B) == [("B-1", 1), ("B-1", 7)] and got(A2) == [("A-1", 1), ("A-1", 7)]
    assert sorted({s["plant"] for s in frame(eid, ids[A[1]])["seeds"]}) == [7, 8, 9, 10, 11, 12]
    assert all(frame(eid, i)["meta"]["batch"] == "run9" for i in ids.values())
    assert all(l["ok"] and l["n_plants"] == 12 for row in r["table"]["rows"] for l in row["lights"])
    assert r["table"]["n_blank"] == 0 and r["table"]["n_renumber"] == 0 and r["table"]["batch"] == "run9"
    # the page repeats this after every upload: photos that already have a treatment are left alone
    assert client.post(f"/api/exps/{eid}/frames/folders", json={"only_blank": True}).json()["changed"] == []

    # a border moved by hand: the third photo joins A-1; both treatments are numbered again and A-1 is flagged (18 != 12)
    r = client.post(f"/api/exps/{eid}/frames/assign", json={"items": [{"ids": [ids[A[2]]], "light": "A-1"}]}).json()
    assert got(A) == [("A-1", 1), ("A-1", 7), ("A-1", 13), ("A-2", 1)]
    row = r["table"]["rows"][0]
    assert {l["light"]: (l["n_plants"], l["ok"]) for l in row["lights"]} == {"A-1": (18, False), "A-2": (6, False)}

    # that row is now "arranged by hand": changing the rule leaves it alone, the other folders follow the rule
    assert [x["manual"] for x in r["table"]["rows"]] == [True, False, False]
    client.post(f"/api/exps/{eid}/frames/folders", json={"plants_each": 6})
    assert got(A) == [("A-1", 1), ("A-1", 7), ("A-1", 13), ("A-2", 1)] and got(B) == [("B-1", 1), ("B-2", 1)]
    client.post(f"/api/exps/{eid}/frames/folders", json={"plants_each": 12})
    assert got(B) == [("B-1", 1), ("B-1", 7)]
    # another group typed for the hand-arranged folder: the borders stay, the treatments are renamed in order
    # (the folder's other date, not arranged by hand, simply follows the rule with the new name)
    r = client.post(f"/api/exps/{eid}/frames/folders", json={"groups": {"0105_crop_1A": "X"}, "folders": ["0105_crop_1A"]}).json()
    assert got(A) == [("X-1", 1), ("X-1", 7), ("X-1", 13), ("X-2", 1)] and r["table"]["rows"][0]["manual"]
    # back under the rule on request
    r = client.post(f"/api/exps/{eid}/frames/folders", json={"groups": {"0105_crop_1A": ""}, "folders": ["0105_crop_1A"], "keep_manual": False}).json()
    assert got(A) == [("A-1", 1), ("A-1", 7), ("A-2", 1), ("A-2", 7)] and not r["table"]["rows"][0]["manual"]
    client.post(f"/api/exps/{eid}/frames/assign", json={"items": [{"ids": [ids[A[2]]], "light": "A-1"}]})

    # a group typed by a person wins over the guess, for that folder only
    r = client.post(f"/api/exps/{eid}/frames/folders", json={"groups": {"0105_crop_1B": "紅光"}, "folders": ["0105_crop_1B"]}).json()
    assert got(B) == [("紅光-1", 1), ("紅光-1", 7)] and got(A)[2] == ("A-1", 13)
    assert r["table"]["rows"][1]["group"] == "紅光" and r["table"]["rows"][1]["group_source"] == "typed"

    # names typed in capture order replace "<group>-<n>"; no rule = one folder is one treatment
    client.post(f"/api/exps/{eid}/frames/folders", json={"names": ["低", "高"], "folders": ["0105_crop_1A"], "keep_manual": False})
    assert got(A) == [("低", 1), ("低", 7), ("高", 1), ("高", 7)]
    client.post(f"/api/exps/{eid}/frames/folders", json={"plants_each": 0, "names": []})
    assert got(A) == [("A", 1), ("A", 7), ("A", 13), ("A", 19)] and got(B) == [("紅光", 1), ("紅光", 7)]

    # cutting: the cut-outs carry batch / date / treatment / plant, and are grouped without the grouping step
    client.post(f"/api/exps/{eid}/frames/folders", json={"plants_each": 12})
    for p in A + A2:
        assert client.post(f"/api/exps/{eid}/frames/{ids[p]}/cut").status_code == 200
    imgs = client.get(f"/api/exps/{eid}").json()["images"]
    assert len(imgs) == 36 and all(i["condition"] for i in imgs)
    assert sorted({i["condition"] for i in imgs}) == ["0105 A-1", "0105 A-2", "0107 A-1"]
    first = sorted((i for i in imgs if i["condition"] == "0107 A-1"), key=lambda i: i["meta"]["plant"])
    assert [i["meta"]["plant"] for i in first] == list(range(1, 13)) and first[0]["meta"]["batch"] == "run9"

    # a plant removed from a photo: the numbers after it no longer continue; the table says so and one call repairs it
    f = frame(eid, ids[B[0]])
    client.patch(f"/api/exps/{eid}/frames/{ids[B[0]]}", json={"seeds": [s for s in f["seeds"] if s["plant"] != 6]})
    assert client.get(f"/api/exps/{eid}/frames/folders").json()["n_renumber"] == 1
    r = client.post(f"/api/exps/{eid}/frames/renumber").json()
    assert r["table"]["n_renumber"] == 0 and frame(eid, ids[B[1]])["meta"]["start_number"] == 6

    # bad input
    assert client.post(f"/api/exps/{eid}/frames/folders", json={"plants_each": 500}).status_code == 400
    assert client.post(f"/api/exps/{eid}/frames/assign", json={"items": [{"ids": [ids[A[0]]], "light": " "}]}).status_code == 400
    assert client.post(f"/api/exps/{eid}/frames/assign", json={"items": [{"ids": ["f9999"], "light": "A-1"}]}).status_code == 404
    assert client.post(f"/api/exps/{eid}/frames/assign", json={"items": []}).status_code == 400
    assert client.get("/api/exps/nope/frames/folders").status_code == 404


def test_photos_without_folder_take_typed_names_in_capture_order():
    eid = new_exp("no folders")
    P = [f"2031-02-01_08-0{k}-00__Color.png" for k in range(4)]
    ids = upload(eid, P)
    t = client.get(f"/api/exps/{eid}/frames/folders").json()
    assert [(r["folder"], r["group"]) for r in t["rows"]] == [("", None)]
    # without a group and without a rule nothing can be filled in
    assert client.post(f"/api/exps/{eid}/frames/folders", json={"only_blank": True}).json()["changed"] == []
    client.post(f"/api/exps/{eid}/frames/folders", json={"plants_each": 12, "names": ["A-1", "B-1"]})
    assert [frame(eid, ids[p])["meta"]["light"] for p in P] == ["A-1", "A-1", "B-1", "B-1"]
    client.post(f"/api/exps/{eid}/frames/folders", json={"plants_each": 6, "names": []})          # no names, no group: T1, T2, ...
    assert [frame(eid, ids[p])["meta"]["light"] for p in P] == ["T1", "T2", "T3", "T4"]


def test_growth_curves_plants_and_paired_change():
    """Two treatments, six plants each, three dates. The numbers are written into the records, so every expected value
    can be worked out by hand: A grows by +0.10 per date for every plant, B by plant-dependent amounts."""
    import growth
    import store
    from stats import describe
    eid = client.post("/api/exps", json={"name": "growth"}).json()["id"]
    P = [f"{g}/2031-03-0{d}_10-00-00__Color.png" for d in (1, 3, 5) for g in ("A-1", "B-1")]
    ids = upload(eid, P)
    client.post(f"/api/exps/{eid}/frames/folders", json={"only_blank": True, "batch": "r1"})
    for p in P:
        assert client.post(f"/api/exps/{eid}/frames/{ids[p]}/cut").status_code == 200
    step = {"2031-03-01": 0, "2031-03-03": 1, "2031-03-05": 2}
    for r in store.list_imgs(eid):                      # known values in place of the measured ones
        m = r["meta"]
        k, t = m["plant"], step[m["date"]]
        r["traits"]["solidity"] = round(0.30 + 0.01 * k + (0.10 * t if m["light"] == "A-1" else 0.02 * k * t), 6)
        r["status"] = "ok"
        store.save_img(eid, r)

    g = client.get(f"/api/exps/{eid}/growth?trait=solidity&control=A-1").json()
    assert g["batch"] == "r1" and g["dates"] == ["2031-03-01", "2031-03-03", "2031-03-05"] and g["lights"] == ["A-1", "B-1"]
    a = next(s for s in g["series"] if s["light"] == "A-1")["points"]
    assert [p["n"] for p in a] == [6, 6, 6]
    assert [round(p["mean"], 4) for p in a] == [0.335, 0.435, 0.535]          # mean of 0.31 .. 0.36, then +0.10 per date
    assert g["n_plants"] == 12 and g["n_twice"] == 0
    p3 = next(p for p in g["plants"] if p["light"] == "B-1" and p["plant"] == 3)
    assert [round(p3["values"][d], 4) for d in g["dates"]] == [0.33, 0.39, 0.45] and set(p3["ids"]) == set(g["dates"])

    ch = g["change"]
    assert (ch["d0"], ch["d1"], ch["control"]) == ("2031-03-01", "2031-03-05", "A-1")
    ra, rb = ch["rows"]
    assert ra["n_pairs"] == 6 and round(ra["mean_change"], 6) == 0.2 and round(ra["sd_change"], 6) == 0 and ra["p_paired"] is None   # every plant +0.20: no spread, no test
    want = [0.04 * k for k in range(1, 7)]              # B: plant k changes by 0.02 * k * 2
    assert rb["n_pairs"] == 6 and round(rb["mean_change"], 6) == round(sum(want) / 6, 6) and round(rb["sd_change"], 6) == round(describe(want)["sd"], 6)
    from scipy import stats as ss
    assert round(rb["p_paired"], 6) == round(float(ss.ttest_1samp(want, 0).pvalue), 6) and rb["p_paired_raw"] == rb["p_paired"]   # one test: Holm changes nothing
    assert round(rb["vs_control"], 6) == round(sum(want) / 6 - 0.2, 6) and ra["vs_control"] is None and ra["is_control"]
    assert round(rb["mean_pct"], 3) == round(sum(100 * w / (0.30 + 0.01 * k) for k, w in enumerate(want, 1)) / 6, 3)

    # two chosen dates, in either order; one treatment only; an unknown batch falls back to the first one
    g2 = client.get(f"/api/exps/{eid}/growth?trait=solidity&d0=2031-03-05&d1=2031-03-03&lights=B-1&batch=nope").json()
    assert (g2["change"]["d0"], g2["change"]["d1"]) == ("2031-03-03", "2031-03-05") and [r["light"] for r in g2["change"]["rows"]] == ["B-1"]
    assert round(g2["change"]["rows"][0]["mean_change"], 6) == round(sum(0.02 * k for k in range(1, 7)) / 6, 6) and g2["batch"] == "r1"

    # a plant missing on the last date is left out of the pairs; a number used twice on one date cannot be followed
    recs = store.list_imgs(eid)
    gone = next(r for r in recs if r["meta"]["light"] == "B-1" and r["meta"]["plant"] == 6 and r["meta"]["date"] == "2031-03-05")
    client.post(f"/api/exps/{eid}/batch", json={"ids": [gone["id"]], "action": "exclude"})
    dup = next(r for r in recs if r["meta"]["light"] == "A-1" and r["meta"]["plant"] == 2 and r["meta"]["date"] == "2031-03-01")
    dup["meta"]["plant"] = 1
    store.save_img(eid, dup)
    g3 = client.get(f"/api/exps/{eid}/growth?trait=solidity").json()
    rows = {r["light"]: r for r in g3["change"]["rows"]}
    assert rows["B-1"]["n_pairs"] == 5 and rows["B-1"]["n_d0"] == 6 and rows["B-1"]["n_d1"] == 5
    assert g3["n_twice"] == 1 and rows["A-1"]["n_pairs"] == 4 and g3["skipped"] == {"excluded": 1}        # plants 1 and 2 of A-1 are out

    assert growth.holm([0.01, None, 0.04, 0.03]) == [0.03, None, 0.06, 0.06]
    assert sorted(["A-10", "A-2", "a-1", "B-1"], key=growth.natural) == ["a-1", "A-2", "A-10", "B-1"]

    # the Excel file carries the same numbers
    import openpyxl, io
    wb = openpyxl.load_workbook(io.BytesIO(client.get(f"/api/exps/{eid}/export.xlsx").content))
    assert {"per_treatment_date", "per_plant_change"} <= set(wb.sheetnames)
    head = [c.value for c in wb["per_treatment_date"][1]]
    one = next(dict(zip(head, [c.value for c in row])) for row in wb["per_treatment_date"].iter_rows(min_row=2)
               if row[head.index("light")].value == "A-1" and row[head.index("date")].value == "2031-03-03" and row[head.index("trait")].value == "solidity")
    assert one["n"] == 6 and round(one["mean"], 4) == 0.435 and one["batch"] == "r1"
    head = [c.value for c in wb["per_plant_change"][1]]
    b3 = next(dict(zip(head, [c.value for c in row])) for row in wb["per_plant_change"].iter_rows(min_row=2)
              if row[head.index("light")].value == "B-1" and row[head.index("plant_no")].value == 3 and row[head.index("trait")].value == "solidity")
    assert round(b3["change"], 6) == 0.12 and b3["first_date"] == "2031-03-01" and b3["last_date"] == "2031-03-05" and b3["n_dates"] == 3


def test_folders_named_like_a_light_code_get_running_numbers_after_the_upload():
    """A folder called A-1 is read as the treatment while each photo is uploaded; the call the page makes after the
    upload must still continue the plant numbers (1-6, 7-12) and fill in the batch, without changing the treatment."""
    eid = new_exp("light code folders")
    P = [f"A-1/2031-04-01_09-0{k}-00__Color.png" for k in range(2)] + ["B-2/2031-04-01_09-30-00__Color.png"]
    ids = upload(eid, P)
    assert [frame(eid, ids[p])["meta"]["light"] for p in P] == ["A-1", "A-1", "B-2"]
    assert [frame(eid, ids[p])["meta"]["start_number"] for p in P] == [1, 1, 1]
    r = client.post(f"/api/exps/{eid}/frames/folders", json={"only_blank": True, "batch": "r7"}).json()
    assert [frame(eid, ids[p])["meta"]["start_number"] for p in P] == [1, 7, 1]
    assert [frame(eid, ids[p])["meta"]["light"] for p in P] == ["A-1", "A-1", "B-2"] and all(frame(eid, i)["meta"]["batch"] == "r7" for i in ids.values())
    assert r["table"]["n_renumber"] == 0
    # asking again changes nothing
    assert client.post(f"/api/exps/{eid}/frames/folders", json={"only_blank": True}).json()["changed"] == []
