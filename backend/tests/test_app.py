"""Acceptance tests (ADR-036). Fixtures: four background-removed single-plant exports from
the PI (2026-11-21) + tray-mode reference images from the class-demo acceptance run.

#4 (old code cannot pass): s2 has a neighbour's leaves fused to the plant; plain alpha
   components (or tray mode) count them as plant (538k px). New code must drop them.
#5 (over-strict code fails): s1 is cut by the frame on the right, but those leaves are
   the plant's own; a rule that removes every frame-cut piece would shrink it. Must stay ~430k.
"""
import io
import os
import sys
import tempfile
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
FIX = HERE / "fixtures"
os.environ["CANOPY_DATA"] = tempfile.mkdtemp(prefix="canopy_test_")
sys.path.insert(0, str(HERE.parent))

from fastapi.testclient import TestClient  # noqa: E402
import app as appmod  # noqa: E402
from stats import compare  # noqa: E402

client = TestClient(appmod.app)
SINGLES = ["s1_big_cut.webp", "s2_big_neighbour.webp", "s3_small_elongated.webp", "s4_small_leaf_right.webp"]


@pytest.fixture(scope="module")
def exp():
    e = client.post("/api/exps", json={"name": "test light"}).json()
    files = [("files", (f, (FIX / f).read_bytes(), "image/webp")) for f in SINGLES]
    up = client.post(f"/api/exps/{e['id']}/images", files=files).json()
    assert len(up) == 4
    return e["id"], {u["filename"]: u for u in up}


def rec(eid, iid):
    return client.get(f"/api/exps/{eid}/images/{iid}").json()


def test_s2_neighbour_leaves_removed(exp):            # ADR-036 #4
    eid, up = exp
    r = rec(eid, up["s2_big_neighbour.webp"]["id"])
    assert r["source"] == "alpha"
    assert 450_000 < r["traits"]["area"] < 470_000, r["traits"]["area"]   # naive: 538,290
    roles = [x["role"] for x in r["regions"]]
    assert roles.count("split_neighbour") == 2
    assert all(not x["included"] for x in r["regions"] if x["role"] == "split_neighbour")
    assert "neighbour_split_off" in r["flags"] and r["status"] == "check"


def test_s1_own_cut_leaves_kept(exp):                  # ADR-036 #5
    eid, up = exp
    r = rec(eid, up["s1_big_cut.webp"]["id"])
    assert 425_000 < r["traits"]["area"] < 435_000, r["traits"]["area"]
    assert "split_neighbour" not in [x["role"] for x in r["regions"]]
    assert "cut_by_frame" in r["flags"] and r["cut_included"] is True
    neigh = [x for x in r["regions"] if x["role"] == "neighbour"]
    assert len(neigh) == 3 and not any(x["included"] for x in neigh)


def test_small_plants_clean(exp):
    eid, up = exp
    s3 = rec(eid, up["s3_small_elongated.webp"]["id"])
    s4 = rec(eid, up["s4_small_leaf_right.webp"]["id"])
    assert s3["flags"] == [] and s3["status"] == "ok"
    assert 100_000 < s3["traits"]["area"] < 115_000
    assert s4["status"] == "ok" and 58_000 < s4["traits"]["area"] < 63_000   # neighbour leaf (7.6k) excluded
    assert s3["traits"]["solidity"] < s4["traits"]["solidity"] < 0.8         # elongated plant is looser


def test_click_toggles_region_and_logs(exp):
    eid, up = exp
    iid = up["s2_big_neighbour.webp"]["id"]
    before = rec(eid, iid)
    sn = next(x for x in before["regions"] if x["role"] == "split_neighbour")
    after = client.post(f"/api/exps/{eid}/images/{iid}/toggle", json={"x": sn["cx"], "y": sn["cy"]}).json()
    assert after["toggled"] == sn["id"]
    assert after["traits"]["area"] == pytest.approx(before["traits"]["area"] + sn["area"], abs=5)
    assert after["reviewed"] is True and after["edits"][-1]["action"] == "include"
    back = client.post(f"/api/exps/{eid}/images/{iid}/toggle", json={"x": sn["cx"], "y": sn["cy"]}).json()
    assert back["traits"]["area"] == pytest.approx(before["traits"]["area"], abs=5)


def test_assign_evaluate_export(exp):
    eid, up = exp
    big = [up["s1_big_cut.webp"]["id"], up["s2_big_neighbour.webp"]["id"]]
    small = [up["s3_small_elongated.webp"]["id"], up["s4_small_leaf_right.webp"]["id"]]
    client.post(f"/api/exps/{eid}/batch", json={"ids": big, "action": "assign", "condition": "L01"})
    client.post(f"/api/exps/{eid}/batch", json={"ids": small, "action": "assign", "condition": "L02"})
    ev = client.get(f"/api/exps/{eid}/evaluate", params={"trait": "area", "control": "L01"}).json()
    rows = {r["condition"]: r for r in ev["rows"]}
    assert rows["L01"]["n"] == 2 and rows["L02"]["n"] == 2
    assert rows["L02"]["diff_pct"] < -70 and rows["L02"]["p_dunnett"] is not None
    assert ev["n_lower_bound"] == 2 and "shelf" in ev["note"]
    # excluding one image removes it from the evaluation and lists it as skipped
    client.post(f"/api/exps/{eid}/batch", json={"ids": [small[0]], "action": "exclude"})
    ev2 = client.get(f"/api/exps/{eid}/evaluate", params={"trait": "area", "control": "L01"}).json()
    assert {r["condition"]: r["n"] for r in ev2["rows"]}["L02"] == 1
    assert any(s["reason"] == "excluded" for s in ev2["skipped"])
    client.post(f"/api/exps/{eid}/batch", json={"ids": [small[0]], "action": "include"})
    # scale sent the pre-v0.6 way: 2 px/mm = 20 px/cm -> area_cm2 = area / 400
    assert client.patch(f"/api/exps/{eid}", json={"px_per_mm": 2.0}).json()["px_per_cm"] == 20.0
    x = client.get(f"/api/exps/{eid}/export.xlsx", params={"control": "L01"})
    assert x.status_code == 200
    import pandas as pd
    book = pd.read_excel(io.BytesIO(x.content), sheet_name=None)
    assert {"README", "per_plant", "per_condition", "parameters", "how_measured", "segmentation", "manual_edits"} <= set(book)
    hm = book["how_measured"].set_index("column")
    assert {"area", "hull_area", "solidity", "perimeter", "width", "height", "hue", "parts"} <= set(hm.index)
    assert hm.loc["perimeter", "how_measured"] and "1,190" in hm.loc["perimeter", "caveat"]
    pp = book["per_plant"]
    assert len(pp) == 4
    assert np.allclose(pp["area_cm2"], pp["area"] / 400, atol=1e-3)
    assert np.allclose(pp["width_cm"], pp["width"] / 20, atol=1e-3) and "area_mm2" not in pp
    assert pp.set_index("filename").loc["s1_big_cut.webp", "area_is_lower_bound"]
    assert not pp.set_index("filename").loc["s3_small_elongated.webp", "area_is_lower_bound"]
    assert (book["manual_edits"]["action"] == "include").any()


def test_filename_pattern(exp):
    eid, up = exp
    r = client.post(f"/api/exps/{eid}/pattern", json={"regex": r"^s(\d)_", "group": 1}).json()
    assert r["n_matched"] == 4 and {x["new"] for x in r["rows"]} == {"1", "2", "3", "4"}
    assert r["applied"] is False   # preview does not change anything
    assert rec(eid, up["s1_big_cut.webp"]["id"])["condition"] == "L01"


# Two fixtures are crops of a published figure; they stay on the lab server and are not in the public repository.
# The tests that need them are skipped where the files are absent.
def _lab_only(name):
    if not (FIX / name).exists():
        pytest.skip(f"{name} is kept on the lab server only (crop of a published figure)")
    return FIX / name


def test_colour_fallback_single():
    _lab_only("single_colour_panel_b.png")
    e = client.post("/api/exps", json={"name": "colour"}).json()
    up = client.post(f"/api/exps/{e['id']}/images",
                     files=[("files", ("panel_b.png", (FIX / "single_colour_panel_b.png").read_bytes(), "image/png"))]).json()
    r = rec(e["id"], up[0]["id"])
    assert r["source"] == "colour" and r["traits"]["area"] > 1000


def test_tray_mode_unchanged():
    t = client.post("/api/tray/analyze", files={"file": ("t.jpg", (FIX / "tray_arabidopsis.jpg").read_bytes(), "image/jpeg")}).json()
    assert t["n_plants"] == 18 and t["messages"] == []


def test_tray_mode_unchanged_black_background():
    d = client.post("/api/tray/analyze", files={"file": ("d.png", _lab_only("tray_panel_d.png").read_bytes(), "image/png")}).json()
    assert d["n_plants"] == 1 and d["plants"][0]["area"] == 16013.0


def test_dunnett_known_case():
    rng = np.random.default_rng(0)
    g = {"C": list(rng.normal(10, 1, 12)), "same": list(rng.normal(10, 1, 12)), "up": list(rng.normal(13, 1, 12))}
    res = compare(g, "C")
    rows = {r["condition"]: r for r in res["rows"]}
    assert rows["up"]["p_dunnett"] < 0.001 and rows["same"]["p_dunnett"] > 0.05
    assert rows["C"]["p_dunnett"] is None and rows["C"]["is_control"]
    again = {r["condition"]: r for r in compare(g, "C")["rows"]}       # fixed seed: reproducible p
    assert again["same"]["p_dunnett"] == rows["same"]["p_dunnett"]


def test_folder_paths_grouping_and_duplicates():
    """Instrument exports are one folder per plant with a fixed name (Color.png):
    grouping must work from the folder, and re-uploading the same folder must not double the plants."""
    e = client.post("/api/exps", json={"name": "folders"}).json()
    eid = e["id"]
    pairs = [("run1/L01/p1/Color.png", "s3_small_elongated.webp"), ("run1/L01/p2/Color.png", "s4_small_leaf_right.webp"),
             ("run1/L02/p1/Color.png", "s1_big_cut.webp")]
    files = [("files", ("Color.png", (FIX / src).read_bytes(), "image/png")) for _, src in pairs]
    data = {"paths": [rel for rel, _ in pairs]}
    up = client.post(f"/api/exps/{eid}/images", files=files, data=data).json()
    assert [u["relpath"] for u in up] == [p for p, _ in pairs] and not any(u["duplicate"] for u in up)
    again = client.post(f"/api/exps/{eid}/images", files=files[:1], data={"paths": data["paths"][:1]}).json()
    assert again[0]["duplicate"] is True and len(client.get(f"/api/exps/{eid}").json()["images"]) == 3
    prev = client.post(f"/api/exps/{eid}/pattern", json={"field": "folder", "level": 1}).json()
    assert [r["new"] for r in prev["rows"]] == ["L01", "L01", "L02"] and prev["applied"] is False
    client.post(f"/api/exps/{eid}/pattern", json={"field": "folder", "level": 1, "apply": True})
    assert client.get(f"/api/exps/{eid}").json()["conditions"] == ["L01", "L02"]
    # measurement picture and plant close-up exist for every image
    for u in up:
        for kind in ("measure.jpg", "measure2.jpg", "crop.jpg"):          # measure.jpg: the name before v0.15, same picture
            r = client.get(f"/api/exps/{eid}/images/{u['id']}/{kind}")
            assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg", kind
    # a picture drawn by an older version is drawn again (with the ellipse and the longest path) and the old file removed
    import store
    new, old = store.img_path(eid, up[0]["id"], "measure2.jpg"), store.img_path(eid, up[0]["id"], "measure.jpg")
    new.rename(old)
    assert client.get(f"/api/exps/{eid}/images/{up[0]['id']}/measure2.jpg").status_code == 200 and new.exists() and not old.exists()


def test_measurement_picture_draws_what_is_measured():
    """The lines of the picture are the shapes the numbers come from: ellipse axes and longest path equal the values."""
    import numpy as np, cv2, traits
    m = np.zeros((400, 600), np.uint8)
    cv2.ellipse(m, (300, 200), (220, 70), 25, 0, 360, 1, -1)              # long axis 440, short 140, turned 25 degrees
    cv2.circle(m, (120, 330), 30, 1, -1)                                 # a lobe, so the shape is not a plain ellipse
    bgr = np.dstack([m * 60, m * 160, m * 60]).astype(np.uint8)
    t, g = traits.traits_from_mask(bgr, m), traits.geometry(m)
    assert sorted(round(float(a), 2) for a in g["ellipse"][1]) == [t["ellipse_minor"], t["ellipse_major"]]
    assert round(g["path"][2], 2) == t["longest_path"] and t["longest_path"] > t["ellipse_minor"]
    plain = np.zeros((400, 600), np.uint8)                               # a plain ellipse: the drawn long axis lies along it
    cv2.ellipse(plain, (300, 200), (220, 70), 25, 0, 360, 1, -1)
    (ex, ey), axes, ang = traits.geometry(plain)["ellipse"]
    k = int(np.argmax(axes)); along = ang + (0 if k == 0 else 90)        # the direction draw_measure uses for the axis called "a"
    assert abs(((along - 25 + 90) % 180) - 90) < 2 and abs(axes[k] - 440) < 6 and abs(axes[1 - k] - 140) < 6
    pic = traits.draw_measure(np.dstack([bgr, m * 255]).astype(np.uint8), m)
    blue = (np.abs(pic.astype(int) - np.array(traits.C_ELLIPSE)).sum(axis=2) < 60).sum()
    orange = (np.abs(pic.astype(int) - np.array(traits.C_PATH)).sum(axis=2) < 60).sum()
    assert blue > 500 and orange > 300
    assert traits.draw_measure(np.dstack([bgr, m * 255]).astype(np.uint8), np.zeros_like(m)).shape == pic.shape   # empty mask: plain picture


def test_crop_is_centred_on_the_included_plant(exp):
    """The close-up must follow what is counted: s3's small plant fills the crop, and after
    re-including s2's split-off neighbour leaves the crop grows to contain them."""
    import cv2
    eid, up = exp
    def crop_shape(iid):
        b = client.get(f"/api/exps/{eid}/images/{iid}/crop.jpg").content
        return cv2.imdecode(np.frombuffer(b, np.uint8), cv2.IMREAD_COLOR).shape[:2]
    h, w = crop_shape(up["s3_small_elongated.webp"]["id"])
    assert max(h, w) == 280 and 0.6 < w / h < 1.6          # plant bbox 537x406 → landscape close-up, not the 1139x1096 frame
    iid = up["s2_big_neighbour.webp"]["id"]
    r = rec(eid, iid); sn = next(x for x in r["regions"] if x["role"] == "split_neighbour")
    before = crop_shape(iid)
    client.post(f"/api/exps/{eid}/images/{iid}/toggle", json={"x": sn["cx"], "y": sn["cy"]})
    after = crop_shape(iid)
    client.post(f"/api/exps/{eid}/images/{iid}/toggle", json={"x": sn["cx"], "y": sn["cy"]})
    assert after[0] / after[1] > before[0] / before[1]      # neighbour leaves sit above → crop gets taller


def test_docs_cover_every_trait_and_flag():
    m = client.get("/api/meta").json()
    assert set(m["traits"]) == set(m["trait_docs"])
    for k, d in m["trait_docs"].items():
        assert all(d[f] for f in ("zh", "unit", "meaning", "how", "formula", "caveat")), k
    assert {"cut_by_frame", "neighbour_split_off", "ambiguous_target", "no_plant"} <= set(m["flag_docs"])
    guide = (HERE.parent.parent / "USER_GUIDE.md").read_text()
    for k, d in m["trait_docs"].items():   # the user guide must explain every value the app reports
        assert f"`{k}`" in guide, f"USER_GUIDE.md does not explain {k}"


def test_parts_counts_separate_pieces(exp):
    eid, up = exp
    assert rec(eid, up["s3_small_elongated.webp"]["id"])["traits"]["parts"] == 1


# ---------------- v0.4: real instrument crops, folder naming, image database ----------------
# Fixtures lib_*.png are Color.png files from the lab's Greenhouse database (lettuce, 2026-06/07).
def _seg(name):
    import store
    from seg_single import segment_single, included_mask
    img = store.read_image(FIX / name)
    r = segment_single(img, {})
    return img, r, int(included_mask(r["regions"], r["info"]).sum())


def test_seedling_leaves_in_two_pieces_are_one_plant():
    """Old rule kept only the larger leaf (2,443 px) and called the other a neighbour."""
    img, r, inc = _seg("lib_two_leaves.png")
    assert inc == int((img[..., 3] > 0).sum()) == 4761
    assert [x["role"] for x in r["info"]] == ["target", "piece"] and r["info"][1]["joined"]
    assert r["flags"] == [] and r["params"]["speck_px_used"] < 200       # seedling: limits follow the plant


def test_far_piece_is_not_joined_but_asks_for_review():
    """Over-eager joining would count every piece in the crop (2,256 px)."""
    img, r, inc = _seg("lib_far_piece.png")
    assert inc == 1375 and "detached_piece" in r["flags"]
    assert sum(1 for x in r["info"] if x["role"] == "neighbour" and not x["included"]) == 2


def test_mask_cut_by_a_line_inside_the_crop_is_flagged():
    """A sam31 mask ends in a 319 px straight line in the middle of the crop, with thin leftovers below it:
    the outermost-row test alone saw nothing and the area went out as if it were whole."""
    img, r, inc = _seg("lib_line_cut.png")
    tgt = [x for x in r["info"] if x["role"] == "target"][0]
    assert "cut_by_frame" in r["flags"] and tgt["line_cut"] == ["bottom"] and tgt["cut"]["bottom"] >= 300
    for name in ("lib_two_leaves.png", "lib_far_piece.png"):               # natural leaf edges are not lines
        assert "cut_by_frame" not in _seg(name)[1]["flags"]


def test_neighbours_cut_by_the_cell_edge_stay_out():
    """Big plant, five neighbour leaves entering from the cell edges (80k px): none may be joined."""
    img, r, inc = _seg("lib_cell_neighbours.png")
    assert 430_000 < inc < 438_000, inc                                  # whole mask: 547,126
    edge = [x for x in r["info"] if x.get("cell_edge")]
    assert len(edge) == 5 and all(not x["included"] for x in edge)
    assert r["params"]["speck_px_used"] == 200 and r["params"]["hole_px_used"] == 300   # big plants: unchanged limits


def test_naming_parser():
    from naming import parse_path, make_label, auto_scheme
    m = parse_path("A-1/2026-06-08_13-48-07/plant-03/Color.png")
    assert m == dict(plant=3, date="2026-06-08", time="13:48:07", light="A-1")
    assert parse_path("lettuce-run2/2026-07-15/C-3/plant-21/Color.png") == dict(plant=21, light="C-3", date="2026-07-15", batch="lettuce-run2")
    assert parse_path("0608 A1/plant-01/Color.png") == dict(plant=1, date="06-08", light="A-1")
    assert parse_path("0608_a2/x.png")["light"] == "A-2"
    assert parse_path("R3/L05/株03/Color.png")["light"] == "L05"          # zero-padded codes keep their spelling
    assert parse_path("photos/IMG_1234.png") == {} and "light" not in parse_path("p1/Color.png")
    one = [parse_path("run1/2026-06-08/A-1/plant-01/Color.png")]
    two = one + [parse_path("run1/2026-06-10/A-1/plant-01/Color.png")]
    three = two + [parse_path("run2/2026-07-15/A-1/plant-01/Color.png")]
    assert auto_scheme(one) == ["light"] and auto_scheme(two) == ["date", "light"] and auto_scheme(three) == ["batch", "date", "light"]
    assert [make_label(x, auto_scheme(three)) for x in three] == ["R1 0608 A-1", "R1 0610 A-1", "R2 0715 A-1"]
    assert make_label(parse_path("0602 notes/x.png"), ["light"]) is None  # a date alone never labels


def test_upload_with_instrument_naming_is_labelled_automatically():
    e = client.post("/api/exps", json={"name": "naming"}).json()
    eid = e["id"]
    small = (FIX / "lib_two_leaves.png").read_bytes()
    far = (FIX / "lib_far_piece.png").read_bytes()
    files = [("files", ("Color.png", small, "image/png")), ("files", ("Color.png", far, "image/png")),
             ("files", ("Color.png", (FIX / "s3_small_elongated.webp").read_bytes(), "image/webp"))]
    paths = ["A-1/2026-06-08_13-48-07/plant-01/Color.png", "B-2/2026-06-08_14-02-11/plant-07/Color.png", "misc/photo/Color.png"]
    up = client.post(f"/api/exps/{eid}/images", files=files, data={"paths": paths}).json()
    assert up[0]["meta"]["light"] == "A-1" and up[1]["meta"]["plant"] == 7 and up[0]["condition"] is None
    r = client.post(f"/api/exps/{eid}/autolabel", json={"apply": True}).json()
    assert r["n_matched"] == 2 and r["parts"] == ["light"] and r["dims"]["date"] == ["2026-06-08"]
    imgs = {i["relpath"]: i for i in client.get(f"/api/exps/{eid}").json()["images"]}
    assert imgs[paths[0]]["condition"] == "A-1" and imgs[paths[1]]["condition"] == "B-2" and imgs[paths[2]]["condition"] is None
    assert imgs[paths[0]]["condition_source"] == "auto"
    # a second date arrives → labels now carry the date, without a manual step
    client.post(f"/api/exps/{eid}/images", files=[("files", ("Color.png", (FIX / "s4_small_leaf_right.webp").read_bytes(), "image/webp"))],
                data={"paths": ["A-1/2026-06-10_13-50-00/plant-01/Color.png"]})
    # … but a condition a person chose by hand is kept
    client.post(f"/api/exps/{eid}/batch", json={"ids": [imgs[paths[1]]["id"]], "action": "assign", "condition": "mine"})
    r = client.post(f"/api/exps/{eid}/autolabel", json={"apply": True}).json()
    assert r["parts"] == ["date", "light"]
    conds = sorted(i["condition"] for i in client.get(f"/api/exps/{eid}").json()["images"] if i["condition"])
    assert conds == ["0608 A-1", "0610 A-1", "mine"], conds
    r = client.post(f"/api/exps/{eid}/autolabel", json={"scheme": "light", "apply": True, "only_unassigned": False}).json()
    conds = sorted(i["condition"] for i in client.get(f"/api/exps/{eid}").json()["images"] if i["condition"])
    assert conds == ["A-1", "A-1", "B-2"], conds                          # explicit overwrite relabels the hand-made one too
    xl = client.get(f"/api/exps/{eid}/export.xlsx")
    import pandas as pd
    pp = pd.read_excel(io.BytesIO(xl.content), sheet_name="per_plant")
    assert {"batch", "date", "light", "plant_no", "condition_from"} <= set(pp.columns)
    assert sorted(pp["light"].dropna()) == ["A-1", "A-1", "B-2"] and set(pp["plant_no"].dropna()) == {1, 7}


@pytest.fixture()
def tiny_library(tmp_path, monkeypatch):
    """Three plants in the database layout, with a database built by the real build script's schema."""
    import shutil, sqlite3
    import library
    lib = tmp_path / "lib"
    rows = [(11, "lettuce-run1", 1, "2026-06-08", "A-1", 1, "lib_two_leaves.png", 241, 141),
            (12, "lettuce-run1", 1, "2026-06-08", "B-2", 7, "lib_far_piece.png", 157, 136),
            (13, "lettuce-run1", 1, "2026-06-10", "A-1", 1, None, None, None),
            (14, "lettuce-run1", 1, "2026-06-10", "A-1", 2, "lib_far_piece.png", 157, 136)]      # stands in for a composite
    lib.mkdir()
    con = sqlite3.connect(lib / "greenhouse_color.sqlite")
    con.executescript("""CREATE TABLE plants(id INTEGER PRIMARY KEY, batch_code, batch_no, batch_name, light_code, date, captured_at,
        plant_number, has_color, rel_path, width_px, height_px, quality_status, mask_source, ndvi_mean, color_source);
        CREATE TABLE batches(batch_code, batch_no, crop, display_name, plants_per_light, first_date, last_date, n_records, n_color, n_dates, n_lights);
        CREATE TABLE info(key, value);
        INSERT INTO batches VALUES ('lettuce-run1', 1, 'lettuce', '萵苣第1批', 12, '2026-06-08', '2026-06-10', 4, 3, 2, 2);
        INSERT INTO info VALUES ('name', 'test library');""")
    for pid, b, bn, d, l, n, fx, w, h in rows:
        comp = pid == 14
        rel = f"{b}/{d}/{l}/plant-{n:02d}/{'Color_composite' if comp else 'Color'}.png" if fx else None
        if fx:
            (lib / "dataset" / rel).parent.mkdir(parents=True)
            shutil.copy(FIX / fx, lib / "dataset" / rel)
        con.execute("INSERT INTO plants VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (pid, b, bn, "萵苣第1批", l, d, d + " 13:48:07", n, int(bool(fx)), rel, w, h, "ok",
                     "sam31" if comp else "vegetation_fallback", 0.2, None if not fx else "composite" if comp else "instrument"))
    con.commit(); con.close()
    for k, v in dict(LIB=lib, DB=lib / "greenhouse_color.sqlite", FILES=lib / "dataset", CACHE=tmp_path / "thumbs").items():
        monkeypatch.setattr(library, k, v)
    return lib


def test_library_browse_and_import(tiny_library):
    ov = client.get("/api/library").json()
    assert ov["available"] and ov["n"] == 4 and ov["n_color"] == 3 and ov["n_composite"] == 1
    assert [d["n_composite"] for d in ov["batches"][0]["dates"]] == [0, 1]
    assert [d["date"] for d in ov["batches"][0]["dates"]] == ["2026-06-08", "2026-06-10"]
    q = client.get("/api/library/plants", params={"batch": "lettuce-run1", "dates": "2026-06-08"}).json()
    assert q["total"] == 2 and [r["light_code"] for r in q["rows"]] == ["A-1", "B-2"]
    assert client.get("/api/library/img/11", params={"size": 64}).headers["content-type"] == "image/png"
    assert client.get("/api/library/img/11", params={"size": 0}).content == (FIX / "lib_two_leaves.png").read_bytes()
    assert client.get("/api/library/img/13").status_code == 404           # record without a colour image
    ids = client.get("/api/library/ids", params={"batch": "lettuce-run1"}).json()
    assert ids == [11, 12, 14]                                            # only records that have a colour image
    eid = client.post("/api/exps", json={"name": "from library"}).json()["id"]
    r = client.post(f"/api/exps/{eid}/import_library", json={"ids": [11, 12, 13]}).json()
    assert [bool(x.get("skipped")) for x in r] == [False, False, True]
    assert r[0]["relpath"] == "lettuce-run1/2026-06-08/A-1/plant-01/Color.png" and r[0]["meta"]["library_id"] == 11
    again = client.post(f"/api/exps/{eid}/import_library", json={"ids": [11]}).json()
    assert again[0]["duplicate"] is True                                  # importing twice does not double-count
    lab = client.post(f"/api/exps/{eid}/autolabel", json={"apply": True}).json()
    assert sorted(x["new"] for x in lab["rows"]) == ["A-1", "B-2"]
    ev = client.get(f"/api/exps/{eid}/evaluate", params={"trait": "area"}).json()
    assert {p["condition"]: p["value"] for p in ev["points"]} == {"A-1": 4761, "B-2": 1375}


def test_dunnett_is_skipped_for_too_many_conditions():
    rng = np.random.default_rng(0)
    groups = {f"c{i:02d}": list(rng.normal(1, 0.1, 4)) for i in range(43)}
    r = compare(groups, "c00")
    assert "dunnett_skipped" in r["omnibus"] and all(x["p_dunnett"] is None for x in r["rows"])
    assert r["omnibus"]["anova"]["p"] is not None                          # the omnibus tests still run


def test_library_composite_image(tiny_library):
    """A record without Color.png on the source is served by its composite and stays marked as one."""
    import pandas as pd
    q = client.get("/api/library/plants", params={"batch": "lettuce-run1", "dates": "2026-06-10"}).json()
    assert [(r["id"], r["color_source"]) for r in q["rows"]] == [(13, None), (14, "composite")]
    eid = client.post("/api/exps", json={"name": "composite"}).json()["id"]
    r = client.post(f"/api/exps/{eid}/import_library", json={"ids": [11, 14]}).json()
    assert r[1]["relpath"] == "lettuce-run1/2026-06-10/A-1/plant-02/Color_composite.png"
    assert r[1]["filename"] == "Color_composite.png" and r[1]["meta"]["image_source"] == "composite"
    assert r[0]["meta"]["image_source"] == "instrument"
    lab = client.post(f"/api/exps/{eid}/autolabel", json={"apply": True}).json()
    assert sorted(x["new"] for x in lab["rows"]) == ["0608 A-1", "0610 A-1"]
    x = client.get(f"/api/exps/{eid}/export.xlsx", params={"trait": "area"})
    pp = pd.read_excel(io.BytesIO(x.content), sheet_name="per_plant")
    assert sorted(pp["image_source"]) == ["composite", "instrument"]
    ev = client.get(f"/api/exps/{eid}/evaluate", params={"trait": "hue"}).json()
    assert ev["n_composite"] == 1 and "色相" in ev["composite_note"]                 # colours of a composite are approximate
    assert "composite_note" not in client.get(f"/api/exps/{eid}/evaluate", params={"trait": "area"}).json()


def test_library_without_color_source_column(tiny_library):
    """A database built before composites existed still opens: every stored image counts as the instrument's."""
    import sqlite3
    con = sqlite3.connect(tiny_library / "greenhouse_color.sqlite")
    con.execute("ALTER TABLE plants DROP COLUMN color_source"); con.commit(); con.close()
    ov = client.get("/api/library").json()
    assert ov["n_color"] == 3 and ov["n_composite"] == 0
    q = client.get("/api/library/plants", params={"batch": "lettuce-run1"}).json()
    assert [r["color_source"] for r in q["rows"]] == ["instrument", "instrument", None, "instrument"]


# ---------------- scale calibration from a ruler photo (v0.6) ----------------
def ruler_image(w=1600, h=1200, px_per_cm=40.0, mode="RGB"):
    """A synthetic ruler photo: one horizontal and one vertical ruler, a tick every cm (every 5th longer)."""
    from PIL import Image, ImageDraw
    im = Image.new("L", (w, h), 200)
    d = ImageDraw.Draw(im)
    d.rectangle([80, 560, w - 80, 640], fill=240)
    d.rectangle([760, 60, 840, h - 60], fill=240)
    for k in range(int((w - 200) / px_per_cm) + 1):
        x = round(100 + k * px_per_cm)
        d.line([x, 560, x, 600 if k % 5 else 620], fill=0, width=1)
    for k in range(int((h - 200) / px_per_cm) + 1):
        y = round(100 + k * px_per_cm)
        d.line([760, y, 800 if k % 5 else 820, y], fill=0, width=1)
    if mode == "I;16":
        return Image.fromarray((np.asarray(im).astype(np.uint16) * 20))      # dark 16-bit frame, like an instrument band
    return im.convert(mode)


def png_bytes(im, fmt="PNG", **kw):
    b = io.BytesIO()
    im.save(b, format=fmt, **kw)
    return b.getvalue()


def new_calib(name="溫室相機 test", im=None, filename="ruler.png", data=None):
    data = data if data is not None else png_bytes(im or ruler_image())
    return client.post("/api/calibs", files={"file": (filename, data, "image/png")}, data={"name": name})


H20 = dict(x1=100, y1=600, x2=900, y2=600, length_cm=20)        # 800 px across 20 cm, horizontal
V20 = dict(x1=800, y1=100, x2=800, y2=900, length_cm=20)        # 800 px across 20 cm, vertical


def test_calibration_from_ruler_segments():
    r = new_calib()
    assert r.status_code == 200, r.text
    c = r.json()
    assert c["image"]["width"] == 1600 and c["image"]["height"] == 1200 and c["px_per_cm"] is None
    img = client.get(f"/api/calibs/{c['id']}/image")
    assert img.status_code == 200 and img.headers["content-type"] == "image/jpeg"
    # one segment: 40 px/cm, and a reminder that one segment cannot show distortion
    c = client.patch(f"/api/calibs/{c['id']}", json={"segments": [H20]}).json()
    assert c["px_per_cm"] == 40.0 and c["spread_pct"] is None and any("只量了一段" in w for w in c["warnings"])
    # two directions + a diagonal (300, 400, 500 triangle = 12.5 cm): still 40, spread 0, no warning
    diag = dict(x1=100, y1=100, x2=400, y2=500, length_cm=12.5)
    c = client.patch(f"/api/calibs/{c['id']}", json={"segments": [H20, V20, diag]}).json()
    assert c["px_per_cm"] == 40.0 and c["n_segments"] == 3 and c["spread_pct"] == 0 and c["warnings"] == []
    assert [s["px"] for s in c["segments"]] == [800.0, 800.0, 500.0]
    # a segment that disagrees (820 px for 20 cm = 41 px/cm): length-weighted mean, spread reported and warned
    off = dict(V20, y2=920)
    c = client.patch(f"/api/calibs/{c['id']}", json={"segments": [H20, off]}).json()
    assert c["px_per_cm"] == 40.5 and c["spread_pct"] == pytest.approx(100 / 40.5, abs=0.01)
    assert any("各段相差" in w for w in c["warnings"])
    # a very short segment is accepted but warned about
    c = client.patch(f"/api/calibs/{c['id']}", json={"segments": [H20, dict(x1=100, y1=600, x2=140, y2=600, length_cm=1)]}).json()
    assert c["px_per_cm"] == 40.0 and any("不到 50 像素" in w for w in c["warnings"])
    # camera distance -> how much a raised leaf is overestimated: 50 / (50 - 5) = 1.111
    c = client.patch(f"/api/calibs/{c['id']}", json={"camera_distance_cm": 50, "name": "溫室相機 A"}).json()
    b5 = {b["height_cm"]: b for b in c["height_bias"]}[5]
    assert c["name"] == "溫室相機 A" and b5["length_pct"] == 11.1 and b5["area_pct"] == 23.5 and c["n_segments"] == 2
    assert client.patch(f"/api/calibs/{c['id']}", json={"camera_distance_cm": None}).json()["height_bias"] == []
    listed = client.get("/api/calibs").json()
    assert c["id"] in [x["id"] for x in listed["calibs"]] and "px_per_cm" in listed["formulas"]


def test_calibration_rejects_bad_input():
    assert new_calib(filename="notes.txt", data=b"hello").status_code == 400
    assert new_calib(filename="broken.png", data=b"not a png").status_code == 400
    assert new_calib(name="  ").status_code == 400
    cid = new_calib().json()["id"]
    for bad in (dict(H20, length_cm=0), dict(H20, length_cm=-5), dict(H20, x2=100, y2=600), dict(H20, x2=5000)):
        r = client.patch(f"/api/calibs/{cid}", json={"segments": [bad]})
        assert r.status_code == 400, bad
    assert client.get(f"/api/calibs/{cid}").json()["px_per_cm"] is None            # nothing was saved by the rejected calls
    assert client.patch(f"/api/calibs/{cid}", json={"camera_distance_cm": -1}).status_code == 400
    assert client.get("/api/calibs/nope").status_code == 404 and client.get("/api/calibs/../x/image").status_code == 404
    # a profile with no measured segment cannot be used by an experiment
    e = client.post("/api/exps", json={"name": "no scale yet"}).json()
    assert client.patch(f"/api/exps/{e['id']}", json={"calibration_id": cid}).status_code == 400
    assert client.patch(f"/api/exps/{e['id']}", json={"calibration_id": "nope"}).status_code == 404
    assert client.patch(f"/api/exps/{e['id']}", json={"px_per_cm": -3}).status_code == 400
    assert client.get(f"/api/exps/{e['id']}").json()["exp"]["px_per_cm"] is None


def test_calibration_image_formats():
    from PIL import Image
    # 16-bit grey frame (instrument band): stored as it is, shown stretched to 8 bit at the same size
    dark = ruler_image(mode="I;16")
    c = new_calib(name="16bit", data=png_bytes(dark)).json()
    assert c["image"]["stretched_for_display"] and (c["image"]["width"], c["image"]["height"]) == (1600, 1200)
    view = Image.open(io.BytesIO(client.get(f"/api/calibs/{c['id']}/image").content))
    assert view.size == (1600, 1200) and np.asarray(view).max() > 200 and np.asarray(view).min() < 40
    # a phone photo stored sideways (EXIF orientation 6): the pixel grid is the rotated one, as for the plant photos
    ex = Image.Exif(); ex[0x0112] = 6
    c = new_calib(name="rotated", filename="ruler.jpg", data=png_bytes(ruler_image(), "JPEG", exif=ex)).json()
    assert (c["image"]["width"], c["image"]["height"]) == (1200, 1600)
    # transparent PNG is flattened for display
    c = new_calib(name="rgba", data=png_bytes(ruler_image(mode="RGBA"))).json()
    assert Image.open(io.BytesIO(client.get(f"/api/calibs/{c['id']}/image").content)).mode == "RGB"


def test_experiment_uses_a_calibration_snapshot(exp):
    import pandas as pd
    eid, up = exp
    before = client.get(f"/api/exps/{eid}").json()["exp"]
    cid = new_calib(name="snapshot test").json()["id"]
    client.patch(f"/api/calibs/{cid}", json={"segments": [H20, V20], "camera_distance_cm": 50})
    e = client.patch(f"/api/exps/{eid}", json={"calibration_id": cid}).json()
    assert e["px_per_cm"] == 40.0 and e["scale"]["source"] == "calibration" and e["scale"]["name"] == "snapshot test"
    assert e["control"] == before["control"] and e["name"] == before["name"]         # setting the scale touches nothing else
    assert client.get(f"/api/exps/{eid}").json()["scale_status"] == {"state": "current"}
    assert [u["id"] for u in client.get(f"/api/calibs/{cid}").json()["used_by"]] == [eid]
    area = rec(eid, up["s3_small_elongated.webp"]["id"])["traits"]["area"]
    ev = client.get(f"/api/exps/{eid}/evaluate", params={"trait": "area_cm2"}).json()
    got = {p["filename"]: p["value"] for p in ev["points"]}["s3_small_elongated.webp"]
    assert got == pytest.approx(area / 1600, abs=1e-3)
    book = pd.read_excel(io.BytesIO(client.get(f"/api/exps/{eid}/export.xlsx").content), sheet_name=None)
    par = dict(zip(book["parameters"]["item"], book["parameters"]["value"]))
    assert par["exp:px_per_cm"] == "40.0" and par["scale:name"] == "snapshot test" and par["scale:n_segments"] == "2"
    units = book["README"].set_index("item").loc["單位 units", "text"]
    assert "snapshot test" in units and "40.0 px/cm" in units and "11.1%" in units
    assert {"area_cm2", "hull_area_cm2", "perimeter_cm", "width_cm", "height_cm"} <= set(book["per_plant"])
    assert (book["how_measured"]["column"] == "比例尺 px_per_cm").any()
    # the profile is re-measured: the experiment keeps its numbers and is told the profile changed
    client.patch(f"/api/calibs/{cid}", json={"segments": [dict(H20, x2=920)]})
    g = client.get(f"/api/exps/{eid}").json()
    assert g["exp"]["px_per_cm"] == 40.0 and g["scale_status"] == {"state": "changed", "px_per_cm": 41.0}
    # the profile is deleted: same again
    assert client.delete(f"/api/calibs/{cid}").status_code == 200 and client.get(f"/api/calibs/{cid}").status_code == 404
    g = client.get(f"/api/exps/{eid}").json()
    assert g["exp"]["px_per_cm"] == 40.0 and g["scale_status"] == {"state": "deleted"}
    # typed by hand, then cleared with null (before v0.6 a scale could not be cleared)
    e = client.patch(f"/api/exps/{eid}", json={"px_per_cm": 25}).json()
    assert e["px_per_cm"] == 25 and e["scale"]["source"] == "manual"
    e = client.patch(f"/api/exps/{eid}", json={"px_per_cm": None}).json()
    assert e["px_per_cm"] is None and e["scale"] is None
    pp = pd.read_excel(io.BytesIO(client.get(f"/api/exps/{eid}/export.xlsx").content), sheet_name="per_plant")
    assert not [c for c in pp.columns if c.endswith("_cm") or c.endswith("_cm2")]
    assert client.get(f"/api/exps/{eid}/evaluate", params={"trait": "area_cm2"}).json()["points"] == []


def test_experiment_from_before_v06_is_read_in_cm():
    import json, store
    e = client.post("/api/exps", json={"name": "old one"}).json()
    f = store.exp_dir(e["id"]) / "exp.json"
    old = json.loads(f.read_text())
    old.pop("px_per_cm"); old.pop("scale"); old["px_per_mm"] = 3.94
    f.write_text(json.dumps(old))
    got = client.get(f"/api/exps/{e['id']}").json()["exp"]
    assert got["px_per_cm"] == 39.4 and got["scale"]["source"] == "manual" and "px_per_mm" not in got
    assert [x for x in client.get("/api/exps").json() if x["id"] == e["id"]][0]["px_per_cm"] == 39.4


# ---------------- v0.7: frame mode (one photo, several plants) ----------------
GREEN = (60, 200, 90)          # BGR


def synthetic_frame():
    """1200 x 900, black. Six green plants in two rows; 2 and 3 touch through a leaf of plant 2; plant 4 runs out of
    the photo on the left; plant 6 has a leaf 14 px away from it; a 500 px green speck lies far from every plant."""
    import cv2
    img = np.zeros((900, 1200, 3), np.uint8)
    centres = [(200, 225), (560, 225), (1000, 225), (60, 675), (600, 675), (1000, 675)]
    for c in centres:
        cv2.circle(img, c, 110, GREEN, -1)
    cv2.ellipse(img, (760, 225), (150, 30), 0, 0, 360, GREEN, -1)          # leaf of plant 2 reaching plant 3
    cv2.rectangle(img, (1124, 640), (1170, 700), GREEN, -1)                # loose leaf of plant 6 (gap 14 px)
    cv2.rectangle(img, (300, 440), (324, 460), GREEN, -1)                  # speck, 525 px, > gap_px from all plants
    return img, centres


def frame_png(img):
    import cv2
    return cv2.imencode(".png", img)[1].tobytes()


@pytest.fixture(scope="module")
def frame_exp():
    img, centres = synthetic_frame()
    e = client.post("/api/exps", json={"name": "frame test"}).json()
    up = client.post(f"/api/exps/{e['id']}/frames", files=[("files", ("tray_photo.png", frame_png(img), "image/png"))]).json()
    assert len(up) == 1 and up[0]["id"] == "f0001" and not up[0]["duplicate"]
    return e["id"], up[0]["id"], img, centres


def test_frame_auto_seeds_and_plant_count(frame_exp):
    eid, fid, img, centres = frame_exp
    f = client.get(f"/api/exps/{eid}/frames/{fid}").json()
    assert f["size"] == [1200, 900] and f["meta"]["source"] == "name" and f["meta"]["light"] is None
    # 2 and 3 are one blob (a leaf of 2 reaches 3). Since v0.12 the count comes from the peaks of the smoothed canopy,
    # so both are found without being told the number (before: one seed per blob = 5, one short).
    assert len(f["seeds"]) == 6 and f["summary"]["plants"] == [1, 2, 3, 4, 5, 6]
    for s_, (cx, cy) in zip(f["seeds"], centres):
        assert abs(s_["x"] - max(cx, 50)) < 40 and abs(s_["y"] - cy) < 40, (s_, cx, cy)
    f = client.patch(f"/api/exps/{eid}/frames/{fid}", json={"params": {"n_plants": 6}, "auto": True}).json()
    plants = {p["plant"]: p for p in f["result"]["plants"]}
    assert sorted(plants) == [1, 2, 3, 4, 5, 6]
    for k, (cx, cy) in enumerate(centres, 1):                       # reading order = the order they were drawn in
        assert abs(plants[k]["cx"] - max(cx, 55)) < 90 and abs(plants[k]["cy"] - cy) < 40, (k, plants[k])
    assert plants[4]["touches"] == ["left"] and all(not plants[k]["touches"] for k in (1, 2, 3, 5, 6))
    assert plants[6]["pieces"] == 2                                   # the loose leaf joined plant 6
    assert [c["plants"] for c in f["result"]["contacts"]] == [[2, 3]]
    assert f["result"]["unassigned_px"] == 21 * 25                    # the far speck belongs to nobody
    assert sum(p["area"] for p in plants.values()) + f["result"]["unassigned_px"] == f["result"]["plant_px"]
    assert client.get(f"/api/exps/{eid}/frames/{fid}/overlay.jpg").status_code == 200


def test_frame_cut_keeps_every_pixel_at_native_size(frame_exp):
    import cv2
    eid, fid, img, _ = frame_exp
    f = client.post(f"/api/exps/{eid}/frames/{fid}/cut").json()
    cuts = {c["plant"]: c for c in f["cut_images"]}
    assert sorted(cuts) == [1, 2, 3, 4, 5, 6] and not f["summary"]["cut"]["stale"]
    areas = {p["plant"]: p["area"] for p in f["result"]["plants"]}
    for k, c in cuts.items():
        r = rec(eid, c["id"])
        m = r["meta"]
        assert m["image_source"] == "frame_cut" and m["frame_id"] == fid and m["plant"] == k
        raw = client.get(f"/api/exps/{eid}/images/{c['id']}/original").content
        cut = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_UNCHANGED)
        x, y, w, h = m["frame_bbox"]
        assert cut.shape == (h, w, 4)
        ys, xs = np.nonzero(cut[..., 3])
        assert len(ys) == areas[k]
        assert (cut[ys, xs, :3] == img[ys + y, xs + x]).all()         # same pixels, same grid: nothing was resampled
        assert ys.min() == 30 and xs.min() == 30 and ys.max() == h - 31 and xs.max() == w - 31      # 30 px margin
        assert r["used_params"]["trust_mask"] is True and r["traits"]["area"] == areas[k]           # all of it is measured
        assert r["flags"] == {4: ["cut_by_frame"], 2: ["touches_neighbour"], 3: ["touches_neighbour"]}.get(k, [])
        assert r["status"] == ("check" if k in (2, 3, 4) else "ok")
        assert all(x["included"] for x in r["regions"])
    assert rec(eid, cuts[2]["id"])["meta"]["frame_contacts"] == [3]
    assert len(client.get(f"/api/exps/{eid}").json()["images"]) == 6


def test_frame_light_numbers_and_recut_replace(frame_exp):
    eid, fid, _, _ = frame_exp
    old = {c["id"] for c in client.get(f"/api/exps/{eid}/frames/{fid}").json()["cut_images"]}
    f = client.patch(f"/api/exps/{eid}/frames/{fid}", json={"meta": {"light": "A-1", "batch": "lettuce-run9", "date": "2026-06-26", "start_number": 7}}).json()
    assert sorted({s["plant"] for s in f["seeds"]}) == [7, 8, 9, 10, 11, 12] and f["summary"]["cut"]["stale"]
    f = client.post(f"/api/exps/{eid}/frames/{fid}/cut").json()
    new = {c["plant"]: c for c in f["cut_images"]}
    assert sorted(new) == [7, 8, 9, 10, 11, 12] and not ({c["id"] for c in new.values()} & old)
    imgs = client.get(f"/api/exps/{eid}").json()["images"]
    assert len(imgs) == 6                                            # the earlier cut-outs were replaced, not kept
    assert {i["condition"] for i in imgs} == {"A-1"} and {i["condition_source"] for i in imgs} == {"auto"}
    assert new[7]["relpath"] == "lettuce-run9/2026-06-26/A-1/plant-07/tray_photo__plant-07.png"
    # Excel: where each plant was cut from, and the frame's seeds and parameters
    import pandas as pd
    x = client.get(f"/api/exps/{eid}/export.xlsx")
    assert x.status_code == 200
    sheets = pd.read_excel(io.BytesIO(x.content), sheet_name=None)
    pp = sheets["per_plant"]
    assert set(pp["image_source"]) == {"frame_cut"} and set(pp["frame_file"]) == {"tray_photo.png"} and sorted(pp["plant_no"]) == [7, 8, 9, 10, 11, 12]
    assert sorted(pp["touches_plants"].dropna().astype(int)) == [8, 9] and pp["area_is_lower_bound"].sum() == 1
    fr = sheets["frames"]
    assert len(fr) == 1 and fr["meta_light"][0] == "A-1" and bool(fr["cut_is_current"][0]) and "threshold" in fr["params"][0]
    assert any(str(v).startswith("frame:") for v in sheets["segmentation"].iloc[:, 0])
    # same photo again = the same frame, not a second one
    up = client.post(f"/api/exps/{eid}/frames", files=[("files", ("copy.png", frame_png(synthetic_frame()[0]), "image/png"))]).json()
    assert up[0]["duplicate"] and up[0]["id"] == fid


def test_frame_extra_seed_ignore_seed_and_renumber(frame_exp):
    eid, fid, _, _ = frame_exp
    f = client.get(f"/api/exps/{eid}/frames/{fid}").json()
    seeds = f["seeds"]
    a8 = next(p["area"] for p in f["result"]["plants"] if p["plant"] == 8)
    a9 = next(p["area"] for p in f["result"]["plants"] if p["plant"] == 9)
    # a second seed of plant 9 on the leaf between 8 and 9 moves most of that leaf to plant 9; a seed "0" claims the speck
    f = client.patch(f"/api/exps/{eid}/frames/{fid}", json={"seeds": seeds + [dict(x=700, y=225, plant=9), dict(x=312, y=450, plant=0)]}).json()
    by = {p["plant"]: p["area"] for p in f["result"]["plants"]}
    assert by[9] > a9 + 2000 and by[8] < a8 - 2000 and by[8] + by[9] == a8 + a9
    assert f["result"]["unassigned_px"] == 0 and f["result"]["ignored_px"] == 525 and not f["seeds_auto"]
    # reading order again from 1
    f = client.patch(f"/api/exps/{eid}/frames/{fid}", json={"meta": {"start_number": 1}, "renumber": True}).json()
    assert sorted({s["plant"] for s in f["seeds"]}) == [0, 1, 2, 3, 4, 5, 6]
    assert sum(1 for s in f["seeds"] if s["plant"] == 3) == 2
    # a seed on bare background, far from any plant, is reported and gets nothing
    f = client.patch(f"/api/exps/{eid}/frames/{fid}", json={"seeds": f["seeds"] + [dict(x=600, y=450, plant=20)]}).json()
    assert f["result"]["seeds_off_plant"] == [len(f["seeds"]) - 1]
    assert next(p for p in f["result"]["plants"] if p["plant"] == 20)["area"] == 0


def test_frame_rejects_bad_input_and_deletes(frame_exp):
    eid, fid, _, _ = frame_exp
    for bad in ({"seeds": [dict(x=5000, y=10, plant=1)]}, {"seeds": [dict(x=10, y=10, plant=999)]}, {"seeds": [dict(x=10)]},
                {"params": {"threshold": 400}}, {"meta": {"start_number": 0}}, {"meta": {"light": "../x"}}):
        assert client.patch(f"/api/exps/{eid}/frames/{fid}", json=bad).status_code == 400, bad
    assert client.patch(f"/api/exps/{eid}/frames/nope", json={}).status_code == 404
    up = client.post(f"/api/exps/{eid}/frames", files=[("files", ("notes.txt", b"x", "text/plain")), ("files", ("bad.png", b"x", "image/png"))]).json()
    assert [bool(u.get("skipped")) for u in up] == [True, True]
    black = client.post(f"/api/exps/{eid}/frames", files=[("files", ("black.png", frame_png(np.zeros((300, 400, 3), np.uint8)), "image/png"))]).json()[0]
    assert black["plants"] == [] and client.post(f"/api/exps/{eid}/frames/{black['id']}/cut").status_code == 400
    assert client.delete(f"/api/exps/{eid}/frames/{black['id']}").status_code == 200
    n = len(client.get(f"/api/exps/{eid}").json()["images"])
    assert client.delete(f"/api/exps/{eid}/frames/{fid}?images=true").status_code == 200
    assert client.get(f"/api/exps/{eid}/frames").json() == [] and len(client.get(f"/api/exps/{eid}").json()["images"]) == n - 6


RAW = Path("/home/claude/data/greenhouse_rawframes_20261126/frames/0626_lettuce_13_A/2026-06-26_12-41-00__Color.png")


@pytest.mark.skipif(not RAW.exists() or not appmod.library.available(), reason="raw frame / lab database not on this host")
def test_frame_real_photo_matches_database_time():
    """A real instrument frame: the capture time in the file name finds the light and plant numbers in the lab database,
    and six whole plants come out (the instrument's own grid crops cut plant 1's lower leaves off at y = 880)."""
    e = client.post("/api/exps", json={"name": "real frame"}).json()
    up = client.post(f"/api/exps/{e['id']}/frames", files=[("files", (RAW.name, RAW.read_bytes(), "image/png"))],
                     data={"paths": f"0626_lettuce_13_A/{RAW.name}"}).json()[0]
    f = client.get(f"/api/exps/{e['id']}/frames/{up['id']}").json()
    assert f["meta"] == dict(batch="lettuce-run1", date="2026-06-26", time="12:41:00", light="A-2", start_number=1, n_expected=6, source="database", order="row_lr_tb")
    plants = {p["plant"]: p for p in f["result"]["plants"]}
    assert sorted(plants) == [1, 2, 3, 4, 5, 6] and all(300_000 < p["area"] < 420_000 for p in plants.values())
    x, y, w, h = plants[1]["bbox"]
    assert y + h > 950                                   # the whole plant, beyond the instrument's cell border
    assert plants[4]["touches"] == ["left"]
    assert f["result"]["unassigned_px"] < 0.005 * f["result"]["plant_px"]


def test_frame_manual_region_and_zip_of_cutouts():
    """v0.8: a hand-drawn polygon overrides the automatic split; the cut-outs can be downloaded as files."""
    import cv2, zipfile, csv
    img, _ = synthetic_frame()
    e = client.post("/api/exps", json={"name": "frame regions"}).json()["id"]
    fid = client.post(f"/api/exps/{e}/frames", files=[("files", ("2031-01-02_03-04-05__Color.png", frame_png(img), "image/png"))]).json()[0]["id"]
    assert client.get(f"/api/exps/{e}/cutouts.zip").status_code == 404                  # nothing cut yet
    f = client.patch(f"/api/exps/{e}/frames/{fid}", json={"params": {"n_plants": 6}, "auto": True,
                                                         "meta": {"light": "B-3", "batch": "lettuce-run9"}}).json()
    assert f["meta"]["date"] == "2031-01-02" and f["meta"]["time"] == "03:04:05"
    a = {p["plant"]: p["area"] for p in f["result"]["plants"]}
    # the whole leaf between plants 2 and 3 (x 670..910, y 195..255) is declared plant 3 by hand; the speck is declared "no plant"
    leaf = [[671, 150], [1200 - 1, 150], [1200 - 1, 300], [671, 300]]
    f = client.patch(f"/api/exps/{e}/frames/{fid}", json={"regions": [dict(plant=3, points=leaf), dict(plant=0, points=[[290, 430], [335, 430], [335, 470], [290, 470]])]}).json()
    b = {p["plant"]: p["area"] for p in f["result"]["plants"]}
    lab = cv2.imread(str(appmod.frames.path(e, fid, "labels.png")), cv2.IMREAD_UNCHANGED)
    green = img[..., 1] > 100
    assert (lab[150:301, 671:][green[150:301, 671:]] == 3).all()                        # every plant pixel inside the polygon
    assert b[2] < a[2] and b[3] > a[3] and b[2] + b[3] == a[2] + a[3] and all(b[k] == a[k] for k in (1, 4, 5, 6))
    assert f["result"]["unassigned_px"] == 0 and f["result"]["ignored_px"] == 525 and len(f["regions"]) == 2
    assert [c["plants"] for c in f["result"]["contacts"]] == [[2, 3]]                   # still neighbours: the border is now the drawn line
    # new seeds do not undo a hand-drawn region
    f = client.patch(f"/api/exps/{e}/frames/{fid}", json={"auto": True}).json()
    assert {p["plant"]: p["area"] for p in f["result"]["plants"]} == b
    for bad in ([dict(plant=1, points=[[1, 1], [2, 2]])], [dict(plant=999, points=leaf)], [dict(points=leaf)]):
        assert client.patch(f"/api/exps/{e}/frames/{fid}", json={"regions": bad}).status_code == 400
    # cut, then download
    f = client.post(f"/api/exps/{e}/frames/{fid}/cut").json()
    z = client.get(f"/api/exps/{e}/cutouts.zip")
    assert z.status_code == 200 and z.headers["content-type"] == "application/zip"
    zf = zipfile.ZipFile(io.BytesIO(z.content))
    pngs = sorted(n for n in zf.namelist() if n.endswith(".png"))
    assert pngs == [f"lettuce-run9/2031-01-02/B-3/lettuce-run9_2031-01-02_B-3_plant-{k:02d}.png" for k in range(1, 7)]
    rows = list(csv.DictReader(io.StringIO(zf.read("manifest.csv").decode("utf-8-sig"))))
    assert [r["file"] for r in rows] == pngs and "原尺寸" in zf.read("README.txt").decode()
    for r in rows:                                                                       # the file is the cut-out itself, at native size
        cut = cv2.imdecode(np.frombuffer(zf.read(r["file"]), np.uint8), cv2.IMREAD_UNCHANGED)
        x, y = int(r["frame_x"]), int(r["frame_y"])
        assert cut.shape == (int(r["height_px"]), int(r["width_px"]), 4)
        ys, xs = np.nonzero(cut[..., 3])
        assert len(ys) == b[int(r["plant"])] == int(float(r["area_px"])) and (cut[ys, xs, :3] == img[ys + y, xs + x]).all()
    assert rows[3]["runs_out_of_photo"] == "left" and rows[1]["touches_plants"] == "3" and rows[0]["area_cm2"] == ""
    one = zipfile.ZipFile(io.BytesIO(client.get(f"/api/exps/{e}/cutouts.zip?frame={fid}").content))
    assert len([n for n in one.namelist() if n.endswith(".png")]) == 6
    assert client.get(f"/api/exps/{e}/cutouts.zip?frame=f9999").status_code == 404
    assert not list(appmod.store.exp_dir(e).glob("cutouts_*.zip"))                      # the temporary file is removed after sending


def test_delete_images_and_experiment_go_to_trash():
    """v0.9: deleting is a move to a trash folder, logged, and shown in the Excel file."""
    import pandas as pd
    img, _ = synthetic_frame()
    e = client.post("/api/exps", json={"name": "to delete"}).json()["id"]
    fid = client.post(f"/api/exps/{e}/frames", files=[("files", ("d.png", frame_png(img), "image/png"))]).json()[0]["id"]
    client.patch(f"/api/exps/{e}/frames/{fid}", json={"params": {"n_plants": 6}, "auto": True, "meta": {"light": "C-1"}})
    cut = {c["plant"]: c["id"] for c in client.post(f"/api/exps/{e}/frames/{fid}/cut").json()["cut_images"]}
    d = appmod.store.exp_dir(e)
    r = client.post(f"/api/exps/{e}/batch", json={"ids": [cut[5], cut[6], "nope"], "action": "delete"}).json()
    assert [x.get("deleted", x.get("error")) for x in r] == [True, True, "not found"]
    assert len(client.get(f"/api/exps/{e}").json()["images"]) == 4 and client.get(f"/api/exps/{e}/images/{cut[5]}").status_code == 404
    assert not list((d / "images").glob(f"{cut[5]}.*")) and (d / "trash" / f"{cut[5]}.orig.png").exists()      # moved, not erased
    f = client.get(f"/api/exps/{e}/frames/{fid}").json()
    assert f["summary"]["cut"]["n"] == 4 and sorted(c["plant"] for c in f["cut_images"]) == [1, 2, 3, 4]
    x = pd.read_excel(io.BytesIO(client.get(f"/api/exps/{e}/export.xlsx").content), sheet_name=None)
    assert sorted(x["deleted"]["image_id"]) == sorted([cut[5], cut[6]]) and len(x["per_plant"]) == 4
    assert next(v for v in client.get("/api/exps").json() if v["id"] == e)["n_frames"] == 1
    # the same cut-outs can come back by cutting the frame again
    assert len(client.post(f"/api/exps/{e}/frames/{fid}/cut").json()["cut_images"]) == 6
    # whole experiment
    out = client.delete(f"/api/exps/{e}").json()
    assert out["ok"] and Path(out["moved_to"]).is_dir() and (Path(out["moved_to"]) / "exp.json").exists() and not d.exists()
    assert client.get(f"/api/exps/{e}").status_code == 404 and e not in [v["id"] for v in client.get("/api/exps").json()]
    assert client.delete(f"/api/exps/{e}").status_code == 404


def test_numbering_orders():
    """v0.10: 2 rows x 3 columns, slightly off-grid. Expected = the number each position gets, written as the photo looks."""
    from seg_frame import reading_order, ORDERS
    pos = [(100, 100), (410, 90), (700, 110), (95, 400), (400, 410), (705, 395)]       # top row left..right, bottom row left..right
    want = {"row_lr_tb": [1, 2, 3, 4, 5, 6], "row_rl_tb": [3, 2, 1, 6, 5, 4], "row_lr_bt": [4, 5, 6, 1, 2, 3], "row_rl_bt": [6, 5, 4, 3, 2, 1],
            "col_tb_lr": [1, 3, 5, 2, 4, 6], "col_tb_rl": [5, 3, 1, 6, 4, 2], "col_bt_lr": [2, 4, 6, 1, 3, 5], "col_bt_rl": [6, 4, 2, 5, 3, 1]}
    assert set(want) == set(ORDERS)
    for order, numbers in want.items():
        got = [0] * 6
        for rank, i in enumerate(reading_order(pos, order), 1):
            got[i] = rank
        assert got == numbers, (order, got)
        assert ORDERS[order].split("（")[1].startswith(" ".join(map(str, numbers[:3])) + " / " + " ".join(map(str, numbers[3:]))), order   # the label shows the same picture


def test_frame_layout_hold_and_overview():
    """v0.10: one arrangement for the whole experiment, a 'do not cut yet' mark, small overview pictures, the label map."""
    import cv2
    img, centres = synthetic_frame()
    e = client.post("/api/exps", json={"name": "layout"}).json()["id"]
    up = lambda name, im: client.post(f"/api/exps/{e}/frames", files=[("files", (name, frame_png(im), "image/png"))]).json()[0]["id"]
    f1 = up("a.png", img)
    f2 = up("b.png", img[:, ::-1].copy())                              # mirrored: another photo with the same plants
    assert client.get(f"/api/exps/{e}/frames/layout").json()["layout"] == dict(n_plants=0, order="row_lr_tb")
    # a person moves a seed on f2: its seeds are no longer automatic
    s2 = client.get(f"/api/exps/{e}/frames/{f2}").json()["seeds"]
    s2[0]["x"] += 5
    client.patch(f"/api/exps/{e}/frames/{f2}", json={"seeds": s2})
    r = client.post(f"/api/exps/{e}/frames/layout", json={"n_plants": 6, "order": "col_tb_lr", "apply": "uncut"}).json()
    assert r["layout"] == dict(n_plants=6, order="col_tb_lr") and len(r["changed"]) == 2
    a = client.get(f"/api/exps/{e}/frames/{f1}").json()
    by = {p["plant"]: (p["cx"], p["cy"]) for p in a["result"]["plants"]}
    assert len(by) == 6 and a["seeds_auto"] and a["meta"]["order"] == "col_tb_lr" and a["used_params"]["n_plants"] == 6
    assert by[1][1] < 450 < by[2][1] and abs(by[1][0] - by[2][0]) < 150 and by[1][0] < by[3][0] < by[5][0]      # 1 above 2 in the left column, then to the right
    b = client.get(f"/api/exps/{e}/frames/{f2}").json()                 # edited frame: same seeds (5 of them), only renumbered
    assert not b["seeds_auto"] and sorted((s["x"], s["y"]) for s in b["seeds"]) == sorted((s["x"], s["y"]) for s in s2) and b["meta"]["order"] == "col_tb_lr"
    # one photo can use another order; a later upload starts with the experiment's arrangement
    c = client.patch(f"/api/exps/{e}/frames/{f1}", json={"meta": {"order": "row_rl_bt"}}).json()
    top_right = min(c["result"]["plants"], key=lambda p: (p["cy"] > 450, -p["cx"]))
    assert c["meta"]["order"] == "row_rl_bt" and top_right["plant"] == 4 and c["seeds_auto"] is True      # only the numbers changed, the seeds are still the automatic ones
    assert client.patch(f"/api/exps/{e}/frames/{f1}", json={"meta": {"order": "zigzag"}}).status_code == 400
    assert client.post(f"/api/exps/{e}/frames/layout", json={"order": "zigzag"}).status_code == 400
    f3 = up("c.png", np.flipud(img).copy())
    d = client.get(f"/api/exps/{e}/frames/{f3}").json()
    assert d["meta"]["order"] == "col_tb_lr" and d["used_params"]["n_plants"] == 6 and len(d["result"]["plants"]) == 6
    # hold: nothing is recomputed, the list shows it, cutting clears it
    rev = d["rev"]
    h = client.patch(f"/api/exps/{e}/frames/{f3}", json={"hold": True}).json()
    assert h["hold"] is True and h["rev"] == rev
    assert {x["id"]: x["hold"] for x in client.get(f"/api/exps/{e}/frames").json()} == {f1: False, f2: False, f3: True}
    assert client.post(f"/api/exps/{e}/frames/{f3}/cut").json()["hold"] is False
    # 'uncut' leaves the frame that is already cut alone; 'all' takes it too
    assert len(client.post(f"/api/exps/{e}/frames/layout", json={"n_plants": 6, "order": "row_lr_tb", "apply": "uncut"}).json()["changed"]) == 2
    assert not client.get(f"/api/exps/{e}/frames/{f3}").json()["summary"]["cut"]["stale"]
    assert len(client.post(f"/api/exps/{e}/frames/layout", json={"n_plants": 6, "order": "row_lr_tb", "apply": "all"}).json()["changed"]) == 3
    # overview picture and label map
    t = client.get(f"/api/exps/{e}/frames/{f1}/thumb.jpg")
    th = cv2.imdecode(np.frombuffer(t.content, np.uint8), cv2.IMREAD_COLOR)
    assert t.status_code == 200 and th.shape[1] == 520 and th.shape[0] == 390
    lab = cv2.imdecode(np.frombuffer(client.get(f"/api/exps/{e}/frames/{f1}/labels.png").content, np.uint8), cv2.IMREAD_UNCHANGED)
    areas = {p["plant"]: p["area"] for p in client.get(f"/api/exps/{e}/frames/{f1}").json()["result"]["plants"]}
    assert lab.shape == (900, 1200) and {int(k): int((lab == k).sum()) for k in np.unique(lab) if k} == areas


def test_group_anova_tukey_and_letters():
    """v0.11: ANOVA table, effect size, assumption checks, all-pairs Tukey HSD and grouping letters."""
    from scipy import stats as ss
    from stats import anova_table, letter_display, compare
    rng = np.random.default_rng(1)
    g = {"low": rng.normal(10, 1, 12), "mid": rng.normal(10.4, 1, 12), "high": rng.normal(20, 1, 10), "one": [5.0]}
    r = compare({k: list(v) for k, v in g.items()}, control="low")
    an = r["omnibus"]["anova"]
    f = ss.f_oneway(g["low"], g["mid"], g["high"])
    assert abs(an["F"] - f.statistic) < 1e-9 and abs(an["p"] - f.pvalue) < 1e-12
    assert (an["n_groups"], an["n"], an["df_between"], an["df_within"]) == (3, 34, 2, 31)           # the group with one plant is left out
    assert abs(an["eta2"] - an["ss_between"] / (an["ss_between"] + an["ss_within"])) < 1e-12 and an["eta2"] > 0.9
    assert abs(an["ms_between"] / an["ms_within"] - an["F"]) < 1e-9
    assert 0 <= r["omnibus"]["levene"]["p"] <= 1 and r["omnibus"]["shapiro"]["n"] == 34
    tk = r["omnibus"]["tukey"]
    ref = ss.tukey_hsd(g["low"], g["mid"], g["high"])
    by = {(q["a"], q["b"]): q for q in tk["pairs"]}
    assert tk["n_pairs"] == 3 and abs(by[("low", "high")]["p"] - ref.pvalue[0, 2]) < 1e-12 and abs(by[("low", "mid")]["diff"] - ref.statistic[0, 1]) < 1e-12
    assert by[("low", "high")]["significant"] and by[("mid", "high")]["significant"] and not by[("low", "mid")]["significant"]
    lt = {x["condition"]: x["letters"] for x in r["rows"]}
    assert lt == {"low": "b", "mid": "b", "high": "a", "one": None}                                # a = the highest mean
    assert next(x for x in r["rows"] if x["condition"] == "high")["p_dunnett"] < 0.001             # Dunnett is still there
    # letters, the textbook cases
    order = ["A", "B", "C", "D"]
    assert letter_display(order, lambda a, b: False) == dict(A="a", B="a", C="a", D="a")
    assert letter_display(order, lambda a, b: True) == dict(A="a", B="b", C="c", D="d")
    far = lambda a, b: abs(order.index(a) - order.index(b)) >= 2                                    # only neighbours are alike
    assert letter_display(order, far) == dict(A="a", B="ab", C="bc", D="c")
    out = letter_display(order, lambda a, b: {a, b} == {"A", "D"})                                  # one pair differs
    assert out == dict(A="a", B="ab", C="ab", D="b")
    for a in order:                                                                                 # the rule the letters stand for
        for b in order:
            assert (not set(out[a]) & set(out[b])) == ({a, b} == {"A", "D"})
    # identical values everywhere: no F, no letters, no crash
    flat = compare({"x": [1.0, 1.0, 1.0], "y": [1.0, 1.0, 1.0]})
    assert flat["omnibus"]["anova"]["F"] is None and all(x["letters"] is None for x in flat["rows"])
    # too many groups: skipped with a message
    many = compare({f"g{k}": [k, k + 1.0, k + 2.0] for k in range(41)})
    assert "tukey_skipped" in many["omnibus"] and "tukey" not in many["omnibus"]


def test_anova_in_api_and_excel(exp):
    import pandas as pd
    eid, up = exp
    ids = [u["id"] for u in up.values()]
    client.post(f"/api/exps/{eid}/batch", json={"ids": ids[:2], "action": "assign", "condition": "G1"})
    client.post(f"/api/exps/{eid}/batch", json={"ids": ids[2:], "action": "assign", "condition": "G2"})
    ev = client.get(f"/api/exps/{eid}/evaluate?trait=area&conditions=G1,G2&control=G1").json()
    assert ev["omnibus"]["anova"]["df_between"] == 1 and ev["omnibus"]["anova"]["df_within"] == 2 and ev["omnibus"]["tukey"]["n_pairs"] == 1
    assert {r["condition"]: r["letters"] for r in ev["rows"]}.keys() == {"G1", "G2"} and all(r["letters"] for r in ev["rows"])
    assert set(ev["tests"]) >= {"anova", "eta2", "tukey", "letters", "levene", "shapiro"}
    x = pd.read_excel(io.BytesIO(client.get(f"/api/exps/{eid}/export.xlsx?conditions=G1,G2&control=G1").content), sheet_name=None)
    assert {"ss_between", "df_within", "eta2", "levene_p", "tukey_significant"} <= set(x["omnibus_tests"].columns)
    assert {"trait", "a", "b", "diff", "p", "ci_low", "ci_high", "significant"} <= set(x["tukey_pairs"].columns) and "letters" in x["per_condition"].columns
    assert any("Tukey" in str(v) for v in x["how_measured"]["how_measured"])


# ---------------- v0.12: batch / date / light for many frames at once ----------------
def test_frame_meta_many_fills_light_once_and_continues_numbers():
    import cv2
    e = client.post("/api/exps", json={"name": "meta many"}).json()
    eid, fids = e["id"], []
    for k in range(3):                                   # three different photos of the same six plants
        img = synthetic_frame()[0]
        cv2.circle(img, (30 + 20 * k, 30), 3, GREEN, -1)   # a dot below speck_px: only makes the files differ
        up = client.post(f"/api/exps/{eid}/frames", files=[("files", (f"shot_{k}.png", frame_png(img), "image/png"))],
                         data={"paths": f"day1/shot_{k}.png"}).json()
        fids.append(up[0]["id"])
    client.patch(f"/api/exps/{eid}/frames/{fids[0]}", json={"params": {"n_plants": 6}, "auto": True})
    for f in fids[1:]:
        client.patch(f"/api/exps/{eid}/frames/{f}", json={"params": {"n_plants": 6}, "auto": True})
    before = {f: client.get(f"/api/exps/{eid}/frames/{f}").json() for f in fids}
    assert all(b["meta"]["light"] is None and sorted({s["plant"] for s in b["seeds"]}) == [1, 2, 3, 4, 5, 6] for b in before.values())

    # light only: no pixel is reassigned (same areas), numbers stay, every chosen frame gets the label
    r = client.post(f"/api/exps/{eid}/frames/meta", json={"ids": fids, "light": " A-1 ", "date": "2026-06-26"}).json()
    assert len(r["changed"]) == 3 and r["unchanged"] == 0
    for f in fids:
        now = client.get(f"/api/exps/{eid}/frames/{f}").json()
        assert now["meta"]["light"] == "A-1" and now["meta"]["date"] == "2026-06-26" and now["meta"]["source"] == "manual"
        assert now["rev"] == before[f]["rev"] + 1 and now["result"]["plants"] == before[f]["result"]["plants"]
    # the same values again: nothing is touched
    r = client.post(f"/api/exps/{eid}/frames/meta", json={"ids": fids, "light": "A-1"}).json()
    assert r["changed"] == [] and r["unchanged"] == 3

    # running numbers within the same batch + date + light, in capture order: 1-6, 7-12, 13-18
    r = client.post(f"/api/exps/{eid}/frames/meta", json={"ids": fids[::-1], "numbering": "continue"}).json()
    assert len(r["changed"]) == 2 and r["unchanged"] == 1
    got = [sorted({s["plant"] for s in client.get(f"/api/exps/{eid}/frames/{f}").json()["seeds"]}) for f in fids]
    assert got == [[1, 2, 3, 4, 5, 6], [7, 8, 9, 10, 11, 12], [13, 14, 15, 16, 17, 18]]
    # a different light for one frame starts its own run
    r = client.post(f"/api/exps/{eid}/frames/meta", json={"ids": fids, "light": "B-2", "numbering": "continue", "start_number": 3}).json()
    assert [client.get(f"/api/exps/{eid}/frames/{f}").json()["meta"]["start_number"] for f in fids] == [3, 9, 15]

    # a frame that was cut becomes out of date when its light changes; the cut-outs then carry the new label after re-cutting
    client.post(f"/api/exps/{eid}/frames/{fids[0]}/cut")
    assert not client.get(f"/api/exps/{eid}/frames/{fids[0]}").json()["summary"]["cut"]["stale"]
    client.post(f"/api/exps/{eid}/frames/meta", json={"ids": [fids[0]], "light": "C-3"})
    assert client.get(f"/api/exps/{eid}/frames/{fids[0]}").json()["summary"]["cut"]["stale"]
    f = client.post(f"/api/exps/{eid}/frames/{fids[0]}/cut").json()
    assert {c["condition"] for c in f["cut_images"]} == {"C-3"}

    # nothing to change, no photo chosen, unknown photo, bad characters
    assert client.post(f"/api/exps/{eid}/frames/meta", json={"ids": fids}).status_code == 400
    assert client.post(f"/api/exps/{eid}/frames/meta", json={"ids": [], "light": "A-1"}).status_code == 400
    assert client.post(f"/api/exps/{eid}/frames/meta", json={"ids": ["f9999"], "light": "A-1"}).status_code == 404
    assert client.post(f"/api/exps/{eid}/frames/meta", json={"ids": fids, "light": "A/1"}).status_code == 400


def test_frame_count_without_database_touching_plants_and_seedlings():
    """Counting with n_plants = 0: touching large plants are told apart; a seedling made of loose leaves stays one."""
    import cv2
    import seg_frame
    p = dict(seg_frame.DEFAULTS)
    big = np.zeros((1600, 2000), np.uint8)                       # four rosettes, 2 x 2, each touching its neighbours
    for cx, cy in [(520, 420), (1400, 420), (520, 1180), (1400, 1180)]:
        cv2.circle(big, (cx, cy), 300, 255, -1)
    cv2.ellipse(big, (960, 420), (220, 60), 0, 0, 360, 255, -1)      # leaves bridging the plants
    cv2.ellipse(big, (520, 800), (60, 160), 0, 0, 360, 255, -1)
    cv2.ellipse(big, (1400, 800), (60, 160), 0, 0, 360, 255, -1)
    cv2.ellipse(big, (960, 1180), (220, 60), 0, 0, 360, 255, -1)
    assert cv2.connectedComponents(big)[0] - 1 == 1                 # one blob: the old rule saw one plant
    seeds = seg_frame.propose_seeds(big > 0, 0, p)
    assert len(seeds) == 4
    for (x, y), (cx, cy) in zip(seeds, [(520, 420), (1400, 420), (520, 1180), (1400, 1180)]):
        assert abs(x - cx) < 120 and abs(y - cy) < 120
    assert seeds == seg_frame.propose_seeds(big > 0, 4, p)          # the same seeds as when the count is given

    small = np.zeros((1600, 2000), np.uint8)                     # six seedlings, each three loose leaves 20 px apart
    centres = [(400, 400), (1000, 400), (1600, 400), (400, 1200), (1000, 1200), (1600, 1200)]
    for cx, cy in centres:
        for dx, dy in [(-34, 0), (34, 0), (0, 40)]:
            cv2.ellipse(small, (cx + dx, cy + dy), (24, 14), 0, 0, 360, 255, -1)
    assert cv2.connectedComponents(small)[0] - 1 == 18
    assert len(seg_frame.propose_seeds(small > 0, 0, p)) == 6

