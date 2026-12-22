"""Who watches what and when (FP-25): the history of playbacks in Jellyfin.

- ``record.py``: one sighting of a playback (from the webhook plugin, the sessions or the
  activity log) becomes one row, also when several ways report the same playback.
- ``watcher.py``: the runs that ask Jellyfin (sessions, activity log, what the accounts last
  played) and take the webhooks.
- ``queries.py``: what pages, statistics and the cleanup read.

See ``docs/wiedergaben.md``.
"""
