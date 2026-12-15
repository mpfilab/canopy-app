"""Plant type of an experiment (v0.16): how the plants of a photo are told apart, and how the numbers read.

Finding the plant pixels is the same for every type (same instrument, same black cloth). What differs between plants
is which leaves belong to one plant:

  rosette   a plant is one dense disc of leaves (lettuce). Plants that touch are counted from the peaks of the
            smoothed canopy (seg_frame._peaks_per_blob). This is what the app did before v0.16; nothing changes.
  banana    a plant is a few large leaves on long petioles that meet at the pseudostem. Every large leaf is as dense
            as a whole lettuce, so the peaks would count leaves. Here one connected group of leaves is one plant and
            the seed sits where the leaves meet (seg_frame.propose_seeds_stem).

The type is kept in the experiment (exp["plant_type"]); experiments made before v0.16 have none and are rosettes.
A type also carries its own reading of some values (TRAIT_NOTES): the explanations in traits.TRAIT_DOCS were written
for lettuce, where a loose canopy means elongation.
"""
import copy

import traits

DEFAULT = "rosette"

TYPES = {
    "rosette": dict(
        zh="蓮座型（萵苣等）", en="Rosette (lettuce)", grouping="disc",
        short="一株是一團密實的葉片。葉片相接的幾株，靠冠層有幾個「密集的中心」來分。",
        works_for="波士頓奶油萵苣等葉片貼近中心、從上方看接近圓形的植株。",
        tested="萵苣兩批、88 張有資料庫株數的整張照片（v0.12）。",
        frame_params={}),
    "banana": dict(
        zh="香蕉（盆栽整株）", en="Banana (potted plant)", grouping="stem",
        short="一株是幾片大葉，葉柄在假莖匯合。相連的一群葉片算一株，中心點放在葉片匯合的地方。",
        works_for="葉片大、片數少、葉柄長的盆栽植株，每張照片 1 到數株、彼此不相接。",
        tested="香蕉盆栽苗 76 張整株照片（每張 1–3 株）：不填株數 72 張對；4 張葉片相接的要自己填株數，填了都分對。",
        frame_params=dict(gap_px=150)),
}

# a type's own reading of a value: replaces `meaning` / `caveat` of traits.TRAIT_DOCS, the rest (how, formula) is the same
TRAIT_NOTES = {
    "banana": {
        "area": dict(
            meaning="從正上方看，整株葉片遮住的範圍（投影面積）。香蕉葉會拱起、下垂、互相重疊，所以它比真實葉面積小；用來看同一株隨時間長大多少最合適。",
            caveat="是投影面積：葉片下垂或被上面的葉子蓋住的部分量不到。葉片離鏡頭越近看起來越大，不同高度的植株要先做株高修正才能比公分。植株被畫面切到時是低估值。"),
        "hull_area": dict(
            meaning="用橡皮筋把所有葉尖圍起來的面積：這一株佔了多大的地方。香蕉的葉片少而長，一片新葉展開就會讓它明顯變大。"),
        "solidity": dict(
            meaning="葉片把自己的佔地範圍填滿多少。香蕉的葉片之間本來就有很大的空隙，所以數值天生偏低；它反映的是葉片的排列和片數，不能像萵苣那樣解讀成徒長。",
            caveat="不要拿香蕉的緊密度和萵苣比，也不要當成徒長指標。同一批香蕉之間比較時，片數不同就會造成差異。"),
        "spread": dict(
            meaning="凸包面積 ÷ 面積，和緊密度是同一件事反過來看。香蕉天生偏高，不代表徒長。"),
        "perimeter": dict(
            meaning="整株外輪廓的長度。香蕉每多一片展開的葉子就增加一大段，葉緣撕裂（風或搬動造成）也會讓它變長。"),
        "longest_path": dict(
            meaning="植株最遠兩端的距離，通常是相對兩片最長的葉子的葉尖到葉尖。新葉抽長時上升。",
            caveat="只看最長的一個方向。葉片下垂時從上面看會變短，不等於葉片實際長度。"),
        "eccentricity": dict(
            meaning="整株是圓的還是往一個方向拉長。香蕉葉片少，兩片大葉對生時就會很高；它描述的是葉片的排列，不是生長好壞。"),
        "lab_a": dict(
            meaning="CIELAB 的 a*：負值偏綠、正值偏紅。葉片越綠越負。香蕉幼葉上的暗紅色斑塊會讓它往正的方向移，這是品種特徵，不一定是逆境。"),
        "lab_b": dict(
            meaning="CIELAB 的 b*：負值偏藍、正值偏黃。葉片黃化時上升。褐色、灰褐色的壞死區域要開實驗的「逆境」選項才會算進植株。"),
    },
}


def key_of(exp):
    k = (exp or {}).get("plant_type")
    return k if k in TYPES else DEFAULT


def frame_params(exp):
    """Parameters of seg_frame that the experiment's plant type sets (a frame's own params still win)."""
    t = TYPES[key_of(exp)]
    return dict(t["frame_params"], grouping=t["grouping"], stress=bool((exp or {}).get("stress")))


def trait_docs(kind):
    """traits.TRAIT_DOCS with the type's own `meaning` / `caveat` where it has one."""
    docs = copy.deepcopy(traits.TRAIT_DOCS)
    for k, note in TRAIT_NOTES.get(kind, {}).items():
        if k in docs:
            docs[k].update(note)
            docs[k]["for_type"] = kind
    return docs


# v0.16: what counts as plant, for any plant type. Kept in the experiment (exp["stress"]); absent = green only.
STRESS = dict(
    off=dict(zh="一般（只算綠色）", short="只有綠色的部分算植株。健康植株、比較生長和株型時用這個；v0.15 以前都是這樣算。"),
    on=dict(zh="逆境（黃化、褐化也算）", short="綠色照舊；另外把連在植株上的黃褐色、灰褐色組織（壞死、乾枯的葉片和斑點）也算進植株：面積、形狀、顏色和光譜指數都是把它們算在內的整株數值（不另外分成綠色和黃褐）。"),
    rule="黃褐像素 = 不符合綠色規則，而且 LAB b ≥ 138（偏黃）、a ≤ 150（不偏紅）、L ≥ 70（不暗）；要是實心的一塊並連在綠色植株上（空隙 ≤ 16 像素），或是被植株包住的斑點。",
    limits="掉在盆土或黑布上、沒有連到植株的枯葉不算，目前也不能用手動的方式加進來。紅紫色（花青素）和漂白成白色的組織目前不算。軟體分不出病徵和自然老化。",
    tested="萵苣接種試驗 129 張、香蕉 40 張整張照片：健康香蕉多算 0.04–0.2 %，萵苣對照組中位數 0.1–0.3 %、接種組最多 2.3 %；盆土、盆緣、黑布、比例尺卡沒有被算進來。")


def public():
    """For /api/meta: the types (in menu order) and each type's changed explanations."""
    return dict(default=DEFAULT, stress=STRESS,
                types=[dict(key=k, zh=t["zh"], en=t["en"], short=t["short"], works_for=t["works_for"], tested=t["tested"], grouping=t["grouping"]) for k, t in TYPES.items()],
                notes=TRAIT_NOTES)
