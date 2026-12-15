"""v0.16: plant type of an experiment (banana grouping), colour photo put together from band photos.
Synthetic pictures only: every plant is drawn here, so where its leaves meet is known."""
import math
import os
import struct
import sys
import tempfile
import zlib
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
os.environ.setdefault("CANOPY_DATA", tempfile.mkdtemp(prefix="canopy_test_"))
sys.path.insert(0, str(HERE.parent))

from fastapi.testclient import TestClient  # noqa: E402
import app as appmod  # noqa: E402
import instrument  # noqa: E402
import planttypes  # noqa: E402
import seg_frame  # noqa: E402
import spectral  # noqa: E402
import traits  # noqa: E402

client = TestClient(appmod.app)
W, H = 1600, 1200
GREEN = (60, 200, 90)                                  # BGR; LAB a well below the threshold
LEAVES = [(-150, 30, 95, 45), (-62, 26, 70, 36), (-8, 34, 110, 50), (68, 24, 60, 30), (140, 28, 88, 42)]     # angle, petiole, half length, half width


def draw_plant(img, cx, cy, turn=0, value=GREEN, leaves=LEAVES):
    """A few large leaves on thin petioles that meet at (cx, cy)."""
    for deg, r, a, b in leaves:
        t = math.radians(deg + turn)
        cv2.line(img, (cx, cy), (int(cx + (r + 4) * math.cos(t)), int(cy + (r + 4) * math.sin(t))), value, 7)
        cv2.ellipse(img, (int(cx + (r + a) * math.cos(t)), int(cy + (r + a) * math.sin(t))), (a, b), deg + turn, 0, 360, value, -1)


def picture(centres):
    img = np.zeros((H, W, 3), np.uint8)
    for k, (x, y) in enumerate(centres):
        draw_plant(img, x, y, turn=25 * k)
    return img


def seeds_of(img, n=0, grouping="stem"):
    p = dict(seg_frame.DEFAULTS, grouping=grouping)
    return seg_frame.propose_seeds(seg_frame.plant_pixels(img, p), n, p)


def near(seeds, centres, tol):
    """Every centre has its own seed within tol px."""
    left = list(seeds)
    for c in centres:
        hit = [s for s in left if math.dist(s, c) <= tol]
        if not hit:
            return False
        left.remove(hit[0])
    return True


def test_one_banana_plant_is_one_plant_with_the_seed_where_the_leaves_meet():
    img = picture([(800, 600)])
    s = seeds_of(img)
    assert len(s) == 1 and math.dist(s[0], (800, 600)) < 45, s


def test_separate_banana_plants_are_counted_and_located():
    centres = [(350, 330), (1180, 320), (760, 860)]
    s = seeds_of(picture(centres))
    assert len(s) == 3 and near(s, centres, 45), s
    assert s == [s[i] for i in seg_frame.reading_order(s)]


def test_touching_banana_plants_need_the_count_and_are_then_split():
    centres = [(560, 600), (930, 600)]                      # leaves of the two plants overlap
    img = picture(centres)
    assert len(seeds_of(img)) == 1                          # one connected group: the page asks for the count
    s = seeds_of(img, n=2)
    assert len(s) == 2 and near(s, centres, 90), s
    p = dict(seg_frame.DEFAULTS, grouping="stem")
    mask = seg_frame.plant_pixels(img, p)
    labels, info = seg_frame.assign(img, mask, [dict(x=x, y=y, plant=k) for k, (x, y) in enumerate(s, 1)], p)
    own = np.zeros((H, W), np.uint8)                        # the far halves of the two plants belong to their own plant
    assert (labels[mask & (np.arange(W)[None, :] < 420)] == labels[s[0][1], s[0][0]]).all()
    assert (labels[mask & (np.arange(W)[None, :] > 1080)] == labels[s[1][1], s[1][0]]).all()
    assert info["unassigned_px"] == 0 and own.sum() == 0


def test_plant_type_texts():
    assert planttypes.key_of({}) == planttypes.key_of(dict(plant_type="nonsense")) == "rosette"
    assert planttypes.trait_docs("rosette") == traits.TRAIT_DOCS          # lettuce reads exactly as before
    assert planttypes.frame_params({})["grouping"] == "disc" and planttypes.frame_params(dict(plant_type="banana"))["grouping"] == "stem"
    for kind, notes in planttypes.TRAIT_NOTES.items():
        assert kind in planttypes.TYPES and set(notes) <= set(traits.TRAIT_DOCS)
        docs = planttypes.trait_docs(kind)
        for k, n in notes.items():
            assert docs[k]["meaning"] == n["meaning"] and docs[k]["how"] == traits.TRAIT_DOCS[k]["how"] and docs[k]["formula"] == traits.TRAIT_DOCS[k]["formula"]
    assert "徒長" not in planttypes.trait_docs("banana")["solidity"]["meaning"].replace("不能像萵苣那樣解讀成徒長", "")
    guide = (HERE.parent.parent / "USER_GUIDE.md").read_text()
    for t in planttypes.TYPES.values():
        assert t["zh"] in guide, f"USER_GUIDE.md does not explain plant type {t['zh']}"
    m = client.get("/api/meta").json()
    assert [t["key"] for t in m["plant_types"]["types"]] == list(planttypes.TYPES) and m["frame_defaults"]["grouping"] == "disc"


def png(img):
    return cv2.imencode(".png", img)[1].tobytes()


def post(eid, name, data, folder="A"):
    return client.post(f"/api/exps/{eid}/frames", files=[("files", (name, data, "image/png"))], data={"paths": f"{folder}/{name}"}).json()[0]


def test_plant_type_of_an_experiment_changes_how_frames_are_grouped():
    assert client.post("/api/exps", json=dict(name="bad", plant_type="tree")).status_code == 400
    eid = client.post("/api/exps", json=dict(name="banana as lettuce")).json()["id"]
    assert "plant_type" not in client.get(f"/api/exps/{eid}").json()["exp"]
    fr = post(eid, "2026-12-04_15-25-56__Color.png", png(picture([(430, 600), (1170, 600)])))
    assert client.get(f"/api/exps/{eid}/frames/{fr['id']}").json()["used_params"]["grouping"] == "disc"
    assert client.patch(f"/api/exps/{eid}", json=dict(plant_type="tree")).status_code == 400
    r = client.patch(f"/api/exps/{eid}", json=dict(plant_type="banana")).json()
    assert r["plant_type"] == "banana" and r["frames_redone"] == 1
    one = client.get(f"/api/exps/{eid}/frames/{fr['id']}").json()
    assert len(one["summary"]["plants"]) == 2 and one["used_params"]["grouping"] == "stem"
    assert near([(s["x"], s["y"]) for s in one["seeds"]], [(430, 600), (1170, 600)], 45)
    # a photo somebody has worked on is left alone when the type changes back
    client.patch(f"/api/exps/{eid}/frames/{fr['id']}", json=dict(seeds=[dict(x=430, y=600, plant=1), dict(x=1170, y=600, plant=2)]))
    assert client.patch(f"/api/exps/{eid}", json=dict(plant_type="rosette")).json()["frames_redone"] == 0
    assert client.patch(f"/api/exps/{eid}", json=dict(name="renamed")).json().get("frames_redone") is None
    # a new experiment can start as banana; the Excel explains solidity for banana
    e2 = client.post("/api/exps", json=dict(name="banana", plant_type="banana")).json()
    assert e2["plant_type"] == "banana"
    fr2 = post(e2["id"], "2026-12-04_15-25-56__Color.png", png(picture([(430, 600), (1170, 600)])))
    assert len(fr2["plants"]) == 2


def band_png(refl_img, sbit):
    """16-bit band photo from a reflectance picture (0-1); the file says `sbit` significant bits."""
    data = cv2.imencode(".png", np.round(refl_img * 4095 * 2 ** (16 - sbit)).astype(np.uint16))[1].tobytes()
    chunk = b"sBIT" + bytes([sbit])
    return data[:33] + struct.pack(">I", 1) + chunk + struct.pack(">I", zlib.crc32(chunk)) + data[33:]


def leaf_bands(centres, sbit=11):
    """Band photos of green plants on black cloth: reflectance 4 % in blue, 16 % in green, 6 % in red; cloth 1.5 %."""
    shape = np.zeros((H, W, 3), np.uint8)
    for k, (x, y) in enumerate(centres):
        draw_plant(shape, x, y, turn=25 * k, value=(255, 255, 255))
    on = shape[..., 0] > 0
    return {nm: band_png(np.where(on, r, 0.015).astype(np.float32), sbit) for nm, r in ((450, 0.04), (540, 0.16), (630, 0.06))}


def test_colour_curve_is_the_instruments():
    v = spectral.colour_from_reflectance(*[np.array([[0.0, 0.05, 0.10, 0.20, 0.30, 0.50, 0.59, 0.9]], np.float32)] * 3)
    assert v.shape == (1, 8, 3) and (v[..., 0] == v[..., 1]).all() and (v[..., 1] == v[..., 2]).all()
    got = v[0, :, 0].astype(int).tolist()
    assert got[0] == 0 and got[-2:] == [255, 255] and got == sorted(got)
    for g, want in zip(got[1:6], (49, 82, 130, 167, 230)):                   # read off the instrument's own colour photos
        assert abs(g - want) <= 3, got


def test_capture_without_a_colour_photo_gets_one_from_three_bands():
    eid = client.post("/api/exps", json=dict(name="bands only", plant_type="banana")).json()["id"]
    cap, centres = "2026-12-11_15-53-52", [(430, 600), (1170, 600)]
    b = leaf_bands(centres)
    for nm in (450, 540):
        assert post(eid, f"{cap}__L{nm}.png", b[nm], "20261211_banana")["band"]["nm"] == nm
    r = client.post(f"/api/exps/{eid}/frames/compose").json()
    assert r == dict(made=0, short=[cap])                                    # red band missing: said so, nothing made
    post(eid, f"{cap}__L630.png", b[630], "20261211_banana")
    assert client.post(f"/api/exps/{eid}/frames/compose").json() == dict(made=1, short=[])
    assert client.post(f"/api/exps/{eid}/frames/compose").json()["made"] == 0          # not twice
    (fr,) = client.get(f"/api/exps/{eid}/frames").json()
    assert fr["composed"] == dict(r=630, g=540, b=450) and fr["relpath"] == f"20261211_banana/{cap}__Color.png" and fr["n_bands"] == 3
    assert len(fr["plants"]) == 2 and fr["meta"]["date"] == "2026-12-11"
    view = cv2.imdecode(np.frombuffer(client.get(f"/api/exps/{eid}/frames/{fr['id']}/original").content, np.uint8), cv2.IMREAD_COLOR)
    leaf = view[600, 430 + 34 + 110 - 60]                                    # inside the long leaf of the first plant: green
    assert leaf[1] > leaf[2] + 30 and leaf[1] > leaf[0] + 30 and view[30, 30].max() < 30
    cut = client.post(f"/api/exps/{eid}/frames/{fr['id']}/cut").json()
    imgs = client.get(f"/api/exps/{eid}").json()["images"]
    assert len(imgs) == 2
    rec = client.get(f"/api/exps/{eid}/images/{imgs[0]['id']}").json()
    assert rec["meta"]["image_source"] == "frame_cut" and rec["meta"]["colour_from"] == "bands"
    assert cut is not None


def test_instruments_own_colour_photo_replaces_a_composed_one_that_is_not_cut():
    eid = client.post("/api/exps", json=dict(name="colour later", plant_type="banana")).json()["id"]
    cap = "2026-12-11_16-20-45"
    for nm, data in leaf_bands([(800, 600)]).items():
        post(eid, f"{cap}__L{nm}.png", data, "B")
    assert client.post(f"/api/exps/{eid}/frames/compose").json()["made"] == 1
    post(eid, f"{cap}__Color.png", png(picture([(800, 600)])), "B")
    (fr,) = client.get(f"/api/exps/{eid}/frames").json()
    assert not fr.get("composed") and fr["n_bands"] == 3
    assert client.post(f"/api/exps/{eid}/frames/compose").json()["made"] == 0


def test_instrument_import_takes_band_only_captures():
    names = ["a__Color.png", "a__L450.png", "a__L540.png", "a__L630.png", "a__L800.png", "a__LNDVI.png",
             "b__L450.png", "b__L540.png", "b__L630.png", "b__L800.png", "b__complete.png"]
    assert instrument.pick_files(names, True) == ["a__Color.png", "a__L450.png", "a__L540.png", "a__L630.png", "a__L800.png", "b__L450.png", "b__L540.png", "b__L630.png", "b__L800.png"]
    assert instrument.pick_files(names, False) == ["a__Color.png", "b__L450.png", "b__L540.png", "b__L630.png"]
