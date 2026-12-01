"""Tray mode (many plants in one top-view photo). Segmentation unchanged from the
class-demo rehearsal build (2026-11-18, acceptance in canopy_demo_20261118/rehearsal/bgtest)."""
import base64, datetime
import cv2, numpy as np
from plantcv import plantcv as pcv

pcv.params.debug = None

BRONZE_B = 155   # LAB b ≥ this counts as yellow/bronze leaf (only in leaf="green_red")

FORMULAS = {
    "area": "植株像素數 / plant pixel count",
    "hull_area": "凸包面積 / convex hull area (px)",
    "solidity": "area / hull_area",
    "spread": "hull_area / area",
    "perimeter": "輪廓周長 / contour perimeter (px)",
    "width": "外框寬 / bounding-box width (px)",
    "height": "外框高 / bounding-box height (px)",
    "hue": "植株像素平均色相 (OpenCV HSV, 0–179) / mean hue of plant pixels",
    "leaf_mode": "green: LAB a ≤ 閾值；green_red: 另加 LAB b ≥ %d 且 a < 150、HSV S > 60、LAB L > 70（紅銅色葉）/ green_red also keeps yellow-bronze pixels" % BRONZE_B,
    "merge_px": "葉片間距小於約這麼多像素就算同一株（膨脹核大小）/ leaves closer than this many px count as one plant",
    "edge": "植株像素碰到照片邊緣（面積可能被截斷）/ plant pixels touch the image border",
}

def segment(img, threshold: int, min_area: int, leaf: str = "green", merge_px: int = 15, hue_min: int = 30, hue_max: int = 85):
    a = pcv.rgb2gray_lab(rgb_img=img, channel="a")              # green → low 'a'
    mask = pcv.threshold.binary(gray_img=a, threshold=threshold, object_type="dark")
    if leaf == "green_red":
        # red/bronze leaves have soil-like 'a' but are clearly yellower (high LAB b) than soil.
        # Exclude red pots (a ≥ 150), grey/white background (low saturation) and dark shadows.
        bronze = pcv.threshold.binary(gray_img=pcv.rgb2gray_lab(rgb_img=img, channel="b"), threshold=BRONZE_B, object_type="light")
        not_pot = pcv.threshold.binary(gray_img=a, threshold=150, object_type="dark")
        sat = pcv.threshold.binary(gray_img=pcv.rgb2gray_hsv(rgb_img=img, channel="s"), threshold=60, object_type="light")
        bright = pcv.threshold.binary(gray_img=pcv.rgb2gray_lab(rgb_img=img, channel="l"), threshold=70, object_type="light")
        bronze = pcv.logical_and(pcv.logical_and(bronze, not_pot), pcv.logical_and(sat, bright))
        mask = pcv.logical_or(mask, bronze)
        hue_min = 10                                             # bronze/red leaves have hue ~14–25
    mask = pcv.fill(bin_img=mask, size=50)
    # merge leaves of one rosette: label on a dilated copy, apply labels to the real mask
    # merge_px: leaves closer than ~this many pixels are joined into one plant.
    # It depends on magnification (px per mm), which the app cannot know without a scale card → user slider.
    ksize = max(1, int(merge_px))
    merged = cv2.dilate(mask, np.ones((ksize, ksize), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(merged)
    h, w = mask.shape
    hue = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)[:, :, 0]
    keep = []
    for i in range(1, n):
        px = (lab == i) & (mask > 0)
        real = int(px.sum())
        if real < min_area:
            continue
        green = hue_min <= float(hue[px].mean()) <= hue_max   # drops grey/white edge artefacts
        if not green:
            continue
        # edge test on the REAL plant pixels (the dilated blob can reach the edge when the leaf does not).
        # Plants that touch the edge are kept but flagged: their area may be cut off by the frame.
        ys, xs = np.nonzero(px)
        sides = int(xs.min() == 0) + int(ys.min() == 0) + int(xs.max() == w - 1) + int(ys.max() == h - 1)
        if sides >= 3:            # a "plant" spanning the frame is background (e.g. soil at a too-high threshold)
            continue
        edge = sides > 0
        x, y, bw, bh, _ = st[i]
        keep.append((y + bh / 2, x + bw / 2, i, edge, bh))
    # number plants top→bottom, left→right (row bands = ~ median plant height)
    if keep:
        band = max(np.median([k[4] for k in keep]), 1)
        keep.sort(key=lambda t: (round(t[0] / band), t[1]))
    labeled = np.zeros(mask.shape, np.int32)
    edges = []
    for new, k in enumerate(keep, 1):
        labeled[(lab == k[2]) & (mask > 0)] = new
        edges.append(k[3])
    # diagnostics for the warnings (all returned to the user — glass-box)
    a_i = np.asarray(a, int)
    outside = merged == 0                                   # clearly background
    near = float(((a_i > threshold) & (a_i <= threshold + 4) & outside).sum() / max(outside.sum(), 1))
    mask_px = int((mask > 0).sum())
    kept = float((labeled > 0).sum() / mask_px) if mask_px else 1.0
    diag = {            "coverage": round(float(mask_px / mask.size), 4),
            "kept_fraction": round(kept, 4),
            "background_near_threshold": round(near, 4)}
    return mask, labeled, len(keep), edges, diag

def warnings_for(n, edges, diag):
    msgs = []
    if diag["coverage"] > 0.05 and diag["kept_fraction"] < 0.6:
        msgs.append("閾值過高：遮罩中有 %.0f%% 不是植株（多半是背景）/ threshold too high: %.0f%% of the mask is not plant"
                    % ((1 - diag["kept_fraction"]) * 100, (1 - diag["kept_fraction"]) * 100))
    if diag["background_near_threshold"] > 0.15:
        msgs.append("背景顏色太接近閾值（%.0f%% 背景只差 4 以內），葉緣和陰影可能被算進植株，請降低閾值或換對比較大的背景 / "
                    "background is close to the threshold: leaf rims and shadows may be counted"
                    % (diag["background_near_threshold"] * 100))
    if any(edges):
        ids = [str(i) for i, e in enumerate(edges, 1) if e]
        msgs.append("第 %s 株碰到照片邊緣，面積可能被截斷 / plant %s touches the image edge; area may be cut off"
                    % ("、".join(ids), ", ".join(ids)))
    if n == 0:
        msgs.append("沒有偵測到植株 / no plants detected")
    return msgs

def analyze_tray(img, threshold=115, min_area=1500, merge_px=15, leaf="green", filename=""):
    if leaf not in ("green", "green_red"):
        raise ValueError("leaf must be green or green_red")
    mask, labeled, n, edges, diag = segment(img, threshold, min_area, leaf, merge_px)
    plants = []
    if n:
        pcv.outputs.clear()
        pcv.analyze.size(img=img, labeled_mask=labeled, n_labels=n, label="plant")
        obs = pcv.outputs.observations
        hsv_h = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)[:, :, 0]
        for k in range(1, n + 1):
            o = obs[f"plant_{k}"]
            area, hull = float(o["area"]["value"]), float(o["convex_hull_area"]["value"])
            ys, xs = np.nonzero(labeled == k)
            plants.append({
                "id": k, "area": area, "hull_area": hull,
                "solidity": round(area / hull, 4) if hull else None,
                "spread": round(hull / area, 4) if area else None,
                "perimeter": float(o["perimeter"]["value"]),
                "width": float(o["width"]["value"]), "height": float(o["height"]["value"]),
                "hue": round(float(hsv_h[labeled == k].mean()), 2),
                "cx": int(xs.mean()), "cy": int(ys.mean()),
                "edge": edges[k - 1],
            })
    # overlay: plants magenta, ids in white
    ov = img.copy(); ov[labeled > 0] = (255, 0, 255)
    for k, e in enumerate(edges, 1):                      # edge-touching plants in orange
        if e: ov[labeled == k] = (0, 140, 255)
    ov = cv2.addWeighted(img, 0.45, ov, 0.55, 0)
    for p in plants:
        cv2.putText(ov, str(p["id"]), (p["cx"] - 20, p["cy"] + 15), cv2.FONT_HERSHEY_SIMPLEX, 1.6, (255, 255, 255), 4)
    s = 1200 / max(ov.shape[:2])
    ok, png = cv2.imencode(".jpg", cv2.resize(ov, None, fx=s, fy=s), [cv2.IMWRITE_JPEG_QUALITY, 85])
    return {
        "n_plants": n, "plants": plants,
        "overlay": "data:image/jpeg;base64," + base64.b64encode(png).decode(),
        "params": {"threshold": threshold, "min_area": min_area, "merge_px": merge_px, "leaf": leaf, "filename": filename,
                   "analyzed_at": datetime.datetime.now().isoformat(timespec="seconds"),
                   "image_size": list(img.shape[:2])},
        "formulas": FORMULAS,
        "diagnostics": diag,
        "coverage": diag["coverage"],
        "messages": (msgs := warnings_for(n, edges, diag)),
        "message": " ｜ ".join(msgs) or None,
    }
