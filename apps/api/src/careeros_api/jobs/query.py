"""The search box language: words, "exact phrase", a OR b, -word, company:/title:/skill: fields.

Ported from careeros jobs/search.py (parse). Anything it cannot read stays plain text, so no query
fails: an unclosed quote runs to the end, and "company:" or "-" alone are words.
"""

import re
from dataclasses import dataclass

_TOKEN = re.compile(r'(-)?(?:(company|title|skill):)?(?:"([^"]*)"?|([^\s"]+))', re.I)


@dataclass(frozen=True)
class Term:
    field: str  # "" = title or posting text
    text: str
    phrase: bool = False


@dataclass(frozen=True)
class Query:
    groups: tuple[tuple[Term, ...], ...]  # every group must match; one term in a group is enough
    exclude: tuple[Term, ...]

    @property
    def plain(self) -> bool:
        """Only plain words: searched as one text, as before the language existed."""
        return not self.exclude and all(
            len(g) == 1 and not g[0].field and not g[0].phrase for g in self.groups
        )

    @property
    def text(self) -> str:
        return " ".join(g[0].text for g in self.groups)


def parse(q: str) -> Query:
    """Only a capital OR joins two terms; "or" is an ordinary word."""
    groups: list[list[Term]] = []
    exclude: list[Term] = []
    join = False
    for m in _TOKEN.finditer(q):
        neg, field, quoted, word = m.groups()
        if word == "OR" and not neg and not field and groups:
            join = True
            continue
        text = " ".join((quoted if quoted is not None else word).split())
        if text:
            term = Term((field or "").lower(), text, quoted is not None)
            if neg:
                exclude.append(term)
            elif join:
                groups[-1].append(term)
            else:
                groups.append([term])
        join = False
    return Query(tuple(tuple(g) for g in groups), tuple(exclude))
