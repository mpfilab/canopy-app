"""Frame mode: one raw photo with several plants -> one cut-out per whole plant.

The instrument's own per-plant images are cut along fixed grid cells, so a leaf that crosses a cell border is
cut off. Here every plant keeps all the leaves that are connected to it, wherever they lie in the photo.

  1. plant pixels   LAB a <= threshold (green) and LAB L >= min_l (drops sensor noise in the dark corners);
                    connected pieces smaller than speck_px are dropped. With stress=True (the experiment's stress
                    option, v0.16) yellow / brown tissue that hangs on a plant is added (yellow_brown below); without
                    it nothing changes. The default threshold is 120, not the 115 of
                    the tray mode: on the instrument's frames (black cloth, grey-white chamber, no soil-coloured
                    background outside the pots) 115 leaves out pale midribs, petioles and dim seedlings
                    (6 seedlings of 2026-06-02: 5-46 % fewer pixels than at 124; 6 plants of 06-14: 7-11 % fewer),
                    while from 120 to 124 the area changes by <= 2 % (8 % for one 460 px seedling).
  2. seeds          one point per plant. Proposed automatically (propose_seeds), then moved / added / removed
                    by the user. Several seeds may carry the same plant number (to claim a leaf that went to the
                    wrong plant); a seed with plant number 0 marks pixels that belong to no plant ("ignore").
  3. assignment     every plant pixel goes to the seed with the cheapest path *through plant pixels*
                    (cost per pixel step = 1 + edge_k x local edge strength, so a path that crosses the dark line
                    between two overlapping leaves costs more). Computed at work_scale of the photo with
                    skimage.graph.MCP_Geometric (cheapest-path distance from all seeds) and
                    skimage.segmentation.watershed on that distance map (= which seed the path came from).
  4. loose pieces   a piece no seed can reach through plant pixels joins the plant whose pixels are nearest,
                    when the gap is <= gap_px; otherwise it stays unassigned (shown in grey, not cut out).
  4b. manual regions a polygon drawn by the user: every plant pixel inside it goes to the plant the user named
                    (0 = no plant), whatever the steps above decided. This is the fallback when plants overlap so
                    much that seeds cannot separate them.
  5. cut-out        bounding box of the plant + margin px, RGBA, alpha = the plant's pixels. Same pixel grid as
                    the photo (no resampling), so a scale measured on the photo applies to the cut-outs.

Where two plants touch, the border between them is an estimate: the photo does not show which leaf lies on top
of which plant's petiole. `contacts` lists those pairs so a person can look at them.
"""
import cv2
import numpy as np

DEFAULTS = dict(threshold=120, min_l=20, speck_px=60, n_plants=0, merge_px=40, sig_frac=0.05,
                work_scale=0.5, edge_k=3.0, gap_px=60, snap_px=60, margin=30, edge_run=10, contact_px=20,
                peak_sigma=0.6, peak_floor=2.0, peak_dist=2.0, peak_rel=0.3,
                # v0.16: how the leaves of one plant are grouped. "disc" = a plant is one dense disc of leaves (lettuce);
                # "stem" = a plant is a few large leaves that meet at one point (banana). Set by the experiment's plant type.
                grouping="disc", tip_frac=0.4, max_tips=8, gap_cost=4.0,
                # v0.16: stress experiments. False = only green pixels are plant (as before); True = yellow / brown tissue
                # that hangs on a plant counts too (yellow_brown). Set by the experiment (exp["stress"]).
                stress=False, yb_l=70, yb_b=138, yb_a=150, yb_min_px=60, yb_reach=16)
GROUPINGS = ("disc", "stem")

FORMULAS_FRAME = {
    "threshold": "植株像素 = LAB a ≤ 閾值（綠色，預設 120）而且 LAB L ≥ min_l（去掉暗角的感光雜訊）。黑布背景的整張影像用 120：115 會漏掉偏白的葉脈、葉柄和很暗的小苗 / plant pixels: green and not almost black",
    "speck_px": "小於這個像素數的碎點丟掉 / pieces smaller than this are dropped",
    "stress": "逆境選項（整個實驗設定）：除了綠色，再把「黃褐色」像素算進植株：LAB b ≥ yb_b（偏黃，預設 138）、a ≤ yb_a（不偏紅，150）、L ≥ yb_l（不暗，70；盆土和盆緣比較暗），"
              "而且是實心的一塊（經 3×3 開運算後 ≥ yb_min_px 像素，去掉每片葉子邊緣一個像素的混色），沿著黃褐像素可以連到綠色植株（空隙 ≤ yb_reach 像素）；"
              "被植株包住的黃褐斑點不論大小都算 / stress option: yellow-brown tissue attached to a plant counts as plant",
    "n_plants": "這張照片有幾株；只用在自動找中心點。0 = 自動：先分團，再看每一團的冠層有幾個「密集的中心」（見 seeds_auto）。"
                "葉片大面積重疊、或一株特別小時仍可能數錯，數錯就自己填株數 / plants in the photo, only used to propose the seeds; 0 = counted automatically",
    "seeds_auto": "自動中心點：間距 < merge_px 的碎片先併成一團；面積 ≥ 最大團 × sig_frac 的團至少算一株。"
                  "株數自動時：把植株像素模糊成「冠層密度」（高斯模糊，σ = max(peak_sigma × 最厚處的半寬, peak_floor × merge_px)），"
                  "密度的局部高點（彼此相距 ≥ peak_dist × σ、高度 ≥ 最高點 × peak_rel）各算一株，所以葉片相接的幾株也分得開；"
                  "一團裡有幾個高點就用 k-means 分成幾群。有填株數時：團數不夠就把最大的團用 k-means 分開。"
                  "中心點放在該群重心附近最厚的地方 / one seed per blob; a blob holds as many plants as its smoothed canopy has peaks",
    "seeds_stem": "香蕉這類「幾片大葉在假莖匯合」的植株：間距 < merge_px 的碎片先併成一團，一團算一株（有填株數時取最大的幾團；團數不夠時把最大的團用 k-means 分開）。"
                  "中心點 = 葉片匯合的地方：先找葉尖（沿著植株像素走，離已找到的葉尖最遠的點；距離 < tip_frac × 最遠兩個葉尖的距離就停，最多 max_tips 個），"
                  "再取「沿著植株像素走到所有葉尖的路程總和最短」的那個像素。只有兩個葉尖時取兩者路程的中點 / one plant per group of leaves; the seed sits where the paths to the leaf tips meet",
    "assign": "每個植株像素歸給「沿著植株像素走過去成本最低」的中心點；每走一個像素的成本 = 1 + edge_k × 邊緣強度（0–1），"
              "所以穿過兩片重疊葉片之間暗線的路徑比較貴 / cheapest path through plant pixels, edges cost more",
    "gap_px": "中心點走不到的碎片：離最近的植株 ≤ 這麼多像素就併入那一株，否則不歸給任何一株（灰色，不切出）/ loose pieces join the nearest plant within this gap",
    "regions": "手動圈選：使用者畫的多邊形裡面，所有植株像素都歸給指定的那一株（或「不是植株」），蓋過自動分配的結果；依畫的先後順序套用 / a hand-drawn polygon overrides the automatic assignment",
    "margin": "切出的影像 = 植株的外接方框 + 這麼多像素的透明邊，不縮放 / cut-out = bounding box + this margin, never resampled",
    "touches_frame": "植株像素在照片邊緣上連續 ≥ edge_run 個 = 植株超出照片，面積是低估值 / the plant runs out of the photo",
    "contacts": "兩株相接的邊界長度 ≥ contact_px 就列出來：分界是估計的，請人看圖確認 / pairs of plants that touch; the border is an estimate",
    "order": "編號順序：中心點先分成排（同一排 = 位置相差 < 0.5 × 最近鄰距離的中位數），再照選定的方向編號；預設是每排由左到右、由上排到下排，和學生資料庫相同。可以整個實驗設定一次，個別照片另外選 / numbering order, see ORDERS",
}

IGNORE = 255          # label of pixels claimed by an "ignore" seed (plant number 0)


def _green(lab, p):
    return (lab[..., 1] <= int(p["threshold"])) & (lab[..., 0] >= int(p["min_l"]))


def _no_specks(mask, min_px):
    n, cl, st, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), 8)
    keep = np.zeros(n, bool)
    keep[1:] = st[1:, 4] >= int(min_px)
    return keep[cl]


def _holes(mask):
    """Pixels outside the mask that the mask encloses (not connected to the border of the picture)."""
    n, cl = cv2.connectedComponents((~mask).astype(np.uint8), 4)
    edge = np.unique(np.concatenate([cl[0], cl[-1], cl[:, 0], cl[:, -1]]))
    inner = np.ones(n, bool)
    inner[edge] = False
    inner[0] = False
    return inner[cl]


def yellow_brown(lab, green, plant, p):
    """v0.16 stress option: the yellow / tan / brown pixels that belong to a plant (dead or dying leaf tissue).

    A pixel is a candidate when it is not green by the rule above, is yellowish (LAB b >= yb_b), not reddish
    (a <= yb_a) and not dark (L >= yb_l: pot soil and the pot's rim are darker, the cloth is black, the chamber wall
    and perlite are grey, b ~ 128-131). Candidates count when
      - they are a solid piece (survive a 3x3 opening, which removes the one-pixel mixed rim every leaf has against
        the cloth, and the piece has >= yb_min_px pixels) and the piece hangs on the green plant: reachable from green
        pixels through candidate pixels, bridging gaps of up to yb_reach px (a dried petiole is a few pixels wide);
      - or they lie in a hole of the plant (a spot inside a leaf), whatever their size.
    Returns the pixels to add to `plant` (the green pixels after the speck filter)."""
    L, a, b = lab[..., 0], lab[..., 1], lab[..., 2]
    cand = ~green & (L >= int(p["yb_l"])) & (b >= int(p["yb_b"])) & (a <= int(p["yb_a"]))
    if not cand.any() or not plant.any():
        return np.zeros_like(cand)
    solid = _no_specks(cv2.morphologyEx(cand.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)) > 0, p["yb_min_px"])
    k = int(p["yb_reach"]) + 1                # growing both sides by half of it closes a gap of yb_reach px
    link = cv2.dilate((plant | cand).astype(np.uint8), np.ones((k, k), np.uint8))
    n, cl = cv2.connectedComponents(link, 8)
    on = np.zeros(n, bool)
    on[np.unique(cl[plant])] = True
    on[0] = False
    add = solid & on[cl]
    add |= cand & (cv2.dilate(add.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0)      # the rim the opening took off those pieces
    add |= cand & _holes(plant | add)
    return add


def plant_pixels(bgr, p):
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
    green = _green(lab, p)
    mask = _no_specks(green, p["speck_px"])
    if p.get("stress"):
        mask |= yellow_brown(lab, green, mask, p)
    return mask


def tissue_split(bgr, mask, p=None):
    """(green, yellow_brown) parts of a plant's pixels: green = passes the green rule (LAB a <= threshold, L >= min_l),
    yellow_brown = the rest. Works on a whole photo and on a cut-out (same pixels, so the same answer).
    Not used for the canopy values: the PI (2026-12-15) wants the canopy measured as one piece, because the line between
    yellowing and healthy tissue is not sharp enough at whole-plant scale. Kept for the per-leaf analysis."""
    p = dict(DEFAULTS, **(p or {}))
    m = mask > 0
    green = _green(cv2.cvtColor(np.ascontiguousarray(bgr[..., :3]), cv2.COLOR_BGR2LAB), p) & m
    return green, m & ~green


def _thickest_near(dt, ys, xs, cy, cx):
    """The pixel of a cluster that is deepest inside the plant, among those near the cluster's centroid."""
    r = 0.5 * np.sqrt(((ys - cy) ** 2 + (xs - cx) ** 2).mean()) + 1
    near = (ys - cy) ** 2 + (xs - cx) ** 2 <= r * r
    if not near.any():
        near = np.ones(len(ys), bool)
    k = np.flatnonzero(near)[np.argmax(dt[ys[near], xs[near]])]
    return int(xs[k]), int(ys[k])


def _peaks_per_blob(small, joined_labels, dt, blobs, p, s):
    """How many plants each blob holds when the count is not given: the peaks of the smoothed canopy.
    Lettuce that touches its neighbours forms one blob, but each plant is still a dense disc of leaves: blurring the
    plant pixels with a Gaussian about as wide as the thickest part of a plant leaves one hill per plant.
        sigma = max(peak_sigma x D, peak_floor x merge_px)    D = largest distance-to-background in the photo
        a peak counts when it is >= peak_rel x the highest peak and >= peak_dist x sigma from a higher one
    The floor keeps seedlings (several small leaves each) from being counted leaf by leaf: with a blur wider than a
    seedling every blob has at most one peak, i.e. one plant per blob as before.
    Checked on 88 instrument frames with the plant count from the lab database (2026-06-02 ... 06-30, 2-6 plants):
    right count in 85 (one-per-blob: 62); the 40 frames of large touching plants: 40 (one-per-blob: 18).
    Within peak_sigma 0.5-0.8, peak_floor 1.6-3.0, peak_dist 1.5-2.5 the score stays 83-85."""
    from skimage.feature import peak_local_max
    d_max = max(float(dt[joined_labels == b].max()) for b in blobs)
    sigma = max(float(p["peak_sigma"]) * d_max, float(p["peak_floor"]) * float(p["merge_px"]) * s)
    dens = cv2.GaussianBlur(small.astype(np.float32), (0, 0), sigma)
    pk = peak_local_max(dens, min_distance=max(1, int(round(float(p["peak_dist"]) * sigma))),
                        threshold_rel=float(p["peak_rel"]), exclude_border=False)
    inside = [int(joined_labels[y, x]) for y, x in pk]
    return [inside.count(b) for b in blobs]


def _geo(cost, starts):
    """Cheapest-path distance through the cells of `cost` (>= 0) from the start cells; unreachable = inf."""
    from skimage.graph import MCP_Geometric
    return MCP_Geometric(cost, fully_connected=True).find_costs(starts)[0]


def hub_of(plant, region, p):
    """Where the leaves of one plant meet, on a small mask. plant = the plant's pixels; region = those pixels plus
    the gaps that the merge bridged (walking through a gap costs gap_cost per step instead of 1).
        leaf tips   the pixel farthest (along the plant) from the thickest spot, then the pixel farthest from it,
                    then again and again the pixel farthest from all tips found so far, while it is at least
                    tip_frac x the distance between the first two (at most max_tips).
        hub         the plant pixel with the smallest sum of path lengths to the tips. With three or more leaves
                    that is where they join: moving into one leaf shortens one path and lengthens all the others.
                    With two tips: the middle of the path between them.
    Returns ((x, y), [(x, y) of the tips]). Banana photos, 12 frames with 1-3 plants: the hub fell on or beside the
    pseudostem in every plant (looked at by eye, 2026-12-12)."""
    cost = np.where(plant, 1.0, np.where(region, float(p["gap_cost"]), -1.0))
    ys, xs = np.nonzero(plant)
    dt = cv2.distanceTransform(plant.astype(np.uint8), cv2.DIST_L2, 3)
    k = int(np.argmax(dt[ys, xs]))

    def far(d):
        v = np.where(plant & np.isfinite(d), d, -1.0)
        j = int(np.argmax(v))
        return (j // v.shape[1], j % v.shape[1]), float(v.flat[j])

    t1, _ = far(_geo(cost, [(int(ys[k]), int(xs[k]))]))
    dist = [_geo(cost, [t1])]
    t2, diam = far(dist[0])
    tips = [t1]
    if diam > 0:
        tips.append(t2)
        dist.append(_geo(cost, [t2]))
        while len(tips) < int(p["max_tips"]):
            t, v = far(np.minimum.reduce(dist))
            if v < float(p["tip_frac"]) * diam:
                break
            tips.append(t)
            dist.append(_geo(cost, [t]))
    obj = np.sum(dist, axis=0) if len(dist) >= 3 else np.maximum.reduce(dist)
    obj = np.where(plant & np.isfinite(obj), obj, np.inf)
    j = int(np.argmin(obj))
    return (j % obj.shape[1], j // obj.shape[1]), [(int(x), int(y)) for y, x in tips]


def propose_seeds_stem(mask, n_plants, p, with_tips=False):
    """Seeds for plants made of a few large leaves that meet at a stem (banana): one plant per group of leaves.
    [(x, y)] in reading order; with_tips=True -> ([(x, y)], [[(x, y) leaf tips of that plant]])."""
    h, w = mask.shape
    s = 0.25
    small = cv2.resize(mask.astype(np.uint8) * 255, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) > 0
    k = max(1, int(round(float(p["merge_px"]) * s)))
    joined = cv2.dilate(small.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    n, joined_labels, _, _ = cv2.connectedComponentsWithStats(joined, 8)
    cl = np.where(small, joined_labels, 0)
    areas = np.bincount(cl.ravel(), minlength=n)[1:]
    if not len(areas) or areas.max() == 0:
        return ([], []) if with_tips else []
    order = np.argsort(-areas)
    sig = [int(i) + 1 for i in order if areas[i] >= float(p["sig_frac"]) * areas.max()]
    want = int(n_plants)
    if want <= 0:
        share = {b: 1 for b in sig}
    elif len(sig) >= want:
        share = {b: 1 for b in sig[:want]}
    else:                                                # plants that touch: the largest groups hold several
        share = {b: 1 for b in sig}
        for _ in range(want - len(sig)):
            b = max(share, key=lambda q: areas[q - 1] / (share[q] + 1))
            share[b] += 1
    seeds, tips = [], []
    for b, kk in share.items():
        part, region = cl == b, joined_labels == b
        if kk == 1:
            groups = [part]
        else:                                            # split by position first, then find each part's own hub
            from sklearn.cluster import KMeans
            ys, xs = np.nonzero(part)
            pts = np.column_stack([xs, ys]).astype(np.float32)
            sub = pts[np.random.default_rng(0).choice(len(pts), min(len(pts), 20000), replace=False)]
            lab = KMeans(kk, n_init=8, random_state=0).fit(sub).predict(pts)
            groups = []
            for j in range(kk):
                g = np.zeros_like(part)
                g[ys[lab == j], xs[lab == j]] = True
                groups.append(g)
        cost = np.where(part, 1.0, np.where(region, float(p["gap_cost"]), -1.0))
        for turn in range(3 if kk > 1 else 1):           # touching plants: hubs -> every pixel to the hub nearest along the plant -> hubs again
            found = []
            for g in groups:
                if not g.any():
                    continue
                n_g, cg, st, _ = cv2.connectedComponentsWithStats((g | (region & ~part)).astype(np.uint8), 8)     # the hub is looked for in the largest connected piece
                big = 1 + int(np.argmax([int((g & (cg == i)).sum()) for i in range(1, n_g)]))
                found.append(hub_of(g & (cg == big), cg == big, p))
            if kk == 1 or turn == 2 or len(found) < 2:
                break
            dist = np.stack([_geo(cost, [(y, x)]) for (x, y), _ in found])
            near = np.argmin(dist, axis=0)
            groups = [part & (near == j) & np.isfinite(dist[j]) for j in range(len(found))]
        up = lambda q: (min(max(int(round((q[0] + 0.5) / s)), 0), w - 1), min(max(int(round((q[1] + 0.5) / s)), 0), h - 1))
        for (x, y), tp in found:
            seeds.append(up((x, y)))
            tips.append([up(t) for t in tp])
    order = reading_order(seeds)
    seeds, tips = [seeds[i] for i in order], [tips[i] for i in order]
    return (seeds, tips) if with_tips else seeds


def propose_seeds(mask, n_plants, p):
    """[(x, y)] in reading order; fewer than n_plants when the photo has fewer plants."""
    if p.get("grouping") == "stem":
        return propose_seeds_stem(mask, n_plants, p)
    h, w = mask.shape
    s = 0.25                                             # seeds need no precision: work on a quarter-size mask
    small = cv2.resize(mask.astype(np.uint8) * 255, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) > 0     # any plant pixel in the cell
    k = max(1, int(round(float(p["merge_px"]) * s)))
    joined = cv2.dilate(small.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    n, joined_labels, _, _ = cv2.connectedComponentsWithStats(joined, 8)
    cl = np.where(small, joined_labels, 0)
    areas = np.bincount(cl.ravel(), minlength=n)[1:]
    if not len(areas) or areas.max() == 0:
        return []
    order = np.argsort(-areas)
    sig = [int(i) + 1 for i in order if areas[i] >= float(p["sig_frac"]) * areas.max()]
    dt = cv2.distanceTransform(small.astype(np.uint8), cv2.DIST_L2, 3)
    if int(n_plants) <= 0:                               # count the plants: every sizeable blob holds at least one
        share = {b: max(1, k) for b, k in zip(sig, _peaks_per_blob(small, joined_labels, dt, sig, p, s))}
    elif len(sig) >= int(n_plants):
        share = {b: 1 for b in sig[:int(n_plants)]}
    else:                                                # too few blobs: the largest hold several plants
        share = {b: 1 for b in sig}
        for _ in range(int(n_plants) - len(sig)):
            b = max(share, key=lambda q: areas[q - 1] / (share[q] + 1))
            share[b] += 1
    seeds = []
    for b, kk in share.items():
        ys, xs = np.nonzero(cl == b)
        if kk == 1:
            groups = [np.ones(len(ys), bool)]
        else:
            from sklearn.cluster import KMeans
            pts = np.column_stack([xs, ys]).astype(np.float32)
            sub = pts[np.random.default_rng(0).choice(len(pts), min(len(pts), 20000), replace=False)]
            km = KMeans(kk, n_init=8, random_state=0).fit(sub)
            lab = km.predict(pts)
            groups = [lab == j for j in range(kk)]
        for g in groups:
            if g.any():
                x, y = _thickest_near(dt, ys[g], xs[g], ys[g].mean(), xs[g].mean())
                seeds.append((int(round((x + 0.5) / s)), int(round((y + 0.5) / s))))
    seeds = [(min(max(x, 0), w - 1), min(max(y, 0), h - 1)) for x, y in seeds]
    return [seeds[i] for i in reading_order(seeds)]


# How the plants of a photo are numbered. "row" = row after row, "col" = column after column; then the direction
# inside a row / column and the direction in which the rows / columns follow each other.
ORDERS = {
    "row_lr_tb": "橫排：每排由左到右，由上排到下排（1 2 3 / 4 5 6）— 學生資料庫的順序",
    "row_rl_tb": "橫排：每排由右到左，由上排到下排（3 2 1 / 6 5 4）",
    "row_lr_bt": "橫排：每排由左到右，由下排到上排（4 5 6 / 1 2 3）",
    "row_rl_bt": "橫排：每排由右到左，由下排到上排（6 5 4 / 3 2 1）",
    "col_tb_lr": "直排：每排由上到下，由左排到右排（1 3 5 / 2 4 6）",
    "col_tb_rl": "直排：每排由上到下，由右排到左排（5 3 1 / 6 4 2）",
    "col_bt_lr": "直排：每排由下到上，由左排到右排（2 4 6 / 1 3 5）",
    "col_bt_rl": "直排：每排由下到上，由右排到左排（6 4 2 / 5 3 1）",
}
DEFAULT_ORDER = "row_lr_tb"


def reading_order(points, order=DEFAULT_ORDER):
    """Indices of the points in numbering order (see ORDERS). Points are grouped into rows (or columns): a point
    starts a new row when it lies more than 0.5 x the median nearest-neighbour distance beyond the row's mean."""
    if len(points) < 2:
        return list(range(len(points)))
    kind, inner, outer = (order if order in ORDERS else DEFAULT_ORDER).split("_")
    pts = np.asarray(points, float)
    if kind == "col":                                   # columns = rows of the transposed photo
        pts = pts[:, ::-1]
    # after this, numbering always runs along +x inside a row and along +y from row to row
    pts = pts * np.array([-1.0 if inner in ("rl", "bt") else 1.0, -1.0 if outer in ("rl", "bt") else 1.0])
    d = np.hypot(pts[:, None, 0] - pts[None, :, 0], pts[:, None, 1] - pts[None, :, 1])
    np.fill_diagonal(d, np.inf)
    tol = 0.5 * float(np.median(d.min(1)))
    by_y = np.argsort(pts[:, 1])
    rows, row = [], [int(by_y[0])]
    for i in by_y[1:]:
        if pts[i, 1] - np.mean(pts[row, 1]) < tol:
            row.append(int(i))
        else:
            rows.append(row)
            row = [int(i)]
    rows.append(row)
    return [i for r in rows for i in sorted(r, key=lambda q: pts[q, 0])]


def assign(bgr, mask, seeds, p, regions=None):
    """seeds = [dict(x, y, plant)] (plant 0 = ignore); regions = [dict(plant, points=[[x, y], ...])] drawn by hand.
    Returns (labels uint8 at full size, info)."""
    from skimage.graph import MCP_Geometric
    from skimage.segmentation import watershed
    h, w = mask.shape
    s = float(p["work_scale"])
    sm = cv2.resize(mask.astype(np.uint8) * 255, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) > 0        # any plant pixel in the cell
    sh, sw = sm.shape
    grey = cv2.GaussianBlur(cv2.cvtColor(cv2.resize(bgr, (sw, sh), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2LAB)[..., 0],
                            (0, 0), 1.5).astype(np.float32)
    g = np.hypot(cv2.Sobel(grey, cv2.CV_32F, 1, 0), cv2.Sobel(grey, cv2.CV_32F, 0, 1))
    top = float(np.percentile(g[sm], 95)) if sm.any() else 1.0
    cost = np.where(sm, 1.0 + float(p["edge_k"]) * np.clip(g / max(top, 1e-6), 0, 1), -1.0)
    markers = np.zeros((sh, sw), np.int32)
    starts, off = [], []
    snap = float(p["snap_px"]) * s
    my, mx = np.nonzero(sm)
    for k, sd in enumerate(seeds):
        x, y = min(max(int(sd["x"] * s), 0), sw - 1), min(max(int(sd["y"] * s), 0), sh - 1)
        if not sm[y, x]:
            if not len(mx):
                off.append(k)
                continue
            j = int(np.argmin((mx - x) ** 2 + (my - y) ** 2))
            if np.hypot(mx[j] - x, my[j] - y) > snap:
                off.append(k)
                continue
            x, y = int(mx[j]), int(my[j])
        markers[y, x] = int(sd["plant"]) or IGNORE
        starts.append((y, x))
    lab = np.zeros((sh, sw), np.int32)
    if starts:
        dist, _ = MCP_Geometric(cost, fully_connected=True).find_costs(starts)
        reach = np.isfinite(dist) & sm
        lab = watershed(np.where(reach, dist, 0), markers, mask=reach).astype(np.int32)
        # loose pieces: nearest plant within gap_px (repeat, so a chain of pieces can join one after another)
        gap = float(p["gap_px"]) * s
        for _ in range(4):
            todo = sm & (lab == 0)
            if not todo.any() or not (lab > 0).any():
                break
            n, cl, _, _ = cv2.connectedComponentsWithStats(todo.astype(np.uint8), 8)
            d, idx = cv2.distanceTransformWithLabels((lab == 0).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
            src = np.zeros(idx.max() + 1, np.int32)
            src[idx[lab > 0]] = lab[lab > 0]
            changed = False
            for c in range(1, n):
                m = cl == c
                dm = np.where(m, d, np.inf)
                j = int(np.argmin(dm))
                if dm.flat[j] <= gap:
                    lab[m] = src[idx.flat[j]]
                    changed = True
            if not changed:
                break
    full = cv2.resize(lab.astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST)
    full[~mask] = 0
    for _ in range(2):            # plant pixels on a rim that the coarse grid missed take the label next to them
        rim = mask & (full == 0)
        if not rim.any():
            break
        near = cv2.dilate(full, np.ones((3, 3), np.uint8))
        full[rim] = near[rim]
    for rg in regions or []:      # hand-drawn polygons win over everything above
        poly = np.zeros((h, w), np.uint8)
        cv2.fillPoly(poly, [np.asarray(rg["points"], np.int32).reshape(-1, 1, 2)], 1)
        full[(poly > 0) & mask] = int(rg["plant"]) or IGNORE
    # pairs of plants that touch: neighbouring pixels (left-right, up-down) with different plant labels
    pairs = {}
    for a, b in ((full[:, :-1], full[:, 1:]), (full[:-1, :], full[1:, :])):
        diff = (a != b) & (a > 0) & (b > 0) & (a != IGNORE) & (b != IGNORE)
        lo, hi = np.minimum(a[diff], b[diff]).astype(np.int32), np.maximum(a[diff], b[diff]).astype(np.int32)
        for key, n in zip(*np.unique(lo * 256 + hi, return_counts=True)):
            pairs[int(key)] = pairs.get(int(key), 0) + int(n)
    contacts = [dict(plants=[k // 256, k % 256], length_px=v) for k, v in sorted(pairs.items()) if v >= float(p["contact_px"])]
    plants = []
    run = int(p["edge_run"])
    for k in sorted({int(sd["plant"]) for sd in list(seeds) + list(regions or []) if int(sd["plant"]) > 0}):
        m = full == k
        area = int(m.sum())
        if not area:
            plants.append(dict(plant=k, area=0, bbox=None, touches=[], pieces=0))
            continue
        ys, xs = np.nonzero(m)
        x0, x1, y0, y1 = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
        touches = [side for side, line in (("left", m[:, 0]), ("right", m[:, -1]), ("top", m[0, :]), ("bottom", m[-1, :]))
                   if _longest(line) >= run]
        pieces = cv2.connectedComponents(m[y0:y1 + 1, x0:x1 + 1].astype(np.uint8), connectivity=8)[0] - 1
        plants.append(dict(plant=k, area=area, bbox=[x0, y0, x1 - x0 + 1, y1 - y0 + 1], touches=touches, pieces=int(pieces),
                           cx=int(xs.mean()), cy=int(ys.mean())))
    un = mask & (full == 0)
    info = dict(plants=plants, contacts=contacts, seeds_off_plant=off,
                unassigned_px=int(un.sum()), ignored_px=int((full == IGNORE).sum()), plant_px=int(mask.sum()))
    return full, info


def _longest(v):
    d = np.diff(np.concatenate(([0], v.astype(np.int8), [0])))
    a, b = np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]
    return int((b - a).max()) if len(a) else 0


def cut_plant(bgr, labels, plant, margin):
    """(BGRA cut-out, [x, y, w, h] of the cut-out in photo coordinates; x and y may be negative = transparent margin)."""
    m = labels == plant
    ys, xs = np.nonzero(m)
    if not len(xs):
        return None, None
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    mg = int(margin)
    out = np.zeros((y1 - y0 + 2 * mg, x1 - x0 + 2 * mg, 4), np.uint8)
    sub = m[y0:y1, x0:x1]
    out[mg:mg + (y1 - y0), mg:mg + (x1 - x0), :3] = bgr[y0:y1, x0:x1] * sub[..., None]
    out[mg:mg + (y1 - y0), mg:mg + (x1 - x0), 3] = sub * 255
    return out, [int(x0 - mg), int(y0 - mg), int(out.shape[1]), int(out.shape[0])]


PALETTE = [(60, 180, 255), (255, 140, 60), (90, 220, 90), (230, 90, 230), (60, 230, 230), (255, 90, 120),
           (170, 255, 60), (255, 200, 60), (150, 120, 255), (60, 255, 170), (255, 60, 200), (200, 200, 60)]   # BGR


def colour_of(plant):
    return PALETTE[(int(plant) - 1) % len(PALETTE)]


def draw_overlay(bgr, mask, labels, max_side=1600):
    """The photo (brightened when dark) with each plant tinted and outlined in its colour; unassigned pieces in grey."""
    h, w = labels.shape
    f = min(1.0, max_side / max(h, w))
    img = cv2.resize(bgr, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else bgr.copy()
    lab = cv2.resize(labels, (img.shape[1], img.shape[0]), interpolation=cv2.INTER_NEAREST)
    msk = cv2.resize(mask.astype(np.uint8), (img.shape[1], img.shape[0]), interpolation=cv2.INTER_NEAREST) > 0
    p99 = float(np.percentile(img[msk], 99)) if msk.any() else 255.0
    if p99 < 150:                                        # seedling photos are very dark: stretch for display only
        img = np.clip(img.astype(np.float32) * (200.0 / max(p99, 1.0)), 0, 255).astype(np.uint8)
    out = img.copy()
    t = max(2, int(round(3 * f * max(h, w) / 1600)))
    for k in np.unique(lab):
        if k == 0:
            continue
        col = (150, 150, 150) if k == IGNORE else colour_of(k)
        m = lab == k
        out[m] = (0.72 * img[m] + 0.28 * np.array(col)).astype(np.uint8)
        cs, _ = cv2.findContours(m.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        cv2.drawContours(out, cs, -1, col, t)
    un = msk & (lab == 0)
    if un.any():
        out[un] = (0.5 * img[un] + 0.5 * np.array((200, 200, 200))).astype(np.uint8)
    return out


def segment_frame(bgr, seeds=None, params=None, regions=None):
    """seeds=None -> propose them. Returns dict(mask, labels, seeds, info, params)."""
    p = dict(DEFAULTS, **(params or {}))
    mask = plant_pixels(bgr, p)
    auto = seeds is None
    if auto:
        seeds = [dict(x=x, y=y, plant=k) for k, (x, y) in enumerate(propose_seeds(mask, p["n_plants"], p), 1)]
    labels, info = assign(bgr, mask, seeds, p, regions)
    info["auto_seeds"] = auto
    return dict(mask=mask, labels=labels, seeds=seeds, info=info, params=p)
