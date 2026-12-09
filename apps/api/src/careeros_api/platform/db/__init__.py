"""Database access: one pool per login role, and transactions scoped to a user and workspace."""

from careeros_api.platform.db.pool import make_pool
from careeros_api.platform.db.session import scoped_tx, system_tx

__all__ = ["make_pool", "scoped_tx", "system_tx"]
