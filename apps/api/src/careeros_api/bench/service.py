from psycopg_pool import AsyncConnectionPool

from careeros_api.bench.card import build
from careeros_api.bench.schemas import BenchCardOut
from careeros_api.evidence.case_studies import list_case_studies
from careeros_api.evidence.service import list_evidence
from careeros_api.identity import Principal
from careeros_api.platform.crypto import Kek
from careeros_api.profile.service import card_facts


async def bench_card(pool: AsyncConnectionPool, kek: Kek, who: Principal) -> BenchCardOut:
    prefs, contact, answers = await card_facts(pool, kek, who)
    bank = await list_evidence(pool, kek, who)
    studies = (await list_case_studies(pool, kek, who)).items
    return build(prefs, contact, answers, bank.proof, studies)
