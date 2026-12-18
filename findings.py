"""One-off study: what do real App Store reviews say?

Fetches recent public reviews for the apps in config.json, tags them, and writes
reports/findings.md plus a sample for a person to check. Run it with:

    python findings.py            # keyword tagging
    python findings.py --llm      # language-model tagging; needs ANTHROPIC_API_KEY
"""
import argparse
import csv
import json
import random
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from agents import reviews_fetch, voice
from llm import get_llm

ROOT = Path(__file__).parent


def study(rows, llm=None, seed=7):
    per_app = defaultdict(lambda: {"n": 0, "occasion": Counter(), "pain": Counter(),
                                   "praise": Counter(), "switch": [], "low": 0,
                                   "other": Counter(), "from": Counter(), "asks": []})
    tagged = []
    for r in rows:
        t = voice.tag(r["text"], llm, r.get("rating"), r.get("app"))
        a = per_app[r["app"]]
        a["n"] += 1
        a["low"] += int(r["rating"]) <= 2
        for kind in ("occasion", "pain", "praise"):
            a[kind].update(t[kind])
        a["other"].update(t.get("about_other", []))
        a["asks"] += [(x, r) for x in t.get("asks", [])]
        if t["switch"]:
            a["switch"].append(r)
            a["from"][t.get("switch_from") or "not named"] += 1
        tagged.append((r, t))
    random.seed(seed)
    return dict(per_app), random.sample(tagged, min(15, len(tagged)))


def accuracy(llm=None):
    """Score the tagger against reviews a person has labelled by hand."""
    path = ROOT / "data/eval_reviews.json"
    if not path.exists():
        return None
    rows = json.loads(path.read_text())
    right = {"praise": 0, "pain": 0, "switch": 0}
    for r in rows:
        t = voice.tag(r["text"], llm, r["rating"], "Tricount")
        right["praise"] += sorted(t["praise"]) == sorted(r["praise"])
        right["pain"] += sorted(t["pain"]) == sorted(r["pain"])
        right["switch"] += bool(t["switch"]) == r["switch"]
    return right, len(rows)


def write(per_app, sample, tagger, source, log=None, acc=None):
    L = ["# What the reviews say", "",
         f"_Source: {source}, {date.today().isoformat()}. Tagged with "
         f"{tagger}. Counts are a first pass: check the sample at the end before quoting them._", ""]
    if acc:
        right, n = acc
        L += [f"**Tagger check:** against {n} hand-labelled reviews it got praise right on "
              f"{right['praise']}, pains on {right['pain']} and switching on {right['switch']}. "
              "The rules were tuned on those same reviews, so expect it to do worse on new ones.", ""]
    for app, a in per_app.items():
        share = a["low"] / a["n"] if a["n"] else 0
        L += [f"## {app}", "", f"{a['n']} reviews, {share:.0%} with one or two stars.", ""]
        for kind, title in (("occasion", "Occasions mentioned"),
                            ("praise", "Happy about"), ("pain", "Unhappy about")):
            top = a[kind].most_common(5)
            L.append(f"- **{title}:** " + (", ".join(f"{k} ({n})" for k, n in top) or "none tagged"))
        L.append("- **Complaints about other apps, left here:** " +
                 (", ".join(f"{k} ({n})" for k, n in a["other"].most_common(5)) or "none tagged"))
        L.append(f"- **Feature requests spotted:** {len(a['asks'])}")
        L.append(f"- **Say they switched apps:** {len(a['switch'])}" +
                 (" (from " + ", ".join(f"{k} {n}" for k, n in a["from"].most_common()) + ")"
                  if a["switch"] else ""))
        for r in a["switch"][:3]:
            L.append(f"    - \"{r['text'][:160]}\" ({r['country']}, {r['rating']} stars)")
        L.append("")
    L += ["## Sample to check by hand", "",
          "Fifteen reviews picked at random. If several tags are wrong, do not trust the counts.", ""]
    for r, t in sample:
        L.append(f"- \"{r['text'][:200]}\" ({r['app']}, {r['country']})  ")
        L.append(f"  {r['rating']} stars · occasion: {t['occasion'] or '-'} · happy about: "
                 f"{t['praise'] or '-'} · unhappy about: {t['pain'] or '-'} · other apps: "
                 f"{t.get('about_other') or '-'} · switched: {t.get('switch_from') or t['switch']}")
    if log:
        L += ["", "## What was fetched", "",
              "Every app and country that was asked for. A problem here means the counts above "
              "are missing those reviews.", ""]
        for x in log:
            L.append(f"- {x['app']} {x['country']} page {x['page']}: {x['reviews']} reviews"
                     + (f" (**{x['problem']}**)" if x["problem"] else ""))
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--llm", action="store_true")
    p.add_argument("--from-file", help="use a saved reviews CSV and skip the fetch")
    args = p.parse_args()
    log = []
    if args.from_file:
        rows = voice.load_reviews(args.from_file)
    else:
        rows = reviews_fetch.fetch_all(json.loads((ROOT / "config.json").read_text()), log)
        with open(ROOT / "data/reviews_live.csv", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["date", "app", "country", "rating", "text"])
            w.writeheader()
            w.writerows(rows)
    if not rows:
        raise SystemExit("No reviews fetched. Check the network and the ids in config.json.")
    llm = get_llm() if args.llm else None
    per_app, sample = study(rows, llm)
    out = ROOT / "reports/findings.md"
    out.parent.mkdir(exist_ok=True)
    source = f"the file {args.from_file}" if args.from_file else "Apple's public App Store review feed"
    out.write_text(write(per_app, sample, "a language model" if llm else "keyword rules", source,
                         log, accuracy(llm)))
    print(f"{len(rows)} reviews studied. Findings written to {out}")
