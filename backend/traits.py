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

TRAITS = ["area", "hull_area", "solidity", "spread", "perimeter", "width", "height", "hue", "parts"]
COMPARE_TRAITS = ["area", "hull_area", "solidity", "spread", "perimeter", "width", "height", "hue"]
# px traits and the power of the px→cm conversion they need
PX_POWER = {"area": 2, "hull_area": 2, "perimeter": 1, "width": 1, "height": 1}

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
    "hue": dict(
        zh="色相", en="Hue", unit="0–179（OpenCV；×2 = 色環角度）",
        meaning="葉色偏黃還是偏藍綠。黃 ≈ 30，綠 ≈ 60，青 ≈ 90。",
        how="把每個植株像素轉成 HSV 色彩空間，取色相 H 的平均。",
        formula="hue = mean(H of plant pixels), H = cv2.cvtColor(BGR → HSV)[:, :, 0]",
        caveat="受拍照光源與白平衡影響：不同天、不同燈下拍的照片不能直接比；在紅藍 LED 處理光下拍會偏色。"),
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
    hue = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)[:, :, 0]
    n_parts = cv2.connectedComponents(m, connectivity=8)[0] - 1
    return {
        "area": area, "hull_area": hull,
        "solidity": round(area / hull, 4) if hull else None,
        "spread": round(hull / area, 4) if area else None,
        "perimeter": round(float(o["perimeter"]["value"]), 2),
        "width": float(o["width"]["value"]), "height": float(o["height"]["value"]),
        "hue": round(float(hue[m > 0].mean()), 2),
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


def draw_measure(img, mask, max_side=1400):
    """Picture of how the numbers are measured on THIS plant: green fill = area,
    white = outline (perimeter), magenta = convex hull, yellow = bounding box (width/height)."""
    bgr = img[..., :3].copy()
    if img.shape[2] == 4:
        bgr[img[..., 3] == 0] = (60, 60, 60)
    m = mask.astype(np.uint8)
    out = bgr.copy()
    if m.any():
        tint = out.copy()
        tint[m > 0] = (90, 220, 90)
        out = cv2.addWeighted(out, 0.55, tint, 0.45, 0)
        cnt, hier = cv2.findContours(m, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
        outer = [c for c, h in zip(cnt, hier[0]) if h[3] == -1]
        th = max(2, int(round(max(bgr.shape[:2]) / 450)))
        pts = np.vstack(outer)
        hull = cv2.convexHull(pts)
        x, y, w, h = cv2.boundingRect(pts)
        cv2.rectangle(out, (x, y), (x + w - 1, y + h - 1), (0, 215, 255), th)
        cv2.drawContours(out, [hull], -1, (255, 0, 255), th + 1)
        cv2.drawContours(out, outer, -1, (255, 255, 255), max(1, th - 1))
        fs = max(0.6, max(bgr.shape[:2]) / 1100)
        cv2.putText(out, f"W {w}", (x + 6, max(y - 8, int(24 * fs))), cv2.FONT_HERSHEY_SIMPLEX, fs, (0, 215, 255), 2)
        cv2.putText(out, f"H {h}", (min(x + w + 6, out.shape[1] - int(110 * fs)), y + h // 2), cv2.FONT_HERSHEY_SIMPLEX, fs, (0, 215, 255), 2)
    s = min(1.0, max_side / max(out.shape[:2]))
    return cv2.resize(out, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else out
