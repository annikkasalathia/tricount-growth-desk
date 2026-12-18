"""What is working, where, and why?

Every test holds back a control group and names, before it starts, the behavioural
mechanism it relies on. This script turns the results into two tables:

  1. per market and lever: the extra active users the lever really added, what each
     one cost, and how sure we can be;
  2. per market and mechanism: which psychological idea worked where.

The first table is measured. The second is an inference: a test shows that a message
worked, and the mechanism is our explanation for it.

    python ledger.py
"""
import csv
import json
from collections import defaultdict
from pathlib import Path

from agents.experiments import two_proportion_p

ROOT = Path(__file__).parent


def measure(row):
    """Extra active users against the control group, with cost and confidence."""
    tn, ta = int(row["treated_n"]), int(row["treated_active"])
    cn, ca = int(row["control_n"]), int(row["control_active"])
    lift = ta / tn - ca / cn                     # difference in the share who are active
    extra = lift * tn                            # users who are active because of the lever
    p = two_proportion_p(ca, cn, ta, tn)
    sure = "high" if p < 0.01 else "medium" if p < 0.05 else "low"
    cost = float(row["cost_eur"])
    return {**row, "lift": lift, "extra": extra, "p": p, "sure": sure,
            "cost_each": cost / extra if extra > 0 and cost else None}


def by_mechanism(rows):
    """Average lift per culture and mechanism, counting only results we can be sure of."""
    groups = defaultdict(list)
    for r in rows:
        groups[(r["culture"], r["mechanism"])].append(r)
    out = []
    for (culture, mech), rs in groups.items():
        solid = [r for r in rs if r["sure"] != "low"]
        out.append({"culture": culture, "mechanism": mech, "tests": len(rs), "solid": len(solid),
                    "lift": sum(r["lift"] for r in solid) / len(solid) if solid else None})
    return sorted(out, key=lambda x: (x["culture"], -(x["lift"] or -1)))


def write(rows, mechanisms):
    L = ["# What is working, where, and why", "",
         "_Invented numbers for invented markets, written to show what this report looks like. "
         "They are not evidence that any message works. 'Extra active users' is the difference "
         "against a control group that received nothing._", "",
         "## Measured: per market and lever", "",
         "| Market | Lever | Test | Extra active users | Cost per extra user | How sure |",
         "|---|---|---|---|---|---|"]
    for r in sorted(rows, key=lambda r: (r["market"], -r["extra"])):
        cost = f"EUR {r['cost_each']:.2f}" if r["cost_each"] else ("no media cost" if r["extra"] > 0 else "-")
        L.append(f"| {r['market']} ({r['culture']}) | {r['lever']} | {r['test']} | "
                 f"{r['extra']:+,.0f} | {cost} | {r['sure']} |")
    L += ["", "## Inferred: which idea works in which culture", "",
          "Each test named its mechanism before it started. A result we cannot be sure of is "
          "not counted. One or two tests per row is a lead, not a finding.", "",
          "| Culture | Mechanism | Source | Tests (solid) | Average lift in active share |",
          "|---|---|---|---|---|"]
    for m in by_mechanism(rows):
        lift = f"{m['lift'] * 100:+.1f} points" if m["lift"] is not None else "not sure yet"
        src = mechanisms.get(m["mechanism"], {}).get("source", "?")
        L.append(f"| {m['culture']} | {m['mechanism']} | {src} | {m['tests']} ({m['solid']}) | {lift} |")
    L += ["", "## What it cannot tell us", "",
          "- Word of mouth cannot be held back, so it is not in these tables.",
          "- A person who received two levers is counted under both.",
          "- The mechanism is the explanation we wrote down in advance. The test shows the "
          "message worked; it does not prove the reason."]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    with open(ROOT / "data/lever_results.csv", newline="") as f:
        rows = [measure(r) for r in csv.DictReader(f)]
    mechanisms = json.loads((ROOT / "data/mechanisms.json").read_text())
    out = ROOT / "reports/ledger.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text(write(rows, mechanisms))
    print(out.read_text())
