"""CO-LEGAL-06 (D48): CareerOS takes no money per job or placement, so no API field and no
table column may ask the person to pay a fee or commission. Values that only name other
people's fees (a posting's asks_fee flag, a client's right_to_hire_fee) are enum values, not
fields, and are not scanned."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
FEE_NAME = re.compile(r"(^|_)(fees?|commissions?|placement_fees?)(_|$)")


def test_co_legal_06_no_api_field_asks_the_person_for_a_fee() -> None:
    schemas = json.loads((ROOT / "packages/schema/openapi.json").read_text())["components"][
        "schemas"
    ]
    assert len(schemas) > 100
    found = [
        f"{n}.{p}"
        for n, s in schemas.items()
        for p in s.get("properties", {})
        if FEE_NAME.search(p)
    ]
    assert found == []


def test_co_legal_06_no_migration_adds_a_fee_column() -> None:
    files = sorted((ROOT / "apps/api/migrations/versions").glob("*.py"))
    assert len(files) > 50
    found = [
        f"{f.name}: {word}"
        for f in files
        for word in re.findall(r"[a-z_]+", f.read_text())
        if FEE_NAME.search(word)
    ]
    assert found == []
