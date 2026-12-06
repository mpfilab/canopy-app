"""Condition-level summaries and comparisons (glass-box: every test is named in the output)."""
import math
import warnings
import numpy as np
from scipy import stats as ss

PSEUDOREP_NOTE = (
    "每個條件只有一層架（約 12 株）時，n 是植株數，不是獨立重複：p 值只能說明「這層架上的植株和對照架不同」，"
    "不能單獨歸因於光照（架位、位置、溫度也可能不同）。要歸因於光照，需要跨批次或跨架重複同一條件。"
    " / With one shelf per condition, plants are not independent replicates of the light treatment: "
    "p-values compare shelves, not light recipes, unless conditions are repeated across shelves or batches."
)
TESTS = {
    "dunnett": "Dunnett 檢定（各條件 vs 對照，雙尾，scipy.stats.dunnett，數值積分固定 rng=0 以便重現）/ many-to-one comparison vs control",
    "anova": "單因子 ANOVA（組間）：SS組間 = Σ nᵢ(x̄ᵢ − x̄)²，SS組內 = Σ Σ (x − x̄ᵢ)²，F = (SS組間 ÷ (k−1)) ÷ (SS組內 ÷ (N−k))，p 由 F 分布（和 scipy.stats.f_oneway 相同）"
             " / one-way ANOVA across the selected conditions",
    "eta2": "效果量 η² = SS組間 ÷ (SS組間 + SS組內)：條件之間的差異佔全部變異的比例（0–1）/ share of the variance that lies between conditions",
    "tukey": "Tukey HSD（所有條件兩兩比較，樣本數不同時是 Tukey–Kramer；scipy.stats.tukey_hsd）：p 已針對「同時比很多對」校正；95% 信賴區間是兩條件平均差的區間"
             " / all pairwise comparisons, family-wise error controlled",
    "letters": "分群字母（compact letter display，α = 0.05，依 Tukey HSD）：有共同字母的條件之間沒有顯著差異；沒有共同字母的有。字母 a 給平均最高的那一群。"
               "「沒有顯著差異」不等於「相同」，樣本少時尤其如此 / conditions sharing a letter do not differ significantly",
    "levene": "Levene 檢定（以中位數為中心，scipy.stats.levene）：各條件的變異數是否相近；p < 0.05 表示變異數不齊，ANOVA 和 Tukey 的 p 值較不可靠，請同時看 Kruskal–Wallis"
              " / homogeneity of variance",
    "shapiro": "Shapiro–Wilk（scipy.stats.shapiro）檢定殘差（每個值減掉自己條件的平均）是否接近常態；p < 0.05 表示偏離常態，請同時看 Kruskal–Wallis / normality of the residuals",
    "kruskal": "Kruskal–Wallis（scipy.stats.kruskal，不假設常態）/ rank-based alternative",
    "diff_pct": "(條件平均 − 對照平均) / 對照平均 × 100 / % difference from the control mean",
    "sd": "樣本標準差 (n−1) / sample SD", "se": "SD / √n", "cv": "SD / mean",
}


def _clean(v):
    if v is None:
        return None
    v = float(v)
    return None if math.isnan(v) or math.isinf(v) else v


def describe(vals):
    a = np.asarray(vals, float)
    n = len(a)
    if n == 0:
        return dict(n=0, mean=None, sd=None, se=None, median=None, min=None, max=None, cv=None)
    sd = float(a.std(ddof=1)) if n > 1 else None
    m = float(a.mean())
    return dict(n=n, mean=m, sd=sd, se=sd / math.sqrt(n) if sd is not None else None,
                median=float(np.median(a)), min=float(a.min()), max=float(a.max()),
                cv=sd / m if (sd is not None and m) else None)


MAX_TUKEY = 40        # 40 groups = 780 pairs; more than that no table or plot can show
ALPHA = 0.05


def anova_table(arrs):
    """One-way ANOVA written out, so the sums of squares can be reported (same F and p as scipy.stats.f_oneway)."""
    k, n = len(arrs), sum(len(a) for a in arrs)
    grand = float(np.concatenate(arrs).mean())
    ssb = float(sum(len(a) * (a.mean() - grand) ** 2 for a in arrs))
    ssw = float(sum(((a - a.mean()) ** 2).sum() for a in arrs))
    dfb, dfw = k - 1, n - k
    out = dict(n_groups=k, n=n, df_between=dfb, df_within=dfw, ss_between=ssb, ss_within=ssw,
               ms_between=ssb / dfb if dfb else None, ms_within=ssw / dfw if dfw > 0 else None, F=None, p=None,
               eta2=ssb / (ssb + ssw) if ssb + ssw > 0 else None)
    if dfb and dfw > 0 and ssw > 0:
        out["F"] = (ssb / dfb) / (ssw / dfw)
        out["p"] = float(ss.f.sf(out["F"], dfb, dfw))
    return {q: _clean(v) if isinstance(v, float) else v for q, v in out.items()}


def letter_display(order, differ):
    """Compact letter display (insert-and-absorb, Piepho 2004). order = names, best first; differ(a, b) -> True when the
    two are significantly different. Names that share a letter are not significantly different."""
    cols = [set(order)]
    for i, a in enumerate(order):
        for b in order[i + 1:]:
            if not differ(a, b):
                continue
            new = []
            for c in cols:
                new += [c - {a}, c - {b}] if (a in c and b in c) else [c]
            cols = []
            for c in sorted(new, key=len, reverse=True):          # absorb: a column inside another one says nothing new
                if c and not any(c <= d for d in cols):
                    cols.append(c)
    rank = {n: i for i, n in enumerate(order)}
    cols.sort(key=lambda c: sorted(rank[n] for n in c))
    abc = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
    return {n: "".join(abc[i % len(abc)] for i, c in enumerate(cols) if n in c) for n in order}


MAX_DUNNETT = 40      # more groups than this takes minutes (36 groups ≈ 3 s, 60 ≈ 11 s) and no plot can show them


def compare(groups, control=None, posthoc=True):
    """groups: {condition: [values]} in display order. Returns rows + omnibus tests.
    posthoc=False leaves out the pairwise tests (Tukey HSD, Dunnett), which take most of the time with many groups."""
    rows = []
    for c, v in groups.items():
        rows.append(dict(condition=c, **describe(v), diff_pct=None, p_dunnett=None,
                         ci_low=None, ci_high=None, letters=None, is_control=(c == control)))
    usable = {c: np.asarray(v, float) for c, v in groups.items() if len(v) >= 2}
    omni = {}
    if len(usable) >= 2:
        arrs = list(usable.values())
        try:
            omni["anova"] = anova_table(arrs)
        except Exception as ex:
            omni["anova"] = dict(error=str(ex))
        with warnings.catch_warnings():              # constant groups: the tests return nan, which is reported as "–"
            warnings.simplefilter("ignore")
            try:
                lv = ss.levene(*arrs, center="median")
                omni["levene"] = dict(W=_clean(lv.statistic), p=_clean(lv.pvalue))
            except Exception as ex:
                omni["levene"] = dict(error=str(ex))
            try:
                resid = np.concatenate([a - a.mean() for a in arrs])
                if 3 <= len(resid) <= 5000:
                    sw = ss.shapiro(resid)
                    omni["shapiro"] = dict(W=_clean(sw.statistic), p=_clean(sw.pvalue), n=len(resid))
            except Exception as ex:
                omni["shapiro"] = dict(error=str(ex))
            names = list(usable)
            if not posthoc:
                omni["tukey_skipped"] = "這個數值在整批匯出時只做 ANOVA，沒有做兩兩比較；要看請在 app 的「④ 比較」選這個指標。 / pairwise tests not run for this value in the bulk export."
            elif len(names) > MAX_TUKEY:
                omni["tukey_skipped"] = (f"一次比較 {len(names)} 個條件，超過 {MAX_TUKEY} 個，沒有做兩兩比較和分群字母；請用「快速選擇」縮小範圍。"
                                         f" / Tukey skipped: more than {MAX_TUKEY} conditions selected.")
            else:
                try:
                    tk = ss.tukey_hsd(*arrs)
                    ci = tk.confidence_interval(1 - ALPHA)
                    pv = np.asarray(tk.pvalue, float)
                    pairs = [dict(a=names[i], b=names[j], diff=_clean(float(tk.statistic[i, j])), p=_clean(float(pv[i, j])),
                                  ci_low=_clean(float(ci.low[i, j])), ci_high=_clean(float(ci.high[i, j])),
                                  significant=bool(pv[i, j] < ALPHA))
                             for i in range(len(names)) for j in range(i + 1, len(names))]
                    idx = {n: i for i, n in enumerate(names)}
                    best_first = sorted(names, key=lambda n: -float(usable[n].mean()))
                    if not np.isnan(pv).any():
                        lt = letter_display(best_first, lambda a, b: pv[idx[a], idx[b]] < ALPHA)
                        for r in rows:
                            r["letters"] = lt.get(r["condition"])
                    omni["tukey"] = dict(alpha=ALPHA, pairs=pairs, n_pairs=len(pairs), n_significant=sum(q["significant"] for q in pairs))
                except Exception as ex:
                    omni["tukey"] = dict(error=str(ex))
        try:
            k = ss.kruskal(*arrs)
            omni["kruskal"] = dict(H=_clean(k.statistic), p=_clean(k.pvalue))
        except Exception as ex:
            omni["kruskal"] = dict(error=str(ex))
    if control is not None and control in usable:
        ctrl = usable[control]
        others = [c for c in usable if c != control]
        cm = float(ctrl.mean())
        for r in rows:
            if r["mean"] is not None and cm:
                r["diff_pct"] = (r["mean"] - cm) / cm * 100
        if not posthoc:
            omni["dunnett_skipped"] = "整批匯出時沒有做 Dunnett 檢定；要看請在 app 的「④ 比較」選這個指標。 / Dunnett not run for this value in the bulk export."
        elif len(others) > MAX_DUNNETT:
            omni["dunnett_skipped"] = (f"一次比較 {len(others) + 1} 個條件，超過 {MAX_DUNNETT} 個，沒有做 Dunnett 檢定；"
                                       "請用「快速選擇」縮小到某一天、某一批或某一種光照。"
                                       f" / Dunnett skipped: more than {MAX_DUNNETT} conditions selected.")
        elif others:
            try:
                d = ss.dunnett(*[usable[c] for c in others], control=ctrl, rng=0)   # fixed seed: same data → same p
                with warnings.catch_warnings():      # tiny n: CI may not converge; p-values are unaffected
                    warnings.simplefilter("ignore")
                    ci = d.confidence_interval()
                for i, c in enumerate(others):
                    r = next(r for r in rows if r["condition"] == c)
                    r["p_dunnett"] = _clean(d.pvalue[i])
                    r["ci_low"], r["ci_high"] = _clean(ci.low[i]), _clean(ci.high[i])
            except Exception as ex:
                omni["dunnett_error"] = str(ex)
    for r in rows:
        for k, v in list(r.items()):
            if isinstance(v, float):
                r[k] = _clean(v)
    return dict(rows=rows, omnibus=omni, control=control, tests=TESTS, note=PSEUDOREP_NOTE)
