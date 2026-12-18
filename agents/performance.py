"""Performance agent: where should next week's budget go?

Reads campaign and invitation-loop numbers. Every figure is calculated here, in code.
"""
import csv
from collections import defaultdict

ANOMALY_THRESHOLD = 0.20   # flag week-on-week moves above 20%
MIN_INSTALLS = 500         # ignore cells too small to trust


def load_campaigns(path):
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["spend_eur"] = float(r["spend_eur"])
        r["installs"] = int(r["installs"])
        r["d30_active"] = int(r["d30_active"])
    return rows


def cost_per_retained(spend, d30_active):
    """Euros spent per user still active 30 days after installing."""
    return round(spend / d30_active, 2) if d30_active else None


def summarise(rows):
    out = defaultdict(dict)
    for r in rows:
        out[r["week"]][(r["country"], r["channel"])] = {
            "spend": r["spend_eur"], "installs": r["installs"], "d30_active": r["d30_active"],
            "cpi": round(r["spend_eur"] / r["installs"], 2) if r["installs"] else None,
            "d30_rate": round(r["d30_active"] / r["installs"], 3) if r["installs"] else None,
            "cost_retained": cost_per_retained(r["spend_eur"], r["d30_active"]),
        }
    return dict(out)


def find_anomalies(this_week, last_week):
    """Cells whose cost per retained user moved more than the threshold."""
    found = []
    for key, now in sorted(this_week.items()):
        before = last_week.get(key)
        if not before or now["installs"] < MIN_INSTALLS:
            continue
        a, b = now["cost_retained"], before["cost_retained"]
        if a and b and abs(a - b) / b > ANOMALY_THRESHOLD:
            found.append({"country": key[0], "channel": key[1], "before": b, "now": a,
                          "change": (a - b) / b})
    return found


def recommend(this_week):
    """Propose moving 20% of the most expensive cell's budget to the cheapest one."""
    usable = {k: v for k, v in this_week.items()
              if v["cost_retained"] and v["installs"] >= MIN_INSTALLS}
    if len(usable) < 2:
        return None
    best = min(usable, key=lambda k: usable[k]["cost_retained"])
    worst = max(usable, key=lambda k: usable[k]["cost_retained"])
    shift = round(usable[worst]["spend"] * 0.20, -2)
    gain = int(shift / usable[best]["cost_retained"]) - int(shift / usable[worst]["cost_retained"])
    return {"best": best, "worst": worst, "shift_eur": shift,
            "best_cost": usable[best]["cost_retained"],
            "worst_cost": usable[worst]["cost_retained"], "net_retained_users": gain}


def load_loop(path):
    with open(path, newline="") as f:
        return {r["week"]: {k: int(v) for k, v in r.items() if k != "week"}
                for r in csv.DictReader(f)}


def k_factor(w):
    """K = share of creators who invite x invitations each x share of friends who join."""
    share = w["creators_inviting"] / w["creators"]
    each = w["invites_sent"] / w["creators_inviting"]
    join = w["invitees_joined"] / w["invites_sent"]
    return {"share_inviting": share, "invites_each": each, "join_rate": join,
            "k": share * each * join}
