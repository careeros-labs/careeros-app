"""The whole reply to a vendor requirement, built from the mail and from what the person
confirmed (mail/replies.py full_reply). Read side only: nothing is stored, nothing is sent."""

from datetime import UTC, datetime

from psycopg_pool import AsyncConnectionPool

from careeros_api import mailrules
from careeros_api.bench.card import build as bench_card
from careeros_api.evidence.schemas import EvidenceOut
from careeros_api.evidence.service import list_evidence
from careeros_api.identity import Principal
from careeros_api.mail.replies import FullFacts, SkillAsk, full_reply
from careeros_api.mail.schemas import ReplyFullOut, ReplyFullSourceOut
from careeros_api.mailjobs import Message
from careeros_api.mailjobs.vendor import vendor_job
from careeros_api.matching.coverage import job_skills
from careeros_api.matching.skills import same_skill
from careeros_api.platform.crypto import Kek
from careeros_api.profile.schemas import Preferences
from careeros_api.profile.service import card_facts

_PROOF_CHARS = 80


async def full_draft(
    pool: AsyncConnectionPool,
    kek: Kek,
    who: Principal,
    mail: mailrules.Message,
    prefs: Preferences,
) -> ReplyFullOut | None:
    """None when the mail holds no vendor requirement."""
    found = vendor_job(
        Message(
            mail.sender, mail.subject, mail.date or datetime.now(UTC), mailrules.visible_text(mail)
        )
    )
    if found is None:
        return None
    saved_prefs, contact, answers = await card_facts(pool, kek, who)
    bank = await list_evidence(pool, kek, who)
    card = bench_card(saved_prefs, contact, answers, bank.proof, [], None)
    proven = [p.skill for p in bank.proof if p.level == "proven"]
    asked = job_skills(found.job.text, proven, found.company)["required"]
    terms = found.facts.get("tax_terms", {}).get("value")
    out = full_reply(
        FullFacts(
            mail_text=found.job.text,
            title=found.job.title,
            location=found.job.locations[0] if found.job.locations else None,
            end_client=found.company,
            duration=found.duration,
            vendor_name=found.vendor_name,
            terms=tuple(terms) if isinstance(terms, list) else (),
            floors=tuple(prefs.rate_floors),
            work_status=card.work_status,
            start_date=card.available_from,
            skills=tuple(
                SkillAsk(
                    s["name"], s["quote"], _proof(s["name"], bank.items) if s["have"] else None
                )
                for s in asked
            ),
        )
    )
    return ReplyFullOut(
        subject=out.subject,
        text=out.text,
        placeholders=out.placeholders,
        sources=[
            ReplyFullSourceOut(line=s.line, source=s.source, quote=s.quote) for s in out.sources
        ],
        gaps=out.gaps,
    )


def _proof(skill: str, items: list[EvidenceOut]) -> str:
    """What the person confirmed they did with the skill, in their own words, cut short."""
    for item in items:
        if item.verified and any(same_skill(skill, s) for s in item.skills):
            words = " ".join((item.built or item.action or "").split())
            if words:
                return words.split(".")[0][:_PROOF_CHARS].rstrip()
    return "confirmed in my work history"
