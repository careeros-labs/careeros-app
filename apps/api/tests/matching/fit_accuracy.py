"""How well the fit label agrees with the hand labels of the fit gold sets: made-up people and
postings, labelled before the rules were read. Set 1 (fit_gold.json) was used to tune the band
cuts; set 2 (fit_gold_2.json) is the held-out judge and was used once, to accept fit-4: any further
tuning is judged on a new set 3. Each posting goes the way a real one
does: our fact rules read it (to_facts), the job card is built, and fit scores it with the person's
preferences. `make fit-accuracy` writes the result to rules/fit_accuracy.json, which
test_fit_gold.py holds as the floor: a change to the matcher, weights or skill dictionary may not
lower agreement, raise traps above Low, or lose a band order it had.

Per label: "pairs" carry that hand label, "agreed" of them got it, "called" is how many pairs got it
(right or wrong). "near" counts pairs one label away. A trap (a hard blocker) is right only as Low.
"mean_score" per hand label shows the band order Excellent > Good > Fair > Low."""

import json
import sys
from collections import Counter
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path
from typing import Any, get_args
from uuid import uuid7

from careeros_api.jobs.facts import to_facts
from careeros_api.jobs.schemas import FitOut, JobCard, RawJob
from careeros_api.jobs.service import job_card
from careeros_api.matching.fit import WEIGHTS_FILE, Label
from careeros_api.profile.schemas import Preferences

GOLD: dict[str, Any] = json.loads((Path(__file__).parent / "fit_gold.json").read_text())
HELD_OUT: dict[str, Any] = json.loads((Path(__file__).parent / "fit_gold_2.json").read_text())
RESULT_FILE = WEIGHTS_FILE.with_name("fit_accuracy.json")
LABELS: tuple[str, ...] = get_args(Label)


def fit_for(pair: dict[str, Any], profiles: dict[str, Any] = GOLD["profiles"]) -> FitOut:
    """The fit a real posting with this text gets: our fact rules, the job card, then fit."""
    fit = card_for(pair, profiles).fit
    if fit is None:
        raise RuntimeError(f"{pair['id']}: no fit with preferences set")
    return fit


def card_for(pair: dict[str, Any], profiles: dict[str, Any] = GOLD["profiles"]) -> JobCard:
    """The job card the API would send for this posting, scored with the pair's person."""
    prefs = Preferences.model_validate(profiles[pair["profile"]]).model_dump(mode="json")
    job = RawJob(
        source_job_id=pair["id"],
        title=pair["title"],
        url=f"https://jobs.example.com/{pair['id']}",
        text=pair["text"],
        workplace=pair.get("workplace"),
    )
    row = {
        "id": uuid7(),
        "title": pair["title"],
        "company_id": None,
        "facts": to_facts(job),
        "posted_at": None,
        "first_seen_at": datetime.now(UTC),
        "status": "active",
        "apply_url": None,
        "requisition_id": None,
        "raw_text": pair["text"],
    }
    return job_card(row, None, prefs)


def measure(gold: dict[str, Any] = GOLD) -> dict[str, Any]:
    pairs: list[dict[str, Any]] = gold["pairs"]
    wanted, agreed, called, near = Counter[str](), Counter[str](), Counter[str](), Counter[str]()
    scores: dict[str, list[int]] = {label: [] for label in LABELS}
    traps_above_low: list[str] = []
    misses: list[str] = []
    for pair in pairs:
        want = pair["want"]
        fit = fit_for(pair, gold["profiles"])
        got, points = fit.label, fit.score
        wanted[want] += 1
        called[got] += 1
        agreed[want] += got == want
        near[want] += abs(LABELS.index(got) - LABELS.index(want)) == 1
        scores[want].append(points)
        if pair["trap"] and got != "low":
            traps_above_low.append(pair["id"])
        if got != want:
            misses.append(f"{pair['id']}: want {want}, got {got} ({points})")
    means = {label: round(sum(s) / len(s), 1) if s else None for label, s in scores.items()}
    ordered = [mean for mean in means.values() if mean is not None]
    return {
        "pairs": len(pairs),
        "agreed": sum(agreed.values()),
        "agreement": round(sum(agreed.values()) / len(pairs), 3),
        "traps": sum(pair["trap"] for pair in pairs),
        "traps_above_low": traps_above_low,
        "band_order_holds": all(a > b for a, b in pairwise(ordered)),
        "labels": {
            label: {
                "pairs": wanted[label],
                "agreed": agreed[label],
                "called": called[label],
                "near": near[label],
                "mean_score": means[label],
            }
            for label in LABELS
        },
        "misses": misses,
    }


if __name__ == "__main__":
    result = measure() | {"held_out": measure(HELD_OUT)}
    RESULT_FILE.write_text(json.dumps(result, indent=1) + "\n")
    sys.stdout.write(f"{result['agreed']} of {result['pairs']} agree; see {RESULT_FILE.name}\n")
