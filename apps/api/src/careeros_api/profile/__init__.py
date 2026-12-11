"""Profiles: target roles, preferences kept as versioned facts, and resumes."""

from careeros_api.profile.schemas import Phone
from careeros_api.profile.service import (
    default_preferences,
    export_engagements,
    get_contact,
    get_preferences,
    legal_reconfirm,
    list_profiles,
    list_resumes,
    newest_resume_text,
    own_preferences,
    resume_lines,
    work_status_trusted_at,
    work_status_waiting,
)

__all__ = [
    "Phone",
    "default_preferences",
    "export_engagements",
    "get_contact",
    "get_preferences",
    "legal_reconfirm",
    "list_profiles",
    "list_resumes",
    "newest_resume_text",
    "own_preferences",
    "resume_lines",
    "work_status_trusted_at",
    "work_status_waiting",
]
