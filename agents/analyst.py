"""Analyst agent: from "what changed" to "why, and what to test".

Takes what the other agents found and looks for a possible cause of each unusual
move: a competitor release, a seasonal occasion, or a shift in what customers say.
It proposes a hypothesis and a test. These are leads for a person to judge,
never conclusions.
"""
import json


def occasions_in(calendar_path, week_dates):
    cal = json.loads(open(calendar_path).read())
    return [o for o in cal if o["start"] <= week_dates[1] and o["end"] >= week_dates[0]]


def explain(anomalies, moves, occasions, pain_shifts, week_dates):
    leads = []
    for a in anomalies:
        causes = []
        country = a["country"].lower()
        for m in moves:
            if m["kind"] == "new version" and m["country"] in (country, "all") \
                    and week_dates[0] <= m["date"] <= week_dates[1]:
                causes.append(f"{m['app']} released a new version on {m['date']}")
        for o in occasions:
            if o["country"] in (a["country"], "ALL"):
                causes.append(f"seasonal occasion: {o['name']}")
        for p in pain_shifts:
            causes.append(f"reviews of {p['app']} mention '{p['pain']}' {p['now']} times, "
                          f"up from {p['before']}")
        direction = "rose" if a["change"] > 0 else "fell"
        test = (f"Hold {a['country']} / {a['channel']} budget flat for two weeks against a "
                f"matched country, with the sample and end date fixed in advance.")
        leads.append({"what": f"{a['country']} / {a['channel']}: cost per retained user "
                              f"{direction} {abs(a['change']):.0%} "
                              f"(EUR {a['before']:.2f} to EUR {a['now']:.2f})",
                      "possible_causes": causes or ["no cause found in this week's data"],
                      "proposed_test": test})
    return leads


def message_idea(voice):
    """Turn the most common switching pain into one content idea."""
    pains = [(k, n) for k, n in voice["counts"]["pain"].items() if k[0] != "Our app"]
    if not pains:
        return None
    (app, pain), n = max(pains, key=lambda kv: kv[1])
    return (f"{n} reviews of {app} this week mention '{pain}'. Idea: a comparison page and "
            f"an App Store line that answers it directly.")
