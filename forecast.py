"""Can the plan reach the goal? A simulation, not a promise.

Each source of growth gets a low, likely and high size, and each new lever also gets a
chance of working at all. The script plays the year 20,000 times and reports how often
the total reaches the goal, and which unknown matters most. Change data/levers.json as
real results come in and run it again: the answer should move every week.

    python forecast.py
"""
import json
import random
import statistics
from pathlib import Path

ROOT = Path(__file__).parent
RUNS = 20000


def draw(x, rng):
    return rng.triangular(x["low"], x["high"], x["likely"])


def simulate(plan, rng, fixed=None, use_levers=True):
    """One year. `fixed` pins one source at its likely value, to see how much it matters."""
    total = 0.0
    for b in plan["base"]:
        total += b["likely"] if fixed == b["name"] else draw(b, rng)
    if use_levers:
        for lv in plan["levers"]:
            if fixed == lv["name"]:
                total += lv["chance"] * lv["likely"]
            elif rng.random() < lv["chance"]:
                total += draw(lv, rng)
    return total


def chance_of_goal(plan, seed=1, **kw):
    rng = random.Random(seed)
    results = [simulate(plan, rng, **kw) for _ in range(RUNS)]
    hit = sum(r >= plan["goal"] for r in results) / RUNS
    return hit, statistics.median(results), results


def report(plan):
    base_hit, base_mid, _ = chance_of_goal(plan, use_levers=False)
    hit, mid, results = chance_of_goal(plan)
    results.sort()
    L = ["# Can the plan reach the goal?", "",
         f"Goal: {plan['goal']:.1f}M extra monthly users. {RUNS:,} simulated years. "
         "Every input is an assumption in data/levers.json.", "",
         f"- **Paid and organic only:** reaches the goal in {base_hit:.0%} of years "
         f"(typical result {base_mid:.1f}M).",
         f"- **With the six levers:** reaches the goal in {hit:.0%} of years "
         f"(typical result {mid:.1f}M; 1 year in 10 lands below {results[RUNS // 10]:.1f}M).", "",
         "## Which unknown matters most", "",
         "How wide the range of outcomes is today, and how much narrower it gets if we knew "
         "this one number exactly. The biggest drop is the first thing to measure.", ""]
    spread = statistics.pstdev(results)
    rows = []
    for x in plan["base"] + plan["levers"]:
        _, _, r = chance_of_goal(plan, fixed=x["name"])
        rows.append((1 - statistics.pstdev(r) / spread, x["name"]))
    for cut, name in sorted(rows, reverse=True):
        L.append(f"- {name}: range narrows by {cut:.0%}")
    return "\n".join(L) + "\n", hit, base_hit


if __name__ == "__main__":
    plan = json.loads((ROOT / "data/levers.json").read_text())
    text, _, _ = report(plan)
    out = ROOT / "reports/forecast.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text(text)
    print(text)
