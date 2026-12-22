"""The calendar (FP-17.1): what Radarr and Sonarr expect to come out, and how far each entry is
in Filmarr's eyes (not out yet, out, loading, there).

Radarr and Sonarr are asked for their calendars with a short cache (``read.py``); Filmarr does
not mirror them. Where an entry stands comes from what the sync already holds: the titles, the
queues and Jellyfin (``entries.py``). See ``docs/kalender.md``.
"""
