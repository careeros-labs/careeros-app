"""Owner rule 9 Dec 2026: kept job mail stays until the person deletes it (no 90-day delete)."""

import ast
from pathlib import Path

import careeros_api.worker_main as worker_main


def test_the_scheduler_never_deletes_kept_mail_by_age() -> None:
    # #100 brings a per-person keep time (default: keep) and calls forget_old again: then this goes.
    tree = ast.parse(Path(worker_main.__file__).read_text())
    calls = [
        ast.unparse(node.func)
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
    ]
    assert "mail_sync.forget_old" not in calls
