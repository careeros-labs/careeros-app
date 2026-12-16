"""Database roles and grants. tests/platform/test_roles.py checks the live server against this."""

LOGIN_ROLES = frozenset(
    {
        "careeros_migrator",
        "careeros_app",
        "careeros_queue",
        "careeros_ingest",
        "careeros_relay",
        "careeros_matcher",
    }
)
OWNER_ROLE = "careeros_owner"
# Own the SECURITY DEFINER functions; nobody logs in as them and no role inherits their rights.
AUTH_ROLE = "careeros_auth"
FENCE_ROLE = "careeros_fence"
NOTIFY_ROLE = "careeros_notify"
KEYS_ROLE = "careeros_keys"
LIMITS_ROLE = "careeros_limits"
POOLED_ROLE = "careeros_pooled"
ADMIN_ROLE = "careeros_admin"
# Owns the legal log's cleanup and export functions (schema legal).
LEGAL_ROLE = "careeros_legal"
# Roles nobody can log in as. Extra ones made by other branches on a shared server do no harm.
NOLOGIN_ROLES = frozenset(
    {
        OWNER_ROLE,
        AUTH_ROLE,
        FENCE_ROLE,
        NOTIFY_ROLE,
        KEYS_ROLE,
        LIMITS_ROLE,
        ADMIN_ROLE,
        LEGAL_ROLE,
        POOLED_ROLE,
    }
)
_CRUD = frozenset({"SELECT", "INSERT", "UPDATE", "DELETE"})
# Table privileges per role, added slice by slice.
TABLE_GRANTS: dict[str, dict[str, frozenset[str]]] = {
    "careeros_app": {
        **{
            t: frozenset({"SELECT"})
            for t in (
                "workspaces",
                "users",
                "memberships",
                "auth_identities",
                "companies",
                "boards",
                "requisitions",
                "award_signals",
                "employer_lca_years",
                "lca_loads",
                "rules_release",
                "job_vectors",
            )
        },
        # Private jobs only: row-level security limits inserts to the request's own workspace,
        # and deletes to its mail jobs ("delete my mail data").
        "jobs": frozenset({"SELECT", "INSERT", "DELETE"}),
        # UPDATE is a column grant (not listed here): confirming again replaces the key.
        "question_confirmations": frozenset({"SELECT", "INSERT", "DELETE"}),
        "job_facts": frozenset({"SELECT", "INSERT"}),
        "sessions": frozenset({"SELECT", "INSERT"}),
        # DELETE only for unsaving: a restrictive policy allows it in the "saved" stage only.
        "applications": frozenset({"SELECT", "INSERT", "DELETE"}),
        "application_events": frozenset({"SELECT", "INSERT"}),
        # UPDATE is a column grant (not listed here): the round's fields, never its owner.
        "interview_rounds": frozenset({"SELECT", "INSERT", "DELETE"}),
        "application_views": frozenset({"SELECT", "INSERT", "DELETE"}),
        # UPDATE is a column grant: the two waits, never the owner.
        "follow_up_settings": frozenset({"SELECT", "INSERT"}),
        # The daily digest: UPDATE on the settings is a column grant; a digest is never changed.
        "digest_settings": frozenset({"SELECT", "INSERT"}),
        "today_digests": frozenset({"SELECT", "INSERT"}),
        # Reviewed weeks: UPDATE is a column grant (paused, reviewed_at), never the owner.
        "reviewed_weeks": frozenset({"SELECT", "INSERT"}),
        # Saving replaces the whole set, so no UPDATE.
        "availability_windows": frozenset({"SELECT", "INSERT", "DELETE"}),
        # UPDATE is a column grant on both: the words or the switch, never the owner or source.
        "memories": frozenset({"SELECT", "INSERT", "DELETE"}),
        "memory_settings": frozenset({"SELECT", "INSERT"}),
        # UPDATE is a column grant: the text and its time, never the owner or the date.
        "journal_entries": frozenset({"SELECT", "INSERT", "DELETE"}),
        # UPDATE is a column grant on both: the rules or the run's state, never its owner.
        "autopilot_settings": frozenset({"SELECT", "INSERT"}),
        "autopilot_runs": frozenset({"SELECT", "INSERT"}),
        # UPDATE is a column grant (not listed here): the level and its time, never the owner.
        "autonomy_levels": frozenset({"SELECT", "INSERT"}),
        # Kill switches: team rows (global, per ATS) and the person's own; attempts only add.
        "kill_switches": frozenset({"SELECT", "INSERT", "UPDATE"}),
        "submit_attempts": frozenset({"SELECT", "INSERT"}),
        "profiles": frozenset({"SELECT", "INSERT"}),
        # DELETE only for the two work-status facts (a restrictive policy), on withdrawn consent.
        "profile_facts": frozenset({"SELECT", "INSERT", "DELETE"}),
        "resumes": frozenset({"SELECT", "INSERT", "DELETE"}),
        "saved_searches": frozenset({"SELECT", "INSERT", "DELETE"}),
        # One row per person; UPDATE is a column grant (not listed here).
        "plans": frozenset({"SELECT", "INSERT"}),
        "watches": frozenset({"SELECT", "INSERT", "DELETE"}),
        # UPDATE is a column grant (not listed here): the reason, note and time of a pass.
        "passed_jobs": frozenset({"SELECT", "INSERT", "DELETE"}),
        "unsubscribe_tokens": frozenset({"INSERT"}),
        "oauth_codes": frozenset({"INSERT"}),
        # Own key only; UPDATE (column grant, not listed here) may only shred it.
        "user_keys": frozenset({"SELECT", "INSERT"}),
        # Append-only and write-only: a shred is written down, never read, changed or removed.
        "key_shreds": frozenset({"INSERT"}),
        # Append-only: a consent is never changed or deleted by the app.
        "consents": frozenset({"SELECT", "INSERT"}),
        # UPDATE is a column grant (not listed here): the contact's fields, never its owner.
        "contacts": frozenset({"SELECT", "INSERT", "DELETE"}),
        "contact_applications": frozenset({"SELECT", "INSERT", "DELETE"}),
        # A logged call can be removed; its links and promises go with it (ON DELETE CASCADE).
        "calls": frozenset({"SELECT", "INSERT", "DELETE"}),
        "call_applications": frozenset({"SELECT", "INSERT"}),
        # UPDATE is a column grant (not listed here): only marking a promise done.
        "promises": frozenset({"SELECT", "INSERT"}),
        # UPDATE is a column grant (not listed here); an ask goes only with its contact.
        "referral_asks": frozenset({"SELECT", "INSERT"}),
        # UPDATE is a column grant (not listed here): the state and the proof, never the owner.
        "apply_runs": frozenset({"SELECT", "INSERT"}),
        # UPDATE is a column grant (not listed here): status and progress, never the owner.
        **{t: frozenset({"SELECT", "INSERT"}) for t in ("documents", "document_changes")},
        "tailor_runs": frozenset({"SELECT", "INSERT"}),
        "account_exports": frozenset({"SELECT", "INSERT", "DELETE"}),
        # INSERT and UPDATE are column grants (not listed here): no dates, and only cancelling.
        "account_deletions": frozenset({"SELECT"}),
        # Connecting again deletes the old row and inserts a new one, so no UPDATE.
        # UPDATE is a column grant (not listed here): the sync state only.
        "mail_accounts": frozenset({"SELECT", "INSERT", "DELETE"}),
        "mail_messages": frozenset({"SELECT", "INSERT", "DELETE"}),
        "mail_job_sources": frozenset({"SELECT", "INSERT", "DELETE"}),
        # No DELETE: the ledger is proof. UPDATE (column grant) only for notes and withdrawing.
        "rtr_records": frozenset({"SELECT", "INSERT"}),
        "vendor_records": frozenset({"SELECT", "INSERT"}),
        "offers": frozenset({"SELECT", "INSERT", "DELETE"}),
        # DELETE only for the 30-minute undo of an accept.
        "contracts": frozenset({"SELECT", "INSERT", "DELETE"}),
        # Append-only: an extension is history.
        "contract_extensions": frozenset({"SELECT", "INSERT"}),
        "invoices": frozenset({"SELECT", "INSERT", "DELETE"}),
        "timesheets": frozenset({"SELECT", "INSERT", "DELETE"}),
        "insurance_policies": frozenset({"SELECT", "INSERT", "DELETE"}),
        "contract_insurance": frozenset({"SELECT", "INSERT", "DELETE"}),
        # A tick is added or removed, never changed; a row in start_check_off means "off".
        "contract_start_steps": frozenset({"SELECT", "INSERT", "DELETE"}),
        "start_check_off": frozenset({"SELECT", "INSERT", "DELETE"}),
        "status_dates": frozenset({"SELECT", "INSERT", "DELETE"}),
        "status_unemployment": frozenset({"SELECT", "INSERT", "DELETE"}),
        # UPDATE is a column grant (not listed here); off clears the numbers, no row is deleted.
        "money_profile": frozenset({"SELECT", "INSERT"}),
        # UPDATE is a column grant (not listed here): a new answer replaces the old one.
        "vendor_screens": frozenset({"SELECT", "INSERT"}),
        "application_receipts": frozenset({"SELECT", "INSERT", "DELETE"}),
        "channel_plans": frozenset({"SELECT", "INSERT"}),
        # UPDATE is a column grant (not listed here): pinning again moves the pin.
        "resume_pins": frozenset({"SELECT", "INSERT", "DELETE"}),
        "evidence": frozenset({"SELECT", "INSERT", "DELETE"}),
        # UPDATE is a column grant (not listed here): confirming again replaces the values.
        "resume_engagements": frozenset({"SELECT", "INSERT", "DELETE"}),
        "case_studies": frozenset({"SELECT", "INSERT", "DELETE"}),
        "project_briefs": frozenset({"SELECT", "INSERT", "DELETE"}),
        "hiring_signals": frozenset({"SELECT", "INSERT", "DELETE"}),
        "search_excludes": frozenset({"SELECT", "INSERT", "DELETE"}),
        "events": frozenset({"SELECT", "INSERT", "DELETE"}),
        # Append-only: never changed or deleted by the app; rows go with the account.
        "action_events": frozenset({"SELECT", "INSERT"}),
        "active_minutes": frozenset({"SELECT", "INSERT"}),
        # UPDATE is a column grant (not listed here): confirming or dismissing only.
        "mail_suggestions": frozenset({"SELECT", "INSERT"}),
        # Written in the same transaction as the change it announces; the relay numbers it.
        "live_events": frozenset({"SELECT", "INSERT"}),
        # INSERT and UPDATE are column grants (not listed here): the app never writes a team reply.
        "support_tickets": frozenset({"SELECT"}),
        "support_ticket_replies": frozenset({"SELECT"}),
    },
    "careeros_queue": {
        **{t: _CRUD for t in ("tasks", "leader_leases")},
        "worker_heartbeats": frozenset({"SELECT", "INSERT", "UPDATE"}),
    },
    # UPDATE is a column grant (not listed here): the stream position only.
    "careeros_relay": {"live_events": frozenset({"SELECT", "DELETE"})},
    "careeros_ingest": {
        **{
            t: frozenset({"SELECT", "INSERT", "UPDATE"})
            for t in (
                "companies",
                "boards",
                "jobs",
                "job_facts",
                "requisitions",
                "award_signals",
                "job_vectors",
            )
        },
        # Read and moved on only; its one row comes with the migration.
        "signal_sources": frozenset({"SELECT", "UPDATE"}),
        # Loading a fiscal year again deletes it and inserts it whole, so no UPDATE.
        "employer_lca_years": frozenset({"SELECT", "INSERT", "DELETE"}),
        "lca_loads": frozenset({"SELECT", "INSERT", "DELETE"}),
        # Notes are moved on by an upsert and dropped when old.
        "board_pages_without_job": frozenset({"SELECT", "INSERT", "UPDATE", "DELETE"}),
    },
    # Only through the admin_* functions it owns; no one logs in as it.
    "careeros_admin": {
        "boards": frozenset({"SELECT", "INSERT", "UPDATE"}),
        "companies": frozenset({"SELECT", "INSERT"}),
        "worker_heartbeats": frozenset({"SELECT"}),
        "board_suggestion_dismissals": frozenset({"SELECT", "INSERT"}),
    },
    # Read only by question_map_shared(), which returns counts of 10 or more people, never a row.
    "careeros_pooled": {"question_confirmations": frozenset({"SELECT"})},
}
# careeros_admin's column grants: {table: {privilege: columns}}. Never a task's payload or key.
ADMIN_COLUMN_GRANTS: dict[str, dict[str, frozenset[str]]] = {
    "users": {"SELECT": frozenset({"id", "role", "deleted_at"})},
    "jobs": {
        # url, apply_url, title and captured_by only inside admin_board_links(), which returns no
        # private text.
        "SELECT": frozenset(
            {
                "id",
                "board_id",
                "status",
                "owner_workspace_id",
                "url",
                "apply_url",
                "title",
                "captured_by",
            }
        ),
        "UPDATE": frozenset({"status"}),
    },
    "tasks": {"SELECT": frozenset({"state", "due_at"})},
}
# The only users columns the app may UPDATE (never role, email, id or age_confirmed_18).
APP_UPDATABLE_USER_COLUMNS = frozenset(
    {
        "name",
        "country",
        "settings",
        "last_feed_visit_at",
        "previous_feed_visit_at",
        "time_zone",
        "locale",  # CO-FND-13: how numbers are written, and the person's currency
        "currency",
    }
)
# Functions the app may call, each run as a narrow role nobody can log in as. Nobody else may run
# them.
APP_FUNCTIONS: dict[str, str] = {
    "identity_sign_in": AUTH_ROLE,
    "identity_account_email": AUTH_ROLE,
    "session_resolve": AUTH_ROLE,
    "magic_link_issue": AUTH_ROLE,
    "magic_link_consume": AUTH_ROLE,
    "oauth_code_use": AUTH_ROLE,
    "oauth_grant_start": AUTH_ROLE,
    "oauth_refresh": AUTH_ROLE,
    "oauth_token_resolve": AUTH_ROLE,
    "oauth_token_resolve_jkt": AUTH_ROLE,
    "dpop_jti_use": AUTH_ROLE,
    "oauth_revoke": AUTH_ROLE,
    "oauth_revoke_grant": AUTH_ROLE,
    "user_confirm_age_18": AUTH_ROLE,
    # Account deletion: ends the extension sign-ins on request, then the erase itself.
    "account_revoke_grants": AUTH_ROLE,
    "account_erase": AUTH_ROLE,
    "task_lease_is_current": FENCE_ROLE,
    "digests_due": NOTIFY_ROLE,
    "unsubscribe_owner": NOTIFY_ROLE,
    "data_key_kek_ids": KEYS_ROLE,
    "plaintext_owners": KEYS_ROLE,
    # Counters are shared by everyone and used before sign-in; the app never reads them.
    "rate_hit": LIMITS_ROLE,
    "budget_take": LIMITS_ROLE,
    # CO-APP-14: question mappings 10 or more people confirmed; counts only, never an id.
    "question_map_shared": POOLED_ROLE,
    # Each checks admin_only() first: only a person with users.role = 'admin' gets through.
    "admin_board_add": ADMIN_ROLE,
    "admin_board_set": ADMIN_ROLE,
    "admin_board_check": ADMIN_ROLE,
    "admin_system_health": ADMIN_ROLE,
    "admin_board_links": ADMIN_ROLE,
    "admin_dismiss_board": ADMIN_ROLE,
    "admin_dismissed_boards": ADMIN_ROLE,
}
# Functions only the scheduler's role may call: they list or change every person's rows (IDs only).
QUEUE_FUNCTIONS: dict[str, str] = {
    "account_work_due": AUTH_ROLE,
    "account_exports_expire": AUTH_ROLE,
    "mail_syncs_due": NOTIFY_ROLE,
    "today_digests_due": NOTIFY_ROLE,
    "mail_forget_old": NOTIFY_ROLE,  # deletes nothing since 0154
    "mail_forget_by_keep_time": NOTIFY_ROLE,
    "alert_pages_due": NOTIFY_ROLE,
}
