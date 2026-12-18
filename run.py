"""Growth desk: five small agents, one Monday brief, three decisions.

    Performance   -> where should the budget go?
    Experiments   -> which test do we stop, continue or decide on?
    Voice         -> why are people coming, leaving and recommending?
    Market watch  -> what did competitors change?
    Analyst       -> why did a number move, and what should we test?

Every figure is calculated in code. A language model is optional and is only used to
read review text. A person reads the brief and makes every decision.
"""
import argparse
import json
from datetime import date, timedelta
from pathlib import Path

from agents import analyst, experiments, market, performance, voice
from llm import get_llm

ROOT = Path(__file__).parent


def week_dates(week):
    """'2026-W50' -> ('2026-12-07', '2026-12-13')"""
    year, num = week.split("-W")
    monday = date.fromisocalendar(int(year), int(num), 1)
    return monday.isoformat(), (monday + timedelta(days=6)).isoformat()


def previous_week(week):
    monday = date.fromisoformat(week_dates(week)[0]) - timedelta(days=7)
    iso = monday.isocalendar()
    return f"{iso[0]}-W{iso[1]:02d}"


def fmt(value, pattern):
    return pattern.format(value) if value is not None else "n/a"


def write_brief(week, perf, rec, loop, exps, v, moves, leads, idea):
    L = [f"# Growth desk brief, {week}", "",
         "_Figures are calculated from the input files. Possible causes and ideas are leads "
         "for a person to judge. Nothing changes until someone decides._", "",
         "## Three decisions this week", ""]
    if rec:
        L.append(f"1. **Budget:** move about EUR {rec['shift_eur']:,.0f} from "
                 f"{rec['worst'][0]} / {rec['worst'][1]} (EUR {rec['worst_cost']:.2f} per retained "
                 f"user) to {rec['best'][0]} / {rec['best'][1]} (EUR {rec['best_cost']:.2f}), as a "
                 f"two-week test. Expected: about {rec['net_retained_users']:,} more users still "
                 f"active at day 30.")
    else:
        L.append("1. **Budget:** not enough data for a recommendation.")
    decide = [e for e in exps if e["verdict"] != "CONTINUE"]
    L.append("2. **Experiments:** " + ("; ".join(f"{e['name']}: {e['verdict']}" for e in decide)
                                       if decide else "nothing to decide, all tests continue") + ".")
    L.append("3. **Message:** " + (idea or "no clear theme in this week's reviews."))

    L += ["", "## Performance", "",
          "| Country | Channel | Spend (EUR) | Installs | Cost per install | Day-30 rate | "
          "Cost per retained user |", "| --- | --- | ---: | ---: | ---: | ---: | ---: |"]
    for key, c in sorted(perf.items(), key=lambda kv: kv[1]["cost_retained"] or 1e9):
        L.append(f"| {key[0]} | {key[1]} | {c['spend']:,.0f} | {c['installs']:,} | "
                 f"{fmt(c['cpi'], '{:.2f}')} | {fmt(c['d30_rate'], '{:.0%}')} | "
                 f"{fmt(c['cost_retained'], '{:.2f}')} |")
    if loop:
        L += ["", f"Invitation loop: {loop['share_inviting']:.0%} of creators invite x "
                  f"{loop['invites_each']:.1f} invitations each x {loop['join_rate']:.0%} who join "
                  f"= **K {loop['k']:.3f}**. Each acquired user becomes "
                  f"{1 / (1 - loop['k']):.2f} users once invitations play out."]

    L += ["", "## Experiments", "",
          "Rules were fixed before each test started. Results are not read early.", "",
          "| Test | Verdict | Why |", "| --- | --- | --- |"]
    L += [f"| {e['name']} | **{e['verdict']}** | {e['reason']} |" for e in exps]

    L += ["", "## What customers are saying", "", f"{v['n']} reviews this week.", ""]
    for kind, title in (("occasion", "Occasions"), ("pain", "Unhappy about"), ("praise", "Happy about")):
        top = v["counts"][kind].most_common(4)
        L.append(f"- **{title}:** " + (", ".join(f"{a}: {n} ({c})" for (a, n), c in top)
                                       if top else "none tagged"))
    L.append(f"- **Mentions of switching apps:** {len(v['switches'])}")

    L += ["", "## Competitor moves", ""]
    L += [f"- {m['app']} ({m['country']}): {m['kind']}, {m['text']}" for m in moves] \
        or ["- No changes detected."]

    L += ["", "## Unusual moves, possible causes and a test", ""]
    if not leads:
        L.append("- No move above 20% this week.")
    for lead in leads:
        L.append(f"- **{lead['what']}**")
        L += [f"    - Possible cause: {c}" for c in lead["possible_causes"]]
        L.append(f"    - Proposed test: {lead['proposed_test']}")
    return "\n".join(L) + "\n"


def write_check_sample(week, v):
    L = [f"# Tags to check by hand, {week}", "",
         "Five reviews picked at random. Correct any wrong tag before trusting the counts.", ""]
    for r, t in v["check_sample"]:
        L.append(f"- \"{r['text']}\" ({r['app']}, {r['country']})  ")
        L.append(f"  occasion: {t['occasion'] or '-'} · unhappy about: {t['pain'] or '-'} · "
                 f"happy about: {t['praise'] or '-'} · switched: {t.get('switch_from') or t['switch']}")
    return "\n".join(L) + "\n"


def run(args):
    weeks = performance.summarise(performance.load_campaigns(args.campaigns))
    week = args.week or sorted(weeks)[-1]
    last = previous_week(week)
    dates, last_dates = week_dates(week), week_dates(last)
    today = date.fromisoformat(args.today) if args.today else \
        date.fromisoformat(dates[1]) + timedelta(days=1)

    perf = weeks[week]
    anomalies = performance.find_anomalies(perf, weeks.get(last, {}))
    rec = performance.recommend(perf)
    loops = performance.load_loop(args.loop)
    loop = performance.k_factor(loops[week]) if week in loops else None

    exps = experiments.review(args.experiments, today)

    llm = get_llm() if args.llm else None
    reviews = voice.load_reviews(args.reviews)
    v = voice.summarise(reviews, dates, llm)
    shifts = voice.pain_shift(reviews, dates, last_dates, llm)

    state = Path(args.state)
    before = json.loads(state.read_text()) if state.exists() else {}
    now = market.collect(json.loads(Path(args.config).read_text()), args.offline)
    moves = market.diff(now, before)

    leads = analyst.explain(anomalies, moves, analyst.occasions_in(args.occasions, dates),
                            shifts, dates)
    idea = analyst.message_idea(v)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"brief-{week}.md").write_text(
        write_brief(week, perf, rec, loop, exps, v, moves, leads, idea))
    (out / f"check-sample-{week}.md").write_text(write_check_sample(week, v))
    if not args.offline:      # a demo run must not overwrite the real snapshot
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text(json.dumps(now, indent=2))
    return out / f"brief-{week}.md"


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Write the weekly growth desk brief.")
    p.add_argument("--campaigns", default=ROOT / "data/campaigns.csv")
    p.add_argument("--loop", default=ROOT / "data/invite_loop.csv")
    p.add_argument("--experiments", default=ROOT / "data/experiments.json")
    p.add_argument("--reviews", default=ROOT / "data/reviews.csv")
    p.add_argument("--occasions", default=ROOT / "data/occasions.json")
    p.add_argument("--config", default=ROOT / "config.json")
    p.add_argument("--state", default=ROOT / "state/competitors.json")
    p.add_argument("--out", default=ROOT / "reports")
    p.add_argument("--week", help="for example 2026-W50; default is the latest week in the data")
    p.add_argument("--today", help="YYYY-MM-DD; default is the day after the week ends")
    p.add_argument("--offline", help="a saved competitor snapshot, skips the live lookup")
    p.add_argument("--llm", action="store_true", help="tag reviews with a language model")
    print(f"Brief written to {run(p.parse_args())}")
