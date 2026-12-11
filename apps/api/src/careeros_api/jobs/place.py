"""City, state and country read from a stored place such as "Austin, TX, United States". A place is
a free text, so each part is matched as a whole comma-separated piece, never inside another word."""

import re

_STATES = (
    "AL Alabama|AK Alaska|AZ Arizona|AR Arkansas|CA California|CO Colorado|CT Connecticut"
    "|DE Delaware|DC District of Columbia|FL Florida|GA Georgia|HI Hawaii|ID Idaho|IL Illinois"
    "|IN Indiana|IA Iowa|KS Kansas|KY Kentucky|LA Louisiana|ME Maine|MD Maryland"
    "|MA Massachusetts|MI Michigan|MN Minnesota|MS Mississippi|MO Missouri|MT Montana"
    "|NE Nebraska|NV Nevada|NH New Hampshire|NJ New Jersey|NM New Mexico|NY New York"
    "|NC North Carolina|ND North Dakota|OH Ohio|OK Oklahoma|OR Oregon|PA Pennsylvania"
    "|RI Rhode Island|SC South Carolina|SD South Dakota|TN Tennessee|TX Texas|UT Utah"
    "|VT Vermont|VA Virginia|WA Washington|WV West Virginia|WI Wisconsin|WY Wyoming"
)
_BY_NAME = {name.casefold(): code for code, name in (s.split(" ", 1) for s in _STATES.split("|"))}
_BY_CODE = {code.casefold(): code for code in _BY_NAME.values()}
_US = ("us", "usa", "u.s.", "u.s.a.", "united states", "united states of america")


def _piece(*words: str) -> str:
    """A regex for a comma-separated piece of a place that is exactly one of these words."""
    inner = "|".join(re.escape(w) for w in words)
    return rf"(^|,)\s*({inner})\s*(,|$)"


def city_pattern(city: str) -> str:
    return rf"^\s*{re.escape(city.strip())}\s*(,|$)"


def state_pattern(state: str) -> str:
    key = state.strip().casefold()
    code = _BY_CODE.get(key) or _BY_NAME.get(key)
    return (
        _piece(*(code, next(n for n, c in _BY_NAME.items() if c == code)))
        if code
        else _piece(state.strip())
    )


def country_pattern(country: str) -> str:
    key = country.strip().casefold()
    return _piece(*_US) if key in _US else _piece(country.strip())
