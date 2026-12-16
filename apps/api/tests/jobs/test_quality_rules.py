"""CO-ING-06 (book product/requirements.md, 3rd pass): each warning sign is a named, versioned rule
in rules/quality.json with its evidence text, loaded by jobs/quality.py and not written in code."""

import json
from pathlib import Path
from typing import get_args

from careeros_api.jobs import quality
from careeros_api.jobs.schemas import QualityCode

RULES = Path(quality.__file__).resolve().parents[3] / "rules" / "quality.json"


def test_co_ing_06_every_rule_is_named_versioned_and_explained() -> None:
    data = json.loads(RULES.read_text())
    rules = data["rules"]
    codes = [r["code"] for r in rules]
    assert len(codes) == len(set(codes))
    assert set(codes) <= set(get_args(QualityCode))
    for r in rules:
        assert r["level"] in {"high", "check"}, r["code"]
        assert isinstance(r["version"], int), r["code"]
        assert r["version"] >= 1, r["code"]
        assert r["reason"].endswith("."), r["code"]


def test_co_ing_06_the_code_loads_the_rules_and_holds_no_reason_text() -> None:
    data = json.loads(RULES.read_text())
    loaded = {s.code: s.reason for s in quality._signals()}
    assert loaded == {r["code"]: r["reason"] for r in data["rules"]}
    source = Path(quality.__file__).read_text()
    for r in data["rules"]:
        assert r["reason"][:40] not in source, r["code"]
