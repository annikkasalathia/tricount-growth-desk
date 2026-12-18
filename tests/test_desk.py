import sys, tempfile, unittest
from argparse import Namespace
from datetime import date
from pathlib import Path
ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
import run
from agents import analyst, experiments, market, performance, reviews_fetch, voice
import findings


class Performance(unittest.TestCase):
    def test_cost_per_retained_matches_hand_calculation(self):
        # EUR 1.86 per install at 45% day-30 retention = EUR 4.13 per retained user
        self.assertEqual(performance.cost_per_retained(1860, 450), 4.13)
        self.assertIsNone(performance.cost_per_retained(100, 0))

    def test_k_factor(self):
        k = performance.k_factor({"creators": 1000, "creators_inviting": 300,
                                  "invites_sent": 900, "invitees_joined": 225})
        self.assertAlmostEqual(k["k"], 0.225)

    def test_recommend_ignores_small_cells(self):
        tiny = {"spend": 10, "installs": 20, "d30_active": 19, "cost_retained": 0.53}
        big = {"spend": 5000, "installs": 1000, "d30_active": 500, "cost_retained": 10.0}
        self.assertIsNone(performance.recommend({("A", "x"): tiny, ("B", "x"): big}))


class Experiments(unittest.TestCase):
    base = {"end": "2026-12-20", "planned_sample_per_arm": 1000, "min_effect": 0.15,
            "control": {"n": 1000, "successes": 300}, "variant": {"n": 1000, "successes": 400},
            "guardrails": [{"metric": "retention", "baseline": 0.5, "current": 0.5, "max_drop": 0.05}]}

    def test_scale_when_sample_reached_and_effect_is_real(self):
        self.assertEqual(experiments.judge(self.base, date(2026, 12, 14))[0], "DECIDE: SCALE")

    def test_no_peeking_before_sample_or_end_date(self):
        early = dict(self.base, control={"n": 200, "successes": 60},
                     variant={"n": 200, "successes": 120})   # looks great, but too early
        self.assertEqual(experiments.judge(early, date(2026, 12, 14))[0], "CONTINUE")

    def test_guardrail_stops_even_a_winning_test(self):
        hurt = dict(self.base, guardrails=[{"metric": "retention", "baseline": 0.5,
                                            "current": 0.45, "max_drop": 0.05}])
        self.assertEqual(experiments.judge(hurt, date(2026, 12, 14))[0], "STOP")

    def test_small_effect_is_stopped(self):
        flat = dict(self.base, variant={"n": 1000, "successes": 310})
        self.assertEqual(experiments.judge(flat, date(2026, 12, 21))[0], "DECIDE: STOP")


class Voice(unittest.TestCase):
    def test_rules_tag_occasion_pain_and_switch(self):
        t = voice.tag("The per day limit ruined our trip. Switched to another app.")
        self.assertIn("trip", t["occasion"])
        self.assertIn("daily limit", t["pain"])
        self.assertTrue(t["switch"])

    def test_bad_model_answer_falls_back_to_rules(self):
        t = voice.tag("Free and fair for our flat.", llm=lambda prompt: "not json")
        self.assertIn("flat", t["occasion"])


class RealReviews(unittest.TestCase):
    feed = {"feed": {"entry": [
        {"title": {"label": "About the app"}},                       # no rating: skipped
        {"author": {"name": {"label": "someone"}}, "updated": {"label": "2026-12-10T09:00:00-07:00"},
         "im:rating": {"label": "1"}, "title": {"label": "Daily limit"},
         "content": {"label": "Switched after the limit ruined our trip."}}]}}

    def test_feed_is_parsed_and_names_are_dropped(self):
        rows = reviews_fetch.parse_feed(self.feed, "X", "nl")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["date"], "2026-12-10")
        self.assertEqual(rows[0]["country"], "NL")
        self.assertNotIn("someone", str(rows[0]))

    def test_single_entry_object_is_handled(self):
        one = {"feed": {"entry": self.feed["feed"]["entry"][1]}}
        self.assertEqual(len(reviews_fetch.parse_feed(one, "X", "nl")), 1)

    def test_study_counts_per_app(self):
        rows = reviews_fetch.parse_feed(self.feed, "X", "nl")
        per_app, sample = findings.study(rows)
        self.assertEqual(per_app["X"]["n"], 1)
        self.assertEqual(per_app["X"]["pain"]["daily limit"], 1)
        self.assertEqual(len(per_app["X"]["switch"]), 1)


class AnalystAndMarket(unittest.TestCase):
    def test_links_anomaly_to_same_country_release(self):
        anomaly = [{"country": "ES", "channel": "search", "before": 4.0, "now": 5.5, "change": 0.375}]
        moves = [{"app": "X", "country": "es", "kind": "new version", "text": "", "date": "2026-12-09"},
                 {"app": "Y", "country": "fr", "kind": "new version", "text": "", "date": "2026-12-09"}]
        lead = analyst.explain(anomaly, moves, [], [], ("2026-12-07", "2026-12-13"))[0]
        self.assertEqual(len(lead["possible_causes"]), 1)
        self.assertIn("X released", lead["possible_causes"][0])

    def test_competitor_diff(self):
        before = {"X|nl": {"version": "1.0", "rating": 4.6, "released": "", "notes": ""}}
        now = {"X|nl": {"version": "1.1", "rating": 4.5, "released": "2026-12-09", "notes": "n"}}
        self.assertEqual(len(market.diff(now, before)), 2)


class EndToEnd(unittest.TestCase):
    def test_week_dates(self):
        self.assertEqual(run.week_dates("2026-W50"), ("2026-12-07", "2026-12-13"))

    def test_full_run_writes_a_brief(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = ROOT / "data"
            out = run.run(Namespace(
                campaigns=d / "campaigns.csv", loop=d / "invite_loop.csv",
                experiments=d / "experiments.json", reviews=d / "reviews.csv",
                occasions=d / "occasions.json", config=ROOT / "config.json",
                state=d / "competitors_sample_before.json", out=tmp, week=None, today=None,
                offline=str(d / "competitors_sample.json"), llm=False))
            text = out.read_text()
            for section in ("Three decisions", "Performance", "Experiments",
                            "What customers are saying", "Competitor moves", "possible causes"):
                self.assertIn(section, text)


if __name__ == "__main__":
    unittest.main()
