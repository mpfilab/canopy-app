"""Per-plant traits from a binary mask — same definitions as tray mode (PlantCV analyze.size).

TRAIT_DOCS is the single source for every explanation of a value: the app's ⓘ tooltips,
the guide page, the Excel `how_measured` sheet and USER_GUIDE.md (a test checks that the
guide mentions every trait). Numbers quoted in the caveats were measured on synthetic
shapes with this exact code (2026-11-22).
"""
import numpy as np
import cv2
from plantcv import plantcv as pcv

pcv.params.debug = None

TRAITS = ["area", "hull_area", "solidity", "spread", "perimeter", "width", "height", "longest_path", "ellipse_major", "ellipse_minor",
          "eccentricity", "hue", "saturation", "lab_l", "lab_a", "lab_b", "parts"]
COMPARE_TRAITS = [t for t in TRAITS if t != "parts"]
# added in v0.15; records measured before lack them until they are measured again (store.upgrade_traits)
NEW_V015 = ["longest_path", "ellipse_major", "ellipse_minor", "eccentricity", "saturation", "lab_l", "lab_a", "lab_b"]
# px traits and the power of the px→cm conversion they need
PX_POWER = {"area": 2, "hull_area": 2, "perimeter": 1, "width": 1, "height": 1, "longest_path": 1, "ellipse_major": 1, "ellipse_minor": 1}

TRAIT_DOCS = {
    "area": dict(
        zh="面積", en="Area", unit="px（有比例尺時 cm²）",
        meaning="從正上方看，植株遮住的範圍（投影面積）。越大代表植株越大或葉片越平展。",
        how="數植株遮罩（綠框內、算進這株的區塊）裡有幾個像素。",
        formula="area = 植株像素數 = cv2.moments(mask).m00（PlantCV analyze.size）",
        caveat="是投影面積，不是真實葉面積：葉片上舉或捲曲會讓它變小。植株被畫面切到時是低估值（Excel 的 area_is_lower_bound）。"),
    "hull_area": dict(
        zh="凸包面積", en="Convex hull area", unit="px（有比例尺時 cm²）",
        meaning="植株的「佔地範圍」：像用橡皮筋把所有葉尖圍起來，圍出的面積。",
        how="取植株外輪廓上的所有點，找出包住它們的最小凸多邊形（凸包），再算多邊形面積。圖上洋紅色的線。",
        formula="hull_area = cv2.contourArea(cv2.convexHull(輪廓點))",
        caveat="多邊形的頂點在像素中心，所以很飽滿的形狀會比像素數略小（100×100 正方形：凸包 9,801，面積 10,000）。"),
    "solidity": dict(
        zh="緊密度", en="Solidity", unit="無單位（約 0–1）",
        meaning="植株把自己的佔地範圍填滿多少。徒長時葉柄伸長、葉片之間空隙變大，緊密度下降。越低越鬆散。",
        how="面積 ÷ 凸包面積。",
        formula="solidity = area / hull_area",
        caveat="很飽滿的小形狀可能略大於 1（原因見凸包面積）。樣本照片：細長那株 0.70，緊密的大株約 0.80。"),
    "spread": dict(
        zh="展開度", en="Spread", unit="無單位（≥ 約 1）",
        meaning="和緊密度同一件事反過來看：越大代表越鬆散、越攤開。",
        how="凸包面積 ÷ 面積。",
        formula="spread = hull_area / area = 1 / solidity",
        caveat="和緊密度是同一個資訊，統計時擇一報告即可。"),
    "perimeter": dict(
        zh="周長", en="Perimeter", unit="px（有比例尺時 cm）",
        meaning="植株外輪廓的長度。葉緣越複雜（裂葉、皺葉、葉片越分開）越長。",
        how="沿著植株外輪廓逐像素走一圈的長度：水平或垂直一步算 1，斜一步算 √2。葉片之間圍出來的內部空洞不算。圖上白色的線。",
        formula="perimeter = cv2.arcLength(外輪廓, closed=True)（PlantCV analyze.size）",
        caveat="植株若由幾塊不相連的部分組成，PlantCV 會把各塊輪廓串成一條，連接線也算進去，數值偏大（兩個分開的 100×100 正方形 = 1,190，不是 792）。單張檢視會顯示「不相連塊數」。"),
    "width": dict(
        zh="寬", en="Width", unit="px（有比例尺時 cm）",
        meaning="植株在照片上左右方向的最大跨度。",
        how="畫一個水平、剛好包住植株的長方形（外框），取它的寬。圖上黃色的框。",
        formula="x, y, width, height = cv2.boundingRect(輪廓點)",
        caveat="會隨植株在照片裡的擺放角度改變（同一個 100×300 長方形轉 45° 後，寬×高從 101×301 變成 283×283）。盆子方向不固定時不適合當生物指標。"),
    "height": dict(
        zh="高（照片上下）", en="Height (in the image)", unit="px（有比例尺時 cm）",
        meaning="植株在照片上上下方向的最大跨度。⚠️ 不是株高：上視圖量不到植株有多高。",
        how="同一個外框（黃色）的高。",
        formula="x, y, width, height = cv2.boundingRect(輪廓點)",
        caveat="和寬一樣會隨擺放角度改變。要量株高需要側拍或 3D 儀器的株高數據。"),
    "longest_path": dict(
        zh="最長跨距", en="Longest path", unit="px（有比例尺時 cm）",
        meaning="植株最遠的兩端有多遠：通過重心、連接凸包上相對兩點的最長線段。徒長、葉片往外伸時變長；不受照片擺放角度影響。",
        how="PlantCV analyze.size 的 longest_path：從重心往最遠的凸包頂點畫一條直線，再往反方向延伸到凸包的另一邊；這條線在凸包裡面的長度。圖上橘色的線（L）。",
        formula="longest_path = PlantCV analyze.size → longest_path",
        caveat="只看最長的一個方向；一片特別長的葉子就會把它拉大。和面積一起看（例如 最長跨距² ÷ 面積）才知道是整株變大還是變鬆散。"),
    "ellipse_major": dict(
        zh="橢圓長軸", en="Ellipse major axis", unit="px（有比例尺時 cm）",
        meaning="用一個橢圓去貼合植株輪廓，橢圓比較長的那個方向的長度。不受擺放角度影響，可以取代「寬／高」。",
        how="PlantCV analyze.size：對植株外輪廓的點做橢圓擬合（cv2.fitEllipse），取長軸。圖上藍色的橢圓，長軸標 a。",
        formula="ellipse_major = PlantCV analyze.size → ellipse_major_axis",
        caveat="輪廓很不規則時橢圓只是粗略的概括。"),
    "ellipse_minor": dict(
        zh="橢圓短軸", en="Ellipse minor axis", unit="px（有比例尺時 cm）",
        meaning="同一個橢圓比較短的那個方向的長度。",
        how="PlantCV analyze.size：同上，取短軸。",
        formula="ellipse_minor = PlantCV analyze.size → ellipse_minor_axis",
        caveat="同橢圓長軸。"),
    "eccentricity": dict(
        zh="離心率", en="Eccentricity", unit="無單位（0–1）",
        meaning="植株整體是圓的還是拉長的：0 = 正圓，越接近 1 越細長。蓮座型的植株往單一方向伸長時上升。",
        how="用橢圓的長軸 a 和短軸 b 計算。",
        formula="eccentricity = sqrt(1 − (b/a)²)（PlantCV analyze.size → ellipse_eccentricity）",
        caveat="往四面八方均勻徒長的植株仍然是圓的，離心率不會變；那種情況看緊密度。"),
    "hue": dict(
        zh="色相", en="Hue", unit="0–179（OpenCV；×2 = 色環角度）",
        meaning="葉色偏黃還是偏藍綠。黃 ≈ 30，綠 ≈ 60，青 ≈ 90。",
        how="把每個植株像素轉成 HSV 色彩空間，取色相 H 的平均。",
        formula="hue = mean(H of plant pixels), H = cv2.cvtColor(BGR → HSV)[:, :, 0]",
        caveat="受拍照光源與白平衡影響：不同天、不同燈下拍的照片不能直接比；在紅藍 LED 處理光下拍會偏色。"),
    "saturation": dict(
        zh="飽和度", en="Saturation", unit="0–255",
        meaning="顏色有多鮮豔：越高越濃，越低越灰白。",
        how="把每個植株像素轉成 HSV 色彩空間，取飽和度 S 的平均。",
        formula="saturation = mean(S of plant pixels), S = cv2.cvtColor(BGR → HSV)[:, :, 1]",
        caveat="和色相一樣受拍照光源與曝光影響，只適合同一種拍攝條件下互相比。"),
    "lab_l": dict(
        zh="明度 L*", en="Lightness L*", unit="0–100",
        meaning="CIELAB 色彩空間的明度：0 = 黑，100 = 白。葉色深時低。",
        how="把每個植株像素從 sRGB 轉成 CIELAB（D65），取 L* 的平均。",
        formula="L* = mean(cv2.cvtColor(BGR/255 float32 → Lab)[:, :, 0])",
        caveat="用的是照片的 RGB 值，沒有色卡校正：不同天、不同設定拍的照片只能看相對高低。儀器的彩色照片是由 3 個波段合成的，和廠商軟體算的 L*a*b* 會有一點差。"),
    "lab_a": dict(
        zh="綠紅軸 a*", en="Green–red a*", unit="約 −128 到 127",
        meaning="CIELAB 的 a*：負值偏綠、正值偏紅。葉片越綠越負；花青素累積（變紅紫）時上升。",
        how="同上，取 a* 的平均。",
        formula="a* = mean(cv2.cvtColor(BGR/255 float32 → Lab)[:, :, 1])",
        caveat="同明度 L*。要量花青素，有波段照片時用光譜的花青素指數比較直接。"),
    "lab_b": dict(
        zh="藍黃軸 b*", en="Blue–yellow b*", unit="約 −128 到 127",
        meaning="CIELAB 的 b*：負值偏藍、正值偏黃。葉片黃化時上升。",
        how="同上，取 b* 的平均。",
        formula="b* = mean(cv2.cvtColor(BGR/255 float32 → Lab)[:, :, 2])",
        caveat="同明度 L*。"),
    "parts": dict(
        zh="不相連塊數", en="Separate parts", unit="塊",
        meaning="算進這株的部分有幾塊彼此不相連。1 = 完整一塊。",
        how="數遮罩裡 8 方向相連的區塊數。",
        formula="parts = connectedComponents(mask, connectivity=8) − 1",
        caveat="大於 1 時周長會偏大（見周長）；也可能代表誤加了別的東西，請在單張檢視確認。這個值不拿來比較條件。"),
}
TRAIT_LABELS = {k: f"{d['zh']} {d['en']}" for k, d in TRAIT_DOCS.items()}
FORMULAS = {k: f"{d['how']}｜{d['formula']}" for k, d in TRAIT_DOCS.items()}
FORMULAS["*_cm / *_cm2"] = "有設定比例尺時：長度(cm) = 像素 ÷ px_per_cm，面積(cm²) = 像素數 ÷ px_per_cm² / converted with the experiment's px_per_cm"


def traits_from_mask(bgr, mask):
    m = mask.astype(np.uint8)
    if not m.any():
        return None
    pcv.outputs.clear()
    pcv.analyze.size(img=bgr, labeled_mask=m, n_labels=1, label="plant")
    o = pcv.outputs.observations["plant_1"]
    area, hull = float(o["area"]["value"]), float(o["convex_hull_area"]["value"])
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    hue = hsv[:, :, 0]
    ys, xs = np.nonzero(m)                                   # colour in CIELAB from the plant's pixels only (true L* a* b*, not 8-bit codes)
    lab = cv2.cvtColor((bgr[ys, xs].astype(np.float32) / 255.0)[None], cv2.COLOR_BGR2Lab)[0].mean(axis=0)
    n_parts = cv2.connectedComponents(m, connectivity=8)[0] - 1
    num = lambda k, d=2: (round(float(o[k]["value"]), d) if k in o and o[k]["value"] is not None else None)
    return {
        "area": area, "hull_area": hull,
        "solidity": round(area / hull, 4) if hull else None,
        "spread": round(hull / area, 4) if area else None,
        "perimeter": round(float(o["perimeter"]["value"]), 2),
        "width": float(o["width"]["value"]), "height": float(o["height"]["value"]),
        "longest_path": num("longest_path"), "ellipse_major": num("ellipse_major_axis"), "ellipse_minor": num("ellipse_minor_axis"),
        "eccentricity": num("ellipse_eccentricity", 4),
        "hue": round(float(hue[m > 0].mean()), 2), "saturation": round(float(hsv[:, :, 1][m > 0].mean()), 2),
        "lab_l": round(float(lab[0]), 2), "lab_a": round(float(lab[1]), 2), "lab_b": round(float(lab[2]), 2),
        "parts": int(n_parts),
    }


def scaled(traits, px_per_cm):
    """Add *_cm / *_cm2 columns when a scale is set."""
    out = dict(traits or {})
    if not px_per_cm or not traits:
        return out
    for k, pw in PX_POWER.items():
        if traits.get(k) is not None:
            out[f"{k}_cm{2 if pw == 2 else ''}"] = round(traits[k] / px_per_cm ** pw, 4)
    return out


def values(rec, px_per_cm):
    """Every comparable number of an image record: the shape traits (with cm columns when a scale is set) and,
    for plants cut from a frame that has band photos, reflectance and indices (spectral.py)."""
    out = scaled(rec.get("traits"), px_per_cm)
    if rec.get("traits"):
        out.update((rec.get("spectral") or {}).get("values") or {})
    return out


def geometry(mask):
    """The shapes behind the numbers of analyze.size, found the way PlantCV finds them (same helpers, same order),
    so the picture shows the lines the values come from: outline points, convex hull, bounding box, fitted ellipse
    and the longest path (line through the centre of mass and the farthest hull vertex, cut to the hull)."""
    import importlib
    from scipy.spatial.distance import euclidean
    from plantcv.plantcv._helpers import _cv2_findcontours, _object_composition
    m = (mask > 0).astype(np.uint8) * 255
    cnt, hier = _cv2_findcontours(bin_img=m)
    obj = _object_composition(contours=cnt, hierarchy=hier)
    if len(obj) <= 5:
        return None
    hull = cv2.convexHull(obj)
    mo = cv2.moments(m, binaryImage=True)
    cmx, cmy = mo["m10"] / mo["m00"], mo["m01"] / mo["m00"]
    g = dict(outline=[c for c, h in zip(cnt, hier[0]) if h[3] == -1], hull=hull, box=cv2.boundingRect(obj), centre=(cmx, cmy),
             ellipse=cv2.fitEllipse(obj), path=None)
    try:                                                    # private helper of the pinned PlantCV; the picture works without it
        longest = importlib.import_module("plantcv.plantcv.analyze.size")._longest_axis
        n, pts = longest(height=m.shape[0], width=m.shape[1], hull=hull, cmx=cmx, cmy=cmy)
        a, b = tuple(int(v) for v in pts[n - 1]), tuple(int(v) for v in pts[0])
        g["path"] = (a, b, float(euclidean(a, b)))
    except Exception:
        pass
    return g


# colours of the measurement picture (BGR) - the legends in the app use the same ones (index.css .sw.*)
C_BOX, C_HULL, C_OUTLINE, C_ELLIPSE, C_PATH = (0, 215, 255), (255, 0, 255), (255, 255, 255), (255, 200, 60), (40, 110, 255)


def _tag(out, text, at, colour, fs):
    """Short label with a dark backing so it reads on leaves and on the background alike; kept inside the picture."""
    (tw, th), base = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, fs, 2)
    x = int(min(max(at[0], 4), out.shape[1] - tw - 6))
    y = int(min(max(at[1], th + 6), out.shape[0] - base - 4))
    cv2.rectangle(out, (x - 3, y - th - 4), (x + tw + 3, y + base + 2), (25, 25, 25), -1)
    cv2.putText(out, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, fs, colour, 2, cv2.LINE_AA)


def draw_measure(img, mask, max_side=1400):
    """Picture of how the numbers are measured on THIS plant: green fill = area, white = outline (perimeter),
    magenta = convex hull, yellow = bounding box (width/height), blue = fitted ellipse with its long (a) and
    short (b) axis, orange = longest path (L)."""
    bgr = img[..., :3].copy()
    if img.shape[2] == 4:
        bgr[img[..., 3] == 0] = (60, 60, 60)
    m = mask.astype(np.uint8)
    out = bgr.copy()
    g = geometry(m) if m.any() else None
    if m.any():
        tint = out.copy()
        tint[m > 0] = (90, 220, 90)
        out = cv2.addWeighted(out, 0.55, tint, 0.45, 0)
    if g:
        th = max(2, int(round(max(bgr.shape[:2]) / 450)))
        fs = max(0.6, max(bgr.shape[:2]) / 1100)
        x, y, w, h = g["box"]
        cv2.rectangle(out, (x, y), (x + w - 1, y + h - 1), C_BOX, th)
        cv2.drawContours(out, [g["hull"]], -1, C_HULL, th + 1)
        cv2.drawContours(out, g["outline"], -1, C_OUTLINE, max(1, th - 1))
        (ex, ey), axes, ang = g["ellipse"]
        tags = []
        if all(np.isfinite([ex, ey, *axes, ang])) and min(axes) > 0:
            cv2.ellipse(out, ((ex, ey), axes, ang), C_ELLIPSE, th, cv2.LINE_AA)
            for k, name in ((int(np.argmax(axes)), "a"), (1 - int(np.argmax(axes)), "b")):
                t = np.deg2rad(ang + (0 if k == 0 else 90))  # axes[0] lies along the ellipse angle, axes[1] across it
                dx, dy = np.cos(t) * axes[k] / 2, np.sin(t) * axes[k] / 2
                p, q = (int(round(ex - dx)), int(round(ey - dy))), (int(round(ex + dx)), int(round(ey + dy)))
                cv2.line(out, p, q, C_ELLIPSE, max(1, th - 1), cv2.LINE_AA)
                tags.append((f"{name} {axes[k]:.0f}", (q[0] + 6, q[1] - 6), C_ELLIPSE))
        if g["path"]:
            a, b, length = g["path"]
            cv2.line(out, a, b, C_PATH, th + 1, cv2.LINE_AA)
            for pt in (a, b):
                cv2.circle(out, pt, th * 3, C_PATH, -1, cv2.LINE_AA)
            tags.append((f"L {length:.0f}", (a[0] + 8, a[1] + int(30 * fs)), C_PATH))
        cv2.circle(out, (int(round(g["centre"][0])), int(round(g["centre"][1]))), th * 3, (255, 255, 255), -1, cv2.LINE_AA)
        cv2.circle(out, (int(round(g["centre"][0])), int(round(g["centre"][1]))), th * 3, (25, 25, 25), 1, cv2.LINE_AA)
        tags += [(f"W {w}", (x + 6, y - 8), C_BOX), (f"H {h}", (x + w + 6, y + h // 2), C_BOX)]
        for text, at, colour in tags:
            _tag(out, text, at, colour, fs)
    s = min(1.0, max_side / max(out.shape[:2]))
    return cv2.resize(out, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else out
