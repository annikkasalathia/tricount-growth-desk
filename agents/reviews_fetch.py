"""Fetch real, public App Store reviews.

Uses Apple's public customer-reviews feed: no key, no login. Only the review text,
rating, date, country and app are kept. Reviewer names are dropped on purpose.
"""
import json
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


def fetch_reviews(app, country, pages=2):
    rows = []
    for page in range(1, pages + 1):
        url = FEED.format(country=country, page=page, app_id=app["id"])
        try:
            with urllib.request.urlopen(url, timeout=20) as resp:
                found = parse_feed(json.load(resp), app["name"], country)
        except Exception:
            break                      # a failed page ends this app and country, quietly
        if not found:
            break
        rows += found
    return rows


def fetch_all(config):
    rows = []
    for app in config["apps"]:
        for country in config["countries"]:
            rows += fetch_reviews(app, country, config.get("review_pages", 2))
    return rows
