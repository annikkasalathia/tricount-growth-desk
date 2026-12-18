"""Market-watch agent: what did competitors change?

Looks each app up by id on Apple's public App Store lookup and compares with last week's
snapshot. One failed lookup never stops the brief.
"""
import json
import urllib.parse
import urllib.request


def fetch_app(app_id, country):
    """Look one app up by its App Store id. Public service, no key needed."""
    url = "https://itunes.apple.com/lookup?" + urllib.parse.urlencode(
        {"id": app_id, "country": country})
    with urllib.request.urlopen(url, timeout=20) as resp:
        results = json.load(resp).get("results", [])
    if not results:
        return None
    a = results[0]
    return {"name": a.get("trackName"), "version": a.get("version"),
            "rating": round(a.get("averageUserRating", 0), 2),
            "ratings": a.get("userRatingCount", 0),
            "released": (a.get("currentVersionReleaseDate") or "")[:10],
            "notes": (a.get("releaseNotes") or "").strip()[:400]}


def collect(config, offline_path=None):
    if offline_path:
        return json.loads(open(offline_path).read())
    snapshot = {}
    for app in config["apps"]:
        for country in config["countries"]:
            key = f"{app['name']}|{country}"
            try:
                snapshot[key] = fetch_app(app["id"], country)
            except Exception as err:
                snapshot[key] = {"error": str(err)}
    return snapshot


def diff(now, before):
    moves = []
    for key, a in sorted(now.items()):
        b = before.get(key)
        if not a or "error" in a:
            continue
        app, country = key.split("|")
        if not b or "error" in b:
            moves.append({"app": app, "country": country, "kind": "first snapshot",
                          "text": f"version {a['version']}, rating {a['rating']}", "date": a["released"]})
            continue
        if a["version"] != b["version"]:
            moves.append({"app": app, "country": country, "kind": "new version",
                          "text": f"{a['version']}: {a['notes'] or 'no release notes'}",
                          "date": a["released"]})
        if round(abs(a["rating"] - b["rating"]), 2) >= 0.1:
            moves.append({"app": app, "country": country, "kind": "rating change",
                          "text": f"{b['rating']} to {a['rating']}", "date": a["released"]})
    return moves
