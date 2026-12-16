"""The answer bank over HTTP: saving the person's own answers, sealed, and matching them to forms.

The database is read as admin to prove what is really stored. Every person here is fictional.
"""

from typing import Any

import psycopg

from tests.conftest import World
from tests.profile.test_contact import bearer, new_profile, person

MATCH = "/api/v1/answers/match"


def answers_url(profile_id: str, key: str = "") -> str:
    return f"/api/v1/profiles/{profile_id}/answers" + (f"/{key}" if key else "")


def stored(admin_db: str, profile_id: str) -> list[tuple[str, int, str, bytes | None]]:
    with psycopg.connect(admin_db) as conn:
        return conn.execute(
            "SELECT key, version, value::text, value_enc FROM profile_facts"
            " WHERE profile_id = %s AND key LIKE 'answer.%%' ORDER BY key, version",
            (profile_id,),
        ).fetchall()


def question(text: str, field_type: str = "text", options: list[str] | None = None) -> Any:
    return {"text": text, "field_type": field_type, "options": options or []}


def test_co_prof_03_answers_round_trip_and_are_sealed(world: World, admin_db: str) -> None:
    with person("ravi.answers@example.com") as client:
        profile_id = new_profile(client)
        example = {"question_text_example": "What is your notice period?"}
        notice = client.put(
            answers_url(profile_id, "notice_period"), json={"answer": "  Two weeks "} | example
        )
        same = client.put(
            answers_url(profile_id, "notice_period"), json={"answer": "Two weeks"} | example
        )
        changed = client.put(answers_url(profile_id, "notice_period"), json={"answer": "Ten days"})
        years = client.put(answers_url(profile_id, "years_with_python"), json={"answer": 6})
        listed = client.get(answers_url(profile_id))
    assert (notice.status_code, same.status_code, changed.status_code) == (200, 200, 200)
    assert notice.json() | {"updated_at": None} == {
        "key": "notice_period",
        "kind": "text",
        "legal": False,
        "answer": "Two weeks",
        "question_text_example": "What is your notice period?",
        "source": "user",
        "version": 1,
        "updated_at": None,
    }
    assert same.json()["version"] == 1  # nothing changed, so no new version
    assert changed.json()["version"] == 2
    assert changed.json()["question_text_example"] is None
    assert years.json()["answer"] == 6
    assert listed.status_code == 200
    assert listed.headers["cache-control"] == "no-store"
    assert [(a["key"], a["answer"]) for a in listed.json()["items"]] == [
        ("notice_period", "Ten days"),
        ("years_with_python", 6),
    ]
    rows = stored(admin_db, profile_id)
    assert [(key, version) for key, version, *_ in rows] == [
        ("answer.notice_period", 1),
        ("answer.notice_period", 2),
        ("answer.years_with_python", 1),
    ]
    assert all(value == "null" and sealed for _, _, value, sealed in rows)
    for secret in (b"Two weeks", b"Ten days", b"notice period"):
        assert all(secret not in sealed for *_, sealed in rows if sealed)


def test_co_prof_03_delete_removes_every_version(world: World, admin_db: str) -> None:
    with person("ravi.answers@example.com") as client:
        profile_id = new_profile(client)
        client.put(answers_url(profile_id, "relocate"), json={"answer": True})
        client.put(answers_url(profile_id, "relocate"), json={"answer": False})
        client.put(answers_url(profile_id, "start_date"), json={"answer": "2027-01-04"})
        removed = client.delete(answers_url(profile_id, "relocate"))
        again = client.delete(answers_url(profile_id, "relocate"))
        listed = client.get(answers_url(profile_id)).json()["items"]
    assert (removed.status_code, again.status_code) == (204, 404)
    assert [a["key"] for a in listed] == ["start_date"]
    assert [key for key, *_ in stored(admin_db, profile_id)] == ["answer.start_date"]


def test_co_prof_03_refuses_unknown_keys_and_wrong_kinds(world: World, admin_db: str) -> None:
    with person("ravi.answers@example.com") as client:
        profile_id = new_profile(client)
        answers = [
            client.put(answers_url(profile_id, "favourite_colour"), json={"answer": "Blue"}),
            client.put(answers_url(profile_id, "years_experience"), json={"answer": 7}),
            client.put(answers_url(profile_id, "relocate"), json={"answer": "Yes"}),
            client.put(answers_url(profile_id, "years_with_python"), json={"answer": "six"}),
            client.put(answers_url(profile_id, "years_with_python"), json={"answer": True}),
            client.put(answers_url(profile_id, "years_with_python"), json={"answer": 61}),
            client.put(answers_url(profile_id, "notice_period"), json={"answer": "   "}),
            client.put(answers_url(profile_id, "notice_period"), json={"answer": "x" * 2001}),
            client.put(answers_url(profile_id, "notice_period"), json={"answer": 14}),
            client.put(answers_url(profile_id, "notice_period"), json={"answer": "2", "extra": 1}),
        ]
    assert [a.status_code for a in answers] == [422] * 10
    assert stored(admin_db, profile_id) == []


def test_co_ans_04_never_filled_questions_cannot_be_saved(world: World, admin_db: str) -> None:
    with person("ravi.answers@example.com") as client:
        profile_id = new_profile(client)
        answers = [
            client.put(answers_url(profile_id, key), json={"answer": "No", "consent": True})
            for key in ("criminal_history", "salary_history", "legal_statement", "how_heard")
        ]
    assert [a.status_code for a in answers] == [422] * 4
    assert stored(admin_db, profile_id) == []


def test_h2_legal_answers_need_the_persons_ok_in_the_same_request(
    world: World, admin_db: str
) -> None:
    with person("ravi.answers@example.com") as client:
        profile_id = new_profile(client)
        refused = client.put(answers_url(profile_id, "authorized_to_work"), json={"answer": True})
        eeo = client.put(answers_url(profile_id, "eeo_gender"), json={"answer": "Male"})
        saved = client.put(
            answers_url(profile_id, "authorized_to_work"), json={"answer": True, "consent": True}
        )
    for response in (refused, eeo):
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "consent_required"
        assert response.json()["error"]["details"] == {"field": "consent"}
    assert saved.status_code == 200
    assert (saved.json()["legal"], saved.json()["source"]) == (True, "user")
    assert [key for key, *_ in stored(admin_db, profile_id)] == ["answer.authorized_to_work"]


def test_co_prof_03_match_fills_saved_answers_and_says_what_needs_the_person(
    world: World,
) -> None:
    with person("ravi.match@example.com") as client:
        profile_id = new_profile(client)
        client.put(f"/api/v1/profiles/{profile_id}/contact", json={"years_experience": 7})
        for key, answer in (
            ("notice_period", "Two weeks"),
            ("years_with_python", 6),
            ("relocate", False),
        ):
            client.put(answers_url(profile_id, key), json={"answer": answer})
        client.put(answers_url(profile_id, "sponsorship"), json={"answer": False, "consent": True})
        response = client.post(
            MATCH,
            json={
                "questions": [
                    question("What is your notice period?"),
                    question("How many years of experience do you have with Python?", "number"),
                    question("Are you willing to relocate?", "radio", ["Yes", "No"]),
                    question(
                        "Will you now or in the future require sponsorship?", "select", ["Y", "N"]
                    ),
                    question("Will you now or in the future require sponsorship?", "select"),
                    question("Have you ever been convicted of a crime?", "radio", ["Yes", "No"]),
                    question("When can you start?"),
                    question("Why do you want to work here?", "textarea"),
                    question("How many years of experience do you have?", "number"),
                    question("Will you now or in the future require sponsorship?", "text"),
                ]
            },
        )
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["items"] == [
        {
            "key": "notice_period",
            "status": "filled",
            "value": "Two weeks",
            "legal": False,
            "reason": None,
            "needs_reconfirm": False,
            "proof": None,
            "eeo": None,
            "warning": None,
        },
        {
            "key": "years_with_python",
            "status": "filled",
            "value": "6",
            "legal": False,
            "reason": None,
            "needs_reconfirm": False,
            "proof": None,
            "eeo": None,
            "warning": None,
        },
        {
            "key": "relocate",
            "status": "filled",
            "value": "No",
            "legal": False,
            "reason": None,
            "needs_reconfirm": False,
            "proof": None,
            "eeo": None,
            "warning": None,
        },
        {
            "key": "sponsorship",
            "status": "needs_answer",
            "value": None,
            "legal": True,
            "reason": "no_matching_option",
            "needs_reconfirm": False,
            "proof": None,
            "eeo": None,
            "warning": None,
        },
        {
            "key": "sponsorship",
            "status": "needs_answer",
            "value": None,
            "legal": True,
            "reason": "no_matching_option",
            "needs_reconfirm": False,
            "proof": None,
            "eeo": None,
            "warning": None,
        },
        {
            "key": "criminal_history",
            "status": "needs_answer",
            "value": None,
            "legal": True,
            "reason": "never_filled",
            "needs_reconfirm": False,
            "proof": None,
            "eeo": None,
            "warning": None,
        },
        {
            "key": "start_date",
            "status": "needs_answer",
            "value": None,
            "legal": False,
            "reason": "no_saved_answer",
            "needs_reconfirm": False,
            "proof": None,
            "eeo": None,
            "warning": None,
        },
        {
            "key": None,
            "status": "needs_answer",
            "value": None,
            "legal": False,
            "reason": "unknown_question",
            "needs_reconfirm": False,
            "proof": None,
            "eeo": None,
            "warning": None,
        },
        {
            "key": "years_experience",
            "status": "filled",
            "value": "7",
            "legal": False,
            "reason": None,
            "needs_reconfirm": False,
            "proof": None,
            "eeo": None,
            "warning": None,
        },
        {
            "key": "sponsorship",
            "status": "filled",
            "value": "No",
            "legal": True,
            "reason": None,
            "needs_reconfirm": False,
            "proof": None,
            "eeo": None,
            "warning": None,
        },
    ]


def test_h2_legal_answers_are_never_inferred_from_other_facts(world: World) -> None:
    """A green card in the preferences answers no work-status question: only typed answers do."""
    with person("ravi.legal@example.com") as client:
        profile_id = new_profile(client)
        client.put(
            f"/api/v1/profiles/{profile_id}/preferences",
            json={"work_status": "green_card", "work_status_consent": True},
        )
        client.put(answers_url(profile_id, "us_citizen"), json={"answer": False, "consent": True})
        items = client.post(
            MATCH,
            json={
                "questions": [
                    question("Are you legally authorized to work in the United States?"),
                    question("Will you now or in the future require sponsorship?"),
                    question("Are you a U.S. citizen?", "radio", ["Yes", "No"]),
                    question(
                        "Are you a U.S. citizen or permanent resident?", "radio", ["Yes", "No"]
                    ),
                ]
            },
        ).json()["items"]
    assert [(i["status"], i["value"]) for i in items] == [
        ("needs_answer", None),
        ("needs_answer", None),
        ("filled", "No"),  # L07: the person's own "No", never a guess from the status
        ("needs_answer", None),
    ]


def test_co_prof_03_answers_of_another_workspace_stay_hidden(world: World) -> None:
    with person("meera.answers@example.com") as meera:
        theirs = new_profile(meera)
        meera.put(answers_url(theirs, "notice_period"), json={"answer": "One month"})
    with person("ravi.alone.answers@example.com") as ravi:
        read = ravi.get(answers_url(theirs))
        write = ravi.put(answers_url(theirs, "notice_period"), json={"answer": "Now"})
        delete = ravi.delete(answers_url(theirs, "notice_period"))
        new_profile(ravi)
        items = ravi.post(MATCH, json={"questions": [question("What is your notice period?")]})
    assert (read.status_code, write.status_code, delete.status_code) == (404, 404, 404)
    assert items.json()["items"][0]["reason"] == "no_saved_answer"


def test_co_prof_03_match_without_a_profile_needs_the_person(world: World) -> None:
    with person("ravi.noprofile@example.com") as client:
        response = client.post(MATCH, json={"questions": [question("When can you start?")]})
    assert response.status_code == 200
    assert response.json()["items"][0]["status"] == "needs_answer"


def test_co_app_02_fill_read_token_can_read_and_match_but_not_write(world: World) -> None:
    with person("ravi.token.answers@example.com") as other:
        save_only = bearer(other, "jobs:save")
    with person("ravi.token.answers@example.com") as client:
        profile_id = new_profile(client)
        client.put(answers_url(profile_id, "notice_period"), json={"answer": "Two weeks"})
        headers = bearer(client, "fill:read")
        body = {"questions": [question("Notice period")]}
        listed = client.get(answers_url(profile_id), headers=headers)  # cookie-only route
        matched = client.post(MATCH, json=body, headers=headers)
        write = client.put(
            answers_url(profile_id, "notice_period"), json={"answer": "Now"}, headers=headers
        )
        delete = client.delete(answers_url(profile_id, "notice_period"), headers=headers)
        wrong_scope = client.post(MATCH, json=body, headers=save_only)
    assert (listed.status_code, listed.json()["error"]["code"]) == (401, "unauthenticated")
    assert matched.json()["items"][0]["value"] == "Two weeks"
    assert (write.status_code, write.json()["error"]["code"]) == (403, "insufficient_scope")
    assert delete.status_code == 401  # cookie-only route: the token is not even looked at
    assert (wrong_scope.status_code, wrong_scope.json()["error"]["code"]) == (
        403,
        "insufficient_scope",
    )


def test_co_prof_10_fill_write_token_saves_one_answer_and_nothing_else(world: World) -> None:
    with person("ravi.fillwrite@example.com") as client:
        profile_id = new_profile(client)
        headers = bearer(client, "fill:write")
        saved = client.put(
            answers_url(profile_id, "notice_period"), json={"answer": "Two weeks"}, headers=headers
        )
        private = client.put(
            answers_url(profile_id, "salary_history"),
            json={"answer": "90k", "consent": True},
            headers=headers,
        )
        too_long = client.put(
            answers_url(profile_id, "notice_period"), json={"answer": "x" * 2001}, headers=headers
        )
        match = client.post(MATCH, json={"questions": [question("Notice period")]}, headers=headers)
        delete = client.delete(answers_url(profile_id, "notice_period"), headers=headers)
        prefs = client.put(
            f"/api/v1/profiles/{profile_id}/preferences",
            json={"titles": ["Data Engineer"]},
            headers=headers,
        )
        profile = client.post("/api/v1/profiles", json={"name": "Other"}, headers=headers)
    assert (saved.status_code, saved.json()["answer"]) == (200, "Two weeks")
    assert (private.status_code, too_long.status_code) == (422, 422)  # same refusals as the web
    assert (match.status_code, match.json()["error"]["code"]) == (403, "insufficient_scope")
    assert (delete.status_code, prefs.status_code, profile.status_code) == (401, 401, 401)


def test_co_adm_01_answers_need_sign_in_and_csrf(world: World) -> None:
    with person("ravi.csrf.answers@example.com") as client:
        profile_id = new_profile(client)
        client.headers.pop("X-CSRF-Token")
        write = client.put(answers_url(profile_id, "notice_period"), json={"answer": "Now"})
        match = client.post(MATCH, json={"questions": [question("Notice period")]})
        client.cookies.clear()
        nobody = client.post(MATCH, json={"questions": [question("Notice period")]})
    assert (write.status_code, match.status_code) == (403, 403)
    assert (nobody.status_code, nobody.json()["error"]["code"]) == (401, "unauthenticated")


def test_co_prof_03_match_refuses_odd_requests(world: World) -> None:
    with person("ravi.odd.answers@example.com") as client:
        answers = [
            client.post(MATCH, json={"questions": []}),
            client.post(MATCH, json={"questions": [question("x" * 1001)]}),
            client.post(MATCH, json={"questions": [question("Notice")] * 201}),
            client.post(MATCH, json={"questions": [question("Notice", "password")]}),
            client.post(MATCH, json={"questions": [question("Notice", "select", ["a"] * 201)]}),
        ]
    assert [a.status_code for a in answers] == [422] * 5


def test_h2_a_negated_legal_question_is_never_filled(world: World) -> None:
    """With "US citizen: No" saved, "No" to "Are you NOT a US citizen?" would claim citizenship."""
    with person("ravi.negated@example.com") as client:
        profile_id = new_profile(client)
        client.put(answers_url(profile_id, "us_citizen"), json={"answer": False, "consent": True})
        items = client.post(
            MATCH,
            json={
                "questions": [
                    question("Are you NOT a US citizen?", "radio", ["Yes", "No"]),
                    question("Are you a US citizen?", "radio", ["Yes", "No"]),
                ]
            },
        ).json()["items"]
    assert items == [
        {
            "key": None,
            "status": "needs_answer",
            "value": None,
            "legal": False,
            "reason": "unknown_question",
            "needs_reconfirm": False,
            "proof": None,
            "eeo": None,
            "warning": None,
        },
        {
            "key": "us_citizen",
            "status": "filled",
            "value": "No",
            "legal": True,
            "reason": None,
            "needs_reconfirm": False,
            "proof": None,
            "eeo": None,
            "warning": None,
        },
    ]
