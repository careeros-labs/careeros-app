import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[3] / "infra" / "backup.sh"

# Stands in for `docker compose exec`: pg_dump prints bytes (or fails); pg_restore reads them.
FAKE_DOCKER = """#!/bin/sh
case "$*" in
  *pg_dump*) [ -z "$FAKE_DUMP_FAILS" ] && echo dump-bytes || exit 1 ;;
  *pg_restore*) cat >/dev/null ;;
esac
"""


def run_backup(tmp_path: Path, **env: str) -> subprocess.CompletedProcess[str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    (bin_dir / "docker").write_text(FAKE_DOCKER)
    (bin_dir / "docker").chmod(0o755)
    full_env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", **env}
    full_env["BACKUP_DIR"] = str(tmp_path / "backups")
    # Runs our own script with a fake docker; no outside input reaches the command.
    return subprocess.run([SCRIPT], env=full_env, capture_output=True, text=True, check=False)  # noqa: S603


def old_dumps(folder: Path, names: list[str]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        (folder / f"careeros-{name}.dump").write_text("old")


def names(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir())


@pytest.fixture
def backups(tmp_path: Path) -> Path:
    old_dumps(tmp_path / "backups" / "daily", [f"2020-01-0{d}" for d in range(1, 10)])
    old_dumps(tmp_path / "backups" / "weekly", [f"2020-W0{w}" for w in range(1, 7)])
    return tmp_path / "backups"


def test_backup_keeps_seven_daily_and_four_weekly_dumps(tmp_path: Path, backups: Path) -> None:
    result = run_backup(tmp_path)
    assert result.returncode == 0, result.stderr

    daily = names(backups / "daily")
    assert len(daily) == 7
    assert daily[:6] == [f"careeros-2020-01-0{d}.dump" for d in range(4, 10)]
    new_dump = backups / "daily" / daily[6]
    assert new_dump.read_text() == "dump-bytes\n"
    assert new_dump.stat().st_mode & 0o077 == 0  # personal data: only the owner may read it

    weekly = names(backups / "weekly")
    assert len(weekly) == 4
    assert weekly[:3] == [f"careeros-2020-W0{w}.dump" for w in range(4, 7)]


def test_failed_dump_keeps_every_old_backup(tmp_path: Path, backups: Path) -> None:
    before = names(backups / "daily"), names(backups / "weekly")
    result = run_backup(tmp_path, FAKE_DUMP_FAILS="1")
    assert result.returncode != 0
    assert (names(backups / "daily"), names(backups / "weekly")) == before
