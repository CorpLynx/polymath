"""Reference vectors for the app's FSRS scheduler, from py-fsrs (the reference implementation).

    python -m venv /tmp/fsrsref && /tmp/fsrsref/bin/pip install fsrs==6.3.4
    /tmp/fsrsref/bin/python shared/fixtures/fsrs/generate.py > shared/fixtures/fsrs/vectors.json

Fuzzing is off so results are deterministic. Each case reviews one new card with a sequence of ratings, each
after a given delay (seconds since the previous review), and records the state after every review.
"""

import json
import random
import sys
from datetime import UTC, datetime, timedelta

import fsrs
from fsrs import Card, Rating, Scheduler

START = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)
NAMES = {1: "again", 2: "hard", 3: "good", 4: "easy"}


def run(ratings_and_delays, scheduler):
    card = Card(card_id=1)
    now = START
    steps = []
    for rating, delay in ratings_and_delays:
        now = now + timedelta(seconds=delay)
        card, _ = scheduler.review_card(card, Rating(rating), review_datetime=now)
        steps.append({
            "rating": NAMES[rating],
            "delaySeconds": delay,
            "state": card.state.name.lower(),
            "step": card.step,
            "stability": card.stability,
            "difficulty": card.difficulty,
            "dueSeconds": round((card.due - now).total_seconds()),
        })
    return steps


def on_time(ratings, scheduler):
    """Each review happens exactly when the card falls due."""
    card = Card(card_id=1)
    now = START
    out = []
    for i, r in enumerate(ratings):
        delay = 0 if i == 0 else round((card.due - now).total_seconds())
        now = now + timedelta(seconds=delay)
        card, _ = scheduler.review_card(card, Rating(r), review_datetime=now)
        out.append((r, delay, card))
    return out


def case(name, ratings, scheduler, delays=None):
    if delays is None:
        pairs = [(r, d) for r, d, _ in on_time(ratings, scheduler)]
    else:
        pairs = list(zip(ratings, delays, strict=True))
    return {"name": name, "steps": run(pairs, scheduler)}


s = Scheduler(enable_fuzzing=False)
cases = [
    case("all good", [3] * 10, s),
    case("all easy", [4] * 6, s),
    case("all hard", [2] * 8, s),
    case("first again then good", [1, 3, 3, 3, 3, 3], s),
    case("lapse after reviews", [3, 3, 3, 3, 1, 3, 3, 3], s),
    case("mixed", [3, 3, 2, 3, 4, 1, 1, 3, 2, 4], s),
    case("late reviews", [3, 3, 3, 3, 3], s, delays=[0, 600, 86400 * 3, 86400 * 30, 86400 * 200]),
    case("early reviews same day", [3, 3, 3, 2, 4], s, delays=[0, 600, 3600, 7200, 3600]),
]
random.seed(7)
for i in range(12):
    ratings = random.choices([1, 2, 3, 4], weights=[1, 1, 5, 1], k=12)
    cases.append(case(f"random {i}", ratings, s))
# Random gaps, including reviews long before and after the due date.
for i in range(6):
    ratings = random.choices([1, 2, 3, 4], weights=[1, 1, 5, 1], k=10)
    delays = [0] + [random.choice([30, 600, 3600, 86400, 86400 * 4, 86400 * 21, 86400 * 90]) for _ in range(9)]
    cases.append(case(f"random gaps {i}", ratings, s, delays=delays))

json.dump({
    "generator": f"py-fsrs {fsrs.__version__ if hasattr(fsrs, '__version__') else '6.3.4'}",
    "parameters": list(s.parameters),
    "desiredRetention": s.desired_retention,
    "learningStepsSeconds": [int(x.total_seconds()) for x in s.learning_steps],
    "relearningStepsSeconds": [int(x.total_seconds()) for x in s.relearning_steps],
    "maximumIntervalDays": s.maximum_interval,
    "start": START.isoformat(),
    "cases": cases,
}, sys.stdout, indent=1)
sys.stdout.write("\n")
