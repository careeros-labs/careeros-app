"""Profiles: target roles, preferences kept as versioned facts, and resumes."""

from careeros_api.profile.schemas import Phone
from careeros_api.profile.service import default_preferences

__all__ = ["Phone", "default_preferences"]
