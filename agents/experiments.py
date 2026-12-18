"""Experiment guard: stop, continue or decide?

Each test is written down BEFORE it starts: hypothesis, planned sample, end date,
smallest worthwhile effect and guardrails. This agent enforces those rules every week,
so nobody stops a test early because it happens to look good. It is preregistration,
applied to marketing.
"""
import json
import math
from datetime import date


def two_proportion_p(x1, n1, x2, n2):
    """Two-sided p-value for a difference between two rates."""
    if not (n1 and n2):
        return 1.0
    p = (x1 + x2) / (n1 + n2)
    se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2))
    if se == 0:
        return 1.0
    z = abs(x1 / n1 - x2 / n2) / se
    return 2 * (1 - 0.5 * (1 + math.erf(z / math.sqrt(2))))


def judge(exp, today):
    """Return (verdict, reason) for one experiment, using only its pre-set rules."""
    for g in exp.get("guardrails", []):
        drop = (g["baseline"] - g["current"]) / g["baseline"]
        if drop > g["max_drop"]:
            return "STOP", (f"guardrail broken: {g['metric']} fell {drop:.0%} "
                            f"(limit {g['max_drop']:.0%})")
    c, v = exp["control"], exp["variant"]
    reached = min(c["n"], v["n"]) >= exp["planned_sample_per_arm"]
    ended = today >= date.fromisoformat(exp["end"])
    if not (reached or ended):
        done = min(c["n"], v["n"]) / exp["planned_sample_per_arm"]
        return "CONTINUE", (f"{done:.0%} of the planned sample; results are not read "
                            f"until the sample is reached or {exp['end']}")
    rate_c, rate_v = c["successes"] / c["n"], v["successes"] / v["n"]
    lift = (rate_v - rate_c) / rate_c if rate_c else 0.0
    p = two_proportion_p(c["successes"], c["n"], v["successes"], v["n"])
    p_text = "p < 0.001" if p < 0.001 else f"p = {p:.3f}"
    detail = f"{rate_c:.1%} to {rate_v:.1%} (lift {lift:+.0%}, {p_text})"
    if lift >= exp["min_effect"] and p < 0.05:
        return "DECIDE: SCALE", detail
    return "DECIDE: STOP", detail + f"; below the pre-set minimum of {exp['min_effect']:+.0%}"


def review(path, today):
    exps = json.loads(open(path).read())
    out = []
    for e in exps:
        verdict, reason = judge(e, today)
        out.append({"name": e["name"], "hypothesis": e["hypothesis"], "metric": e["metric"],
                    "verdict": verdict, "reason": reason})
    return out
