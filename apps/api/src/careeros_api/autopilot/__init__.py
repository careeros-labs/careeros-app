"""Autopilot: supervised runs. It prepares; only the user submits."""

from careeros_api.autopilot.service import get_levels, get_settings, list_runs
from careeros_api.autopilot.switches import my_switch

__all__ = ["get_levels", "get_settings", "list_runs", "my_switch"]
