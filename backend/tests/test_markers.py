"""v0.16 stage 2: colour scheme and fixed range of the index pictures; markers on a plant (point, circle, rectangle,
outline). Synthetic photos (test_spectral's six plants with reflectance set by hand), so every number has an answer."""
import io
import math
import zipfile

import cv2
import numpy as np
import pandas as pd

from test_spectral import client, colour_png, bands, post, plant_refl, CENTRES  # noqa: F401  (sets CANOPY_DATA first)
import display  # noqa: E402
import markers  # noqa: E402
import spectral  # noqa: E402

CAP = "2026-06-10_09-58-27"


def experiment(name="markers"):
    eid = client.post("/api/exps", json=dict(name=name)).json()["id"]
    fr = post(eid, f"{CAP}__Color.png", colour_png())
    bands(eid, CAP)
    assert client.post(f"/api/exps/{eid}/frames/{fr['id']}/cut").status_code == 200
    imgs = sorted(client.get(f"/api/exps/{eid}").json()["images"], key=lambda i: i["meta"]["plant"])
    return eid, imgs


def png_of(resp):
    return cv2.imdecode(np.frombuffer(resp.content, np.uint8), cv2.IMREAD_COLOR)


def test_colour_schemes_run_from_blue_to_red_and_brown_to_blue():
    lo, hi = display.lut("rainbow")[[8, 247]].astype(int)                 # BGR
    assert lo[0] > lo[2] + 80 and hi[2] > hi[0] + 80, (lo, hi)                      # low = blue, high = red
    lo, hi = display.lut("water")[[0, 255]].astype(int)
    assert lo[2] > lo[0] + 60 and hi[0] > hi[2] + 60                      # low = brown, high = blue
    assert display.default_for("wi")["cmap"] == "water" and display.default_for("ndvi") == dict(cmap="rainbow", mode="fixed", lo=0.2, hi=0.9)
    assert display.default_for("refl_800")["hi"] == 65 and display.default_for("my_index")["mode"] == "auto"
    m = client.get("/api/meta").json()["display"]
    assert set(m["cmaps"]) == set(display.CMAPS) and len(m["cmaps"]["rainbow"]["stops"]) == 11 and m["default_cmap"] == "rainbow"


def test_fixed_range_makes_plants_comparable():
    eid, imgs = experiment("ranges")
    a, f = imgs[0]["id"], imgs[5]["id"]                                    # plant 6 reflects 25 % more near infrared than plant 1
    d = client.get(f"/api/exps/{eid}/display").json()["display"]
    assert d["refl_800"] == dict(cmap="rainbow", mode="fixed", lo=0, hi=65, origin="default")
    ra = client.get(f"/api/exps/{eid}/images/{a}/map/refl_800.jpg?native=true")
    rf = client.get(f"/api/exps/{eid}/images/{f}/map/refl_800.jpg?native=true")
    assert ra.headers["x-range"] == "0,65" and ra.headers["x-mode"] == "fixed" and ra.headers["content-type"] == "image/png"
    pa, pf = png_of(ra), png_of(rf)
    w, h = client.get(f"/api/exps/{eid}/markers/{a}").json()["size"]
    assert pa.shape[:2] == (h, w)                                          # native: pixel for pixel on the cut-out
    ca, cf = pa[h // 2, w // 2].astype(int), pf[h // 2, w // 2].astype(int)
    assert abs(ca - cf).sum() > 30 and (pa[2, 2] == 28).all()              # same scale: the brighter plant has another colour
    # the old behaviour (each plant on its own 2nd-98th percentile) is still there when asked for
    auto = client.get(f"/api/exps/{eid}/images/{a}/map/refl_800.jpg?native=true&mode=auto")
    assert auto.headers["x-mode"] == "auto" and auto.headers["x-range"] != "0,65"
    assert client.get(f"/api/exps/{eid}/images/{a}/map/refl_800.jpg").headers["content-type"] == "image/jpeg"      # with the bar, as before
    # an experiment's own range and scheme
    assert client.post(f"/api/exps/{eid}/display", json=dict(key="refl_800", lo=50, hi=10)).status_code == 400
    assert client.post(f"/api/exps/{eid}/display", json=dict(key="refl_800", cmap="pink")).status_code == 400
    r = client.post(f"/api/exps/{eid}/display", json=dict(key="refl_800", cmap="grey", lo=20, hi=40)).json()
    assert r == dict(cmap="grey", mode="fixed", lo=20, hi=40, origin="experiment")
    g = png_of(client.get(f"/api/exps/{eid}/images/{a}/map/refl_800.jpg?native=true"))[h // 2, w // 2].astype(int)
    assert abs(g[0] - g[2]) <= 2 and abs(g[0] - 255 * (30 - 20) / 20) <= 6                 # 30 % on a grey 20-40 scale = middle grey
    fit = client.post(f"/api/exps/{eid}/display", json=dict(key="refl_800", fit=True)).json()
    assert fit["fitted_plants"] == 6 and fit["lo"] <= 30 <= 37.5 <= fit["hi"] and fit["hi"] - fit["lo"] < 15
    assert client.post(f"/api/exps/{eid}/display", json=dict(key="refl_800", reset=True)).json()["origin"] == "default"


def test_marker_shapes_count_only_the_plant():
    eid, imgs = experiment("shapes")
    iid = imgs[0]["id"]
    w, h = client.get(f"/api/exps/{eid}/markers/{iid}").json()["size"]
    cx, cy = w / 2, h / 2                                                  # the plant is a disc of radius 90 in the middle
    put = lambda ms: client.put(f"/api/exps/{eid}/markers/{iid}", json=dict(markers=ms))
    r = put([dict(name="中心", shape="circle", x=cx, y=cy, r=30), dict(name="邊緣", shape="circle", x=cx + 90, y=cy, r=30),
             dict(name="框", shape="rect", x=cx, y=cy, w=40, h=20), dict(name="點", shape="point", x=cx, y=cy),
             dict(name="葉1", kind="leaf", shape="polygon", points=[[cx - 50, cy - 50], [cx + 50, cy - 50], [cx + 50, cy + 50], [cx - 50, cy + 50]]),
             dict(name="外面", shape="circle", x=8, y=8, r=5)])
    assert r.status_code == 200, r.text
    ms = {m["name"]: m for m in r.json()["markers"]}
    assert len({m["id"] for m in ms.values()}) == 6 and r.json()["has_bands"]
    whole = r.json()["plant"]                                              # the whole plant's own numbers come along, to show beside the markers
    assert abs(whole["values"]["refl_800"] - 30) < 0.05 and "ndvi" in whole["values"] and whole["n_px"] > 20000 and "pri" in whole["not_computed"]
    c = ms["中心"]["stats"]
    assert abs(c["px"] - math.pi * 900) < 40 and c["cover"] == 1 and c["n_px"] == c["px"] and c["r"] == 30
    assert abs(c["values"]["refl_800"] - plant_refl(800, 0) * 100) < 0.05 and c["sd"]["refl_800"] < 0.01
    ndvi = (plant_refl(800, 0) - plant_refl(680, 0)) / (plant_refl(800, 0) + plant_refl(680, 0))
    assert abs(c["values"]["ndvi"] - ndvi) < 2e-3 and len([k for k in c["values"] if k.startswith("refl_")]) == 16
    e = ms["邊緣"]["stats"]                                               # half on the plant, half on the cloth: same size, fewer pixels
    assert e["area_shape_px"] == c["area_shape_px"] and 0.3 < e["cover"] < 0.6 and abs(e["values"]["refl_800"] - c["values"]["refl_800"]) < 0.05
    assert ms["框"]["stats"]["px"] == 800 and ms["框"]["stats"]["area_shape_px"] == 800
    assert ms["點"]["stats"]["px"] == 9 and abs(ms["點"]["stats"]["values"]["refl_540"] - 16) < 0.05
    assert ms["葉1"]["kind"] == "leaf" and abs(ms["葉1"]["stats"]["px"] - 10000) < 250 and ms["葉1"]["stats"]["area_shape_px"] == 10000 and ms["葉1"]["stats"]["n_points"] == 4
    assert ms["外面"]["stats"]["px"] == 0 and ms["外面"]["stats"]["values"] == {}
    for bad in ([dict(name="", shape="circle", x=1, y=1, r=5)], [dict(name="a", shape="star", x=1, y=1)], [dict(name="a", shape="circle", x=1, y=1)],
                [dict(name="a", shape="polygon", points=[[1, 1], [2, 2]])], [dict(name="a", shape="circle", x=1, y=1, r=0.2)]):
        assert put(bad).status_code == 400, bad
    assert len(client.get(f"/api/exps/{eid}/markers/{iid}").json()["markers"]) == 6          # a refused change changes nothing
    assert client.get(f"/api/exps/{eid}").json()["n_markers"] == 6


def test_same_size_on_other_plants_table_excel_and_package():
    eid, imgs = experiment("compare")
    sizes = {}
    for k, im in enumerate(imgs):
        w, h = client.get(f"/api/exps/{eid}/markers/{im['id']}").json()["size"]
        ms = [dict(name="葉中央", shape="circle", x=w / 2, y=h / 2, r=25)]
        if k == 0:
            ms.append(dict(name="大圈", shape="circle", x=w / 2, y=h / 2, r=60))
        if k == 1:
            ms.append(dict(name="大圈", shape="circle", x=w / 2, y=h / 2, r=40))            # the same name with another size: pointed out
        assert client.put(f"/api/exps/{eid}/markers/{im['id']}", json=dict(markers=ms)).status_code == 200
        client.post(f"/api/exps/{eid}/batch", json=dict(ids=[im["id"]], action="assign", condition="低" if k < 3 else "高"))
        sizes[im["id"]] = (w, h)
    t = client.get(f"/api/exps/{eid}/markers?key=refl_800").json()
    assert len(t["rows"]) == 8 and "refl_800" in t["keys"] and "ndvi" in t["keys"]
    tm = {(x["name"], x["size"]): x for x in t["templates"]}
    assert tm[("葉中央", "圓 r=25")]["plants"] == 6 and tm[("葉中央", "圓 r=25")]["r"] == 25 and ("大圈", "圓 r=60") in tm and ("大圈", "圓 r=40") in tm
    s = {x["name"]: x for x in t["summary"]}
    assert s["葉中央"]["same_size"] and not s["大圈"]["same_size"] and s["大圈"]["sizes"] == ["圓 r=40", "圓 r=60"]
    g = {x["condition"]: x for x in s["葉中央"]["groups"]}
    if set(g) == {"低", "高"}:                                             # plants 1-3 vs 4-6: near infrared rises 5 % of the base per plant
        assert g["低"]["n"] == g["高"]["n"] == 3
        assert abs(g["低"]["mean"] - 30 * 1.05) < 0.05 and abs(g["高"]["mean"] - 30 * 1.20) < 0.05 and g["低"]["sd"] > 0
    else:
        raise AssertionError(g)
    areas = {r["area_px"] for r in t["rows"] if r["name"] == "葉中央"}
    assert len(areas) == 1 and abs(areas.pop() - math.pi * 625) < 30        # the same circle covers the same number of pixels on every plant
    x = client.get(f"/api/exps/{eid}/export.xlsx")
    assert x.status_code == 200
    sheet = pd.read_excel(io.BytesIO(x.content), sheet_name="markers")
    assert len(sheet) == 8 and {"name", "shape", "r", "area_px", "area_shape_px", "cover", "refl_800", "sd_refl_800", "ndvi", "sd_ndvi", "condition", "plant_no"} <= set(sheet.columns)
    readme = pd.read_excel(io.BytesIO(x.content), sheet_name="README")
    assert (readme["item"] == "markers").any()
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/exps/{eid}/dataset.zip?images=false").content))
    assert "markers.csv" in z.namelist() and z.read("markers.csv").decode("utf-8-sig").count("\n") == 9


def test_markers_follow_the_outline_and_scale():
    eid, imgs = experiment("follow")
    iid = imgs[0]["id"]
    w, h = client.get(f"/api/exps/{eid}/markers/{iid}").json()["size"]
    client.put(f"/api/exps/{eid}/markers/{iid}", json=dict(markers=[dict(name="a", shape="circle", x=w / 2, y=h / 2, r=20)]))
    assert "area_cm2" not in client.get(f"/api/exps/{eid}/markers").json()["rows"][0]
    client.patch(f"/api/exps/{eid}", json=dict(px_per_cm=10))
    row = client.get(f"/api/exps/{eid}/markers").json()["rows"][0]
    assert abs(row["area_cm2"] - row["area_px"] / 100) < 1e-3 and abs(row["area_shape_cm2"] - math.pi * 4) < 0.01
    # the plant is excluded from the outline (click on it in step 2): the marker has no plant pixels left
    rec = client.get(f"/api/exps/{eid}/images/{iid}").json()
    reg = rec["regions"][0]
    client.post(f"/api/exps/{eid}/images/{iid}/toggle", json=dict(x=reg["cx"], y=reg["cy"]))
    m = client.get(f"/api/exps/{eid}/markers/{iid}").json()["markers"][0]
    assert m["stats"]["px"] == 0 and m["stats"]["area_shape_px"] == round(math.pi * 400, 1)
    assert markers.shape_mask(dict(shape="rect", x=5, y=5, w=4, h=2), 10, 10).sum() == 8
    wide = markers.shape_mask(dict(shape="circle", x=30, y=5, r=3), 40, 10)                 # w = 40, h = 10
    assert wide.shape == (10, 40) and wide[5, 30] and wide.sum() > 20
    assert markers.size_of(eid, dict(size=[10, 40])) == [40, 10]                            # an image record keeps [h, w]
    rec_ = client.get(f"/api/exps/{eid}/images/{iid}").json()
    native = png_of(client.get(f"/api/exps/{eid}/images/{iid}/map/ndvi.jpg?native=true"))
    assert [native.shape[1], native.shape[0]] == [w, h] == [rec_["size"][1], rec_["size"][0]]
    assert spectral.index_map(spectral.load_crop(eid, imgs[1]["id"]), "nope") is None
