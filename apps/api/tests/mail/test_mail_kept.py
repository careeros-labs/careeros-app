"""Owner rule 9 Dec 2026: kept job mail stays until the person deletes it (no 90-day delete)."""

import ast
from pathlib import Path

import careeros_api

SRC = Path(careeros_api.__file__).parent
DEFINED_IN = SRC / "mail" / "sync.py"  # defines forget_old around mail_forget_old(); never calls it


def test_nothing_deletes_kept_mail_by_age() -> None:
    # #100 brings a per-person keep time (default: keep) and calls forget_old again: then this
    # becomes a test that the default keep deletes nothing.
    found = []
    for path in SRC.rglob("*.py"):
        text = path.read_text()
        if path != DEFINED_IN and "mail_forget_old(" in text:
            found.append(f"{path.relative_to(SRC)}: mail_forget_old(")
        for node in ast.walk(ast.parse(text)):
            func = ast.unparse(node.func) if isinstance(node, ast.Call) else ""
            if func.endswith("forget_old") and ("mail" in func or path == DEFINED_IN):
                found.append(f"{path.relative_to(SRC)}: {func}")
            if isinstance(node, ast.ImportFrom) and (node.module or "").endswith("mail.sync"):
                names = [a.name for a in node.names]
                if "forget_old" in names:
                    found.append(f"{path.relative_to(SRC)}: imports forget_old")
    assert found == []
