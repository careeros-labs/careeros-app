import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[3] / "infra" / "backup.sh"
# A real -Fc dump starts with PGDMP, then binary bytes (zeros too) that must pass through unchanged.
PLAIN = b"PGDMP\x01\x0e\x00\xff fake dump from Example Bank\x00"
PLAIN_OCTAL = "".join(f"\\{byte:03o}" for byte in PLAIN)

# Stands in for `docker compose exec`: pg_dump prints the fake dump, fails, or prints garbage.
FAKE_DOCKER = f"""#!/bin/sh
[ -n "$FAKE_LOG" ] && echo "$*" >> "$FAKE_LOG"
case "$*" in
  *pg_dump*)
    [ -n "$FAKE_DUMP_FAILS" ] && exit 1
    case "$*" in *"-t user_keys"*) [ -n "$FAKE_KEYS_FAIL" ] && exit 1 ;; esac
    [ -n "$FAKE_DUMP_GARBAGE" ] && {{ printf 'error: not a dump'; exit 0; }}
    printf '{PLAIN_OCTAL}' ;;
esac
"""


def sh(*args: str | Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[bytes]:
    # Runs age, age-keygen or our own backup script with fixed arguments; no outside input.
    return subprocess.run(args, env=env, capture_output=True, check=False)  # noqa: S603


@pytest.fixture
def key(tmp_path: Path) -> Path:
    key_file = tmp_path / "key.txt"
    assert sh("age-keygen", "-o", key_file).returncode == 0
    return key_file


def recipient(key_file: Path) -> str:
    return sh("age-keygen", "-y", key_file).stdout.decode().strip()


def run_backup(tmp_path: Path, env: dict[str, str]) -> subprocess.CompletedProcess[bytes]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    (bin_dir / "docker").write_text(FAKE_DOCKER)
    (bin_dir / "docker").chmod(0o755)
    path = f"{bin_dir}:{os.environ['PATH']}"
    backup_dir = str(tmp_path / "backups")
    return sh(SCRIPT, env={**os.environ, **env, "PATH": path, "BACKUP_DIR": backup_dir})


def old_dumps(folder: Path, names: list[str]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        (folder / f"careeros-{name}.dump.age").write_text("old")


def names(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir())


@pytest.fixture
def backups(tmp_path: Path) -> Path:
    old_dumps(tmp_path / "backups" / "daily", [f"2020-01-0{d}" for d in range(1, 10)])
    old_dumps(tmp_path / "backups" / "weekly", [f"2020-W0{w}" for w in range(1, 7)])
    return tmp_path / "backups"


def test_backup_is_encrypted_and_keeps_seven_daily_and_four_weekly(
    tmp_path: Path, backups: Path, key: Path
) -> None:
    result = run_backup(tmp_path, {"CAREEROS_BACKUP_AGE_RECIPIENT": recipient(key)})
    assert result.returncode == 0, result.stderr

    daily = names(backups / "daily")
    assert daily[:6] == [f"careeros-2020-01-0{d}.dump.age" for d in range(4, 10)]
    assert len(daily) == 7
    weekly = names(backups / "weekly")
    assert weekly[:3] == [f"careeros-2020-W0{w}.dump.age" for w in range(4, 7)]
    assert len(weekly) == 4

    new_dump = backups / "daily" / daily[6]
    assert new_dump.stat().st_mode & 0o077 == 0  # personal data: only the owner may read it
    assert sh("age", "-d", "-i", key, new_dump).stdout == PLAIN
    for file in backups.rglob("*"):
        assert not file.is_file() or PLAIN not in file.read_bytes(), f"plain text in {file}"


@pytest.mark.parametrize(
    "case",
    ["pg_dump fails", "pg_dump prints garbage", "age refuses the key", "no key is set"],
    ids=lambda case: case,
)
def test_a_failed_backup_keeps_every_old_backup(
    tmp_path: Path, backups: Path, key: Path, case: str
) -> None:
    env = {
        "pg_dump fails": {"FAKE_DUMP_FAILS": "1", "CAREEROS_BACKUP_AGE_RECIPIENT": recipient(key)},
        "pg_dump prints garbage": {
            "FAKE_DUMP_GARBAGE": "1",
            "CAREEROS_BACKUP_AGE_RECIPIENT": recipient(key),
        },
        "age refuses the key": {"CAREEROS_BACKUP_AGE_RECIPIENT": "age1notakey"},
        "no key is set": {"CAREEROS_BACKUP_AGE_RECIPIENT": ""},
    }[case]
    before = names(backups / "daily"), names(backups / "weekly")
    assert run_backup(tmp_path, env).returncode != 0
    assert (names(backups / "daily"), names(backups / "weekly")) == before


def test_co_priv_04_keys_are_left_out_of_the_main_file_and_dumped_after_it(
    tmp_path: Path, backups: Path, key: Path
) -> None:
    """The main file holds ciphertext but no person key; the keys go to a file of their own,
    dumped after the main one, so every key a sealed value in the main file needs is in it."""
    log = tmp_path / "docker.log"
    old_dumps(backups / "daily-keys", [f"keys-2020-01-0{d}" for d in range(1, 10)])
    env = {"CAREEROS_BACKUP_AGE_RECIPIENT": recipient(key), "FAKE_LOG": str(log)}
    result = run_backup(tmp_path, env)
    assert result.returncode == 0, result.stderr

    dumps = [line for line in log.read_text().splitlines() if "pg_dump" in line]
    assert len(dumps) == 2
    assert "--exclude-table-data=user_keys" in dumps[0]
    assert "--data-only" in dumps[1]
    assert "-t user_keys" in dumps[1]
    keys = names(backups / "daily-keys")
    assert len(keys) == 7  # one week only: then a shredded key is gone from every backup
    new_keys = backups / "daily-keys" / keys[-1]
    assert new_keys.name.startswith("careeros-keys-")
    assert new_keys.stat().st_mode & 0o077 == 0
    assert sh("age", "-d", "-i", key, new_keys).stdout == PLAIN
    assert not any("keys" in name for name in names(backups / "weekly"))


def test_co_priv_04_a_failed_keys_dump_fails_the_backup_loudly(
    tmp_path: Path, backups: Path, key: Path
) -> None:
    old_dumps(backups / "daily-keys", ["keys-2020-01-01"])
    env = {"CAREEROS_BACKUP_AGE_RECIPIENT": recipient(key), "FAKE_KEYS_FAIL": "1"}
    result = run_backup(tmp_path, env)
    assert result.returncode != 0
    assert names(backups / "daily-keys") == ["careeros-keys-2020-01-01.dump.age"]
