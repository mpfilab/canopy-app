"""Band photos -> reflectance and indices per plant (backend/spectral.py). Synthetic photos only: the reflectance of
every plant is set by hand, so each number has a known answer."""
import io
import os
import struct
import sys
import tempfile
import zlib
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
os.environ.setdefault("CANOPY_DATA", tempfile.mkdtemp(prefix="canopy_test_"))
sys.path.insert(0, str(HERE.parent))

from fastapi.testclient import TestClient  # noqa: E402
import app as appmod  # noqa: E402
import indices  # noqa: E402
import spectral  # noqa: E402

client = TestClient(appmod.app)
W, H = 900, 600
CENTRES = [(150, 150), (450, 150), (750, 150), (150, 450), (450, 450), (750, 450)]


def colour_png():
    import cv2
    img = np.zeros((H, W, 3), np.uint8)
    for c in CENTRES:
        cv2.circle(img, c, 90, (60, 200, 90), -1)
    return cv2.imencode(".png", img)[1].tobytes()


def band_png(refl, sbit, background=0.02):
    """16-bit band photo: refl = reflectance (0-1) of the six plants; the file says `sbit` significant bits."""
    import cv2
    scale = 4095 * 2 ** (16 - sbit)
    img = np.full((H, W), round(background * scale), np.uint16)
    for c, r in zip(CENTRES, refl):
        cv2.circle(img, c, 90, int(round(r * scale)), -1)
    png = cv2.imencode(".png", img)[1].tobytes()
    chunk = b"sBIT" + bytes([sbit])                              # OpenCV writes no sBIT: put it right after IHDR
    return png[:33] + struct.pack(">I", 1) + chunk + struct.pack(">I", zlib.crc32(chunk)) + png[33:]


def post(eid, name, data, folder="A"):
    return client.post(f"/api/exps/{eid}/frames", files=[("files", (name, data, "image/png"))], data={"paths": f"{folder}/{name}"}).json()[0]


# reflectance of the six plants in every band; plant k is a bit brighter in the near infrared than plant k-1
def plant_refl(nm, k):
    base = {405: .06, 430: .05, 450: .05, 475: .06, 500: .11, 540: .16, 600: .15, 630: .12, 680: .08, 700: .16,
            730: .25, 770: .28, 800: .30, 850: .31, 900: .32, 980: .33}[nm]
    return base * (1 + 0.05 * k) if nm >= 700 else base


def bands(eid, cap, skip=(), folder="A"):
    for nm in spectral.KNOWN:
        if nm in skip:
            continue
        sbit = 12 if nm in (600, 800, 850, 900, 980) else 11          # mixed, as the instrument writes them
        r = post(eid, f"{cap}__L{nm}.png", band_png([plant_refl(nm, k) for k in range(6)], sbit), folder)
        assert r["band"]["nm"] == nm and r["band"]["sbit"] == sbit, r


def test_names_and_sbit():
    assert spectral.parse_band_name("2026-06-10_09-58-27__L630.png") == ("2026-06-10_09-58-27", 630)
    assert spectral.parse_band_name("2026-06-10_09-58-27__LNDVI.png") is None and spectral.parse_band_name("2026-06-10_09-58-27__Color.png") is None
    assert spectral.is_extra("x__LNDVI.png") and spectral.is_extra("x__complete.png") and not spectral.is_extra("x__Color.png") and not spectral.is_extra("x__L630.png")
    assert spectral.capture_of("0610_lettuce_5A/2026-06-10_09-58-27__Color.png") == ("0610_lettuce_5A", "2026-06-10_09-58-27")
    assert spectral.read_sbit(band_png([.1] * 6, 11)) == 11 and spectral.read_sbit(band_png([.1] * 6, 12)) == 12
    assert spectral.read_sbit(colour_png()) is None
    # the same 16-bit value is half the reflectance when the file says 11 bits; on the common scale both read the same
    dn = np.array([32760], np.uint16)
    assert abs(float(spectral.reflectance(dn, 12)[0]) - 0.5) < 1e-4 and abs(float(spectral.reflectance(dn, 11)[0]) - 0.25) < 1e-4
    assert int(spectral.unify(dn, 12)[0]) == 32760 and int(spectral.unify(dn, 11)[0]) == 16380
    assert abs(16380 / spectral.UNIT - 0.25) < 1e-6


def test_formulas_are_plantcv_and_safe():
    """Every shipped row that names PlantCV gives exactly what PlantCV's own function gives on the same pixels."""
    from plantcv import plantcv as pcv
    rng = np.random.default_rng(1)
    B = spectral.KNOWN
    cube = rng.uniform(0.03, 0.6, (7, 9, len(B))).astype(np.float64)
    hsi = pcv.Spectral_data(array_data=cube, max_wavelength=max(B), min_wavelength=min(B), max_value=1.0, min_value=0.0, d_type=cube.dtype,
                            wavelength_dict={float(w): i for i, w in enumerate(B)}, samples=9, lines=7, interleave="bil", wavelength_units="nm",
                            array_type="datacube", pseudo_rgb=None, filename="test", default_bands=None)
    rows = indices.rows(B)
    checked = 0
    for r in rows:
        if "PlantCV" not in r["source"] or not r["available"]:
            continue
        ours = indices.evaluate(indices.parse(r["formula"])[0], {int(w): cube[..., B.index(b)] for w, b in r["uses"].items()})
        theirs = getattr(pcv.spectral_index, r["key"])(hsi, distance=20).array_data
        assert np.allclose(ours, theirs, rtol=1e-9, atol=1e-12), r["key"]
        checked += 1
    assert checked == 23, checked
    by = {r["key"]: r for r in rows}
    assert not by["pri"]["available"] and by["pri"]["missing"] == [570]          # PlantCV would silently take 540 nm twice
    assert not by["psri"]["available"] and by["ndvi"]["uses"] == {"670": 680, "800": 800}
    for bad in ("__import__('os').system('x')", "R800 +", "open('x')", "x + 1", "R800.real", "3 + 4", "R800 if R680 else 1", "[R800]", "R" + "8" * 400):
        try:
            indices.parse(bad)
            raise AssertionError("accepted: " + bad)
        except ValueError:
            pass
    assert indices.parse("（R800 − R680）÷（R800 + R680）")[1] == [680, 800] and indices.parse("sqrt(R800 ^ 2) * max(R540, R600)")[1] == [540, 600, 800]


def test_cut_gives_reflectance_indices_and_band_cutouts():
    eid = client.post("/api/exps", json={"name": "spectral"}).json()["id"]
    cap = "2026-06-10_09-58-27"
    bands(eid, cap)                                                   # bands first, colour photo after: order must not matter
    fr = post(eid, f"{cap}__Color.png", colour_png())
    assert fr["n_bands"] == 16 and len(fr["plants"]) == 6, fr
    assert "skipped" in post(eid, f"{cap}__LNDVI.png", colour_png())  # vendor index picture: not a frame, not a band
    assert len(client.get(f"/api/exps/{eid}/frames").json()) == 1
    made = client.post(f"/api/exps/{eid}/frames/{fr['id']}/cut").json()
    assert made["summary"]["cut"]["n"] == 6, made["summary"]
    e = client.get(f"/api/exps/{eid}").json()
    n_idx = len(spectral.index_keys())
    assert e["spectral_keys"][:2] == ["refl_405", "refl_430"] and "ndvi" in e["spectral_keys"] and len(e["spectral_keys"]) == 16 + n_idx and n_idx >= 25
    assert e["spectral_stale"] == 0 and e["n_band_cutouts"] == 6
    import store
    recs = sorted((r for r in store.list_imgs(eid)), key=lambda r: r["meta"]["plant"])
    for k, r in enumerate(recs):                                      # plants are numbered in reading order = CENTRES order
        v = r["spectral"]["values"]
        for nm in spectral.KNOWN:
            assert abs(v[f"refl_{nm}"] - 100 * plant_refl(nm, k)) < 0.03, (k, nm, v[f"refl_{nm}"])
        r8, r68, r73, r54 = plant_refl(800, k), plant_refl(680, k), plant_refl(730, k), plant_refl(540, k)
        assert abs(v["ndvi"] - (r8 - r68) / (r8 + r68)) < 2e-3                    # PlantCV: 800 and 670 -> the 680 nm band
        assert abs(v["ndre"] - (r8 - r73) / (r8 + r73)) < 2e-3                    # 790 -> 800, 720 -> 730
        assert abs(v["ci_green"] - (r8 / r54 - 1)) < 5e-3
        assert abs(v["ari"] - (1 / r54 - 1 / plant_refl(700, k))) < 2e-2
        assert abs(v["wi"] - plant_refl(900, k) / plant_refl(980, k)) < 2e-3
        assert "pri" not in v and "pri" in r["spectral"]["not_computed"]
        assert r["spectral"]["rim_removed"] and r["spectral"]["saturated_px"] == 0 and r["spectral"]["sbit"]["630"] == 11
        assert 0.9 * r["traits"]["area"] < r["spectral"]["n_px"] < r["traits"]["area"]
        assert spectral.crop_path(eid, r["id"]).exists()
    # the band cut-outs: one picture to look at, and files for the collaborators' database
    one = recs[2]
    pic = client.get(f"/api/exps/{eid}/images/{one['id']}/bands.jpg")
    assert pic.status_code == 200 and pic.headers["content-type"] == "image/jpeg" and len(pic.content) > 5000
    mp = client.get(f"/api/exps/{eid}/images/{one['id']}/map/ndvi.jpg")
    lo, hi = map(float, mp.headers["x-range"].split(","))
    assert mp.status_code == 200 and lo <= one["spectral"]["values"]["ndvi"] <= hi + 1e-6
    assert client.get(f"/api/exps/{eid}/images/{one['id']}/map/refl_630.jpg").status_code == 200
    assert client.get(f"/api/exps/{eid}/images/{one['id']}/map/pri.jpg").status_code == 404          # no band close enough: no map
    med, sd = one["spectral"]["spread"]["ndvi"]
    assert abs(med - one["spectral"]["values"]["ndvi"]) < 1e-3 and sd < 1e-3                       # a uniform plant: no spread
    # the values added in v0.15 for the shape and the colour of the cut-out
    tr = one["traits"]
    assert 175 < tr["longest_path"] < 185 and 0 <= tr["eccentricity"] < 0.2 and 178 < tr["ellipse_major"] < 183 and tr["lab_a"] < -30 and 0 < tr["lab_l"] < 100, tr
    old = dict(one, traits={k: v for k, v in tr.items() if k not in ("eccentricity", "lab_a", "longest_path")})
    store.save_img(eid, old)
    assert client.get(f"/api/exps/{eid}").json()["traits_old"] == 1
    assert client.post(f"/api/exps/{eid}/traits/upgrade").json() == dict(plants=1)
    again = store.load_img(eid, one["id"])["traits"]
    assert again["eccentricity"] == tr["eccentricity"] and again["lab_a"] == tr["lab_a"] and again["area"] == tr["area"] and client.get(f"/api/exps/{eid}").json()["traits_old"] == 0
    import cv2, zipfile
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/exps/{eid}/cutouts.zip", params={"bands": True}).content))
    names = z.namelist()
    stem = [n for n in names if n.endswith("plant-03.png")][0][:-4]
    assert f"{stem}_mask.png" in names and sum(n.startswith(stem + "_L") for n in names) == 16
    colour = cv2.imdecode(np.frombuffer(z.read(stem + ".png"), np.uint8), cv2.IMREAD_UNCHANGED)
    raw630 = z.read(stem + "_L630.png")
    b630 = cv2.imdecode(np.frombuffer(raw630, np.uint8), cv2.IMREAD_UNCHANGED)
    b800 = cv2.imdecode(np.frombuffer(z.read(stem + "_L800.png"), np.uint8), cv2.IMREAD_UNCHANGED)
    mask = cv2.imdecode(np.frombuffer(z.read(stem + "_mask.png"), np.uint8), cv2.IMREAD_UNCHANGED)
    assert b630.dtype == np.uint16 and b630.shape == colour.shape[:2] == mask.shape and spectral.read_sbit(raw630) == 12
    assert np.array_equal(mask > 0, colour[..., 3] > 0) and (b630[mask == 0] == 0).all()      # same pixels as the colour cut-out, background 0
    # one scale for every band, whatever the instrument wrote: 630 nm came as 11 bits, 800 nm as 12 bits
    assert abs(np.median(b630[mask > 0]) / 655.2 - 100 * plant_refl(630, 2)) < 0.05
    assert abs(np.median(b800[mask > 0]) / 655.2 - 100 * plant_refl(800, 2)) < 0.05
    man = z.read("manifest.csv").decode("utf-8-sig")
    assert "refl_630" in man.splitlines()[0] and "反射率(%) = 像素值 ÷ 655.2" in z.read("README.txt").decode()
    assert not any("_L630" in n for n in zipfile.ZipFile(io.BytesIO(client.get(f"/api/exps/{eid}/cutouts.zip").content)).namelist())
    # the values reach the comparison, the growth view, the spectrum chart and the Excel file
    client.post(f"/api/exps/{eid}/frames/folders", json={"plants_each": 3})        # A-1 = plants 1-3, A-2 = plants 4-6
    client.post(f"/api/exps/{eid}/frames/{fr['id']}/cut")
    lights = sorted({r["meta"]["light"] for r in store.list_imgs(eid)})
    sp = client.get(f"/api/exps/{eid}/spectrum").json()
    assert sp["wavelengths"] == spectral.KNOWN and sp["date"] == "2026-06-10" and sp["lights"] == lights
    for s in sp["series"]:
        assert s["n"] > 0 and len(s["points"]) == 16
    g = client.get(f"/api/exps/{eid}/growth", params={"trait": "ndvi"}).json()
    assert g["trait"] == "ndvi" and g["n_rows"] == 6
    import pandas as pd
    x = client.get(f"/api/exps/{eid}/export.xlsx")
    pp = pd.read_excel(io.BytesIO(x.content), sheet_name="per_plant")
    assert {"refl_630", "ndvi", "wi", "spectral_px"} <= set(pp.columns) and pp["ndvi"].notna().all()
    how = pd.read_excel(io.BytesIO(x.content), sheet_name="how_measured")
    wp = pd.read_excel(io.BytesIO(x.content), sheet_name="spectral_within_plant")
    assert {"image_id", "value", "mean", "median", "sd"} <= set(wp.columns) and len(wp) == 6 * (16 + n_idx)
    assert {"longest_path", "eccentricity", "lab_a"} <= set(pp.columns)
    assert {"ndvi", "refl_630"} <= set(how["column"]) and how[how["column"] == "ndvi"]["formula"].iloc[0].startswith("(R800 - R670) / (R800 + R670)")


def test_custom_formulas_and_deleting_the_band_photos():
    eid = client.post("/api/exps", json={"name": "spectral formulas"}).json()["id"]
    cap = "2026-06-14_09-00-00"
    fr = post(eid, f"{cap}__Color.png", colour_png())
    bands(eid, cap)
    client.post(f"/api/exps/{eid}/frames/{fr['id']}/cut")
    import store
    lst = client.get("/api/indices").json()
    assert lst["bands"] == spectral.KNOWN and {"ndvi", "pri"} <= {r["key"] for r in lst["rows"]} and lst["hidden"] == 0
    ndvi = next(r for r in lst["rows"] if r["key"] == "ndvi")
    assert ndvi["origin"] == "default" and "PlantCV" in ndvi["source"] and ndvi["available"]
    # try a formula before saving: bands it would use, a value for an example leaf
    chk = client.post("/api/indices/check", json={"key": "x", "formula": "(R770 - R630) / (R770 + R630)"}).json()
    assert chk["uses"] == {"630": 630, "770": 770} and abs(chk["example"] - (0.28 - 0.12) / 0.40) < 1e-9
    assert client.post("/api/indices/check", json={"key": "x", "formula": "R531 / R570"}).json()["missing"] == [570]
    assert client.post("/api/indices/check", json={"key": "x", "formula": "R800 +"}).status_code == 400
    # add the vendor's NDVI as a custom row: plants are stale until recomputed, then carry it
    r = client.put("/api/indices/ndvi_vendor", json={"key": "ndvi_vendor", "name": "廠商 NDVI", "formula": "(R770 − R630) ÷ (R770 + R630)", "source": "vendor formula.txt"})
    assert r.status_code == 200 and r.json()["origin"] == "custom" and r.json()["formula"] == "(R770 - R630) / (R770 + R630)"
    assert client.get(f"/api/exps/{eid}").json()["spectral_stale"] == 6
    assert client.post(f"/api/exps/{eid}/spectral/recompute").json() == dict(plants=6, current=0)
    e = client.get(f"/api/exps/{eid}").json()
    assert e["spectral_stale"] == 0 and "ndvi_vendor" in e["spectral_keys"]
    v = sorted(store.list_imgs(eid), key=lambda r: r["meta"]["plant"])[0]["spectral"]["values"]
    assert abs(v["ndvi_vendor"] - (plant_refl(770, 0) - 0.12) / (plant_refl(770, 0) + 0.12)) < 2e-3
    assert "ndvi_vendor" in client.get("/api/meta").json()["spectral"]["labels"]
    # edit a shipped row, delete another: both are local changes that can be undone
    assert client.put("/api/indices/ndvi", json={"key": "ndvi", "name": "NDVI", "formula": "(R800 - R630) / (R800 + R630)"}).json()["origin"] == "edited"
    assert client.delete("/api/indices/wi").json() == dict(ok=True)
    lst = client.get("/api/indices").json()
    assert "wi" not in {r["key"] for r in lst["rows"]} and lst["hidden"] == 1
    client.post(f"/api/exps/{eid}/spectral/recompute")
    v = sorted(store.list_imgs(eid), key=lambda r: r["meta"]["plant"])[0]["spectral"]["values"]
    assert "wi" not in v and abs(v["ndvi"] - (plant_refl(800, 0) - 0.12) / (plant_refl(800, 0) + 0.12)) < 2e-3
    exp = client.get("/api/indices/export.json").json()
    assert "ndvi_vendor" in exp["items"] and exp["items"]["ndvi"]["formula"] == "(R800 - R630) / (R800 + R630)" and "wi" not in exp["items"]
    # names that would clash, bad keys and bad formulas are refused
    for key, formula in (("area", "R800"), ("refl_800", "R800"), ("Bad Key", "R800"), ("ok_key", "R800 / x"), ("ok_key", "")):
        assert client.put(f"/api/indices/{key}", json={"key": key, "formula": formula}).status_code == 400, key
    assert client.delete("/api/indices/nope").status_code == 404
    # one click frees the big band photos; the plants keep numbers and band cut-outs and can still be recomputed
    st = client.get(f"/api/exps/{eid}/bands/storage").json()
    assert st["deletable_frames"] == 1 and st["not_ready_frames"] == 0 and st["deletable_bytes"] == st["bytes"] > 0
    out = client.post(f"/api/exps/{eid}/bands/delete_photos").json()
    assert out["frames"] == 1 and out["freed_bytes"] == st["bytes"]
    assert client.get(f"/api/exps/{eid}/bands/storage").json()["bytes"] == 0
    f1 = client.get(f"/api/exps/{eid}/frames").json()[0]
    assert f1["n_bands"] == 16 and f1["bands_deleted"]
    client.post("/api/indices/restore")                                          # shipped rows back; the custom row stays
    lst = client.get("/api/indices").json()
    assert lst["hidden"] == 0 and next(r for r in lst["rows"] if r["key"] == "ndvi")["origin"] == "default" and "ndvi_vendor" in {r["key"] for r in lst["rows"]}
    assert client.post(f"/api/exps/{eid}/spectral/recompute").json()["plants"] == 6
    v = sorted(store.list_imgs(eid), key=lambda r: r["meta"]["plant"])[0]["spectral"]["values"]
    assert "wi" in v and abs(v["ndvi"] - (plant_refl(800, 0) - 0.08) / (plant_refl(800, 0) + 0.08)) < 2e-3
    assert client.get(f"/api/exps/{eid}/images/{store.list_imgs(eid)[0]['id']}/bands.jpg").status_code == 200
    client.delete("/api/indices/ndvi_vendor")
    assert "ndvi_vendor" not in {r["key"] for r in client.get("/api/indices").json()["rows"]}
    client.post(f"/api/exps/{eid}/spectral/recompute")


def test_bands_after_cut_and_missing_bands():
    eid = client.post("/api/exps", json={"name": "spectral late"}).json()["id"]
    cap = "2026-06-12_10-00-00"
    fr = post(eid, f"{cap}__Color.png", colour_png())
    client.post(f"/api/exps/{eid}/frames/{fr['id']}/cut")
    import store
    assert all("spectral" not in r for r in store.list_imgs(eid))                  # no band photos: shape traits only
    assert client.get(f"/api/exps/{eid}").json()["spectral_keys"] == []
    assert client.get(f"/api/exps/{eid}/spectrum").json()["series"] == []
    assert client.get(f"/api/exps/{eid}/images/{store.list_imgs(eid)[0]['id']}/bands.jpg").status_code == 404
    bands(eid, cap, skip=(800,))                                                  # one band is missing
    out = client.post(f"/api/exps/{eid}/frames/spectral").json()
    assert out == dict(frames=1, plants=6, waiting=0), out
    v = store.list_imgs(eid)[0]["spectral"]["values"]
    assert "refl_630" in v and "refl_800" not in v and "ndvi" not in v and "npci" in v      # indices that need 800 nm are left out
    assert client.post(f"/api/exps/{eid}/frames/spectral").json()["plants"] == 0          # nothing new: nothing redone
    bands(eid, cap)                                                                # the missing band arrives
    assert client.post(f"/api/exps/{eid}/frames/spectral").json()["plants"] == 6
    assert "ndvi" in store.list_imgs(eid)[0]["spectral"]["values"]
    # a band photo of another size, an 8-bit file and a file without sBIT are refused with a reason
    import cv2
    small = cv2.imencode(".png", np.zeros((10, 10), np.uint16))[1].tobytes()
    assert "sBIT" in post(eid, f"{cap}__L630.png", small)["skipped"]
    assert "16-bit" in post(eid, f"{cap}__L630.png", cv2.imencode(".png", np.zeros((H, W), np.uint8))[1].tobytes())["skipped"]


def test_bands_from_a_folder_of_another_name_find_the_colour_photo_by_capture_time():
    """Colour photos came from a copy that holds only the colour photos; the bands come later from the instrument's
    folder, whose name (or depth) is another one."""
    import store
    eid = client.post("/api/exps", json={"name": "spectral other folder"}).json()["id"]
    cap, other = "2026-06-13_10-00-00", "2026-06-13_10-05-00"
    fr = post(eid, f"{cap}__Color.png", colour_png(), folder="copy of colour photos")
    import cv2
    second = cv2.imdecode(np.frombuffer(colour_png(), np.uint8), cv2.IMREAD_COLOR)
    second[0, 0] = 9                                                                 # another photo, not the same bytes
    fr2 = post(eid, f"{other}__Color.png", cv2.imencode(".png", second)[1].tobytes(), folder="copy of colour photos")
    assert fr2["id"] != fr["id"]
    for f in (fr, fr2):
        client.post(f"/api/exps/{eid}/frames/{f['id']}/cut")
    bands(eid, cap, folder="PIC/0613_lettuce_A")
    assert post(eid, f"{cap}__Color.png", colour_png(), folder="PIC/0613_lettuce_A")["duplicate"]     # the same photo is not taken twice
    assert client.post(f"/api/exps/{eid}/frames/spectral").json() == dict(frames=1, plants=6, waiting=0)
    recs = {r["id"]: r for r in store.list_imgs(eid)}
    cut = {f["id"]: f for f in client.get(f"/api/exps/{eid}/frames").json()}
    assert cut[fr["id"]]["n_bands"] == 16 and cut[fr2["id"]]["n_bands"] == 0             # only the capture whose bands came
    assert sum("spectral" in r for r in recs.values()) == 6
    # the same capture time under two folder names, none of them the frame's: no guess
    bands(eid, other, folder="X")
    n_bands = lambda: {f["id"]: f["n_bands"] for f in client.get(f"/api/exps/{eid}/frames").json()}[fr2["id"]]
    assert n_bands() == 16
    bands(eid, other, folder="Y")
    assert n_bands() == 0
    # deleting the frame takes the band photos it used with it
    assert spectral.band_dir(eid, f"copy of colour photos/{cap}__Color.png").exists()
    client.delete(f"/api/exps/{eid}/frames/{fr['id']}")
    assert not spectral.band_dir(eid, f"PIC/0613_lettuce_A/{cap}__Color.png").exists()


def test_overexposed_band_is_left_out():
    eid = client.post("/api/exps", json={"name": "spectral saturated"}).json()["id"]
    cap = "2026-06-20_14-16-06"
    bands(eid, cap, skip=(405,))
    import cv2
    img = np.full((H, W), 65535, np.uint16)                                        # L405 came out white: over-exposed
    png = cv2.imencode(".png", img)[1].tobytes()
    chunk = b"sBIT" + bytes([12])
    r = post(eid, f"{cap}__L405.png", png[:33] + struct.pack(">I", 1) + chunk + struct.pack(">I", zlib.crc32(chunk)) + png[33:])
    assert r["band"]["nm"] == 405
    fr = post(eid, f"{cap}__Color.png", colour_png())
    client.post(f"/api/exps/{eid}/frames/{fr['id']}/cut")
    import store
    for r in store.list_imgs(eid):
        sp = r["spectral"]
        assert sp["dropped_bands"] == [405] and sp["saturated_px"] == sp["n_px"]
        assert "refl_405" not in sp["values"] and "refl_430" in sp["values"] and "ndvi" in sp["values"]       # only what needs 405 nm is missing
    client.post(f"/api/exps/{eid}/frames/folders", json={"plants_each": 6, "groups": {"A": "A"}})
    client.post(f"/api/exps/{eid}/frames/{fr['id']}/cut")
    sp = client.get(f"/api/exps/{eid}/spectrum").json()
    assert sp["overexposed"] == {"405": 6} and 405 not in sp["wavelengths"]


def test_analysis_from_cutouts_without_cutting():
    """Cut in one experiment, download the ZIP, take it into another experiment (or another computer): same numbers."""
    src = client.post("/api/exps", json={"name": "cut here"}).json()["id"]
    cap = "2026-06-18_09-00-00"
    bands(src, cap)
    fr = post(src, f"{cap}__Color.png", colour_png())
    client.post(f"/api/exps/{src}/frames/folders", json={"plants_each": 6, "groups": {"A": "A"}, "batch": "run9"})
    client.post(f"/api/exps/{src}/frames/{fr['id']}/cut")
    import store, zipfile
    a = {(r["meta"]["light"], r["meta"]["plant"]): r for r in store.list_imgs(src)}
    zdata = client.get(f"/api/exps/{src}/cutouts.zip", params={"bands": True}).content
    # 1. the ZIP as it is
    dst = client.post("/api/exps", json={"name": "analyse there"}).json()["id"]
    res = client.post(f"/api/exps/{dst}/cutouts/zip", files={"file": ("cutouts.zip", zdata, "application/zip")}).json()
    assert res["plants"] == 6 and res["added"] == 6 and res["with_bands"] == 6 and not res["skipped"] and not res["problems"], res
    b = {(r["meta"]["light"], r["meta"]["plant"]): r for r in store.list_imgs(dst)}
    assert set(a) == set(b) and all(r["meta"]["batch"] == "run9" and r["meta"]["date"] == "2026-06-18" and r["meta"]["image_source"] == "cut_import" for r in b.values())
    for k in a:
        for key, v in a[k]["spectral"]["values"].items():
            assert abs(b[k]["spectral"]["values"][key] - v) < 1e-6, (k, key)
        assert abs(b[k]["traits"]["area"] - a[k]["traits"]["area"]) <= 0.01 * a[k]["traits"]["area"] and b[k]["condition"]
    e = client.get(f"/api/exps/{dst}").json()
    assert len(e["conditions"]) == 1 and "ndvi" in e["spectral_keys"] and client.get(f"/api/exps/{dst}/spectrum").json()["lights"] == ["A-1"]
    assert client.post(f"/api/exps/{dst}/cutouts/zip", files={"file": ("cutouts.zip", zdata, "application/zip")}).json()["duplicate"] == 6      # twice: nothing doubles
    assert len(store.list_imgs(dst)) == 6
    # 2. the unpacked files, a plant at a time, without the manifest: the fields come from the folders
    dst2 = client.post("/api/exps", json={"name": "analyse from files"}).json()["id"]
    z = zipfile.ZipFile(io.BytesIO(zdata))
    stem = [n for n in z.namelist() if n.endswith("plant-02.png")][0][:-4]
    group = [n for n in z.namelist() if n.startswith(stem)]
    out = client.post(f"/api/exps/{dst2}/cutouts", files=[("files", (n.split("/")[-1], z.read(n), "image/png")) for n in group], data={"paths": group}).json()
    assert len(out["plants"]) == 1 and out["plants"][0]["n_bands"] == 16 and not out["plants"][0]["problems"], out
    r = store.list_imgs(dst2)[0]
    assert (r["meta"]["batch"], r["meta"]["date"], r["meta"]["light"], r["meta"]["plant"]) == ("run9", "2026-06-18", "A-1", 2)
    assert abs(r["spectral"]["values"]["ndvi"] - a[("A-1", 2)]["spectral"]["values"]["ndvi"]) < 1e-6
    # 3. a band file on another scale (an instrument file renamed) is not used, and the reason is given
    odd = client.post(f"/api/exps/{dst2}/cutouts", files=[("files", ("x_plant-07.png", z.read(stem + ".png"), "image/png")),
                                                         ("files", ("x_plant-07_L630.png", band_png([.1] * 6, 11)[:], "image/png"))], data={"paths": ["x_plant-07.png", "x_plant-07_L630.png"]}).json()
    assert odd["plants"][0]["n_bands"] == 0 and odd["plants"][0]["problems"]
    assert client.post(f"/api/exps/{dst2}/cutouts/zip", files={"file": ("x.zip", b"not a zip", "application/zip")}).status_code == 400
