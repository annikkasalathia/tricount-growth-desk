"""Fetch real, public App Store reviews.

Uses Apple's public customer-reviews feed: no key, no login. Only the review text,
rating, date, country and app are kept. Reviewer names are dropped on purpose.
"""
import json
import time
import urllib.request

FEED = ("https://itunes.apple.com/{country}/rss/customerreviews/"
        "page={page}/id={app_id}/sortby=mostrecent/json")


def parse_feed(payload, app_name, country):
    """Turn one page of the feed into plain rows. Entries without a rating are skipped."""
    entries = payload.get("feed", {}).get("entry", [])
    if isinstance(entries, dict):      # a single review comes back as an object, not a list
        entries = [entries]
    rows = []
    for e in entries:
        rating = e.get("im:rating", {}).get("label")
        if not rating:
            continue
        title = e.get("title", {}).get("label", "")
        body = e.get("content", {}).get("label", "")
        rows.append({"date": e.get("updated", {}).get("label", "")[:10], "app": app_name,
                     "country": country.upper(), "rating": rating,
                     "text": f"{title}. {body}".replace("\n", " ").strip()})
    return rows


def fetch_reviews(app, country, pages=2, log=None, tries=3, pause=2.0):
    """Fetch up to `pages` pages. Every failure is written to `log`, never hidden."""
    rows = []
    for page in range(1, pages + 1):
        url = FEED.format(country=country, page=page, app_id=app["id"])
        found, problem = None, ""
        for attempt in range(tries):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 growth-desk"})
                with urllib.request.urlopen(req, timeout=20) as resp:
                    found = parse_feed(json.load(resp), app["name"], country)
                if found:
                    break
                problem = "empty page"     # Apple often answers with nothing, then works
            except Exception as e:
                problem = f"{type(e).__name__}: {e}"[:80]
            time.sleep(pause * (attempt + 1))
        if log is not None:
            log.append({"app": app["name"], "country": country.upper(), "page": page,
                        "reviews": len(found or []), "problem": "" if found else problem})
        if not found:
            break
        rows += found
        time.sleep(pause / 2)
    return rows


def fetch_all(config, log=None, pause=2.0):
    rows, seen = [], set()
    for app in config["apps"]:
        for country in config["countries"]:
            for r in fetch_reviews(app, country, config.get("review_pages", 2), log, pause=pause):
                key = (r["app"], r["country"], r["date"], r["text"])
                if key not in seen:
                    seen.add(key)
                    rows.append(r)
    return rows
