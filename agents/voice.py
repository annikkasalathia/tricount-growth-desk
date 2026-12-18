"""Voice-of-customer agent: why are people coming, leaving and recommending?

Reads app reviews, tags each one by occasion, pain and praise, and counts the themes.
Tagging uses keyword rules by default, or a language model when a key is set.
Either way, a random sample is written out for a person to check: the tags are a
starting point, not the truth.
"""
import csv
import json
import random
from collections import Counter

# Keyword rules cover English plus a few common French, Spanish, German and Dutch words.
# They are a rough first pass. Use --llm for proper tagging in any language.
TAGS = {
    "occasion": {"trip": ["trip", "holiday", "travel", "vacation", "ski", "festival", "voyage",
                          "vacances", "viaje", "vacaciones", "reise", "urlaub", "vakantie"],
                 "flat": ["flat", "roommate", "housemate", "rent", "household", "groceries",
                          "coloc", "loyer", "piso", "alquiler", "wg", "miete", "huisgeno"],
                 "going out": ["dinner", "drinks", "restaurant", "night out", "bar",
                               "resto", "cena", "essen", "etentje"],
                 "event": ["wedding", "bachelor", "birthday", "gift", "mariage", "boda",
                           "hochzeit", "geschenk", "cadeau", "bruiloft"]},
    "pain": {"daily limit": ["limit", "per day", "paywall", "locked", "límite", "payant"],
             "ads": ["ads", "advert", "pub ", "anuncio", "werbung", "reclame"],
             "install friction": ["download", "install", "sign up", "account", "compte",
                                  "cuenta", "konto", "registr"],
             "sync or bugs": ["sync", "crash", "bug", "lost", "perdu", "error", "fehler"],
             "currency": ["currency", "exchange rate", "devise", "moneda", "währung", "valuta"]},
    "praise": {"free": ["free", "gratuit", "gratis", "kostenlos"],
               "simple": ["simple", "easy", "quick", "facile", "fácil", "einfach", "makkelijk"],
               "fair": ["fair", "no arguments", "no awkward", "argument", "équitable", "eerlijk"]},
}
SWITCH_WORDS = ["switched", "moved from", "left", "instead of", "used to use", "alternative",
                "remplac", "cambi", "gewechselt", "overgestapt"]


def load_reviews(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def tag_with_rules(text):
    t = text.lower()
    tags = {kind: [name for name, words in groups.items() if any(w in t for w in words)]
            for kind, groups in TAGS.items()}
    tags["switch"] = any(w in t for w in SWITCH_WORDS)
    return tags


def tag(text, llm=None):
    """Use the language model if one is supplied and it answers well; else the rules."""
    if llm:
        prompt = ("Tag this app review. Reply with JSON only, with keys occasion, pain, praise "
                  "(lists chosen from " + json.dumps({k: list(v) for k, v in TAGS.items()}) +
                  ") and switch (true if the writer changed apps).\nReview: " + text)
        try:
            out = json.loads(llm(prompt))
            if all(k in out for k in ("occasion", "pain", "praise", "switch")):
                return out
        except Exception:
            pass   # any failure falls back to the rules, so the brief never breaks
    return tag_with_rules(text)


def summarise(reviews, week_dates, llm=None, seed=7):
    """Count themes for one week and pick a sample for a person to check."""
    this = [r for r in reviews if week_dates[0] <= r["date"] <= week_dates[1]]
    counts = {"occasion": Counter(), "pain": Counter(), "praise": Counter()}
    switches, tagged = [], []
    for r in this:
        t = tag(r["text"], llm)
        tagged.append((r, t))
        for kind in counts:
            for name in t[kind]:
                counts[kind][(r["app"], name)] += 1
        if t["switch"]:
            switches.append(r)
    random.seed(seed)
    sample = random.sample(tagged, min(5, len(tagged)))
    return {"n": len(this), "counts": counts, "switches": switches, "check_sample": sample}


def pain_shift(reviews, this_dates, last_dates, llm=None):
    """Pains mentioned at least twice as often as last week (and at least 3 times)."""
    now = summarise(reviews, this_dates, llm)["counts"]["pain"]
    before = summarise(reviews, last_dates, llm)["counts"]["pain"]
    return [{"app": k[0], "pain": k[1], "before": before.get(k, 0), "now": n}
            for k, n in now.items() if n >= 3 and n >= 2 * max(before.get(k, 0), 1)]
