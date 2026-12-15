"""How a band or an index is drawn over a plant (v0.16): colour scheme and the range the colours run over.

Before v0.16 every picture ran from the 2nd to the 98th percentile of that one plant: good for seeing the pattern
inside a plant, useless for comparing two plants (both use the whole scale). Now every value has a fixed range, the
same for every plant, so a redder plant is a higher plant. "auto" (the old behaviour) can still be chosen.

Colour schemes come from matplotlib (the same ones PlantCV's visualize.pseudocolor takes):
    rainbow  matplotlib "turbo" without its near-black ends: low = blue, middle = green / yellow, high = red
    water    brown (dry) -> pale -> blue (wet); used for the water index
    viridis  dark purple -> yellow (the scheme of v0.15; readable with colour-blindness and in grey print)
    grey     black -> white
The default ranges were chosen once, as round numbers around the 0.5th-99.5th percentile of the pixels of 73 plants
(lettuce and banana, 2026-12-12). An experiment can keep its own range and scheme per value (exp["display"]).
"""
import numpy as np

import indices
import store

CMAPS = {
    "rainbow": dict(zh="彩虹（低＝藍，高＝紅）", mpl="turbo", span=(0.08, 0.92)),      # without turbo's near-black ends
    "water": dict(zh="水分（低＝黃褐，高＝藍）", colors=["#7f4f1d", "#c99a4b", "#f3e9c0", "#a6d5e8", "#3b8fc7", "#0b3c8c"]),
    "viridis": dict(zh="viridis（低＝深紫，高＝黃）", mpl="viridis"),
    "grey": dict(zh="灰階（低＝黑，高＝白）", mpl="gray"),
}
DEFAULT_CMAP = "rainbow"
INDEX_CMAP = {"wi": "water"}
RANGES = {
    "ndvi": (0.2, 0.9), "ndre": (0, 0.3), "gndvi": (0, 0.8), "ci_rededge": (0, 3.5), "ci_green": (0, 6), "ari": (-2, 6), "mari": (-0.5, 3),
    "cri550": (0, 10), "cri700": (0, 14), "sipi": (0.8, 1.05), "npci": (0, 0.6), "mcari": (0, 0.5), "evi": (0, 0.9), "savi": (0, 0.8),
    "sr": (1, 16), "gdvi": (0, 0.5), "wi": (0.85, 1.1), "pssr_chla": (1, 16), "pssr_chlb": (1, 12), "pssr_car": (2, 22),
    "psnd_chla": (0.2, 0.9), "psnd_chlb": (0.2, 0.9), "psnd_car": (0.4, 0.95), "vari": (0.1, 0.7), "vi_green": (0.1, 0.6),
}
_LUT = {}


def band_range(nm):
    """Default range of a band's reflectance in %."""
    return (0, 12) if nm < 490 else (0, 25) if nm < 690 else (0, 30) if nm < 715 else (0, 65)


def lut(name):
    """256 x 3 uint8 BGR lookup table of a colour scheme."""
    if name not in _LUT:
        import matplotlib
        from matplotlib.colors import LinearSegmentedColormap
        c = CMAPS[name]
        cm = matplotlib.colormaps[c["mpl"]] if "mpl" in c else LinearSegmentedColormap.from_list(name, c["colors"])
        a, b = c.get("span", (0, 1))
        _LUT[name] = np.ascontiguousarray((cm(np.linspace(a, b, 256))[:, 2::-1] * 255).round().astype(np.uint8))
    return _LUT[name]


def stops(name, n=11):
    """n hex colours from low to high, for drawing the colour bar on the page."""
    t = lut(name)[np.linspace(0, 255, n).round().astype(int)]
    return ["#%02x%02x%02x" % (int(r), int(g), int(b)) for b, g, r in t]


def default_for(key):
    """dict(cmap, mode, lo, hi) of a value nobody changed. mode 'fixed' = the same range for every plant;
    'auto' = 2nd-98th percentile of each plant (values without a default range, e.g. an index somebody added)."""
    if key.startswith("refl_"):
        lo, hi = band_range(int(key[5:]))
        return dict(cmap=DEFAULT_CMAP, mode="fixed", lo=lo, hi=hi)
    if key in RANGES:
        return dict(cmap=INDEX_CMAP.get(key, DEFAULT_CMAP), mode="fixed", lo=RANGES[key][0], hi=RANGES[key][1])
    return dict(cmap=INDEX_CMAP.get(key, DEFAULT_CMAP), mode="auto", lo=None, hi=None)


def resolved(exp, key):
    """The setting in use for one value in an experiment, with origin = 'default' | 'experiment'."""
    d = default_for(key)
    own = ((exp or {}).get("display") or {}).get(key)
    if own:
        d.update({k: own[k] for k in ("cmap", "mode", "lo", "hi") if k in own})
        if d["mode"] == "fixed" and (d["lo"] is None or d["hi"] is None):
            d["mode"] = "auto"
    return dict(d, origin="experiment" if own else "default")


def set_for(eid, key, cmap=None, mode=None, lo=None, hi=None, reset=False):
    """Keep an experiment's own setting for one value (reset=True: back to the default). Returns resolved()."""
    with store.lock(eid):
        e = store.load_exp(eid)
        disp = dict(e.get("display") or {})
        if reset:
            disp.pop(key, None)
        else:
            cur = resolved(e, key)
            new = dict(cmap=cmap or cur["cmap"], mode=mode or cur["mode"], lo=cur["lo"] if lo is None else float(lo), hi=cur["hi"] if hi is None else float(hi))
            if new["cmap"] not in CMAPS:
                raise ValueError("不認得的配色")
            if new["mode"] not in ("fixed", "auto"):
                raise ValueError("範圍要是 fixed 或 auto")
            if new["mode"] == "fixed":
                if new["lo"] is None or new["hi"] is None or not np.isfinite([new["lo"], new["hi"]]).all() or new["hi"] <= new["lo"]:
                    raise ValueError("固定範圍要填最小值和最大值，而且最大值要比最小值大")
            disp[key] = new
        e["display"] = disp
        store.save_exp(e)
        return resolved(e, key)


def all_for(exp, keys):
    return {k: resolved(exp, k) for k in keys}


def public():
    return dict(cmaps={k: dict(zh=v["zh"], stops=stops(k)) for k, v in CMAPS.items()}, default_cmap=DEFAULT_CMAP,
                ranges={k: dict(lo=lo, hi=hi, cmap=INDEX_CMAP.get(k, DEFAULT_CMAP)) for k, (lo, hi) in RANGES.items()},
                band_ranges=[dict(nm="405–475", lo=0, hi=12), dict(nm="490–680", lo=0, hi=25), dict(nm="700", lo=0, hi=30), dict(nm="730–980", lo=0, hi=65)])


def pixel_values(crop, key):
    """(values, valid) of one band (reflectance %) or index for every pixel of a band cut-out, or None."""
    import spectral
    m = crop["mask"] > 0
    nm = [int(x) for x in crop["nm"]]
    if key.startswith("refl_"):
        if not key[5:].isdigit() or int(key[5:]) not in nm:
            return None
        v = crop["data"][..., nm.index(int(key[5:]))].astype(np.float32) / spectral.UNIT * 100
    else:
        row = next((r for r in indices.rows(nm) if r["key"] == key and r.get("available")), None)
        if row is None:
            return None
        with np.errstate(all="ignore"):
            v = np.asarray(indices.pixel_values(row, {w: crop["data"][..., j].astype(np.float32) / spectral.UNIT for j, w in enumerate(nm)}), np.float32)
    return v, m & np.isfinite(v)


def fit_range(eid, key, max_plants=60):
    """A range that covers the plants of this experiment: from the smallest 2nd percentile to the largest 98th
    percentile of the plants (at most max_plants, evenly picked). Returns dict(lo, hi, plants) or None."""
    import spectral
    recs = [r for r in store.list_imgs(eid) if r.get("spectral") and not r.get("excluded")]
    if len(recs) > max_plants:
        recs = [recs[i] for i in np.linspace(0, len(recs) - 1, max_plants).round().astype(int)]
    lo, hi, n = [], [], 0
    for r in recs:
        crop = spectral.load_crop(eid, r["id"])
        got = pixel_values(crop, key) if crop is not None else None
        if got is None or not got[1].any():
            continue
        a, b = np.percentile(got[0][got[1]], [2, 98])
        lo.append(float(a)); hi.append(float(b)); n += 1
    if not n or max(hi) <= min(lo):
        return None
    step = 10 ** np.floor(np.log10((max(hi) - min(lo)) / 10))          # round outwards to a tidy number
    return dict(lo=float(np.floor(min(lo) / step) * step), hi=float(np.ceil(max(hi) / step) * step), plants=n)
