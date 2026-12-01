"""Single-plant mode: one target plant per image.

Input is usually a background-removed RGBA export (plant = alpha > 0, background
transparent). Images without a usable alpha channel fall back to the tray-mode colour
threshold (LAB a, optional red/bronze leaves).

Every candidate part of the image becomes a *region* the user can click to include or
exclude, so a human can correct the automatic choice in one click:
  target          the plant this image is about (included)
  neighbour       a separate piece that belongs to another plant (excluded)
  split_neighbour part of the target blob that looks like a neighbour's leaves entering
                  from a cut frame edge (excluded, image flagged for review)
  piece           other part of a split target blob (included)
"""
import numpy as np
import cv2

DEFAULTS = dict(source="auto", speck_px=200, hole_px=300, split_px=41, cut_run=40,
                centre_sigma=0.5, threshold=115, leaf="green", merge_px=15, min_area=1500,
                # v0.4 (real instrument crops: seedlings of a few thousand px, leaves in separate pieces)
                speck_frac=0.02, speck_min=30, hole_frac=0.01, join_frac=0.35, join_max_px=60, edge_run=20, detached_frac=0.15,
                # v0.5 (masks cut by a straight line somewhere inside the crop, e.g. the instrument's sam31 masks)
                line_k=5.0,
                # v0.7 (cut-outs made by the frame mode: every alpha pixel was already given to this plant)
                trust_mask=False)

FORMULAS_SINGLE = {
    "source": "auto: 有透明背景就用 alpha>0 當植株，否則用顏色閾值 / alpha>0 when the image has a transparent background, else colour threshold",
    "speck_px": "小於這個像素數的碎點丟掉（3D 去背的雜點）/ specks smaller than this are dropped",
    "hole_px": "葉片內小於這個像素數的孔補起來；葉片之間較大的空隙不補 / only holes smaller than this are filled",
    "target": "目標株 = 面積 × exp(-(d / (0.5 × 半對角線))²) 最大的區塊，d = 區塊重心到畫面中心 / the region with the largest area × centre-proximity score",
    "cut_run": "區塊在最外側的同一列/行上有 ≥ 這麼多像素 = 被畫面直線裁切（自然葉緣不會這麼直）/ a straight crop line",
    "split_px": "目標株被裁切時，用這個直徑的圓形 opening 在細窄處切開，再把像素還給最近的片段；從裁切邊進來、位於主體外側的片段標為疑似鄰株 / opening diameter used to split a cut target at narrow necks",
    "speck_frac": "小苗用：碎點門檻 = 最大區塊面積 × 這個比例，夾在 speck_min 和 speck_px 之間（大株仍是 speck_px）；補洞門檻同理用 hole_frac / small plants: speck and hole limits scale with the largest piece, never above speck_px / hole_px",
    "join_frac": "分開的葉片：和主角（含已併入的片段）的間隙 ≤ min(這個比例 × √主角面積, join_max_px) 的區塊算同一株；0 = 不合併 / detached pieces closer than this to the target are counted as the same plant",
    "line_k": "算進的區塊有一段筆直的邊（同一列/行上連續的邊緣像素，隔壁那一列/行整段都是空的）≥ max(cut_run, 這個倍數 × √區塊寬度) = 遮罩被一條直線切掉，面積是低估值；"
              "自然葉緣約 2×√寬度以下。0 = 不檢查 / a long, perfectly straight edge anywhere on an included region = the mask was cut by a line",
    "edge_run": "區塊在整張遮罩的最外緣（儀器每株格子的邊界）上有 ≥ max(這麼多, 2.5×√該邊長度) 個像素 = 從格子外伸進來的鄰株，不併入 / a piece cut by the cell edge is a neighbour, never joined",
    "detached_frac": "沒併入、也沒被格子邊界切到的區塊，面積 ≥ 主角 × 這個比例時標黃框請人確認 / a sizeable piece that was not joined asks for review",
    "trust_mask": "「整張切株」切出的影像：透明背景以外的每個像素都已經判給這一株，所以全部算進來，不再挑目標株、不找鄰株、不在細窄處切開 / cut-outs from the frame mode: every non-transparent pixel is the plant",
    "cut_by_frame": "目標株碰到畫面裁切線：植株超出畫面，面積是低估值 / the plant extends beyond the frame; area is a lower bound",
}


def frame_cut_sides(mask, cut_run):
    ys, xs = np.nonzero(mask)
    if not len(xs):
        return {}
    out = {}
    for side, arr, ext in (("left", xs, xs.min()), ("right", xs, xs.max()),
                           ("top", ys, ys.min()), ("bottom", ys, ys.max())):
        run = int((arr == ext).sum())
        if run >= cut_run:
            out[side] = run
    return out


def _longest_run(v):
    d = np.diff(np.concatenate(([0], v.astype(np.int8), [0])))
    start, end = np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]
    return int((end - start).max()) if len(start) else 0


def line_cut_sides(m, plant, cut_run, line_k):
    """Sides on which region `m` ends in a long, perfectly straight edge: a run of its pixels in one row (column) with
    nothing of the plant mask in the next row (column) all along. Unlike frame_cut_sides, the line may lie anywhere,
    not only on the outermost row: thin leftovers of the mask beyond the line do not hide it.
    A round leaf gives a run of about 2·√width; the limit is max(cut_run, line_k·√width)."""
    out = {}
    if line_k <= 0 or not m.any():
        return out
    for side, a, b in (("bottom", m, plant), ("top", m[::-1], plant[::-1]),
                       ("right", m.T, plant.T), ("left", m.T[::-1], plant.T[::-1])):
        edge = a.copy()
        edge[:-1] &= ~b[1:]
        need = max(cut_run, line_k * np.sqrt(int(a.any(0).sum()) + 1))
        cnt = edge.sum(1)
        best = 0
        for i in np.argsort(cnt)[::-1][:8]:
            if cnt[i] < need or cnt[i] <= best:
                break
            best = max(best, _longest_run(edge[i]))
        if best >= need:
            out[side] = best
    return out


def edge_sides(m, cell, edge_run):
    """Sides on which a piece is cut by the edge of the instrument's per-plant cell (= bounding box of the whole
    mask). A round leaf merely touching the edge gives a run of about 2·√width; a cut leaf gives much more."""
    ys, xs = np.nonzero(m)
    out = {}
    for side, arr, ext, span in (("left", xs, xs.min(), np.ptp(ys)), ("right", xs, xs.max(), np.ptp(ys)),
                                 ("top", ys, ys.min(), np.ptp(xs)), ("bottom", ys, ys.max(), np.ptp(xs))):
        if ext != cell[side]:
            continue
        run = int((arr == ext).sum())
        if run >= max(edge_run, 2.5 * np.sqrt(span + 1)):
            out[side] = run
    return out


def join_detached(clab, best, rest, p):
    """Leaves of the target that the mask left unconnected (thin petioles). A piece is the same plant when it is
    not cut by the cell edge / a straight line and lies within `join` px of the target or of a piece already joined."""
    ys, xs = np.nonzero(clab > 0)
    cell = dict(left=xs.min(), right=xs.max(), top=ys.min(), bottom=ys.max())
    join = min(float(p["join_frac"]) * np.sqrt(best["area"]), float(p["join_max_px"]))
    cand = []
    for c in rest:
        m = clab == c["cid"]
        c["edge"] = edge_sides(m, cell, int(p["edge_run"])) or frame_cut_sides(m, int(p["cut_run"]))
        if not c["edge"]:
            cand.append(c)
    union = clab == best["cid"]
    own = []
    changed = True
    while changed and cand:
        changed = False
        dt = cv2.distanceTransform((~union).astype(np.uint8), cv2.DIST_L2, 3)
        for c in list(cand):
            m = clab == c["cid"]
            gap = float(dt[m].min())
            if gap <= join:
                c["gap"] = round(gap, 1)
                union |= m
                own.append(c)
                cand.remove(c)
                changed = True
    return own, round(join, 1)


def fill_small_holes(mask, hole_px):
    inv = (~mask).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(inv, 4)
    small = np.zeros(n, bool)
    small[1:] = st[1:, 4] < hole_px
    return mask | small[lab]


def grow_pieces(mask, seeds):
    """Give every mask pixel the label of the nearest seed, moving only through the mask."""
    lab = seeds.astype(np.int32).copy()
    k = np.ones((3, 3), np.uint8)
    for _ in range(5000):
        todo = mask & (lab == 0)
        if not todo.any():
            break
        grown = cv2.dilate(lab.astype(np.float32), k).astype(np.int32)
        new = todo & (grown > 0)
        if not new.any():
            break
        lab[new] = grown[new]
    return lab


def has_alpha_background(rgba):
    if rgba.ndim != 3 or rgba.shape[2] != 4:
        return False
    a = rgba[..., 3]
    frac = float((a == 0).mean())
    return 0.02 < frac < 0.995


def plant_mask(img_bgra, p):
    """Return (mask, source, components_for_colour_mode or None)."""
    src = p["source"]
    if src == "auto":
        src = "alpha" if has_alpha_background(img_bgra) else "colour"
    if src == "alpha":
        if img_bgra.shape[2] != 4:
            raise ValueError("source=alpha but the image has no alpha channel")
        return img_bgra[..., 3] > 0, "alpha"
    from seg_tray import segment
    bgr = img_bgra[..., :3].copy()
    mask, labeled, n, edges, diag = segment(bgr, int(p["threshold"]), 0, p["leaf"], int(p["merge_px"]))
    return mask > 0, "colour"


def segment_single(img_bgra, params=None):
    p = dict(DEFAULTS, **(params or {}))
    h, w = img_bgra.shape[:2]
    raw, source = plant_mask(img_bgra, p)
    # 1. specks
    n, lab, st, _ = cv2.connectedComponentsWithStats(raw.astype(np.uint8), 8)
    speck_px, hole_px = int(p["speck_px"]), int(p["hole_px"])
    if source == "alpha" and n > 1:           # seedlings: limits follow the plant, never above the fixed ones
        biggest = float(st[1:, 4].max())
        speck_px = int(np.clip(float(p["speck_frac"]) * biggest, min(int(p["speck_min"]), speck_px), speck_px))
        hole_px = int(np.clip(float(p["hole_frac"]) * biggest, min(10, hole_px), hole_px))
    p = dict(p, speck_px_used=speck_px, hole_px_used=hole_px)
    keep = np.zeros(n, bool)
    keep[1:] = st[1:, 4] >= speck_px
    mask = keep[lab]
    specks = int((~keep[1:]).sum())
    mask = fill_small_holes(mask, hole_px)
    # 2. components (colour mode: leaves of one rosette joined by a dilation of merge_px)
    if source == "colour":
        k = max(1, int(p["merge_px"]))
        joined = cv2.dilate(mask.astype(np.uint8), np.ones((k, k), np.uint8))
        n, clab, _, _ = cv2.connectedComponentsWithStats(joined, 8)
        clab = np.where(mask, clab, 0)
        min_area = int(p["min_area"])
    else:
        n, clab, _, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), 8)
        min_area = speck_px
    half_diag = np.hypot(h, w) / 2
    comps = []
    for i in range(1, n):
        m = clab == i
        area = int(m.sum())
        if area < min_area:
            continue
        ys, xs = np.nonzero(m)
        cx, cy = float(xs.mean()), float(ys.mean())
        d = np.hypot(cx - w / 2, cy - h / 2)
        comps.append(dict(cid=i, area=area, cx=cx, cy=cy,
                          score=float(area * np.exp(-(d / (float(p["centre_sigma"]) * half_diag)) ** 2))))
    regions = np.zeros((h, w), np.int32)
    info = []
    flags = []
    if not comps:
        return dict(regions=regions, info=info, flags=["no_plant"], source=source, specks=specks, params=p)
    trust = bool(p.get("trust_mask")) and source == "alpha"
    comps.sort(key=lambda c: -(c["area"] if trust else c["score"]))
    best = comps[0]
    own = []
    if trust:                     # the frame mode already decided that all of this is one plant
        own = comps[1:]
        for c in own:
            c["gap"] = None
    elif source == "alpha" and len(comps) > 1 and float(p["join_frac"]) > 0:
        own, join_px = join_detached(clab, best, comps[1:], p)
        p = dict(p, join_px_used=join_px)
    others = [c for c in comps[1:] if c not in own]
    if others and others[0]["score"] > 0.5 * best["score"]:
        flags.append("ambiguous_target")
    # a sizeable piece that is neither joined nor cut by the cell edge: could be a far leaf of this plant
    if source == "alpha" and any(not c.get("edge") and c["area"] >= float(p["detached_frac"]) * best["area"] for c in others):
        flags.append("detached_piece")
    target = clab == best["cid"]
    plant_all = clab > 0
    # frame-mode cut-outs: the frame mode knows which plants ran out of the photo or touch a neighbour (see
    # store.process); a straight edge here is only the estimated border between two plants, not a cropping line
    tcut = {} if trust else frame_cut_sides(target, int(p["cut_run"]))
    rid = 0

    def add(m, role, included, extra=None):
        nonlocal rid
        rid += 1
        regions[m] = rid
        ys, xs = np.nonzero(m)
        cut = {} if trust else frame_cut_sides(m, int(p["cut_run"]))
        if included and source == "alpha" and not trust:
            line = {k: v for k, v in line_cut_sides(m, plant_all, int(p["cut_run"]), float(p["line_k"])).items() if k not in cut}
            if line:
                cut = dict(cut, **line)
                extra = dict(extra or {}, line_cut=sorted(line))
        info.append(dict(id=rid, role=role, included=included, area=int(m.sum()),
                         cx=int(xs.mean()), cy=int(ys.mean()), cut=cut, **(extra or {})))

    split_done = False
    if tcut and int(p["split_px"]) > 1 and not trust:
        flags.append("cut_by_frame")
        ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(p["split_px"]), int(p["split_px"])))
        op = cv2.morphologyEx(target.astype(np.uint8), cv2.MORPH_OPEN, ker)
        pn, pl, ps, _ = cv2.connectedComponentsWithStats(op, 8)
        big = np.zeros(pn, bool)
        big[1:] = ps[1:, 4] >= 2000
        seeds = np.where(big[pl], pl, 0)
        if big.sum() > 1:
            pieces = grow_pieces(target, seeds)
            ids = [j for j in np.unique(pieces) if j > 0]
            core = max(ids, key=lambda j: int((pieces == j).sum()))
            cy_, cx_ = np.nonzero(pieces == core)
            ext = dict(top=cy_.min(), bottom=cy_.max(), left=cx_.min(), right=cx_.max())
            hgt, wid = cy_.max() - cy_.min(), cx_.max() - cx_.min()
            add(pieces == core, "target", True)
            for j in ids:
                if j == core:
                    continue
                pm = pieces == j
                py, px = np.nonzero(pm)
                outside = [s for s in frame_cut_sides(pm, int(p["cut_run"]))
                           if (s == "top" and py.mean() < ext["top"] + 0.15 * hgt)
                           or (s == "bottom" and py.mean() > ext["bottom"] - 0.15 * hgt)
                           or (s == "left" and px.mean() < ext["left"] + 0.15 * wid)
                           or (s == "right" and px.mean() > ext["right"] - 0.15 * wid)]
                if outside:
                    add(pm, "split_neighbour", False, dict(enters_from=outside))
                else:
                    add(pm, "piece", True)
            split_done = True
            if any(r["role"] == "split_neighbour" for r in info):
                flags.append("neighbour_split_off")
    elif tcut:
        flags.append("cut_by_frame")
    if not split_done:
        add(target, "target", True)
    for c in own:                 # detached leaves of the same plant
        add(clab == c["cid"], "piece", True, dict(joined=True, gap_px=c["gap"]))
    for c in others:
        add(clab == c["cid"], "neighbour", False, dict(cell_edge=c["edge"]) if c.get("edge") else None)
    if "cut_by_frame" not in flags and any(r.get("line_cut") for r in info):
        flags.append("cut_by_frame")          # the mask ends in a straight line inside the crop
    return dict(regions=regions, info=info, flags=flags, source=source, specks=specks, params=p,
                target_cut=tcut)


def included_mask(regions, info):
    inc = np.zeros(len(info) + 1, bool)
    for r in info:
        inc[r["id"]] = r["included"]
    return inc[regions]


def draw_overlay(img_bgra, regions, info, max_side=1200, labels=True, cut=None):
    """Included regions green, excluded neighbours red, split-off neighbour leaves orange."""
    bgr = img_bgra[..., :3].copy()
    if img_bgra.shape[2] == 4 and has_alpha_background(img_bgra):
        bg = img_bgra[..., 3] == 0
        bgr[bg] = (60, 60, 60)
    s = min(1.0, max_side / max(bgr.shape[:2]))
    out = cv2.resize(bgr, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else bgr
    reg = cv2.resize(regions.astype(np.int32).astype(np.float32), (out.shape[1], out.shape[0]),
                     interpolation=cv2.INTER_NEAREST).astype(np.int32)
    th = max(2, int(round(3 * out.shape[1] / 1200)) + 1)
    for r in info:
        col = (120, 255, 0) if r["included"] else ((0, 150, 255) if r["role"] == "split_neighbour" else (60, 60, 255))
        m = (reg == r["id"]).astype(np.uint8)
        cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(out, cs, -1, col, th)
        if labels:
            cv2.putText(out, str(r["id"]), (int(r["cx"] * s) - 10, int(r["cy"] * s) + 10),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.9 * out.shape[1] / 1200 + 0.3, (255, 255, 255), 2)
    return out


# ---------- plain-language explanations (app review panel, guide, Excel) ----------
FLAG_DOCS = {
    "cut_by_frame": dict(
        title="植株超出畫面", tag="✂",
        meaning="植株的葉子碰到照片的裁切線（或整張影像的邊緣），或遮罩在影像中間被一條直線切掉，線外的部分量不到，所以面積、凸包、周長都偏小。",
        action="這裡沒辦法補回來。確認綠框圈得對，就按「圈得對」。Excel 會標 area_is_lower_bound = TRUE。"
               "如果很多張都這樣，請在儀器匯出時把每株的裁切框放大。"),
    "neighbour_split_off": dict(
        title="已自動切掉疑似鄰株的葉子", tag="橘",
        meaning="有葉子從畫面邊緣伸進來、黏在這株上。電腦判斷是隔壁株的，用橘框標出來，沒有算進去。",
        action="看橘框是不是真的別株的葉子：是 → 按「圈得對」；其實是這株自己的 → 點一下橘框把它加回來（變綠）。"),
    "ambiguous_target": dict(
        title="不確定哪一株才是主角", tag="?",
        meaning="照片裡有兩塊差不多大的植物，電腦選了比較大、比較靠中間的那塊。",
        action="確認綠框是你要量的那株。不是的話：點綠框把它移除，再點正確那株把它加入。"),
    "detached_piece": dict(
        title="有一塊分開的葉片沒有算進去", tag="⋯",
        meaning="有一塊不算小的區塊（至少主角的 15%）離主角比較遠，也沒有被格子邊界切到。電腦不確定它是不是同一株的葉子，先當作別株（紅框），沒有算進去。",
        action="是這株自己的葉子 → 點那個紅框把它加進來（變綠）；是別株或雜物 → 按「圈得對」。"),
    "touches_neighbour": dict(
        title="和鄰株的葉片相接", tag="⇄",
        meaning="這株是從整張影像切出來的，而且有葉片和隔壁株接在一起或疊在一起。照片看不出重疊的地方是誰的，兩株之間的分界是電腦估計的，"
                "所以這株的面積可能多算或少算了一點（隔壁株則相反）。",
        action="到「整張切株」頁看那張影像的分界合不合理：合理 → 回來按「圈得對」；不合理 → 在歸錯的葉片上加一個中心點再重新切出。"),
    "no_plant": dict(
        title="沒有找到植株", tag="∅",
        meaning="照片裡沒有夠大的植物區塊。",
        action="照片真的沒有植株 → 按「排除這張」。有植株卻沒找到 → 照片可能沒有透明背景，請回報給管理者調整參數。"),
    "error": dict(
        title="讀檔或分析錯誤", tag="!",
        meaning="檔案打不開或分析時出錯。",
        action="按「排除這張」，並把檔名回報給管理者。"),
}

SEG_STEPS = [
    ("找出植株像素", "照片有透明背景（3D 去背輸出）→ 不透明的像素就是植物；沒有透明背景 → 改用顏色閾值（LAB a 通道，同整盤模式）。"),
    ("去掉雜點、補小洞", "小於 speck_px（預設 200）像素的碎點丟掉；葉片內小於 hole_px（300）像素的小洞補起來，葉片之間較大的空隙不補。"
                 "小苗（最大區塊小於 1 萬像素）門檻會跟著縮小：碎點 = 最大區塊的 2%（最少 30），小洞 = 1%，才不會把小葉片丟掉或把葉間空隙補滿。"),
    ("選出主角", "每個區塊算分數 = 面積 × 靠近畫面中心的程度，分數最高的就是這張的主角（綠框）。"),
    ("把分開的葉片併回同一株", "小苗的葉柄很細，遮罩常把一株切成幾塊。離主角很近的區塊（間隙 ≤ 0.35 × √主角面積，最多 60 像素）算同一株（綠框）；"
                    "被儀器每株格子的邊界切到的區塊是從隔壁伸進來的，和其他離得遠的區塊一樣當作鄰株（紅框），不算進去。"),
    ("檢查有沒有被畫面切到", "區塊最外側的同一行或同一列上有 ≥ cut_run（40）個像素，代表是被一條直線切掉，而不是自然葉緣（自然葉緣最多約 15 個）。"
                  "去背影像另外檢查算進的區塊有沒有一段筆直的邊（≥ max(40, 5×√區塊寬度) 個像素連成一直線、線外是空的）："
                  "有些遮罩是在影像中間被一條直線切掉，線外只剩零星碎點，這種也算被切到。"),
    ("切開黏在一起的鄰株葉子", "主角被切到時，才用直徑 split_px（41）的圓在細窄處切開；從裁切邊伸進來、位在主體外側的片段標成橘框（疑似鄰株），不算進去。"),
    ("人工確認", "黃框照片由人逐張確認；點區塊可以切換算進／不算進，每次點擊都記錄在 Excel 的 manual_edits。"),
    ("量測", "對算進的區塊用 PlantCV analyze.size 量面積、凸包、周長、外框，另外算平均色相與不相連塊數。"),
]
