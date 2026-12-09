"""Mail: connect a mailbox (Gmail, read-only for now), its status, and disconnect."""

from careeros_api.mail.service import revoke_grant

__all__ = ["revoke_grant"]
