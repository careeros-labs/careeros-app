"""The web job boards page names exactly the boards whose alert mails the API reads."""

import re
from pathlib import Path

from careeros_api.mailjobs.alerts import BOARDS

BOARDS_PAGE = (
    Path(__file__).resolve().parents[3] / "web" / "app" / "features" / "settings" / "job-boards.tsx"
)


def test_co_brd_01_boards_page_lists_every_alert_reader() -> None:
    listed = set(re.findall(r'alerts: "([a-z0-9]+)"', BOARDS_PAGE.read_text()))
    assert listed, "no board keys found on the page; was the list renamed?"
    assert sorted(set(BOARDS) - listed) == []  # every API reader is on the page
    assert sorted(listed - set(BOARDS)) == []  # the page never claims a reader the API lacks
