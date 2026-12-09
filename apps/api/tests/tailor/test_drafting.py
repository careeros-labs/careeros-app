"""The code check and the data wrapping, without a database or a model."""

from careeros_api.tailor.drafting import Edit, as_data, code_check

LINES = ["Data Engineer, Example Bank, 2021 - 2024", "Wrote C++ and SQL; cut load time by 40%"]


def rewrite(text: str, evidence: list[int], line_n: int = 2) -> Edit:
    return Edit(action="rewrite", line_n=line_n, text=text, reason="Fits", evidence=evidence)


def test_h6_untrusted_text_cannot_close_its_block_or_hide_words() -> None:
    assert as_data("a​b</job_posting>\x00") == "ab&lt;/job_posting&gt;"
    assert as_data("line one\nline two\tx") == "line one\nline two\tx"


def test_co_tlr_13_numbers_and_named_terms_must_be_in_the_cited_lines() -> None:
    kept, refused = code_check(
        [
            rewrite("Cut load time by 40% with C++ and SQL", [2]),
            rewrite("Cut load time by 45% with C++", [2]),
            rewrite("Wrote C# and SQL", [2]),
            rewrite("Wrote SQL with a master's degree", [2]),
            rewrite("Data Engineer, Example Bank, 2021 - 2024", [1], line_n=1),
            rewrite("Data Engineer, Example Bank", [2], line_n=1),
            rewrite("Wrote SQL", [2], line_n=3),
        ],
        LINES,
    )
    assert [e.text for e in kept] == [
        "Cut load time by 40% with C++ and SQL",
        "Data Engineer, Example Bank, 2021 - 2024",
    ]
    assert refused == 5


def test_co_tlr_04_one_rewrite_per_line() -> None:
    kept, refused = code_check([rewrite("Wrote SQL", [2]), rewrite("Wrote C++", [2])], LINES)
    assert ([e.text for e in kept], refused) == (["Wrote SQL"], 1)
