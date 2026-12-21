"""Analyses added in the second revision (2026-12-09, reviewers 6 and 7). They describe the index and the
uncertainty of its ranking; none of them estimates validity.

  rank_bounds          rank interval of each herb that holds for every weight vector in W_delta (7-7, 6-3)
  weight_draws         ranks under the perturbation law of the 1,000 random weight draws, extended to more draws (7-7)
  passage_bootstrap    rank intervals when the included passages are resampled with replacement (7-8)
  pareto               herb pairs ordered alike by every non-negative weight vector (7-4)
  cap_variants, missing_variants, ep_variants   alternative caps, missing-value rules, efficacy channel (7-2, 7-3)
  design_extras        VIF, eigenvalues, effective dimension, effective weight, variance shares (7-3)
  exchange_rates       index points per unit of each raw variable (7-4)
  axis_bounds          highest score of a herb whose entry triggers a single efficacy axis (7-19)
  frequency_benchmark  rank correlation when frequency is removed, permuted across herbs or reversed (7-8)
  meridian_chance      hypergeometric test of target meridians and a monograph-table null (7-20)
  first_pass           decisions of the language-model first pass (7-18)
  lofo_formula_scores  formula scores without the formula's own entry in the frequency counts (7-6)
"""
import copy
import math
import os
import re

import numpy as np

import stats
from common import path, read_csv
from features import parse_organs, score

KEYS = ["F", "E", "M", "R", "P", "T"]
TOL = 1e-9


def _Z(rows):
    return np.array([[r["z" + k] for k in KEYS] for r in rows], float)


def _w(w0):
    return np.array([w0[k] for k in KEYS], float)


def _rest(Z, w):
    """Index without the frequency component, summed directly (not S - w_F z_F, which can break ties)."""
    return Z[:, 1:] @ w[1:]


# ---------------------------------------------------------------- rank uncertainty
def rank_bounds(base_rows, w0, deltas):
    """For delta in deltas: L_ij = min over W_delta of w.(z_i - z_j), W_delta = {(1 - delta) w0 <= w <= (1 + delta) w0,
    sum w = sum w0}. Herb i ranks below every j with L_ji > 0 and can rank below only the j with L_ij < 0, so for every
    weight vector in W_delta its rank (1 + number of herbs with a higher score) lies in
    [1 + #{j: L_ji > 0}, 1 + #{j: L_ij < 0}]. Herbs with identical component values always tie and do not bound each
    other. Also returns, per delta, the number of herb pairs with different primary scores whose order holds for every
    weight vector in W_delta."""
    herbs = [r["herb"] for r in base_rows]
    Z, w = _Z(base_rows), _w(w0)
    n = len(herbs)
    S = Z @ w
    out = {h: {} for h in herbs}
    pairs = {}
    for d in deltas:
        L = np.zeros((n, n))
        for i in range(n):
            for j in range(n):
                if i != j:
                    L[i, j] = stats.worst_case_margin(Z[i] - Z[j], w, d)[0]
        lo = 1 + (L.T > TOL).sum(axis=1)
        hi = 1 + (L < -TOL).sum(axis=1)
        tag = int(round(d * 100))
        for i, h in enumerate(herbs):
            out[h][f"bound{tag}_lo"] = int(lo[i])
            out[h][f"bound{tag}_hi"] = int(hi[i])
        nontied = [(i, j) for i in range(n) for j in range(i + 1, n) if abs(S[i] - S[j]) > TOL]
        pairs[d] = (sum(1 for i, j in nontied if L[i, j] > TOL or L[j, i] > TOL), len(nontied))
    return out, pairs


def _ranks_of(S):
    """Ranks (1 + number strictly higher) of each row of S (draws x herbs)."""
    return 1 + (S[:, None, :] > S[:, :, None] + TOL).sum(axis=2)


def weight_draws(base_rows, w0, cfg, n_draws, top=21):
    """Draws from the perturbation law of the random weight draws (each weight multiplied by a factor from
    U(1 - d, 1 + d); rescaling to a sum of 100 does not change ranks), seed random_draws_seed, generated row by row in
    the order of the 1,000-draw summary, so that its draws are the first 1,000 of these. Returns per-herb rank
    summaries, the reversal probability of adjacent herbs among the leading ones, global summaries and the first-1,000
    Spearman median (a check against the 1,000-draw summary)."""
    d = cfg["sensitivity"]["perturbation"]
    rng = np.random.default_rng(cfg["sensitivity"]["random_draws_seed"])
    W = rng.uniform(1 - d, 1 + d, size=(n_draws, 6)) * _w(w0)[None, :]
    herbs = [r["herb"] for r in base_rows]
    Z = _Z(base_rows)
    S0 = Z @ _w(w0)
    r0 = stats.min_rank(S0)
    n = len(herbs)
    ranks = np.empty((n_draws, n), dtype=np.int16)
    for a in range(0, n_draws, 4000):
        ranks[a:a + 4000] = _ranks_of(W[a:a + 4000] @ Z.T)
    per = {}
    for i, h in enumerate(herbs):
        x = ranks[:, i]
        per[h] = dict(draws_median=float(np.median(x)),
                      draws_lo=int(np.quantile(x, 0.025, method="inverted_cdf")),
                      draws_hi=int(np.quantile(x, 0.975, method="inverted_cdf")),
                      p_rank1=float(np.mean(x == 1)), p_top5=float(np.mean(x <= 5)), p_top10=float(np.mean(x <= 10)))
    base5 = r0 <= 5
    top5_same = float(np.mean(np.all((ranks <= 5) == base5[None, :], axis=1)))
    order = sorted(range(n), key=lambda i: (r0[i], herbs[i]))
    lead = [i for i in order if r0[i] <= top]
    adj = []
    for i, j in zip(lead, lead[1:]):
        if S0[i] - S0[j] > TOL:
            c = Z[i] - Z[j]
            adj.append(dict(herb_i=herbs[i], herb_j=herbs[j], rank_i=int(r0[i]), rank_j=int(r0[j]),
                            margin=round(float(S0[i] - S0[j]), 2),
                            p_reversal=round(float(np.mean(W @ c <= TOL)), 4)))
    m = min(1000, n_draws)
    rho1000 = float(np.median([stats.spearman(S0, W[t] @ Z.T) for t in range(m)]))
    glob = dict(n_draws=n_draws, top5_set_unchanged=round(top5_same, 4), first1000_spearman_median=round(rho1000, 3))
    return per, adj, glob


def passage_bootstrap(base_rows, w0, M, n_boot, seed):
    """Passage-level (cluster) bootstrap of the frequency component: the included passages are resampled with
    replacement, f is recomputed from the resampled passages (M: passages x herbs, tier-weighted mentions), z_F is
    rescaled to the new maximum, and the other components are kept; the scored set is fixed. Returns per-herb 95%
    percentile rank intervals and medians."""
    herbs = [r["herb"] for r in base_rows]
    Z, w = _Z(base_rows), _w(w0)
    f0 = np.array([r["f"] for r in base_rows], float)
    if not np.allclose(M.sum(axis=0), f0):
        raise SystemExit("passage bootstrap: the passage matrix does not reproduce f")
    rest = _rest(Z, w)
    rng = np.random.default_rng(seed)
    P = M.shape[0]
    S = np.empty((n_boot, len(herbs)))
    for b in range(n_boot):
        f = np.bincount(rng.integers(0, P, P), minlength=P) @ M
        S[b] = rest + w[0] * np.log1p(f) / np.log1p(f.max())
    ranks = _ranks_of(S)
    return {h: dict(boot_median=float(np.median(ranks[:, i])),
                    boot_lo=int(np.quantile(ranks[:, i], 0.025, method="inverted_cdf")),
                    boot_hi=int(np.quantile(ranks[:, i], 0.975, method="inverted_cdf")))
            for i, h in enumerate(herbs)}


def pareto(base_rows):
    """Pareto dominance: i dominates j when z_i >= z_j in every component and z_i != z_j. A dominated pair is ordered
    alike by every non-negative weight vector. Returns per-herb counts and the pair totals."""
    herbs = [r["herb"] for r in base_rows]
    Z = _Z(base_rows)
    n = len(herbs)
    by, dom, twin = np.zeros(n, int), np.zeros(n, int), np.zeros(n, int)
    n_dom = n_twin = 0
    for i in range(n):
        for j in range(i + 1, n):
            ge, le = np.all(Z[i] >= Z[j] - TOL), np.all(Z[i] <= Z[j] + TOL)
            if ge and le:
                n_twin += 1
                twin[i] += 1
                twin[j] += 1
            elif ge:
                n_dom += 1
                dom[i] += 1
                by[j] += 1
            elif le:
                n_dom += 1
                dom[j] += 1
                by[i] += 1
    per = {h: dict(dominated_by=int(by[i]), dominates=int(dom[i]), identical=int(twin[i]),
                   weightfree_lo=int(1 + by[i]), weightfree_hi=int(n - dom[i] - twin[i]))
           for i, h in enumerate(herbs)}
    return per, dict(pairs=n * (n - 1) // 2, dominance_ordered=n_dom, identical=n_twin)


# ---------------------------------------------------------------- alternative specifications
CAP_ALTERNATIVES = (("E", (2, 4, None)), ("M", (2, 4, None)), ("P", (3, 5, None)))


def cap_variants(rows, w0, caps):
    """The index recomputed with other caps (reviewer 7-2). cap None = uncapped: the raw value divided by its largest
    value among the scored herbs. A cap at or above that largest value is the uncapped form and is listed once.
    caps: the primary caps {"E": 3, "M": 3, "P": 4}."""
    raw = {"E": ("k", "efficacy"), "M": ("m_target", "meridian affinity"), "P": ("p", "pattern coverage")}
    sym = {"E": "k", "M": "m", "P": "p"}
    mx = {k: max(r[col] for r in rows) for k, (col, _) in raw.items()}

    def variant(new):
        cc = dict(caps, **new)
        rr = copy.deepcopy(rows)
        for r in rr:
            for k, (col, _) in raw.items():
                c = cc[k] if cc[k] and cc[k] < mx[k] else mx[k]
                r["z" + k] = min(r[col], c) / c
        return score(rr, w0)

    out, seen = [], set()
    for k, alts in CAP_ALTERNATIVES:
        for cap in alts:
            c = cap if cap and cap < mx[k] else None
            if (k, c) in seen:
                continue
            seen.add((k, c))
            label = (f"{raw[k][1]} min({sym[k]}, {c})/{c}" if c else
                     f"{raw[k][1]} uncapped, {sym[k]}/{mx[k]}")
            out.append((f"cap: {label}", variant({k: c})))
    out.append((f"cap: all three uncapped (k/{mx['E']}, m/{mx['M']}, p/{mx['P']})",
                variant({"E": None, "M": None, "P": None})))
    return out


def missing_variants(rows, w0):
    """Herbs without meridian information (M missing) scored by mean imputation of z_M, or by the available-case index
    S_i = 100 * sum_{m in O_i} w_m z_im / sum_{m in O_i} w_m over the observed components O_i. Returns the variants and
    the ranks of the herbs with a missing value under the primary rule and each variant."""
    miss = [r["herb"] for r in rows if r["meridian_source"] == "none"]
    mean_zm = float(np.mean([r["zM"] for r in rows if r["meridian_source"] != "none"]))
    rr = copy.deepcopy(rows)
    for r in rr:
        if r["herb"] in miss:
            r["zM"] = mean_zm
    mi = score(rr, w0)
    total = sum(w0.values())
    ac = copy.deepcopy(rows)
    for r in ac:
        obs = [k for k in KEYS if not (k == "M" and r["herb"] in miss)]
        r["score"] = total * sum(w0[k] * r["z" + k] for k in obs) / sum(w0[k] for k in obs)
    r_ac = stats.min_rank([r["score"] for r in ac])
    for r, x in zip(ac, r_ac):
        r["rank"] = int(x)
    base = score(copy.deepcopy(rows), w0)
    rb = {r["herb"]: r["rank"] for r in base}
    rm = {r["herb"]: r["rank"] for r in mi}
    ra = {r["herb"]: r["rank"] for r in ac}
    moves = [dict(herb=h, rank_primary=rb[h], rank_mean_imputed=rm[h], rank_available_case=ra[h]) for h in miss]
    return [(f"missing meridian information: mean of the observed z_M imputed ({mean_zm:.3f})", mi),
            ("missing meridian information: available-case index", ac)], moves, mean_zm


def ep_variants(rows, w0):
    """Efficacy and pattern coverage as one channel: merged (E carries both weights, P = 0), or pattern coverage
    replaced by its residual on efficacy, z_P - a - b z_E, rescaled to [0, 1]."""
    merged = score(copy.deepcopy(rows), {**w0, "E": w0["E"] + w0["P"], "P": 0})
    zE = np.array([r["zE"] for r in rows])
    zP = np.array([r["zP"] for r in rows])
    b, a = np.polyfit(zE, zP, 1)
    res = zP - (a + b * zE)
    res = (res - res.min()) / (res.max() - res.min()) if res.max() > res.min() else np.zeros_like(res)
    rr = copy.deepcopy(rows)
    for r, v in zip(rr, res):
        r["zP"] = float(v)
    return [(f"efficacy and pattern coverage merged (E = {w0['E'] + w0['P']:g}, P = 0)", merged),
            ("pattern coverage residualized on efficacy, rescaled to [0, 1]", score(rr, w0))]


# ---------------------------------------------------------------- dependence and interpretation of the weights
def design_extras(base_rows, w0):
    """Pearson correlation matrix R of the 61 x 6 design matrix: variance inflation factors diag(R^-1), eigenvalues,
    participation ratio N_eff = (sum lambda)^2 / sum lambda^2; regression of z_P on z_E (slope b) and the effective
    weight of the efficacy information w_E + b w_P; shares of the variance of the index pi_m = Cov(w_m z_m, S)/Var(S);
    Spearman correlations of the component pairs with approximate 95% intervals."""
    Z, w = _Z(base_rows), _w(w0)
    n = len(Z)
    R = np.corrcoef(Z, rowvar=False)
    vif = np.diag(np.linalg.inv(R))
    lam = np.sort(np.linalg.eigvalsh(R))[::-1]
    b, a = np.polyfit(Z[:, 1], Z[:, 4], 1)
    pred = a + b * Z[:, 1]
    r2 = 1 - ((Z[:, 4] - pred) ** 2).sum() / ((Z[:, 4] - Z[:, 4].mean()) ** 2).sum()
    S = Z @ w
    share = [float(np.mean((w[m] * Z[:, m] - (w[m] * Z[:, m]).mean()) * (S - S.mean())) / S.var()) for m in range(6)]
    comp = [dict(component=k, weight=w0[k], nominal_share=round(w0[k] / w.sum(), 3), vif=round(float(vif[i]), 2),
                 variance_share=round(share[i], 3), positive_herbs=int((Z[:, i] > 0).sum()),
                 distinct_values=len(set(np.round(Z[:, i], 6)))) for i, k in enumerate(KEYS)]
    summ = dict(eigenvalues=" ".join(f"{x:.3f}" for x in lam), smallest_eigenvalue=round(float(lam[-1]), 3),
                participation_ratio=round(float(lam.sum() ** 2 / (lam ** 2).sum()), 2),
                slope_zP_on_zE=round(float(b), 3), intercept=round(float(a), 3), r2_zP_on_zE=round(float(r2), 3),
                effective_weight_efficacy=round(float(w0["E"] + b * w0["P"]), 2),
                variance_share_E_plus_P=round(share[1] + share[4], 3))
    pairs = []
    binary = {k for i, k in enumerate(KEYS) if len(set(np.round(Z[:, i], 6))) == 2}
    for i, k1 in enumerate(KEYS):
        for j in range(i + 1, 6):
            k2 = KEYS[j]
            rho = stats.spearman(Z[:, i], Z[:, j])
            lo, hi = stats.spearman_ci(rho, n)
            pairs.append(dict(pair=f"{k1}-{k2}", spearman=round(rho, 3), ci_lo=round(lo, 2), ci_hi=round(hi, 2),
                              note="binary component: Spearman's rho not informative" if {k1, k2} & binary else ""))
    return comp, summ, pairs


def exchange_rates(w0, caps, fmax, requisite_points=None):
    """Index points per unit of each raw variable. Frequency enters through ln(1 + f), so its rate falls with f:
    dS/df = w_F / ((1 + f) ln(1 + f_max)); the gain from f0 mentions to f_max is w_F (1 - ln(1 + f0)/ln(1 + f_max)),
    which equals the requisite weight at f0 = (1 + f_max)^(1 - w_R/w_F) - 1."""
    L = math.log1p(fmax)
    rq = w0["R"] if requisite_points is None else requisite_points
    out = []
    for f in (1, 3, 7.5, fmax):
        out.append(dict(component="frequency", quantity=f"one more mention at f = {f:g}", points=round(w0["F"] / ((1 + f) * L), 2)))
    for f0 in (1, 2, 3):
        out.append(dict(component="frequency", quantity=f"from f = {f0:g} to f_max = {fmax:g}",
                        points=round(w0["F"] * (1 - math.log1p(f0) / L), 2)))
    out.append(dict(component="frequency", quantity="f below which a requisite designation outweighs raising f to f_max",
                    points=round((1 + fmax) ** (1 - rq / w0["F"]) - 1, 2)))
    out += [dict(component="efficacy", quantity=f"per efficacy axis, up to {caps['E']}", points=round(w0["E"] / caps["E"], 2)),
            dict(component="meridian affinity", quantity=f"per target meridian, up to {caps['M']}", points=round(w0["M"] / caps["M"], 2)),
            dict(component="requisite designation", quantity="designated or not", points=w0["R"]),
            dict(component="pattern coverage", quantity=f"per pattern, up to {caps['P']}", points=round(w0["P"] / caps["P"], 2)),
            dict(component="Large-Intestine tonification", quantity="listed or not", points=w0["T"])]
    return out


def axis_bounds(cfg, w0, caps, base_rows, top=21):
    """Highest score a herb can reach when its entry triggers a single efficacy axis (k = 1, p = number of patterns
    linked to that axis), with the largest frequency and full meridian affinity, without and with a requisite
    designation or tonification, against the score of the herb in position `top` of the primary ranking."""
    s_top = sorted((r["score"] for r in base_rows), reverse=True)[top - 1]
    amap = {int(r["axis"]): r["patterns"].split("|") for r in read_csv(cfg["index"]["axis_pattern_map"])}
    out = []
    for r in read_csv(cfg["index"]["efficacy_axes"]):
        a = int(r["axis"])
        p = len(set(amap.get(a, [])))
        s = w0["F"] + w0["E"] * min(1, caps["E"]) / caps["E"] + w0["M"] + w0["P"] * min(p, caps["P"]) / caps["P"]
        out.append(dict(axis=a, name=r["name_en"], patterns_linked=p, max_score=round(s, 1),
                        max_with_requisite=round(s + w0["R"], 1), max_with_tonification=round(s + w0["T"], 1),
                        score_of_herb_in_position=round(s_top, 1), position=top, below=("yes" if s < s_top else "no")))
    return out


def frequency_benchmark(base_rows, w0, n_perm, seed):
    """Design-based benchmark for analyses that change only the frequency component: Spearman's rho with the primary
    scores when z_F is set to 0, permuted at random across herbs (mean and 5th-95th percentiles), or reversed
    (z_F' = min + max - z_F). The other components are summed directly and scores are rounded to 9 decimals before
    ranking, so that equal scores stay tied (a score obtained by subtraction can differ in the last bits)."""
    Z, w = _Z(base_rows), _w(w0)
    rest = _rest(Z, w)
    zF = Z[:, 0]
    S0 = np.round(rest + w[0] * zF, 9)
    sp = lambda x: stats.spearman(S0, np.round(x, 9))
    rng = np.random.default_rng(seed)
    perm = np.array([sp(rest + w[0] * zF[rng.permutation(len(zF))]) for _ in range(n_perm)])
    return dict(zero=round(sp(rest), 3), permuted_mean=round(float(perm.mean()), 3),
                permuted_p05=round(float(np.percentile(perm, 5)), 3), permuted_p95=round(float(np.percentile(perm, 95)), 3),
                reversed=round(sp(rest + w[0] * (zF.min() + zF.max() - zF)), 3), n_perm=n_perm)


def damage(rho, rho_null):
    """Normalized damage index D = (1 - rho)/(1 - rho_null)."""
    return (1 - rho) / (1 - rho_null) if rho_null < 1 else float("nan")


# ---------------------------------------------------------------- meridians
def _hyper_pmf(x, t, N=12, K=6):
    return math.comb(K, x) * math.comb(N - K, t - x) / math.comb(N, t) if 0 <= x <= min(K, t) and t - x <= N - K else 0.0


def meridian_chance(base_rows, cfg, n_draw, seed):
    """Target meridians against chance. A herb with t listed meridians among 12, 6 of them targets, has under random
    assignment m ~ Hypergeometric(12, 6, t), E m = t/2, Var m = t(12 - t)/44; Z = (sum m - sum t/2)/sqrt(sum t(12 - t)/44).
    The stronger null draws the same number of herbs at random from the whole KIOM monograph table. Also the mean
    z_M by meridian source."""
    targets = set(cfg["index"]["meridian_targets"])

    def tm(s):
        o = set(parse_organs(s))
        return len(o), len(o & targets)

    groups = {"KIOM monograph herbs": [r for r in base_rows if r["meridian_source"] == "KIOM monograph"],
              "all herbs with meridian information": [r for r in base_rows if r["meridian_source"] != "none"]}
    out = []
    for label, rs in groups.items():
        tmv = [tm(r["meridians"]) for r in rs]
        t = np.array([x for x, _ in tmv])
        m = np.array([y for _, y in tmv])
        var = float((t * (12 - t) / 44).sum())
        p_any = np.array([1 - math.comb(6, x) / math.comb(12, x) for x in t])
        p3 = np.array([sum(_hyper_pmf(x, ti) for x in range(3, 7)) for ti in t])
        out.append(dict(group=label, herbs=len(rs), listed_meridians=int(t.sum()), target_meridians_observed=int(m.sum()),
                        expected=round(float(t.sum() / 2), 1), z=round(float((m.sum() - t.sum() / 2) / math.sqrt(var)), 2),
                        share_with_any_target=round(float(np.mean(m > 0)), 3), expected_share_any=round(float(p_any.mean()), 3),
                        probability_all_overlap=round(float(np.prod(p_any)), 4),
                        share_m3=round(float(np.mean(m >= 3)), 3), expected_share_m3=round(float(p3.mean()), 3)))
    mono = [r for r in read_csv(cfg["index"]["meridian_sources"]) if r["source"] == "KIOM monograph" and r["meridians"].strip()]
    mt = np.array([tm(r["meridians"])[1] for r in mono])
    mtt = np.array([tm(r["meridians"])[0] for r in mono])
    kiom = groups["KIOM monograph herbs"]
    obs = sum(tm(r["meridians"])[1] for r in kiom)
    rng = np.random.default_rng(seed)
    sims = np.array([mt[rng.choice(len(mt), size=len(kiom), replace=False)].sum() for _ in range(n_draw)])
    out.append(dict(group=f"monograph-table null: {len(kiom)} of the {len(mono)} monograph herbs drawn at random",
                    herbs=len(kiom), target_meridians_observed=int(obs), expected=round(float(sims.mean()), 1),
                    p_value=round(float((np.sum(sims >= obs) + 1) / (n_draw + 1)), 4),
                    share_of_listed_that_are_targets_table=round(float(mt.sum() / mtt.sum()), 3)))
    by = {}
    for r in base_rows:
        by.setdefault(r["meridian_source"], []).append(r["zM"])
    src = [dict(source=k, herbs=len(v), mean_zM=round(float(np.mean(v)), 3)) for k, v in sorted(by.items())]
    return out, src


# ---------------------------------------------------------------- first pass and formulas
def first_pass(dids):
    """{decision id: (included, tier)} from the language-model first pass: decisions/ai_proposals_R1_출전단위.csv for
    the units of divided passages, decisions/ai_proposals_R1.csv otherwise. The tier is derived from the first pass's
    own Rome V columns by the rule of the final decisions. None when the files are absent (public code)."""
    p1, p2 = "decisions/ai_proposals_R1.csv", "decisions/ai_proposals_R1_출전단위.csv"
    if not (os.path.exists(path(p1)) and os.path.exists(path(p2))):
        return None
    ai = {r["unit_id"]: r for r in read_csv(p1)}
    ai.update({r["unit_id"]: r for r in read_csv(p2)})
    yes = lambda r, k: (r.get(k) or "").strip().upper() == "Y"
    out = {}
    for d in dids:
        r = ai.get(d)
        if r is None:
            continue
        inc = r["최종판정"] == "포함"
        tier = (1 if yes(r, "R4_배변연관통증") and (yes(r, "R4_빈도변화") or yes(r, "R4_형태변화")) else 2) if inc else None
        out[d] = (inc, tier)
    return out


CONST_RX = re.compile(r"\(.*\)$")


def constituents(p):
    return [CONST_RX.sub("", x) for x in p["constituents"].split("|") if x]


def lofo_formula_scores(pres, base_rows, w0, own_mentions):
    """Leave-one-formula-out: for a formula whose entry is itself an included unit, the tier-weighted mentions of that
    entry (own_mentions: unit id -> {herb: weighted count}) are removed from f, z_F is rescaled, and the formula score
    is recomputed from the resulting herb scores. Formulas recommended in an included unit keep their score, because
    herb names inside formula names are not counted."""
    herbs = [r["herb"] for r in base_rows]
    idx = {h: i for i, h in enumerate(herbs)}
    Z, w = _Z(base_rows), _w(w0)
    f0 = np.array([r["f"] for r in base_rows], float)
    out = {}
    for p in pres:
        if p["kind"] != "formula":
            continue
        own = own_mentions.get(p["unit_id"]) if p["in_final_passages"] == "yes" else None
        if not own:
            out[p["unit_id"]] = p["score_zero"]
            continue
        f = f0.copy()
        for h, c in own.items():
            if h in idx:
                f[idx[h]] -= c
        S = _rest(Z, w) + w[0] * np.log1p(f) / np.log1p(f.max())
        cs = constituents(p)
        out[p["unit_id"]] = round(float(sum(S[idx[h]] if h in idx else 0.0 for h in cs) / len(cs)), 4)
    return out


def tier1_associations(decision_rows):
    """How the Rome V associations were recorded in the included units, by Tier (reviewer 7-9)."""
    yes = lambda r, k: (r.get(k) or "").strip().upper() == "Y"
    out = []
    for t in ("1", "2"):
        rs = [r for r in decision_rows if r.get("tier") == t]
        out.append(dict(tier=t, units=len(rs), pain_with_bowel_symptom=sum(yes(r, "R4_배변연관통증") for r in rs),
                        frequency_recorded=sum(yes(r, "R4_빈도변화") for r in rs),
                        form_recorded=sum(yes(r, "R4_형태변화") for r in rs),
                        frequency_and_form=sum(yes(r, "R4_빈도변화") and yes(r, "R4_형태변화") for r in rs),
                        form_not_recorded=sum(not yes(r, "R4_형태변화") for r in rs)))
    return out


DOSE_RX = re.compile(r"^(.+?)\(([0-9.]+(?:e[-+]?[0-9]+)?)分\)$")


def constituent_doses(p):
    """[(herb, dose in fen or None)] from the constituents column of the prescription table."""
    out = []
    for x in p["constituents"].split("|"):
        if not x:
            continue
        m = DOSE_RX.match(x)
        out.append((m.group(1), float(m.group(2))) if m else (CONST_RX.sub("", x), None))
    return out


def reference_doses(units, composer):
    """Reference dose of each herb (reviewer 7-6): the median of its convertible doses (in fen) over the formula
    entries of the clinical chapters that list two or more constituents (single-herb remedies left out)."""
    doses = {}
    for u in units:
        if u.get("type") != "presc" or u.get("chapter_class") != "clinical" or u["CC"].replace(" ", "") == "單方":
            continue
        raw, _ = composer.composition(u)
        comp = [(h, d) for h, d in raw if composer.kind.get(h) in ("herb", "other")]
        if len(comp) < 2:
            continue
        for h, d in comp:
            if d is not None and d > 0:
                doses.setdefault(h, []).append(d)
    return {h: (float(np.median(v)), len(v)) for h, v in doses.items()}


def relative_dose_scores(pres, herb_scores, ref):
    """S_d(R) = sum_h (d_h / dbar_h) S(h) / sum_h (d_h / dbar_h) over the scored constituents of a formula, with dbar_h
    the reference dose of the herb; computed, like the dose-weighted score, only when every scored constituent has a
    convertible dose."""
    out = {}
    for p in pres:
        if p["kind"] != "formula":
            continue
        sc = [(h, d) for h, d in constituent_doses(p) if h in herb_scores]
        if not sc or any(d is None or h not in ref for h, d in sc):
            out[p["unit_id"]] = ""
            continue
        rel = [(h, d / ref[h][0]) for h, d in sc]
        tot = sum(x for _, x in rel)
        out[p["unit_id"]] = round(sum(herb_scores[h] * x for h, x in rel) / tot, 4) if tot else ""
    return out


def composition_groups(pres):
    """Formulas whose constituent sets are identical (reviewer 7-15): unit id -> names of the other formulas with the
    same set of constituents."""
    by = {}
    for p in pres:
        if p["kind"] == "formula":
            by.setdefault(frozenset(constituents(p)), []).append(p)
    out = {}
    for ps in by.values():
        if len(ps) > 1:
            for p in ps:
                out[p["unit_id"]] = "|".join(sorted(q["prescription"] for q in ps if q is not p))
    return out


def rank_desc(values):
    """Ranks by descending value (1 + number of higher values); blank values stay blank."""
    v = [x for x in values if x != ""]
    return [1 + sum(1 for y in v if y > x + TOL) if x != "" else "" for x in values]
