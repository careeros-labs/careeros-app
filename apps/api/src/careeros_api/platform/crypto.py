"""Envelope encryption: one data key per person, locked by the master key.

The master key (KEK) comes from CAREEROS_DATA_KEY. Each person's data key (DEK) is stored only
wrapped by it, in `user_keys`. Values are sealed with AES-256-GCM, a fresh 12-byte nonce each time,
and associated data naming the table, column, workspace, person and row, so a sealed value moved
to another row, column or person does not open. Deleting the data key ("shredding") turns every
sealed value of that person into noise.
"""

import base64
import binascii
import hashlib
import hmac
import secrets
from dataclasses import dataclass, field
from uuid import UUID

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api.settings import Settings

NONCE = 12
MAKE_ONE = "python -c 'import base64,os; print(base64.b64encode(os.urandom(32)).decode())'"


class UnreadableError(RuntimeError):
    """A sealed value or data key does not open: wrong master key, moved value or damage."""


class KeyDestroyedError(UnreadableError):
    """This person's data key was shredded; their sealed data is gone for good."""


@dataclass(frozen=True)
class Kek:
    id: str  # names the key version in user_keys.kek_id, so it can be rotated later
    key: bytes = field(repr=False)


def load_kek(settings: Settings) -> Kek:
    """Required everywhere, dev too: without it nothing sealed could be read after a restart."""
    if settings.data_key is None:
        raise RuntimeError(f"Set CAREEROS_DATA_KEY (32 random bytes, base64). Make one: {MAKE_ONE}")
    try:
        key = base64.b64decode(settings.data_key.get_secret_value(), validate=True)
    except binascii.Error:
        key = b""
    if len(key) != 32:
        raise RuntimeError("CAREEROS_DATA_KEY must be 32 random bytes in base64.")
    # A hash of a 32-byte random key tells nothing about the key.
    return Kek(id=hashlib.sha256(b"careeros kek id\0" + key).hexdigest()[:16], key=key)


async def check_kek(pool: AsyncConnectionPool, kek: Kek) -> None:
    """Refuse to start when stored data keys were locked by another master key."""
    async with pool.connection() as conn:
        cur = await conn.execute("SELECT kek_id FROM data_key_kek_ids()")
        others = {row[0] for row in await cur.fetchall()} - {kek.id}
    if others:
        raise RuntimeError(
            "CAREEROS_DATA_KEY is not the key that locked the stored data keys"
            f" (stored: {', '.join(sorted(others))}; this one: {kek.id})."
        )


def bound_to(table: str, column: str, workspace_id: UUID, user_id: UUID, row_id: UUID) -> bytes:
    """Associated data: where a sealed value belongs. UUIDs hold no "|", so this is unambiguous."""
    return f"careeros|{table}.{column}|{workspace_id}|{user_id}|{row_id}".encode()


def seal(key: bytes, plain: bytes, ad: bytes) -> bytes:
    nonce = secrets.token_bytes(NONCE)
    return nonce + AESGCM(key).encrypt(nonce, plain, ad)


def unseal(key: bytes, sealed: bytes, ad: bytes) -> bytes:
    try:
        return AESGCM(key).decrypt(sealed[:NONCE], sealed[NONCE:], ad)
    except InvalidTag:
        raise UnreadableError("A sealed value did not open (wrong key, or moved).") from None


def file_mac(key: bytes, body: bytes) -> bytes:
    """Finds the same file again without a plain hash: keyed per person, so it goes with the key."""
    mac_key = hmac.new(key, b"careeros resume dedupe v1", hashlib.sha256).digest()
    return hmac.new(mac_key, body, hashlib.sha256).digest()


def _wrap_ad(user_id: UUID) -> bytes:
    return f"careeros|user_keys.dek_wrapped|{user_id}".encode()


async def data_key(conn: AsyncConnection, kek: Kek, user_id: UUID) -> bytes:
    """The person's data key; made on first use. Row-level security shows only the scope user's."""
    row = await _key_row(conn, user_id)
    if row is None:
        await conn.execute(
            "INSERT INTO user_keys (user_id, dek_wrapped, kek_id) VALUES (%s, %s, %s)"
            " ON CONFLICT (user_id) DO NOTHING",
            (user_id, seal(kek.key, secrets.token_bytes(32), _wrap_ad(user_id)), kek.id),
        )
        row = await _key_row(conn, user_id)
    if row is None:
        raise UnreadableError("No data key row after creating one.")
    wrapped, kek_id = row
    if wrapped is None:
        raise KeyDestroyedError(f"The data key of user {user_id} was shredded.")
    if kek_id != kek.id:
        raise UnreadableError(f"This data key was locked by master key {kek_id}, not {kek.id}.")
    return unseal(kek.key, wrapped, _wrap_ad(user_id))


async def _key_row(conn: AsyncConnection, user_id: UUID) -> tuple[bytes | None, str] | None:
    cur = await conn.execute(
        "SELECT dek_wrapped, kek_id FROM user_keys WHERE user_id = %s", (user_id,)
    )
    row = await cur.fetchone()
    return (row[0], row[1]) if row else None


async def shred(conn: AsyncConnection, user_id: UUID) -> bool:
    """Forget the person's data key; a tombstone stays so no fresh key is ever made for them. The
    shred is also written down in key_shreds (main backup), so a restore can shred the key again
    in an older keys file (CO-PRIV-04)."""
    cur = await conn.execute(
        "UPDATE user_keys SET dek_wrapped = NULL, destroyed_at = now()"
        " WHERE user_id = %s AND dek_wrapped IS NOT NULL",
        (user_id,),
    )
    if cur.rowcount != 1:
        return False
    await conn.execute("INSERT INTO key_shreds (user_id) VALUES (%s)", (user_id,))
    return True
