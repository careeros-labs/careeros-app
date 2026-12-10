"""Contacts: the people a job seeker deals with, linked to applications."""

from careeros_api.contacts.schemas import LinkedApplication
from careeros_api.contacts.service import (
    contact_owner,
    linked_application_ids,
    list_people,
    names_of,
)

__all__ = [
    "LinkedApplication",
    "contact_owner",
    "linked_application_ids",
    "list_people",
    "names_of",
]
