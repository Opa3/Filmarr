"""People (FP-22): who is who across Seerr, Jellyfin, the logins of Filmarr and the chat.

- ``accounts.py``: the accounts Filmarr knows of, from Seerr (asked live), Jellyfin
  (``media_accounts``) and the logins (``users``), and how their keys are written.
- ``suggest.py``: which accounts seem to belong together (the Jellyfin account Seerr names, the
  same e-mail address, the same name), as suggestions to confirm.
- ``store.py``: people and their accounts, saved by hand or from a suggestion.
- ``names.py``: the name of the person behind an account, for requests and playbacks.

See ``docs/personen.md``.
"""
