"""The assistant's brain is the free local model only, behind the AI budget (PR #382, #403)."""

from psycopg_pool import AsyncConnectionPool

from careeros_api.platform import ai_budget
from careeros_api.settings import Settings
from careeros_api.tailor.ai import Model
from careeros_api.tailor.local_ai import LocalModel


def build(settings: Settings, pool: AsyncConnectionPool, secret: bytes) -> Model | None:
    """None unless CAREEROS_AI_PROVIDER=local: the assistant never calls Claude."""
    if settings.ai_provider != "local":
        return None
    local = LocalModel(settings.local_ai_url, settings.local_ai_model)
    return ai_budget.BudgetedModel(local, pool, secret, ai_budget.load_rules(), "local")
