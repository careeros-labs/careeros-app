"""Envelope encryption without a database: sealing, associated data and the master key setting."""

import base64
import secrets
from uuid import uuid7

import pytest
from pydantic import SecretStr

from careeros_api.platform import crypto
from careeros_api.settings import Settings

WS, USER, ROW = uuid7(), uuid7(), uuid7()


def test_h8_a_sealed_value_opens_only_where_it_was_sealed() -> None:
    key = secrets.token_bytes(32)
    here = crypto.bound_to("resumes", "text", WS, USER, ROW)
    sealed = crypto.seal(key, b"Zanele Okafor", here)
    assert crypto.unseal(key, sealed, here) == b"Zanele Okafor"
    assert crypto.seal(key, b"Zanele Okafor", here) != sealed  # a fresh nonce every time
    elsewhere = [
        crypto.bound_to("resumes", "text", WS, uuid7(), ROW),  # another person
        crypto.bound_to("resumes", "body", WS, USER, ROW),  # another column
        crypto.bound_to("resumes", "text", WS, USER, uuid7()),  # another row
        crypto.bound_to("resumes", "text", uuid7(), USER, ROW),  # another workspace
    ]
    for ad in elsewhere:
        with pytest.raises(crypto.UnreadableError):
            crypto.unseal(key, sealed, ad)
    with pytest.raises(crypto.UnreadableError):
        crypto.unseal(secrets.token_bytes(32), sealed, here)
    tampered = sealed[:-1] + bytes([sealed[-1] ^ 1])
    with pytest.raises(crypto.UnreadableError):
        crypto.unseal(key, tampered, here)


def test_h8_the_same_file_gets_a_different_mark_for_each_person() -> None:
    first, second = secrets.token_bytes(32), secrets.token_bytes(32)
    assert crypto.file_mac(first, b"%PDF-1.4 x") == crypto.file_mac(first, b"%PDF-1.4 x")
    assert crypto.file_mac(first, b"%PDF-1.4 x") != crypto.file_mac(second, b"%PDF-1.4 x")


def _settings(env: str, data_key: str | None) -> Settings:
    return Settings(env=env, data_key=SecretStr(data_key) if data_key is not None else None)


@pytest.mark.parametrize("env", ["dev", "production"])
def test_h8_no_master_key_means_no_start(env: str) -> None:
    with pytest.raises(RuntimeError, match="CAREEROS_DATA_KEY"):
        crypto.load_kek(_settings(env, None))


@pytest.mark.parametrize(
    "bad", ["", "not base64!", base64.b64encode(b"short").decode(), "A" * 44 + "=="]
)
def test_h8_a_master_key_that_is_not_32_bytes_of_base64_is_refused(bad: str) -> None:
    with pytest.raises(RuntimeError, match="CAREEROS_DATA_KEY"):
        crypto.load_kek(_settings("production", bad))


def test_h8_the_key_id_names_the_key_without_showing_it() -> None:
    raw = secrets.token_bytes(32)
    text = base64.b64encode(raw).decode()
    kek = crypto.load_kek(_settings("production", text))
    assert kek.key == raw
    assert kek.id == crypto.load_kek(_settings("production", text)).id
    assert raw.hex()[:16] not in kek.id
    assert text not in repr(kek)
