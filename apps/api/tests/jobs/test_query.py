"""The search language in the jobs search box: phrases, OR, -word and company:/title:/skill:."""

import random

from careeros_api.jobs.query import Query, Term, parse


def test_co_srch_01_phrase_or_exclude_and_fields() -> None:
    q = parse(
        '"Backend Engineer" python OR golang -senior company:Acme skill:"rest api"'
        ' title:lead -"on site"'
    )
    assert q.groups == (
        (Term("", "Backend Engineer", phrase=True),),
        (Term("", "python"), Term("", "golang")),
        (Term("company", "Acme"),),
        (Term("skill", "rest api", phrase=True),),
        (Term("title", "lead"),),
    )
    assert q.exclude == (Term("", "senior"), Term("", "on site", phrase=True))
    assert not q.plain


def test_co_srch_01_quoted_company_name() -> None:
    q = parse('company:"Capital  One" -company:Initech')
    assert q.groups == ((Term("company", "Capital One", phrase=True),),)
    assert q.exclude == (Term("company", "Initech"),)


def test_co_srch_01_plain_words_stay_one_text() -> None:
    assert parse("python developer").plain
    assert parse("Data  Engineer").groups == ((Term("", "Data"),), (Term("", "Engineer"),))
    assert parse("Data  Engineer").text == "Data Engineer"


def test_co_srch_01_lowercase_or_is_a_word_and_unknown_field_is_text() -> None:
    q = parse("c++: or")
    assert q.groups == ((Term("", "c++:"),), (Term("", "or"),))
    assert q.plain
    assert parse("location:Dallas").groups == ((Term("", "location:Dallas"),),)


def test_co_srch_01_broken_queries_give_plain_text_or_nothing() -> None:
    assert parse('"unclosed phrase').groups == ((Term("", "unclosed phrase", phrase=True),),)
    assert parse("company:").groups == ((Term("", "company:"),),)
    assert parse("-").groups == ((Term("", "-"),),)
    assert parse('"" -"" "').groups == ()
    assert parse("OR python OR").groups == ((Term("", "OR"),), (Term("", "python"),))
    assert parse("") == Query((), ())
    assert parse("   ") == Query((), ())


def test_co_srch_01_any_text_parses() -> None:
    pieces = ['"', "-", "OR", "or", "company:", "title:", "skill:", ":", "a", "c++", "%", "_", "\\"]
    rng = random.Random(7)  # noqa: S311 - a fixed seed for repeatable fuzz text, not secrets
    for _ in range(2000):
        text = "".join(rng.choice([*pieces, " ", " "]) for _ in range(rng.randint(0, 20)))
        q = parse(text)
        for term in (*q.exclude, *(t for group in q.groups for t in group)):
            assert term.text
            assert term.text == term.text.strip()
            assert term.field in {"", "company", "title", "skill"}
