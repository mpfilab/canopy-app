"""Guide figures (frontend/public/guide/measure_*.jpg): the two sample plants with every measurement line.
Run from backend/:  python ../scripts/guide_figs.py <experiment dir holding the two sample photos> <out dir>"""
import sys, json, pathlib
import numpy as np, cv2
sys.path.insert(0, ".")
import traits, store
src, out = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
for iid, name in (("i00003", "measure_elongated"), ("i00002", "measure_compact")):
    rec = json.loads((src / "images" / f"{iid}.json").read_text())
    img = cv2.imread(str(src / "images" / f"{iid}.orig.png"), cv2.IMREAD_UNCHANGED)
    if img.ndim == 2: img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    regions = cv2.imread(str(src / "images" / f"{iid}.regions.png"), cv2.IMREAD_UNCHANGED).astype(np.int32)
    m = store.included_mask(regions, rec["regions"])
    t = traits.traits_from_mask(img[..., :3], m)
    g = traits.geometry(m)
    print(name, img.shape, {k: t[k] for k in ("area", "hull_area", "solidity", "longest_path", "ellipse_major", "ellipse_minor", "eccentricity")},
          "drawn L", round(g["path"][2], 2), "ellipse", [round(v, 2) for v in g["ellipse"][1]])
    ys, xs = np.nonzero(m)
    pad = int(0.12 * max(np.ptp(ys), np.ptp(xs))) + 20
    y0, y1, x0, x1 = max(0, ys.min() - pad), min(m.shape[0], ys.max() + pad), max(0, xs.min() - pad), min(m.shape[1], xs.max() + pad)
    pic = traits.draw_measure(img, m, max_side=10 ** 6)[y0:y1, x0:x1]    # drawn on the whole photo, as the app does, then cut out
    s = min(1.0, 820 / max(pic.shape[:2]))
    pic = cv2.resize(pic, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else pic
    cv2.imwrite(str(out / f"{name}.jpg"), pic, [cv2.IMWRITE_JPEG_QUALITY, 86])
    print(" ->", pic.shape)
