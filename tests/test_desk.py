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
        t = voice.tag("The per day limit ruined our trip. Switched to Tikkie.", rating=1,
                      app="Our app")
        self.assertIn("trip", t["occasion"])
        self.assertIn("daily limit", t["pain"])
        self.assertEqual(t["switch_from"], "tikkie")

    def test_same_word_can_be_praise_or_pain(self):
        happy = voice.tag("Converts foreign currency for you. Great app", rating=5, app="Tricount")
        sad = voice.tag("The currency conversion is broken.", rating=1, app="Tricount")
        self.assertIn("currency", happy["praise"])
        self.assertEqual(happy["pain"], [])
        self.assertIn("currency", sad["pain"])

    def test_complaint_about_another_app_is_not_our_pain(self):
        t = voice.tag("Was using Splitwise but it's getting greedy with lots of ads. "
                      "This is awesome and it's free.", rating=5, app="Tricount")
        self.assertEqual(t["pain"], [])
        self.assertIn("splitwise: ads", t["about_other"])
        self.assertIn("price", t["praise"])
        self.assertEqual(t["switch_from"], "splitwise")

    def test_taking_turns_is_spotted(self):
        t = voice.tag("Great for deciding who's turn it is to pay for coffee.", rating=5,
                      app="Splitwise")
        self.assertIn("taking turns", t["occasion"])

    def test_the_word_left_alone_is_not_a_switch(self):
        t = voice.tag("It adds it as the first expense instead of the last one.", rating=3,
                      app="Tricount")
        self.assertFalse(t["switch"])

    def test_hand_labelled_reviews_stay_mostly_right(self):
        import findings
        for right, n in findings.accuracy().values():
            self.assertGreaterEqual(min(right.values()), n - 2)

    def test_short_words_do_not_match_inside_longer_words(self):
        t = voice.tag("In its current state it keeps asking me to stop.", rating=1, app="Tricount")
        self.assertEqual(t["occasion"], [])          # no "rent" in current, no "ski" in asking
        self.assertIn("flat", voice.tag("We split the rent.", rating=5, app="X")["occasion"])

    def test_pointing_to_a_better_app_is_not_a_complaint_about_it(self):
        t = voice.tag("Now they want money. There are free apps like Tricount.", rating=1,
                      app="Splitwise")
        self.assertEqual(t["about_other"], [])
        self.assertIn("tricount: price", t["prefers_other"])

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



class Forecast(unittest.TestCase):
    plan = {"goal": 6.0,
            "base": [{"name": "paid", "low": 3.0, "likely": 3.0, "high": 3.0001}],
            "levers": [{"name": "sure", "chance": 1.0, "low": 3.5, "likely": 3.5, "high": 3.5001},
                       {"name": "never", "chance": 0.0, "low": 9, "likely": 9, "high": 9.1}]}

    def test_certain_lever_always_reaches_goal_and_zero_chance_never_counts(self):
        import forecast
        hit, mid, _ = forecast.chance_of_goal(self.plan)
        self.assertEqual(hit, 1.0)
        self.assertAlmostEqual(mid, 6.5, places=2)

    def test_without_levers_the_goal_is_missed(self):
        import forecast
        hit, _, _ = forecast.chance_of_goal(self.plan, use_levers=False)
        self.assertEqual(hit, 0.0)



class Ledger(unittest.TestCase):
    row = {"market": "M", "culture": "rounds", "lever": "CRM", "test": "t", "mechanism": "reciprocity",
           "treated_n": "10000", "treated_active": "1000", "control_n": "10000",
           "control_active": "600", "cost_eur": "800"}

    def test_extra_users_and_cost_match_hand_calculation(self):
        import ledger
        m = ledger.measure(self.row)
        self.assertAlmostEqual(m["extra"], 400)          # (10% - 6%) of 10,000
        self.assertAlmostEqual(m["cost_each"], 2.0)      # EUR 800 / 400
        self.assertEqual(m["sure"], "high")

    def test_unsure_result_is_not_counted_for_a_mechanism(self):
        import ledger
        weak = ledger.measure(dict(self.row, treated_n="200", treated_active="14",
                                   control_n="200", control_active="12"))
        self.assertEqual(weak["sure"], "low")
        self.assertIsNone(ledger.by_mechanism([weak])[0]["lift"])

    def test_every_sample_test_names_a_known_mechanism(self):
        import csv, json, ledger
        known = json.loads((ledger.ROOT / "data/mechanisms.json").read_text())
        with open(ledger.ROOT / "data/lever_results.csv", newline="") as f:
            for r in csv.DictReader(f):
                self.assertIn(r["mechanism"], known)


if __name__ == "__main__":
    unittest.main()
