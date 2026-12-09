"""Run Squawk on the SQL of every migration this branch adds or changes.

Each migration keeps its hand-written SQL in a module-level `SQL` string; a migration without one
fails here, because Squawk could not see what it does. Needs `squawk` on PATH.
Usage (from apps/api, so alembic is importable): python ../../tools/lint_migrations.py origin/main
"""

import importlib.util
import subprocess
import sys
import tempfile
from pathlib import Path

VERSIONS = "apps/api/migrations/versions"


def changed_migrations(base_ref: str) -> list[Path]:
    root = Path(git("rev-parse", "--show-toplevel"))
    base = git("merge-base", base_ref, "HEAD")
    # ":(top)" makes the path start at the repo root, whatever folder this runs from.
    names = git(
        "diff", "--name-only", "--diff-filter=AM", base, "HEAD", "--", f":(top){VERSIONS}"
    ).split()
    return [root / name for name in names if name.endswith(".py")]


def sql_of(path: Path) -> str:
    spec = importlib.util.spec_from_file_location(path.stem, path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    sql = getattr(module, "SQL", None)
    if not isinstance(sql, str):
        raise SystemExit(f"{path.name} has no SQL string for Squawk to check")
    return sql


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout.strip()


def main() -> int:
    migrations = changed_migrations(sys.argv[1] if len(sys.argv) > 1 else "origin/main")
    if not migrations:
        print("No changed migrations.")
        return 0
    with tempfile.TemporaryDirectory() as folder:
        files = []
        for path in migrations:
            target = Path(folder) / f"{path.stem}.sql"
            target.write_text(sql_of(path))
            files.append(str(target))
        config = Path(git("rev-parse", "--show-toplevel")) / ".squawk.toml"
        return subprocess.run(["squawk", "--config", str(config), *files], check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
