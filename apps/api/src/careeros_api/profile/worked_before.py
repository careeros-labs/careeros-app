"""CO-ANS-06: "Have you worked for this company before?" from what the person confirmed on their
resume, never guessed. Only "Yes" is ever filled: having no record proves nothing. A direct job at
the employer (W2, or no vendor or client between) is a Yes with its proof; work at the client
through a vendor is only a check, since forms differ on whether it counts. Names match loosely
(norm_company), so the proof shows both names exactly as written.
"""

from careeros_api.jobs.requisitions import norm_company
from careeros_api.profile import answers
from careeros_api.profile.schemas import EngagementIn, FormQuestion, MatchItem

_DIRECT_TAX = {"w2", None}


def worked_before(
    item: MatchItem,
    question: FormQuestion,
    employers: list[str],
    entries: list[tuple[int, EngagementIn]],
) -> MatchItem:
    """`employers`: the job's company and end client as written; `entries`: (line, confirmed)."""
    wanted = {norm_company(e): e for e in employers if norm_company(e)}
    for line, e in entries:
        eor = e.employer_of_record
        if eor and norm_company(eor) in wanted and e.tax_type in _DIRECT_TAX and not e.vendor:
            proof = (
                f'Your confirmed entry, line {line}: "{eor}"'
                + (" (W2)" if e.tax_type == "w2" else "")
                + f'; this job: "{wanted[norm_company(eor)]}".'
            )
            value = answers.pick(True, question.options) if question.options else "Yes"
            if value is None:
                return item.model_copy(update={"reason": "no_matching_option", "proof": proof})
            return item.model_copy(
                update={"status": "filled", "value": value, "reason": None, "proof": proof}
            )
    for line, e in entries:
        if e.client and norm_company(e.client) in wanted:
            through = e.vendor or e.implementation_partner or e.employer_of_record or "a vendor"
            return item.model_copy(
                update={
                    "proof": f'Check: you worked at "{e.client}" through "{through}" (your'
                    f' confirmed entry, line {line}); this job: "{wanted[norm_company(e.client)]}".'
                    " Some forms count this, some do not: you choose."
                }
            )
    return item
