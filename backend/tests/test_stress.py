"""v0.16: the stress option of an experiment. Yellow / brown tissue that hangs on a plant counts as plant; every value
is then of the whole canopy (nothing is split into green and yellow-brown). Synthetic photos: every brown pixel is drawn here."""
import io
import struct
import zlib

import cv2
import numpy as np
import pandas as pd

from test_spectral import client, post, plant_refl, CENTRES, W, H  # noqa: F401  (sets CANOPY_DATA first)
import planttypes  # noqa: E402
import seg_frame  # noqa: E402
import spectral  # noqa: E402

GREEN, BROWN, SOIL, GREY = (60, 200, 90), (95, 140, 165), (20, 35, 50), (130, 130, 130)      # BGR
DEAD = ((CENTRES[0][0] + 100, CENTRES[0][1]), 30)      # a dead leaf on the rim of plant 1
SPOT = (CENTRES[1], 3)                                 # a small spot inside plant 2
LOOSE = ((300, 300), 20)                               # a dead leaf lying far from every plant
POT = ((CENTRES[2][0], CENTRES[2][1] + 100), 30)       # dark pot soil against plant 3
WALL = (CENTRES[3][0] - 140, CENTRES[3][1] - 40, CENTRES[3][0] - 85, CENTRES[3][1] + 40)      # a grey thing against plant 4
CAP = "2026-07-01_10-00-00"


def colour(dead=True):
    img = np.zeros((H, W, 3), np.uint8)
    for c in CENTRES:
        cv2.circle(img, c, 90, GREEN, -1)
    if dead:
        cv2.circle(img, *DEAD, BROWN, -1)
        cv2.circle(img, *SPOT, BROWN, -1)
        cv2.circle(img, *LOOSE, BROWN, -1)
        cv2.circle(img, *POT, SOIL, -1)
        cv2.rectangle(img, WALL[:2], WALL[2:], GREY, -1)
    return img


def png(img):
    return cv2.imencode(".png", img)[1].tobytes()


def band(nm, sbit=12):
    """Band photo of colour(): the plants as in test_spectral, the dead leaf of plant 1 reflects half as much."""
    scale = 4095 * 2 ** (16 - sbit)
    img = np.full((H, W), round(0.02 * scale), np.uint16)
    for k, c in enumerate(CENTRES):
        cv2.circle(img, c, 90, int(round(plant_refl(nm, k) * scale)), -1)
    cv2.circle(img, *DEAD, int(round(plant_refl(nm, 0) * 0.5 * scale)), -1)
    data = cv2.imencode(".png", img)[1].tobytes()
    chunk = b"sBIT" + bytes([sbit])
    return data[:33] + struct.pack(">I", 1) + chunk + struct.pack(">I", zlib.crc32(chunk)) + data[33:]


def experiment(name, stress, with_bands=False, dead=True, cap=CAP):
    eid = client.post("/api/exps", json=dict(name=name, stress=stress)).json()["id"]
    fr = post(eid, f"{cap}__Color.png", png(colour(dead)))
    if with_bands:
        for nm in spectral.KNOWN:
            post(eid, f"{cap}__L{nm}.png", band(nm))
    assert client.post(f"/api/exps/{eid}/frames/{fr['id']}/cut").status_code == 200
    ids = [im["id"] for im in client.get(f"/api/exps/{eid}").json()["images"]]
    assert client.post(f"/api/exps/{eid}/batch", json=dict(ids=ids, action="assign", condition="A")).status_code == 200
    return eid, fr["id"]


def plants(eid):
    out = {}
    for im in client.get(f"/api/exps/{eid}").json()["images"]:
        out[im["meta"]["plant"]] = client.get(f"/api/exps/{eid}/images/{im['id']}").json()
    return out


def plant_one(eid, fid):
    for im in client.get(f"/api/exps/{eid}").json()["images"]:
        if im["meta"]["frame_id"] == fid and im["meta"]["plant"] == 1:
            return client.get(f"/api/exps/{eid}/images/{im['id']}").json()


def n_px(img, value):
    return int((img == np.array(value, np.uint8)).all(axis=2).sum())


def test_without_the_option_nothing_changes():
    img = colour()
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    old = (lab[..., 1] <= 120) & (lab[..., 0] >= 20)                       # the rule of v0.15
    assert seg_frame.DEFAULTS["stress"] is False
    assert np.array_equal(seg_frame.plant_pixels(img, seg_frame.DEFAULTS), old) and old.sum() == n_px(img, GREEN)
    assert planttypes.frame_params({})["stress"] is False and planttypes.frame_params(dict(stress=True, plant_type="banana")) == dict(gap_px=150, grouping="stem", stress=True)
    eid, fid = experiment("plain", False)
    assert "stress" not in client.get(f"/api/exps/{eid}").json()["exp"]
    fr = client.get(f"/api/exps/{eid}/frames/{fid}").json()
    assert all("yb_area" not in p for p in fr["result"]["plants"]) and fr["used_params"]["stress"] is False
    m = client.get("/api/meta").json()
    assert "stress_traits" not in m and set(m["plant_types"]["stress"]) >= {"on", "off", "rule", "limits", "tested"}
    x = client.get(f"/api/exps/{eid}/export.xlsx")
    pp = pd.read_excel(io.BytesIO(x.content), sheet_name="per_plant")
    assert len(pp) == 6 and "area" in pp.columns


def test_yellow_brown_that_hangs_on_a_plant_counts():
    img = colour()
    p = dict(seg_frame.DEFAULTS, stress=True)
    mask = seg_frame.plant_pixels(img, p)
    brown = (img == np.array(BROWN, np.uint8)).all(axis=2)
    dead = np.zeros((H, W), np.uint8)
    cv2.circle(dead, *DEAD, 1, -1)
    spot = np.zeros((H, W), np.uint8)
    cv2.circle(spot, *SPOT, 1, -1)
    assert mask[(dead > 0)].all() and mask[spot > 0].all()                 # the dead leaf on the plant, and a spot of 29 px inside a leaf
    assert not mask[LOOSE[0][1], LOOSE[0][0]]                              # not the dead leaf that lies on its own
    assert not mask[POT[0][1], POT[0][0]] and not mask[WALL[1] + 5, WALL[0] + 5]      # not dark soil, not a grey thing, though both touch a plant
    assert int(mask.sum()) == n_px(img, GREEN) + int(dead.sum()) + int(spot.sum())
    green, yb = seg_frame.tissue_split(img, mask)
    assert int(yb.sum()) == int(dead.sum()) + int(spot.sum()) and np.array_equal(yb, mask & brown) and int(green.sum()) == n_px(img, GREEN)
    # a dead leaf on a thin dried petiole with a gap in it still belongs; one across a wide gap does not
    for gap, joined in ((6, True), (40, False)):
        im = colour(dead=False)
        x0 = CENTRES[0][0] + 90
        cv2.line(im, (x0, 150), (x0 + 20, 150), BROWN, 2)
        cv2.circle(im, (x0 + 20 + gap + 15, 150), 15, BROWN, -1)
        assert bool(seg_frame.plant_pixels(im, p)[150, x0 + 20 + gap + 15]) is joined, gap


def test_experiment_with_the_option_measures_the_whole_canopy():
    """Yellow / brown tissue is part of the plant: every value is of the whole plant. Nothing is split into green and
    yellow-brown (PI, 2026-12-15: the line between yellowing and healthy tissue is not sharp enough for a canopy)."""
    eid, fid = experiment("stress", True, with_bands=True)
    plain, pfid = experiment("stress off", False, with_bands=True)
    assert client.get(f"/api/exps/{eid}").json()["exp"]["stress"] is True
    dead = np.zeros((H, W), np.uint8)
    cv2.circle(dead, *DEAD, 1, -1)
    n_dead, n_spot = int(dead.sum()), 29
    fr = client.get(f"/api/exps/{eid}/frames/{fid}").json()
    assert fr["used_params"]["stress"] is True and fr["result"]["unassigned_px"] == 0
    by = {p["plant"]: p for p in fr["result"]["plants"]}
    off = {p["plant"]: p for p in client.get(f"/api/exps/{plain}/frames/{pfid}").json()["result"]["plants"]}
    assert by[1]["area"] == off[1]["area"] + n_dead and by[2]["area"] == off[2]["area"] + n_spot and by[3]["area"] == off[3]["area"]
    assert all(set(p) == set(off[p["plant"]]) for p in by.values())        # the same fields as without the option
    ps, ps0 = plants(eid), plants(plain)
    assert ps[1]["traits"]["area"] == ps0[1]["traits"]["area"] + n_dead and ps[3]["traits"]["area"] == ps0[3]["traits"]["area"]
    assert all(set(ps[k]["traits"]) == set(ps0[k]["traits"]) for k in ps)   # no green / yellow-brown values
    # reflectance and indices: one value for the whole plant, the dead leaf (15 %) pulls the mean below the green (30 %)
    sp, sp0 = ps[1]["spectral"], ps0[1]["spectral"]
    assert sp0["n_px"] + 2000 < sp["n_px"] <= sp0["n_px"] + n_dead and abs(sp0["values"]["refl_800"] - 30) < 0.05     # (a rim of each plant is left out of the spectrum)
    assert 28 < sp["values"]["refl_800"] < 29 and "parts" not in sp
    mk = client.get(f"/api/exps/{eid}/markers/{ps[1]['id']}").json()
    assert "parts" not in mk["plant"] and "tissue" not in mk
    # Excel: the same columns as without the option, and the sheets say that the option is on
    x, x0 = client.get(f"/api/exps/{eid}/export.xlsx"), client.get(f"/api/exps/{plain}/export.xlsx")
    for sheet in ("per_plant", "spectral_within_plant", "how_measured"):
        a, b = pd.read_excel(io.BytesIO(x.content), sheet_name=sheet), pd.read_excel(io.BytesIO(x0.content), sheet_name=sheet)
        assert list(a.columns) == list(b.columns), sheet
    assert list(pd.read_excel(io.BytesIO(x.content), sheet_name="how_measured")["column"]) == list(pd.read_excel(io.BytesIO(x0.content), sheet_name="how_measured")["column"])
    readme = pd.read_excel(io.BytesIO(x.content), sheet_name="README")
    assert readme["item"].astype(str).str.contains("逆境").any()
    params = pd.read_excel(io.BytesIO(x.content), sheet_name="parameters")
    assert params[params["item"] == "exp:stress"]["value"].iloc[0].startswith("True")
    # the outline picture: the dead leaf is tinted and outlined as part of its plant, nothing marks it apart
    over = cv2.imdecode(np.frombuffer(client.get(f"/api/exps/{eid}/frames/{fid}/overlay.jpg").content, np.uint8), cv2.IMREAD_GRAYSCALE)
    inside = cv2.erode(cv2.resize(dead, over.shape[::-1], interpolation=cv2.INTER_NEAREST), np.ones((9, 9), np.uint8)) > 0
    assert inside.sum() > 1000 and over[inside].std() < 6 and over[inside].max() < 240          # one even tint: no stripes, no white


def test_switching_the_option_on_an_experiment_with_photos():
    eid, fid = experiment("switch", False, with_bands=True)
    clean = post(eid, "2026-07-02_10-00-00__Color.png", png(colour(dead=False)), folder="B")       # a photo with green plants only
    assert client.post(f"/api/exps/{eid}/frames/{clean['id']}/cut").status_code == 200
    seeds = client.get(f"/api/exps/{eid}/frames/{fid}").json()["seeds"]
    before = plant_one(eid, fid)
    r = client.patch(f"/api/exps/{eid}", json=dict(stress=True)).json()
    assert r["stress"] is True and r["stress_redone"]["frames"] == 2 and r["stress_redone"]["changed"] == 1 and r["stress_redone"]["recut"] == 1
    assert set(r["stress_redone"]) == {"frames", "changed", "recut"}
    frs = {f["id"]: f for f in client.get(f"/api/exps/{eid}/frames").json()}
    assert frs[fid]["cut"]["stale"] is True and frs[clean["id"]]["cut"]["stale"] is False       # only the photo whose plants changed is cut again
    assert client.get(f"/api/exps/{eid}/frames/{fid}").json()["seeds"] == seeds                 # the seeds stay where they were
    assert client.post(f"/api/exps/{eid}/frames/{fid}/cut").status_code == 200
    one = plant_one(eid, fid)                                              # the dead leaf is now part of plant 1: area and spectrum of the whole plant
    assert one["traits"]["area"] > before["traits"]["area"] + 2500 and one["spectral"]["n_px"] > before["spectral"]["n_px"] + 2000
    assert one["spectral"]["values"]["refl_800"] < before["spectral"]["values"]["refl_800"] - 1
    assert set(one["traits"]) == set(before["traits"]) and "parts" not in one["spectral"]
    # and off again: the photo is as it was
    r = client.patch(f"/api/exps/{eid}", json=dict(stress=False)).json()
    assert r["stress"] is False and r["stress_redone"]["changed"] == 1
    assert client.post(f"/api/exps/{eid}/frames/{fid}/cut").status_code == 200
    assert plant_one(eid, fid)["traits"]["area"] == before["traits"]["area"]
    assert client.patch(f"/api/exps/{eid}", json=dict(name="same")).json().get("stress_redone") is None        # nothing is redone when the option did not change
