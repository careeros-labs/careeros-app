"""Fail when an installed package has a GPL or AGPL licence, or none we can read.

LGPL (psycopg) and MPL-2.0 (pathspec, axe-core, DOMPurify) are allowed. For "A OR B" one allowed
choice is enough. Run it from `make check` after `make setup`.
"""

import json
import re
import subprocess
import sys
from importlib.metadata import distributions
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUR_PACKAGES = {"careeros-api"}
# \bGPL does not match LGPL; the phrase check skips "GNU Lesser General Public".
BLOCKED = re.compile(r"\bA?GPL|GNU (Affero )?General Public", re.IGNORECASE)
# What pnpm and old setuptools write when a package states no licence.
NO_LICENCE = {"unknown", "unlicensed"}
# Packages whose metadata names no licence, read by a person from the LICENSE file they ship.
# Keyed by version too, so an upgrade has to be read again.
READ_BY_HAND = {
    # fastembed's stemmer; dist-info/licenses/LICENSE says "MIT License" (read 10 Dec 2026).
    ("py_rust_stemmers", "0.1.8"): "MIT",
}


def allowed(licence: str) -> bool:
    choices = [part.strip(" ()") for part in re.split(r"\s+OR\s+", licence)]
    return any(
        choice and choice.lower() not in NO_LICENCE and not BLOCKED.search(choice)
        for choice in choices
    )


def python_licences() -> dict[str, str]:
    found = {}
    for dist in distributions():
        meta = dist.metadata
        if meta["Name"] in OUR_PACKAGES:
            continue
        classifiers = [
            c.split(" :: ")[-1]
            for c in meta.get_all("Classifier") or []
            if c.startswith("License ::")
        ]
        text = (meta.get("License") or "").strip()
        first_line = text.splitlines()[0] if text else ""
        found[meta["Name"]] = (
            meta.get("License-Expression")
            or " OR ".join(classifiers)
            or first_line
            or READ_BY_HAND.get((meta["Name"], meta["Version"]), "")
        )
    return found


def web_licences() -> dict[str, str]:
    out = subprocess.run(
        ["pnpm", "licenses", "list", "--json"], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout
    return {pkg["name"]: licence for licence, pkgs in json.loads(out).items() for pkg in pkgs}


def main() -> int:
    assert allowed("MIT") and allowed("LGPL-3.0-only") and allowed("(MPL-2.0 OR Apache-2.0)")
    assert allowed("GNU Lesser General Public License v3 (LGPLv3)") and allowed("MIT OR GPL-3.0")
    assert not allowed("GPL-3.0-or-later") and not allowed("AGPL-3.0") and not allowed("")
    assert not allowed("GNU General Public License v2 (GPLv2)")
    assert not allowed("Unknown") and not allowed("UNKNOWN") and not allowed("UNLICENSED")

    bad = {
        name: licence or "unknown"
        for name, licence in (python_licences() | web_licences()).items()
        if not allowed(licence)
    }
    for name, licence in sorted(bad.items()):
        print(f"licence not allowed: {name} ({licence})", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
