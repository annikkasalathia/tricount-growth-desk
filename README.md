# Growth desk

Five small agents that write one brief every Monday and prepare three decisions:
where the budget goes, which test to stop or scale, and what to say to customers.

It is built around one rule: **AI for the execution, a person for the thinking.**
Every number is calculated in code. A language model is optional and only reads
review text. Nothing changes until a person decides.

```mermaid
flowchart LR
    A[Campaign and invite data] --> P[Performance agent]
    B[Pre-registered tests] --> E[Experiment guard]
    C[App reviews] --> V[Voice-of-customer agent]
    D[App Store] --> M[Market-watch agent]
    P --> X[Analyst agent]
    V --> X
    M --> X
    P --> R[Monday brief]
    E --> R
    V --> R
    M --> R
    X --> R
    R --> H[A person decides]
```

## The five agents

| Agent | Question it answers | Uses a language model? |
| --- | --- | --- |
| **Performance** | Where should next week's budget go? Ranks every country and channel by cost per user still active at day 30, and calculates K for the invitation loop. | No |
| **Experiment guard** | Which test do we stop, continue or decide on? Each test's sample, end date, smallest worthwhile effect and guardrails are written down before it starts. The guard enforces them, so nobody stops a test early because it looks good. | No |
| **Voice of customer** | Why are people coming, leaving and recommending? Tags reviews by occasion, pain and praise, and counts mentions of switching apps. | Optional |
| **Market watch** | What did competitors change? New versions, release notes and rating changes. | No |
| **Analyst** | Why did a number move, and what should we test? Links each unusual move to a competitor release, a seasonal occasion or a shift in reviews, and proposes a test. | No |

## What comes out

- `reports/brief-<week>.md`: three decisions at the top, then the evidence from each agent.
- `reports/check-sample-<week>.md`: five randomly chosen reviews with their tags, for a
  person to check by hand.

See `reports/sample/` for both.

## Why it is built this way

- **Preregistration, applied to marketing.** The most common mistake in growth teams is
  peeking at a test and stopping when it looks good. The experiment guard will not read a
  result before the planned sample or end date, and it stops a winning test if a guardrail
  such as retention breaks.
- **Tags are checked by a person, and scored.** The first live run tagged "converts foreign
  currency, great app" as a currency complaint, because the rules saw the word and not the
  mood. The tagger now reads each part of a review separately, decides happy or unhappy from
  the words around the topic (the star rating breaks a tie), and files complaints about
  another app apart from complaints about this one. `data/eval_reviews.json` holds 16 reviews
  labelled by hand; every findings report prints how many the tagger got right. The rules
  were tuned on those 16, so the score on new reviews will be lower. It was: the first full
  live run (1,265 reviews) showed short keywords matching inside longer words ("rent" in
  "current", "ski" in "asking"), which inflated the flat and trip counts, and an unhappy
  Splitwise review saying "there are free apps like Tricount" filed as a complaint about
  Tricount. Both are fixed, and the 15 reviews from that run's check sample are now a second
  labelled set in `data/eval_fresh.json`.
- **Causes are leads, not conclusions.** The analyst lists every possible cause it finds.
  In the sample week it finds three for one cost increase. Choosing between them is a
  person's job, and the proposed test is how to find out.
- **Small cells are ignored.** A country with fewer than 500 installs in a week is too
  noisy to act on.
- **No dependencies.** Python standard library only.

## Run it

```
python -m unittest discover tests
python run.py --offline data/competitors_sample.json --state data/competitors_sample_before.json --out reports/sample
python run.py          # live competitor lookup
python run.py --llm    # tag reviews with a language model; needs ANTHROPIC_API_KEY
python findings.py     # fetch real public App Store reviews and write reports/findings.md
```

`.github/workflows/weekly-brief.yml` runs both every Monday at 06:00 UTC.

## Real reviews

`findings.py` fetches recent public reviews for the apps in `config.json` from Apple's
review feed, tags them and writes `reports/findings.md`: occasions, pains, praise and
mentions of switching, per app, with a 15-review sample to check by hand. Reviewer names
are not kept. Keyword tagging works best on English reviews; use `--llm` for the rest.

## Status and limits

- **Everything in `data/` is invented.** It is not Tricount's or anyone's real data. The
  sample reviews and competitor snapshots use placeholder names ("Our app", "Sample app A",
  "Sample app B") so that no invented review is attributed to a real product.
- The calculations, the experiment rules, the tagging, the review parser and a full run are covered by 28 tests.
- The live review fetch has run once (18 December 2026): it returned 100 Tricount reviews
  and nothing for the other apps. The fetch now retries and lists every app and country it
  tried at the end of the report, so a gap is visible. The live App Store lookup and the
  language-model tagging have not had a live run yet.
- The weekly brief reads reviews from a file; `findings.py` fetches real ones.
- Day-30 figures arrive 30 days late. A production version would add an early signal such
  as day-7 retention.
- In a real team the CSV files would be replaced by scheduled queries on the data warehouse.

Built by Annikka Salathia, with Claude as coding assistant.

## Can the plan reach the goal?

`python forecast.py` plays the year 20,000 times from the ranges in `data/levers.json` and
writes `reports/forecast.md`: how often the plan reaches the goal, and which unknown matters
most. Every input is an assumption until a test replaces it. With the first set of
assumptions, paid and organic growth alone almost never reach 6M, the full plan reaches it
in a little under half of the simulated years, and the size of organic growth is the number
most worth measuring first. The output is only as good as the ranges that go in.

## What is working, where, and why?

`python ledger.py` reads test results that each hold back a control group
(`data/lever_results.csv`) and writes `reports/ledger.md`. The first table is measured:
the extra active users each lever added per market, and what each one cost. The second is
inferred: every test names, before it starts, the behavioural mechanism it relies on
(`data/mechanisms.json`: communal norms, reciprocity, curiosity gap, fair process and
others, each with its source), so results can be grouped by idea and by culture. The sample
numbers are invented to show the shape of the report and prove nothing.

