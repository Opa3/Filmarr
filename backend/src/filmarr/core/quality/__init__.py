"""Quality rules (FP-21.4): how many pixels, how big, which audio and subtitle languages.

The rules are kept in the settings (``core/settings/sections/quality.py``) and written into
Radarr, Sonarr and Bazarr as a profile named "Filmarr" (``plan.py``, ``service.py``). Nothing is
switched on until a person says so, and no title moves to the profile without a confirmation.
See ``docs/qualitaet.md``.
"""
