"""Fit gold set 3 stays unspent: no code or test may read it until a real change needs a judge.
Reading it then is an explicit step: add that judge's file to ALLOWED in the same change."""

from pathlib import Path

API = Path(__file__).resolve().parents[2]
NAME = "fit_gold_3.json"
ALLOWED = {Path(__file__).resolve()}


def test_co_eval_01_nothing_reads_the_unspent_set_3() -> None:
    readers = {
        path.resolve()
        for folder in ("src", "tests", "rules")
        for path in (API / folder).rglob("*")
        if path.is_file() and path.suffix in {".py", ".json", ".toml"} and path.name != NAME
        if NAME in path.read_text(errors="ignore")
    }
    assert readers <= ALLOWED, sorted(str(p.relative_to(API)) for p in readers - ALLOWED)
