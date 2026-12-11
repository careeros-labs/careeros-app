"""The released status rules file, loaded once."""

import json
from functools import cache
from pathlib import Path
from typing import Any

from careeros_api.platform.rules_release import released_text

RULES_FILE = Path(__file__).resolve().parents[3] / "rules" / "status_clocks.json"


@cache
def rules() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(released_text(RULES_FILE))
    return data
