"""Meaning vectors come from a pinned model file on our own server, never fetched at run time."""

import hashlib
from pathlib import Path

import pytest

from careeros_api.platform import embed


def test_job_text_is_title_company_and_posting_capped() -> None:
    text = embed.job_text("Data Engineer", "Example Bank", "Airflow and Spark. " * 500)
    assert text.startswith("Data Engineer\nExample Bank\nAirflow and Spark.")
    assert len(text) == embed.MAX_CHARS


def test_job_text_without_a_company_has_no_empty_line() -> None:
    assert embed.job_text("Data Engineer", None, "Airflow") == "Data Engineer\nAirflow"


def test_a_vector_is_written_in_the_form_postgres_reads() -> None:
    assert embed.as_sql([0.5, -0.25, 1e-9]) == "[0.500000,-0.250000,0.000000]"


def test_no_model_files_means_not_ready_and_a_plain_error(tmp_path: Path) -> None:
    assert not embed.ready(tmp_path)
    with pytest.raises(embed.ModelMissingError, match="fetch-model"):
        embed.load(tmp_path)


def test_a_model_file_that_is_not_the_pinned_one_is_refused(tmp_path: Path) -> None:
    model = embed.model_file(tmp_path)
    model.parent.mkdir(parents=True)
    model.write_bytes(b"not the model")
    assert hashlib.sha256(b"not the model").hexdigest() != embed.MODEL_SHA256
    assert embed.ready(tmp_path)
    with pytest.raises(embed.ModelChangedError):
        embed.load(tmp_path)
