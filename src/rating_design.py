"""Design-based summaries of the independent rating, added in the second revision (2026-12-09, reviewer 7-9).

Reads the per-unit results of run_d2.py analyze (d2/d2_per_unit.csv) and the sampling design (d2/design.json); the
estimates of d2_summary.json are not changed. Weights are Horvitz-Thompson weights w_u = 1/pi_h(u) of the stratum of
the unit's passage; intervals resample passages within strata (d2._cluster_ci), with the census stratum kept as it is
for totals, precision and recall, and every stratum resampled for agreement statistics, as in d2.py.
"""
import json
import math
import os

import numpy as np

import d2
import stats
from common import path, read_csv

STRATA = (("A", "passages included by the author when the sample was drawn", "census"),
          ("B", "candidates excluded by the author", "random sample"),
          ("C", "candidates removed by the exclusion filter", "random sample"),
          ("D2", "non-candidates with screening score 2", "random sample"),
          ("D1", "non-candidates with screening score 1", "random sample"),
          ("E", "score-0 passages in sections holding final passages", "random sample"),
          ("F", "other score-0 passages", "not sampled"))


def load(cfg):
    folder = cfg["d2"]["folder"]
    p = os.path.join(folder, "d2_per_unit.csv")
    if not os.path.exists(path(p)):
        return None, None
    per = read_csv(p)
    for x in per:
        x["prob"] = float(x["prob"])
    design = json.load(open(path(folder, "design.json"), encoding="utf-8"))
    return per, design


def _w(x):
    return 1.0 / x["prob"]


def kish(rows):
    w = np.array([_w(x) for x in rows])
    return float(w.sum() ** 2 / (w ** 2).sum()) if len(w) else float("nan")


def weighted_kappa(rows):
    w = np.array([_w(x) for x in rows])
    a = np.array([x["rater_a"] == "포함" for x in rows], float)
    b = np.array([x["rater_b"] == "포함" for x in rows], float)
    W = w.sum()
    po = float((w * (a == b)).sum() / W)
    pa, pb = float((w * a).sum() / W), float((w * b).sum() / W)
    pe = pa * pb + (1 - pa) * (1 - pb)
    return (po - pe) / (1 - pe) if pe < 1 else float("nan")


def weighted_ac1(rows):
    w = np.array([_w(x) for x in rows])
    a = np.array([x["rater_a"] == "포함" for x in rows], float)
    b = np.array([x["rater_b"] == "포함" for x in rows], float)
    W = w.sum()
    po = float((w * (a == b)).sum() / W)
    pi = float((w * (a + b)).sum() / (2 * W))
    pe = 2 * pi * (1 - pi)
    return (po - pe) / (1 - pe) if pe < 1 else float("nan")


def strata_table(per, design):
    """One row per stratum: frame and sample sizes in passages, inclusion probability, and the rated units by the
    raters' reference and the author's decision (unweighted counts)."""
    out = []
    for s, definition, how in STRATA:
        rs = [x for x in per if x["stratum"] == s]
        rel = [x for x in rs if x["reference"] == "포함"]
        irr = [x for x in rs if x["reference"] == "제외"]
        inc = lambda x: x["author"] == "포함"
        out.append(dict(stratum=s, definition=definition, sampling=how, passages_in_frame=design["frame"].get(s, 0),
                        passages_sampled=design["sampled"].get(s, 0),
                        inclusion_probability=round(design["inclusion_probability"].get(s, 0.0), 4),
                        weight=round(1 / design["inclusion_probability"][s], 3) if design["inclusion_probability"].get(s) else "",
                        passages_rated=len({x["block"] for x in rs}), units_rated=len(rs),
                        units_agreed_relevant=len(rel), units_agreed_not_relevant=len(irr),
                        units_disagreed=sum(1 for x in rs if not x["reference"]),
                        units_included_by_author=sum(1 for x in rs if inc(x)),
                        true_positive=sum(1 for x in rel if inc(x)), false_negative=sum(1 for x in rel if not inc(x)),
                        false_positive=sum(1 for x in irr if inc(x)), true_negative=sum(1 for x in irr if not inc(x))))
    return out


def summary(per, design, final_ids, post_rule, codes, seed, n_boot):
    """Weighted confusion table, Horvitz-Thompson totals of relevant units, effective sample sizes with Wilson
    intervals, weighted agreement, the included units outside the agreed relevant ones, and the recall shortfall by
    the step and reason that removed the relevant units."""
    rng = np.random.default_rng(seed + 3)
    done = [x for x in per if x["reference"]]
    inc = lambda x: x["author"] == "포함"
    tot = lambda rs: sum(_w(x) for x in rs)
    rel = [x for x in done if x["reference"] == "포함"]
    tp = [x for x in rel if inc(x)]
    fn = [x for x in rel if not inc(x)]
    fp = [x for x in done if x["reference"] == "제외" and inc(x)]
    tn = [x for x in done if x["reference"] == "제외" and not inc(x)]
    rel_total = lambda rs: tot([x for x in rs if x["reference"] == "포함"])
    missed_total = lambda rs: tot([x for x in rs if x["reference"] == "포함" and not inc(x)])
    out = dict(units_rated=len(per), units_agreed=len(done), passages_rated=len({x["block"] for x in per}),
               weighted_true_positive=round(tot(tp), 2), weighted_false_negative=round(tot(fn), 2),
               weighted_false_positive=round(tot(fp), 2), weighted_true_negative=round(tot(tn), 2),
               weighted_disagreed=round(tot([x for x in per if not x["reference"]]), 2),
               estimated_relevant_units=round(rel_total(done), 1),
               estimated_relevant_units_ci=d2._cluster_ci(done, rel_total, rng, n_boot, census_fixed=True),
               estimated_relevant_units_missing=round(missed_total(done), 1),
               estimated_relevant_units_missing_ci=d2._cluster_ci(done, missed_total, rng, n_boot, census_fixed=True))
    # effective sample sizes (Kish) and Wilson intervals with n_eff, beside the percentile bootstrap
    rec = tot(tp) / tot(rel)
    prec = tot(tp) / tot(tp + fp) if tp + fp else float("nan")
    n_rel, n_pos = kish(rel), kish(tp + fp)
    _, lo, hi = stats.wilson(rec * n_rel, n_rel)
    out.update(kish_n_eff_relevant=round(n_rel, 1), units_relevant=len(rel), recall=round(rec, 4),
               recall_wilson_n_eff=f"{lo:.4f}–{hi:.4f}", kish_n_eff_included=round(n_pos, 1),
               units_included_agreed=len(tp + fp), precision=round(prec, 4))
    if not math.isnan(prec):
        _, lo, hi = stats.wilson(prec * n_pos, n_pos)
        out["precision_wilson_n_eff"] = f"{lo:.4f}–{hi:.4f}"
    for s in ("D2", "D1", "E"):
        out[f"relevant_units_stratum_{s}"] = sum(1 for x in rel if x["stratum"] == s)
    out["relevant_units_below_threshold"] = sum(1 for x in rel if x["screened"] != "yes")
    out["kish_n_eff_rated"] = round(kish(per), 1)
    # agreement weighted to the clinical chapters (outside stratum F), clustered by passage
    out.update(kappa_weighted=round(weighted_kappa(per), 4),
               kappa_weighted_ci=d2._cluster_ci(per, weighted_kappa, rng, n_boot),
               ac1_weighted=round(weighted_ac1(per), 4),
               ac1_weighted_ci=d2._cluster_ci(per, weighted_ac1, rng, n_boot))
    # the included units outside the agreed relevant ones (precision bound if all of them were irrelevant)
    rated = {x["unit_id"]: x for x in per}
    fin = list(final_ids)
    dis = [u for u in fin if u in rated and not rated[u]["reference"]]
    out.update(included_units=len(fin), included_agreed_relevant=sum(1 for u in fin if u in rated and rated[u]["reference"] == "포함"),
               included_agreed_not_relevant=sum(1 for u in fin if u in rated and rated[u]["reference"] == "제외"),
               included_raters_disagreed=len(dis),
               included_raters_disagreed_author_label_relevant=sum(1 for u in dis if rated[u].get("author_label") == "포함"),
               included_not_in_sample=len([u for u in fin if u not in rated]),
               included_not_in_sample_ids="|".join(u for u in fin if u not in rated))
    out["precision_lower_bound_all_others_irrelevant"] = round(out["included_agreed_relevant"] / len(fin), 4) if fin else ""
    # recall shortfall: weighted share of the relevant units removed at each step, and at adjudication by reason,
    # separating the exclusions that rest only on rules adopted after the rating files were sent
    R = tot(rel)
    step = lambda x: ("screening" if x["screened"] != "yes" else "exclusion filter" if x["adjudicated"] != "yes"
                      else "adjudication")
    order = [("E-1", "dysentery or bloody stool"), ("E-3", "acute disease"), ("E-9", "alarm feature"),
             ("E-8", "pain explicitly absent"), ("E-4", "incidental mention"), ("E-5", "theory or prognosis"),
             ("E-7", "systemic disease"), ("E-6", "no change in bowel habit"), ("E-2", "child")]
    reason = lambda c: next((name for k, name in order if k in c), c or "none")
    rows = [dict(step="included (true positive)", reason="", post_rating_rule="", units=len(tp),
                 weighted_share=round(tot(tp) / R, 4))]
    groups = {}
    for x in fn:
        s = step(x)
        r = reason(codes.get(x["unit_id"], "")) if s == "adjudication" else ""
        pr = "yes" if x["unit_id"] in post_rule else ""
        n, w = groups.get((s, r, pr), (0, 0.0))
        groups[(s, r, pr)] = (n + 1, w + _w(x))
    for (s, r, pr), (n, w) in sorted(groups.items(), key=lambda kv: (["screening", "exclusion filter", "adjudication"].index(kv[0][0]), -kv[1][1])):
        rows.append(dict(step=s, reason=r, post_rating_rule=pr, units=n, weighted_share=round(w / R, 4)))
    out["shortfall_post_rating_rules_weighted_share"] = round(sum(w for (s, r, pr), (n, w) in groups.items() if pr) / R, 4)
    out["shortfall_post_rating_rules_units"] = sum(n for (s, r, pr), (n, w) in groups.items() if pr)
    rec_matched = (tot(tp) + sum(w for (s, r, pr), (n, w) in groups.items() if pr)) / R
    out["recall_if_post_rating_rule_units_had_been_included"] = round(rec_matched, 4)
    return out, rows
