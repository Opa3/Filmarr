"""Cleanup suggestions (FP-21.1): what could go to free room, and why.

Built on "Nicht mehr angeschaut" (``core/playback/unwatched.py``): each rule is a filter of that
view. Nothing here deletes anything; deleting goes through ``core/problems/deletion.py``.
See ``docs/aufraeumen.md``.
"""
