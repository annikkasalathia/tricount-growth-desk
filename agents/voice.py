"""Voice-of-customer agent: why are people coming, leaving and recommending?

Reads app reviews, tags each one by occasion, pain and praise, and counts the themes.
Tagging uses keyword rules by default, or a language model when a key is set.
Either way, a random sample is written out for a person to check: the tags are a
starting point, not the truth.
"""
import csv
import json
import random
import re
from collections import Counter

# Keyword rules cover English plus a few common French, Spanish, German and Dutch words.
# They are a rough first pass. Use --llm for proper tagging in any language.
OCCASIONS = {"trip": ["trip", "holiday", "travel", "vacation", "ski", "festival", "voyage",
                      "vacances", "viaje", "vacaciones", "reise", "urlaub", "vakantie"],
             "flat": ["flatmate", "my flat", "our flat", "roommate", "housemate", "rent",
                      "household", "groceries", "coloc", "loyer", "piso", "alquiler", "miete",
                      "huisgeno", "wg", "mitbewohner"],
             "going out": ["dinner", "drinks", "restaurant", "night out", "cena",
                           "etentje"],
             "event": ["wedding", "bachelor", "birthday", "gift", "mariage", "boda",
                       "hochzeit", "geschenk", "cadeau", "bruiloft"],
             "taking turns": ["whose turn", "who's turn", "who’s turn", "turn to pay",
                              "take turns", "taking turns", "my round", "your round",
                              "who should pay", "le toca", "qui le tour", "aan de beurt",
                              "wer dran ist"],
             "couple": ["girlfriend", "boyfriend", "partner", "husband", "wife", "novia",
                        "novio", "copain", "copine", "freundin", "vriendin"]}

# A topic is only a subject. Whether it is praise or a pain is decided afterwards,
# from the words around it and, failing that, from the star rating.
TOPICS = {"price": ["free", "gratuit", "gratis", "kostenlos", "paid version", "premium",
                    "subscription", "paywall", "payant", "greedy"],
          "ease of use": ["simple", "simplicity", "easy", "ease of use", "quick", "intuitiv",
                          "facile", "fácil", "einfach", "makkelijk", "unintuitive", "confusing",
                          "unusable", "inutilisable", "duidelijk"],
          "fairness": ["fair", "no arguments", "no awkward", "équitable", "eerlijk"],
          "daily limit": ["daily limit", "per day", "a day", "par jour", "pro tag", "per dag",
                          "locked", "límite", "limit", "limite", "limited", "timer",
                          "10 seconds", "10s"],
          "ads": ["ads", "advert", "anuncio", "werbung", "reclame"],
          "signing up": ["sign up", "create an account", "have to download", "register",
                         "crear una cuenta", "créer un compte", "registrier"],
          "sync or bugs": ["sync", "crash", "bug", "perdu", "fehler"],
          "currency": ["currency", "exchange rate", "devise", "moneda", "währung", "valuta"],
          "calculation": ["calculation", "calculat", "math", "calcul", "accurate", "inaccurate"],
          "design": ["interface", "design", "dark mode", "modo oscuro", "icon", "ui", "ux"]}

GOOD = ["love", "great", "best", "awesome", "perfect", "excellent", "incredible", "amazing",
        "clean", "happy", "recommend", "hooked", "excelente", "extraordinari", "genial",
        "muy bien", "super", "top", "parfait", "geweldig", "efficient", "could not have been easier"]
BAD = ["worst", "worse", "hate", "greedy", "annoying", "useless", "broken", "terrible", "ruin", "lost", "error",
       "makes no sense", "missing", "mierda", "timado", "odio", "falta", "nul", "schlecht",
       "slecht", "unintuitive", "confusing", "unusable", "inutilisable", "wrong",
       "not accurate", "niet echt", "lots of ads", "too many", "doesn’t", "doesn't", "can't", "cannot"]
ASKS = ["please add", "can you add", "feature request", "would be nice", "wish", "echo en falta",
        "correct that", "one request"]
COMPETITORS = ["splitwise", "tikkie", "tricount", "settle up", "splid", "venmo"]
SWITCH_PATTERNS = [r"switched (from|to)", r"moved from", r"alternative to", r"substitute for",
                   r"replacement for", r"was using", r"used to use", r"instead of",
                   r"user for \d+", r"cambi[ée] de", r"gewechselt von", r"overgestapt van"]


# Short words that must match as a whole word. Without this, "rent" was found inside
# "current", "ski" inside "asking" and "top" inside "stop", which inflated the counts.
WHOLE = {"ui", "ux", "a day", "rent", "ski", "top", "nul", "fair", "free", "bug", "wg", "icon", "math", "lost",
         "ads", "cena", "boda", "gift", "sync", "easy", "quick", "best", "love", "hate",
         "error", "wish", "super", "clean", "limit"}


def has(text, word):
    """True if `word` is in `text` as a word. Longer keywords may carry an ending
    ("trip" matches "trips") but must start at the beginning of a word."""
    w = re.escape(word.strip())
    end = r"(?![a-zà-ÿ])" if word.strip() in WHOLE else ""
    return re.search(r"(?<![a-zà-ÿ])" + w + end, text) is not None


def any_in(text, words):
    return any(has(text, w) for w in words)


def load_reviews(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def _clauses(text):
    """Cut a review into sentences, then into parts, so 'love it but the ads are
    annoying' is judged twice. Returns a list of sentences, each a list of parts."""
    out = []
    for sentence in re.split(r"[.!?;…\n]", text.lower()):
        parts = re.split(r" but | however | although | pero | mais | aber | maar ", sentence)
        parts = [p.strip() for p in parts if p.strip()]
        if parts:
            out.append(parts)
    return out


def _mood(clause, rating):
    """+1 happy, -1 unhappy, 0 unclear. Words in the clause win; stars break a tie."""
    good = sum(has(clause, w) for w in GOOD)
    bad = sum(has(clause, w) for w in BAD)
    if good != bad:
        return 1 if good > bad else -1
    if rating is None:
        return 0
    return 1 if rating >= 4 else -1 if rating <= 2 else 0


def tag_with_rules(text, rating=None, app=None):
    """Tag one review.

    praise and pain are about the app being reviewed. Anything said about another app
    in the same clause goes to about_other, so 'Splitwise has too many ads' is not
    counted as an ads problem for the app the review was left on.
    """
    rating = int(rating) if rating not in (None, "") else None
    own = (app or "").lower()
    t = " " + text.lower() + " "
    out = {"occasion": [n for n, ws in OCCASIONS.items() if any_in(t, ws)],
           "praise": [], "pain": [], "asks": [], "about_other": [], "prefers_other": [],
           "switch": False,
           "switch_from": None}
    for sentence in _clauses(text):
        subject = None                      # which other app this sentence is talking about
        for c in sentence:
            c = " " + c + " "
            named = [x for x in COMPETITORS if x in c and x != own]
            if named:
                subject = named[0]
            elif own and own in c or " this " in c:
                subject = None              # back to the app being reviewed
            mood = _mood(c, rating)
            words_only = _mood(c, None)      # the mood of this part, ignoring the stars
            if any_in(c, ASKS):
                out["asks"].append(c.strip()[:80])
            for topic, words in TOPICS.items():
                if not any_in(c, words):
                    continue
                if named and words_only >= 0 and (rating or 3) <= 2:
                    # an unhappy review that points to another app: "there are free apps
                    # like X". That is praise for X, not a complaint about it.
                    out["prefers_other"].append(f"{named[0]}: {topic}")
                elif subject and mood <= 0:
                    out["about_other"].append(f"{subject}: {topic}")
                elif mood > 0:
                    out["praise"].append(topic)
                elif mood < 0:
                    out["pain"].append(topic)
            if named and any(re.search(p, c) for p in SWITCH_PATTERNS):
                out["switch"], out["switch_from"] = True, named[0]
    whole = text.lower()
    if not out["switch"]:
        others = [x for x in COMPETITORS if x in whole and x != own]
        if others and any(re.search(p, whole) for p in SWITCH_PATTERNS):
            out["switch"], out["switch_from"] = True, others[0]
        elif re.search(r"\bswitched\b|\bmoved from\b|overgestapt|gewechselt", whole):
            out["switch"] = True        # clear verb, but the other app is not named
    out["asks"] = out["asks"][:1]       # one request per review is enough to count it
    for k in ("praise", "pain", "about_other", "prefers_other"):
        out[k] = sorted(set(out[k]))
    out["pain"] = [x for x in out["pain"] if x not in out["praise"]] if (rating or 0) >= 4 else out["pain"]
    return out


def tag(text, llm=None, rating=None, app=None):
    """Use the language model if one is supplied and it answers well; else the rules."""
    if llm:
        prompt = ("Tag this app review. Reply with JSON only, with keys occasion, pain, praise "
                  "(lists; occasion from " + json.dumps(list(OCCASIONS)) + ", praise and pain from "
                  + json.dumps(list(TOPICS)) + "; praise = the writer is happy about it, pain = "
                  "unhappy about it, both only for " + str(app or "the reviewed app") +
                  "), about_other (complaints about a different app, as 'app: topic'), asks "
                  "(feature requests), switch (true only if the writer says they changed apps) "
                  "and switch_from (the app they left, or null).\nStars: " + str(rating) +
                  "\nReview: " + text)
        try:
            out = json.loads(llm(prompt))
            if all(k in out for k in ("occasion", "pain", "praise", "switch")):
                for k, v in (("asks", []), ("about_other", []), ("prefers_other", []),
                             ("switch_from", None)):
                    out.setdefault(k, v)
                return out
        except Exception:
            pass   # any failure falls back to the rules, so the brief never breaks
    return tag_with_rules(text, rating, app)


def summarise(reviews, week_dates, llm=None, seed=7):
    """Count themes for one week and pick a sample for a person to check."""
    this = [r for r in reviews if week_dates[0] <= r["date"] <= week_dates[1]]
    counts = {"occasion": Counter(), "pain": Counter(), "praise": Counter()}
    switches, tagged = [], []
    for r in this:
        t = tag(r["text"], llm, r.get("rating"), r.get("app"))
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
