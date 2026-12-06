"""Harvest records, grade, plant age and the data package (backend/harvest.py, dataset.py).

The experiment is made the way a person makes one: whole photos of two treatments on three dates, labelled from the
folder names and cut into plants. 2 treatments x 6 plants x 3 dates = 36 plant pictures, 12 plants."""
import csv
import io
import os
import sys
import tempfile
import zipfile
from pathlib import Path

import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent
os.environ.setdefault("CANOPY_DATA", tempfile.mkdtemp(prefix="canopy_test_"))
sys.path.insert(0, str(HERE.parent))

from test_folders import client, upload  # noqa: E402
import harvest  # noqa: E402
import store  # noqa: E402

DATES = ("2031-03-01", "2031-03-03", "2031-03-05")


@pytest.fixture(scope="module")
def eid():
    e = client.post("/api/exps", json={"name": "harvest"}).json()["id"]
    P = [f"{g}/{d}_10-00-00__Color.png" for d in DATES for g in ("A-1", "B-1")]
    ids = upload(e, P)
    client.post(f"/api/exps/{e}/frames/folders", json={"only_blank": True, "batch": "run1"})
    for p in P:
        assert client.post(f"/api/exps/{e}/frames/{ids[p]}/cut").status_code == 200
    return e


def xlsx(rows, title_rows=0, sheet="採收"):
    """An Excel file as a lab would keep it: optional title rows above the header."""
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        pd.DataFrame(rows).to_excel(w, sheet_name=sheet, index=False, startrow=title_rows)
        if title_rows:
            w.sheets[sheet]["A1"] = "萵苣第一批採收紀錄"
    return buf.getvalue()


def preview(eid, name, data, **form):
    return client.post(f"/api/exps/{eid}/harvest/preview", files={"file": (name, data, "application/octet-stream")}, data=form)


def table():
    """12 plants. A-1: heavy and short stems, B-1: heavy but long stems (elongated). Plant 6 of B-1 was not harvested."""
    rows = []
    for light, base, stem in (("A1", 150.0, 2.0), ("b-01", 160.0, 5.0)):          # spelled differently from the app on purpose
        for k in range(1, 7):
            if light == "b-01" and k == 6:
                continue
            rows.append({"處理": light, "株號": f"plant-{k:02d}", "鮮重 (g)": base + k, "莖長（cm）": stem + 0.1 * k, "葉數": 20 + k,
                         "評級": "好" if light == "A1" else "不好", "備註": "外葉黃化" if k == 2 else None})
    return rows


def test_day_counts_from_day0_of_each_batch(eid):
    o = client.get(f"/api/exps/{eid}/harvest").json()
    assert o["has"] is False and o["n_plants"] == 12
    assert [(b["batch"], b["n_plants"], b["first_date"], b["last_date"], b["first_day"]) for b in o["batches"]] == [("run1", 12, DATES[0], DATES[2], None)]
    assert client.put(f"/api/exps/{eid}/day0", json={"dates": {"run1": "2031/02/20"}}).status_code == 400
    o = client.put(f"/api/exps/{eid}/day0", json={"kind": "transplant", "dates": {"run1": "2031-02-20"}}).json()
    assert (o["batches"][0]["first_day"], o["batches"][0]["last_day"]) == (9, 13)          # Feb 2031 has 28 days
    g = client.get(f"/api/exps/{eid}/growth?trait=area").json()
    assert g["days"] == {DATES[0]: 9, DATES[1]: 11, DATES[2]: 13} and g["day0_kind"] == "transplant"
    assert harvest.day_of({"dates": {"": "2030-12-28"}}, None, "01-03") == 6               # a photo date without a year


def test_preview_guesses_the_columns_and_import_matches_plants(eid):
    r = preview(eid, "第一批採收.xlsx", xlsx(table(), title_rows=2))
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["header_row"] == 3 and p["n_rows"] == 11 and p["sheets"] == ["採收"]
    roles = {c["header"]: (c["role"], c["key"], c["kind"], c["unit"]) for c in p["columns"]}
    assert roles == {"處理": ("light", None, "text", None), "株號": ("plant", None, "text", None),
                     "鮮重 (g)": ("measure", "fresh_weight", "number", "g"), "莖長（cm）": ("measure", "stem_length", "number", "cm"),
                     "葉數": ("measure", "leaf_number", "number", None), "評級": ("grade", None, "text", None), "備註": ("measure", "note", "text", None)}
    # nothing is stored until the person confirms the columns
    assert client.get(f"/api/exps/{eid}/harvest").json()["has"] is False
    bad = client.post(f"/api/exps/{eid}/harvest/import", json={"mapping": {"鮮重 (g)": "measure"}})
    assert bad.status_code == 400 and "株號" in bad.json()["detail"]
    o = client.post(f"/api/exps/{eid}/harvest/import", json={"mapping": {c["header"]: c["role"] for c in p["columns"]}}).json()
    assert (o["n_imported"], o["n_rows"], o["n_matched"], o["n_problems"], o["n_bad_cells"]) == (11, 11, 11, 0, 0)
    assert o["missing"] == [{"batch": "run1", "light": "B-1", "plant": 6}] and o["n_missing"] == 1
    assert o["grade"]["source"] == "column" and o["grade"]["counts"] == {"good": 6, "not_good": 5, "unknown": 0}
    assert o["grade"]["by_light"] == [{"batch": "run1", "light": "A-1", "n": 6, "good": 6, "not_good": 0}, {"batch": "run1", "light": "B-1", "n": 5, "good": 0, "not_good": 5}]
    row = next(x for x in o["rows"] if x["light"] == "A-1" and x["plant"] == 2)
    assert row["matched"] and row["n_dates"] == 3 and row["values"] == {"fresh_weight": 152.0, "stem_length": 2.2, "leaf_number": 22.0, "note": "外葉黃化"}


def test_rows_that_name_no_plant_are_reported_not_dropped(eid):
    extra = [{"處理": "C-9", "株號": 1, "鮮重 (g)": 99, "莖長（cm）": 1, "葉數": 9, "評級": "好"},
             {"處理": "A-1", "株號": 40, "鮮重 (g)": "沒量", "莖長（cm）": 1, "葉數": 9, "評級": "好"}]
    p = preview(eid, "more.xlsx", xlsx(extra)).json()
    o = client.post(f"/api/exps/{eid}/harvest/import", json={"mapping": {c["header"]: c["role"] for c in p["columns"]}}).json()
    assert o["n_rows"] == 13 and o["n_matched"] == 11                                # merged with the 11 rows stored before
    assert sorted(x["why"] for x in o["problems"]) == ["A-1 沒有第 40 株的照片", "實驗裡沒有處理「C-9」"]
    assert o["bad_cells"] == [{"row": 3, "column": "鮮重 (g)", "value": "沒量"}]
    # the same plant again replaces its row; "replace" forgets everything stored before
    p = preview(eid, "fix.csv", "處理,株號,鮮重 (g)\nA-1,1,175.5\n".encode("utf-8-sig")).json()
    assert p["columns"][2]["key"] == "fresh_weight"
    o = client.post(f"/api/exps/{eid}/harvest/import", json={"mapping": {c["header"]: c["role"] for c in p["columns"]}}).json()
    assert o["n_rows"] == 13 and next(x for x in o["rows"] if x["light"] == "A-1" and x["plant"] == 1)["values"] == {"fresh_weight": 175.5}
    p = preview(eid, "第一批採收.xlsx", xlsx(table(), title_rows=2)).json()
    o = client.post(f"/api/exps/{eid}/harvest/import", json={"mapping": {c["header"]: c["role"] for c in p["columns"]}, "replace": True}).json()
    assert o["n_rows"] == 11 and o["n_matched"] == 11 and o["n_problems"] == 0


def test_big5_csv_and_one_column_for_treatment_and_plant(eid):
    e2 = client.post("/api/exps", json={"name": "harvest big5"}).json()["id"]
    for r in store.list_imgs(eid)[:6]:                       # borrow six plant records: only their naming matters here
        store.save_img(e2, dict(r))
    txt = "植株,鮮重(g)\n" + "".join(f"A-1-{k},{100 + k}\n" for k in range(1, 4))
    p = preview(e2, "big5.csv", txt.encode("cp950")).json()
    assert [(c["header"], c["role"]) for c in p["columns"]] == [("植株", "id"), ("鮮重(g)", "measure")]
    o = client.post(f"/api/exps/{e2}/harvest/import", json={"mapping": {"植株": "id", "鮮重(g)": "measure"}}).json()
    assert o["n_matched"] == 3 and [x["values"]["fresh_weight"] for x in o["rows"]] == [101.0, 102.0, 103.0]
    assert preview(e2, "old.xls", b"x").status_code == 400


def test_grade_from_thresholds_and_custom_words(eid):
    # thresholds: heavy enough and the stem not too long. B-1 is heavier but elongated -> not good.
    bad = client.put(f"/api/exps/{eid}/harvest/grading", json={"grade_from": "rule", "rule": [{"key": "note", "op": ">=", "value": 1}]})
    assert bad.status_code == 400
    o = client.put(f"/api/exps/{eid}/harvest/grading", json={"grade_from": "rule", "rule": [{"key": "fresh_weight", "op": ">=", "value": 153},
                                                                                           {"key": "stem_length", "op": "<=", "value": 3}]}).json()
    g = {(x["light"], x["plant"]): x["grade"] for x in o["rows"]}
    assert [g[("A-1", k)] for k in range(1, 7)] == ["not_good", "not_good", "good", "good", "good", "good"]          # 151, 152 are too light
    assert all(g[("B-1", k)] == "not_good" for k in range(1, 6))
    assert "鮮重 (g) >= 153 且 莖長（cm） <= 3" in o["grade"]["text"]
    # a value the rule needs is missing -> not known, not "not good"
    h = harvest.load(eid)
    del next(r for r in h["rows"] if r["plant"] == 4 and harvest.norm(r["light_raw"]) == "a1")["values"]["stem_length"]
    harvest._save(eid, h)
    assert next(x for x in client.get(f"/api/exps/{eid}/harvest").json()["rows"] if (x["light"], x["plant"]) == ("A-1", 4))["grade"] is None
    # back to the typed column, with the lab's own words
    o = client.put(f"/api/exps/{eid}/harvest/grading", json={"grade_from": "column", "good_values": ["不好"]}).json()
    assert o["grade"]["counts"] == {"good": 5, "not_good": 6, "unknown": 0}
    o = client.put(f"/api/exps/{eid}/harvest/grading", json={"grade_from": "column"}).json()
    assert o["grade"]["counts"] == {"good": 6, "not_good": 5, "unknown": 0} and o["grade"]["rule"]                   # the rule is kept for later


def test_blank_table_lists_every_plant_and_can_be_uploaded_back(eid):
    r = client.get(f"/api/exps/{eid}/harvest/template.xlsx")
    assert r.status_code == 200
    df = pd.read_excel(io.BytesIO(r.content), sheet_name="harvest")
    assert len(df) == 12 and list(df.columns[:3]) == ["批次", "處理", "株號"] and "照片日期數" in df.columns
    assert df[(df["處理"] == "A-1") & (df["株號"] == 3)]["鮮重 (g)"].iloc[0] == 153 and pd.isna(df[(df["處理"] == "B-1") & (df["株號"] == 6)]["鮮重 (g)"].iloc[0])
    p = preview(eid, "back.xlsx", r.content).json()
    roles = {c["header"]: c["role"] for c in p["columns"]}
    assert roles["批次"] == "batch" and roles["處理"] == "light" and roles["株號"] == "plant" and roles["照片日期數"] == "skip" and roles["評級 (好/不好)"] == "grade"
    o = client.post(f"/api/exps/{eid}/harvest/import", json={"mapping": roles, "replace": True}).json()
    assert o["n_matched"] == 12 and o["n_problems"] == 0 and [c["key"] for c in o["columns"]] == ["fresh_weight", "stem_length", "leaf_number", "note"]
    assert o["grade"]["counts"] == {"good": 6, "not_good": 5, "unknown": 1}


def test_data_package_has_one_row_per_plant_per_date_with_the_answer(eid):
    s = client.get(f"/api/exps/{eid}/dataset").json()
    assert (s["n_rows"], s["n_plants"], s["n_dates"], s["n_with_day"], s["n_with_harvest"], s["n_with_grade"]) == (36, 12, 3, 36, 36, 33)
    r = client.get(f"/api/exps/{eid}/dataset.zip")
    assert r.status_code == 200
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = set(z.namelist())
    assert {"plants.csv", "harvest.csv", "columns.csv", "README.txt"} <= names
    rows = list(csv.DictReader(io.StringIO(z.read("plants.csv").decode("utf-8-sig"))))
    assert len(rows) == 36 and len({x["plant_uid"] for x in rows}) == 12
    a = [x for x in rows if x["plant_uid"] == "run1/A-1/03"]
    assert [x["date"] for x in a] == list(DATES) and [x["day"] for x in a] == ["9", "11", "13"] and {x["day0_date"] for x in a} == {"2031-02-20"}
    assert {(x["harvest_fresh_weight"], x["harvest_stem_length"], x["grade"], x["grade_raw"], x["has_harvest"]) for x in a} == {("153.0", "2.3", "good", "好", "True")}
    assert {x["grade"] for x in rows if x["plant_uid"] == "run1/B-1/06"} == {""} and float(a[0]["area"]) > 0 and a[0]["solidity"]
    # every picture and mask named in the table is in the ZIP, and the mask has the size of the picture
    import cv2
    import numpy as np
    assert all(x["file"] in names and x["mask_file"] in names for x in rows)
    img = cv2.imdecode(np.frombuffer(z.read(a[0]["file"]), np.uint8), cv2.IMREAD_UNCHANGED)
    mask = cv2.imdecode(np.frombuffer(z.read(a[0]["mask_file"]), np.uint8), cv2.IMREAD_UNCHANGED)
    assert mask.shape == img.shape[:2] and int((mask > 0).sum()) == int(float(a[0]["area"]))
    # every column of the table is explained, and the README says how the grade was decided and how to split
    cols = {x["column"] for x in csv.DictReader(io.StringIO(z.read("columns.csv").decode("utf-8-sig")))}
    assert cols == set(rows[0])
    readme = z.read("README.txt").decode()
    assert "實驗室在採收表裡填的評級" in readme and "plant_uid" in readme and "good 6 株、not_good 5 株、沒有評級 1 株" in readme and "定植日" in readme
    hv = list(csv.DictReader(io.StringIO(z.read("harvest.csv").decode("utf-8-sig"))))
    assert len(hv) == 12 and hv[0]["plant_uid"] == "run1/A-1/01" and hv[0]["n_dates"] == "3"
    # tables only
    z2 = zipfile.ZipFile(io.BytesIO(client.get(f"/api/exps/{eid}/dataset.zip?images=false").content))
    assert sorted(z2.namelist()) == ["README.txt", "columns.csv", "harvest.csv", "plants.csv"]
    assert "file" not in next(csv.DictReader(io.StringIO(z2.read("plants.csv").decode("utf-8-sig"))))
    assert not list(store.exp_dir(eid).glob("dataset_*.zip"))                          # the temporary file is gone


def test_excel_carries_day_harvest_and_grade(eid):
    r = client.get(f"/api/exps/{eid}/export.xlsx")
    assert r.status_code == 200
    pp = pd.read_excel(io.BytesIO(r.content), sheet_name="per_plant")
    x = pp[(pp["light"] == "A-1") & (pp["plant_no"] == 3)].sort_values("date")
    assert list(x["day"]) == [9, 11, 13] and set(x["harvest_fresh_weight"]) == {153.0} and set(x["grade"]) == {"good"}
    omni = pd.read_excel(io.BytesIO(r.content), sheet_name="omnibus_tests")
    assert not any(str(t).startswith(("harvest_", "day", "grade")) for t in omni["trait"])      # no tests on the harvest columns


def test_without_harvest_nothing_changes_and_clear_keeps_the_file(eid):
    e2 = client.post("/api/exps", json={"name": "no harvest"}).json()["id"]
    for r in store.list_imgs(eid)[:3]:
        store.save_img(e2, dict(r))
    for f in store.exp_dir(eid).glob("images/i0000[123].*"):
        (store.exp_dir(e2) / "images" / f.name).write_bytes(f.read_bytes())
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/exps/{e2}/dataset.zip?images=false").content))
    assert sorted(z.namelist()) == ["README.txt", "columns.csv", "plants.csv"]
    row = next(csv.DictReader(io.StringIO(z.read("plants.csv").decode("utf-8-sig"))))
    assert "grade" not in row and row["day"] == "" and not any(k.startswith("harvest_") for k in row)      # no answer columns without a harvest table
    assert "還沒有匯入採收紀錄" in z.read("README.txt").decode()
    pp = pd.read_excel(io.BytesIO(client.get(f"/api/exps/{e2}/export.xlsx").content), sheet_name="per_plant")
    assert "day" not in pp.columns and "grade" not in pp.columns
    assert client.get("/api/exps/nope/harvest").status_code == 404 and client.delete("/api/exps/nope/harvest").status_code == 404
    o = client.delete(f"/api/exps/{eid}/harvest").json()
    assert o["has"] is False and len(list(store.exp_dir(eid).glob("harvest.removed_*.json"))) == 1


def test_table_of_the_collaborators_layout_sheet_names_and_aliases(eid):
    """The lab's real workbook (2026-12-03): a page of instructions first, the records on a later sheet, plain English
    column names, treatments called Light01 ... while the photos say A-1 ... Values here are made up."""
    e2 = client.post("/api/exps", json={"name": "alias"}).json()["id"]
    for r in store.list_imgs(eid):
        store.save_img(e2, dict(r))
    rows = [{"Trial_ID": "T1", "Experiment_Day": "D29", "Harvest_Date": pd.Timestamp("2031-03-06"), "Light_Condition_ID": f"Light0{j}", "Plant_No": k,
             "Plant_ID": f"T1_L0{j}_P{k:02d}", "Position_Block": None, "SPAD_1": None, "Plant_Height_cm": 8 + k, "Shoot_Fresh_Weight_g": 20.5 + j + k,
             "Dry_Matter_%": 6.1, "Notes": "枯1" if k == 2 else None} for j in (1, 2) for k in range(1, 7)]
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        pd.DataFrame([["收樣說明", None], ["項目", "備註"], ["鮮重", "收穫後立即秤重"]]).to_excel(w, sheet_name="說明", index=False, header=False)
        pd.DataFrame(rows).to_excel(w, sheet_name="D29收樣紀錄", index=False)
    p = preview(e2, "entry.xlsx", buf.getvalue()).json()
    assert p["sheet"] == "D29收樣紀錄" and p["header_row"] == 1 and p["n_rows"] == 12            # not the page of instructions
    col = {c["header"]: (c["role"], c["key"], c["kind"], c["unit"]) for c in p["columns"]}
    assert col["Trial_ID"][0] == "batch" and col["Light_Condition_ID"][0] == "light" and col["Plant_No"][0] == "plant"
    assert col["Position_Block"][0] == "skip" and col["SPAD_1"][0] == "skip"                      # nobody filled them in
    assert col["Shoot_Fresh_Weight_g"] == ("measure", "shoot_fresh_weight_g", "number", "g") and col["Plant_Height_cm"][1:] == ("plant_height_cm", "number", "cm")
    assert col["Dry_Matter_%"][1:] == ("dry_matter_pct", "number", "%") and col["Plant_ID"][1:3] == ("plant_id", "text") and col["Harvest_Date"][1:3] == ("harvest_date", "text")
    o = client.post(f"/api/exps/{e2}/harvest/import", json={"mapping": {c["header"]: c["role"] for c in p["columns"]}}).json()
    assert o["n_rows"] == 12 and o["n_matched"] == 0 and o["lights"] == ["A-1", "B-1"]            # T1 = run1, but Light01 is no treatment here
    assert o["alias"] == [{"raw": "Light01", "n": 6, "light": None, "guess": "A-1"}, {"raw": "Light02", "n": 6, "light": None, "guess": "B-1"}]
    assert client.put(f"/api/exps/{e2}/harvest/alias", json={"alias": {"Light01": "Z-9"}}).status_code == 400
    o = client.put(f"/api/exps/{e2}/harvest/alias", json={"alias": {"Light01": "A-1"}}).json()   # the guess is not applied by itself
    assert o["n_matched"] == 6 and [a["light"] for a in o["alias"]] == ["A-1", None] and {x["why"] for x in o["problems"]} == {"實驗裡沒有處理「Light02」"}
    o = client.put(f"/api/exps/{e2}/harvest/alias", json={"alias": {"light 2": "B-1"}}).json()
    assert o["n_matched"] == 12 and o["n_problems"] == 0
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/exps/{e2}/dataset.zip?images=false").content))
    row = next(x for x in csv.DictReader(io.StringIO(z.read("plants.csv").decode("utf-8-sig"))) if x["plant_uid"] == "run1/B-1/02")
    assert (row["harvest_shoot_fresh_weight_g"], row["harvest_plant_id"], row["harvest_date"], row["harvest_notes"]) == ("24.5", "T1_L02_P02", "2031-03-06", "枯1")
    o = client.put(f"/api/exps/{e2}/day0", json={"kind": "start", "dates": {"run1": "2031-02-05"}}).json()
    assert o["day0"]["kind"] == "start" and o["batches"][0]["last_day"] == 28
    # a column that is not what its header says: renamed, with a note; values, thresholds and a later import follow
    client.put(f"/api/exps/{e2}/harvest/grading", json={"grade_from": "rule", "rule": [{"key": "plant_height_cm", "op": "<=", "value": 11}]})
    assert client.put(f"/api/exps/{e2}/harvest/column", json={"key": "plant_height_cm", "new_key": "Shoot Height"}).status_code == 400
    assert client.put(f"/api/exps/{e2}/harvest/column", json={"key": "plant_height_cm", "new_key": "notes"}).status_code == 400
    assert client.put(f"/api/exps/{e2}/harvest/column", json={"key": "nope", "new_key": "x"}).status_code == 404
    o = client.put(f"/api/exps/{e2}/harvest/column", json={"key": "plant_height_cm", "new_key": "harvest_shoot_height_cm", "name": "株高", "note": "基質表面到最高葉尖"}).json()
    c = next(x for x in o["columns"] if x["key"] == "shoot_height_cm")
    assert (c["header"], c["name"], c["note"]) == ("Plant_Height_cm", "株高", "基質表面到最高葉尖") and o["grade"]["rule"] == [{"key": "shoot_height_cm", "op": "<=", "value": 11.0}]
    assert o["grade"]["counts"] == {"good": 6, "not_good": 6, "unknown": 0} and "株高 <= 11" in o["grade"]["text"]
    p = preview(e2, "entry.xlsx", buf.getvalue()).json()
    o = client.post(f"/api/exps/{e2}/harvest/import", json={"mapping": {c["header"]: c["role"] for c in p["columns"]}}).json()
    assert "shoot_height_cm" in [x["key"] for x in o["columns"]] and "plant_height_cm" not in [x["key"] for x in o["columns"]] and o["n_matched"] == 12
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/exps/{e2}/dataset.zip?images=false").content))
    assert "harvest_shoot_height_cm" in next(csv.DictReader(io.StringIO(z.read("plants.csv").decode("utf-8-sig"))))
    doc = next(x for x in csv.DictReader(io.StringIO(z.read("columns.csv").decode("utf-8-sig"))) if x["column"] == "harvest_shoot_height_cm")
    assert doc["name"] == "株高" and doc["meaning"].startswith("基質表面到最高葉尖。採收表的欄位「Plant_Height_cm」")


def test_light_conditions_are_typed_per_batch_and_treatment(eid):
    """Made-up lamp settings. The grid starts with W, R, G, B, FR and a recipe code; nothing is filled in by the app."""
    e2 = client.post("/api/exps", json={"name": "light"}).json()["id"]
    for r in store.list_imgs(eid):
        store.save_img(e2, dict(r))
    o = client.get(f"/api/exps/{e2}/light").json()
    assert [c["key"] for c in o["channels"]] == ["recipe", "w", "r", "g", "b", "fr"] and [c["par"] for c in o["channels"]] == [False, True, True, True, True, False]
    assert [(r["batch"], r["light"], r["n_plants"], r["values"]) for r in o["rows"]] == [("run1", "A-1", 6, {}), ("run1", "B-1", 6, {})] and o["n_filled"] == 0
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/exps/{e2}/dataset.zip?images=false").content))      # nothing typed: no light columns
    assert "lights.csv" not in z.namelist() and not any(k.startswith("light_") for k in next(csv.DictReader(io.StringIO(z.read("plants.csv").decode("utf-8-sig")))))
    assert "沒有填光條件" in z.read("README.txt").decode()
    assert client.put(f"/api/exps/{e2}/light", json={"values": {"run1\tA-1": {"r": "many"}}}).status_code == 400
    assert client.put(f"/api/exps/{e2}/light", json={"photoperiod": {"run1": 30}}).status_code == 400
    o = client.put(f"/api/exps/{e2}/light", json={"values": {"run1\tA-1": {"recipe": "S3", "w": 100, "r": "60", "b": 40, "fr": 25, "g": ""}}, "photoperiod": {"run1": 10}}).json()
    a = o["rows"][0]
    assert a["values"] == {"recipe": "S3", "w": 100.0, "r": 60.0, "b": 40.0, "fr": 25.0} and a["ppfd_total"] == 200.0 and a["dli"] == 7.2      # far-red is not in the total
    assert o["rows"][1]["ppfd_total"] is None and o["n_filled"] == 1
    o = client.put(f"/api/exps/{e2}/light", json={"values": {"run1\tB-1": {"r": 150, "b": 50}}}).json()          # another row: the first one stays
    assert o["n_filled"] == 2 and o["rows"][0]["values"]["w"] == 100.0
    # the lab's own channel; a channel that is removed takes its cells along
    ch = [c for c in o["channels"] if c["key"] != "g"] + [{"name": "UV-A", "key": "UV A", "unit": "W m-2", "par": False}]
    assert client.put(f"/api/exps/{e2}/light", json={"channels": ch + [{"name": "dup", "key": "uv_a"}]}).status_code == 400
    o = client.put(f"/api/exps/{e2}/light", json={"channels": ch, "values": {"run1\tA-1": {"recipe": "S3", "w": 100, "r": 60, "b": 40, "fr": 25, "uv_a": 1.5}}}).json()
    assert [c["key"] for c in o["channels"]] == ["recipe", "w", "r", "b", "fr", "uv_a"] and o["rows"][0]["values"]["uv_a"] == 1.5
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/exps/{e2}/dataset.zip?images=false").content))
    lights = list(csv.DictReader(io.StringIO(z.read("lights.csv").decode("utf-8-sig"))))
    assert [(x["treatment"], x["light_recipe"], x["light_fr"], x["light_uv_a"], x["light_ppfd_total"], x["light_photoperiod_h"], x["light_dli"]) for x in lights] == \
        [("A-1", "S3", "25.0", "1.5", "200.0", "10.0", "7.2"), ("B-1", "", "", "", "200.0", "10.0", "7.2")]
    rows = list(csv.DictReader(io.StringIO(z.read("plants.csv").decode("utf-8-sig"))))
    assert {(x["light_r"], x["light_dli"]) for x in rows if x["treatment"] == "B-1"} == {("150.0", "7.2")} and len(rows) == 36
    docs = {x["column"]: x for x in csv.DictReader(io.StringIO(z.read("columns.csv").decode("utf-8-sig")))}
    assert set(rows[0]) == set(docs) and docs["light_dli"]["unit"] == "mol m⁻² d⁻¹" and "W 白光 + R 紅光 + B 藍光" in docs["light_ppfd_total"]["meaning"]
    assert "lights.csv 每個批次＋處理一列（2 列）" in z.read("README.txt").decode()
    pp = pd.read_excel(io.BytesIO(client.get(f"/api/exps/{e2}/export.xlsx").content), sheet_name="per_plant")
    assert set(pp[pp["light"] == "A-1"]["light_dli"]) == {7.2} and set(pp[pp["light"] == "A-1"]["light_recipe"]) == {"S3"}
    omni = pd.read_excel(io.BytesIO(client.get(f"/api/exps/{e2}/export.xlsx").content), sheet_name="omnibus_tests")
    assert not any(str(t).startswith("light_") for t in omni["trait"])
