"""A required If-Match: plain ASCII digits only, so "²" is a 422, never a 500."""

import pytest

from careeros_api.applications import router as applications
from careeros_api.interviews import router as interviews
from careeros_api.platform.errors import InvalidVersionError
from careeros_api.platform.versions import required_version


@pytest.mark.parametrize(("tag", "version"), [('"3"', 3), ('W/"3"', 3), ("3", 3), (" 12 ", 12)])
def test_co_trk_01_required_version_reads_the_etag_forms(tag: str, version: int) -> None:
    assert required_version(tag) == version


# Built with chr(): the byte 0xB2 arrives in a header as "²"; isdigit() says yes, int() fails.
@pytest.mark.parametrize(
    "tag", [chr(0xB2), f'"{chr(0xB3)}"', f'W/"{chr(0xFF11)}"', chr(0x663), "", "abc", '"1x"']
)
def test_co_trk_01_required_version_refuses_anything_but_ascii_digits(tag: str) -> None:
    with pytest.raises(InvalidVersionError):
        required_version(tag)


def test_co_trk_01_the_routers_use_the_shared_reader() -> None:
    assert vars(applications)["required_version"] is required_version
    assert vars(interviews)["required_version"] is required_version
