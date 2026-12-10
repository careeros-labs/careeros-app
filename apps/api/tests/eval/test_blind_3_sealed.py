"""Fabrication blind set 3 stays unspent until it judges the regulated-facts check (NFR-11): no code
or test may read it before then. Judging is an explicit step: add the judge's file to ALLOWED in
the same change. Like the fit set 3 seal, this is against mistakes, not attackers: it catches the
name, and names built from pieces (f"blind_claims_{n}.json", a glob, "blind_claims_" + n)."""

import re
from pathlib import Path

API = Path(__file__).resolve().parents[2]
ROOT = API.parents[1]
NAME = "blind_claims_3.json"
BUILT = re.compile(r"blind_claims_(?:[{*?]|[\"']\s*\+)")
ALLOWED = {Path(__file__).resolve()}
WHERE = [API / "src", API / "tests", API / "rules", ROOT / "tools"]


def _files() -> list[Path]:
    found = [ROOT / "Makefile"]
    for folder in WHERE:
        found += [p for p in folder.rglob("*") if p.is_file()]
    return [p for p in found if p.suffix in {".py", ".json", ".toml", ".sh", ".sql", ".mk", ""}]


def test_nfr_11_nothing_reads_the_unspent_blind_set_3() -> None:
    readers = {
        path.resolve()
        for path in _files()
        if path.name != NAME
        and (NAME in (text := path.read_text(errors="ignore")) or BUILT.search(text))
    }
    assert readers <= ALLOWED, sorted(str(p.relative_to(ROOT)) for p in readers - ALLOWED)
