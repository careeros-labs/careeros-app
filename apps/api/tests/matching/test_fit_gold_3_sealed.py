"""Fit gold set 3 stays unspent: no code or test may read it until a real change needs a judge.
Reading it then is an explicit step: add that judge's file to ALLOWED in the same change. The seal
is against mistakes, not attackers: it catches the name, and names built from pieces
(f"fit_gold_{n}.json", a glob "fit_gold_*", "fit_gold_" + n)."""

import re
from pathlib import Path

API = Path(__file__).resolve().parents[2]
ROOT = API.parents[1]
NAME = "fit_gold_3.json"
BUILT = re.compile(r"fit_gold_(?:[{*?]|[\"']\s*\+)")
ALLOWED = {Path(__file__).resolve()}
WHERE = [API / "src", API / "tests", API / "rules", ROOT / "tools"]


def _files() -> list[Path]:
    found = [ROOT / "Makefile"]
    for folder in WHERE:
        found += [p for p in folder.rglob("*") if p.is_file()]
    return [p for p in found if p.suffix in {".py", ".json", ".toml", ".sh", ".sql", ".mk", ""}]


def test_co_eval_01_nothing_reads_the_unspent_set_3() -> None:
    readers = {
        path.resolve()
        for path in _files()
        if path.name != NAME
        and (NAME in (text := path.read_text(errors="ignore")) or BUILT.search(text))
    }
    assert readers <= ALLOWED, sorted(str(p.relative_to(ROOT)) for p in readers - ALLOWED)
