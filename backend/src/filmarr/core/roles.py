"""Roles of Filmarr.

Admins do everything. Readers (FP-22.3, ``docs/personen.md``) look at the pages and change
nothing: which parts of the API they reach is the list ``READER_ROUTES`` in
``api/security.py``; everything else answers them 403, as it answers anyone who is no admin.
"""

from enum import StrEnum


class Role(StrEnum):
    ADMIN = "admin"
    """Everything: settings, connections, actions in the services."""
    READER = "reader"
    """Looks at the titles, requests, calendar, activity, interventions, subtitles and
    statistics. Changes nothing, sees no settings, no connections, no playbacks of anyone and
    nothing of the system page. Only through Keycloak (Einstellungen → Anmeldung)."""
