"""The events that can become notifications, one module per area.

Every module in this package is loaded by itself and offers ``EVENTS``, a tuple of
``EventSpec`` (``core/notifications/catalog.py``). An area adds its events here in a file of
its own; nothing else changes. ``docs/benachrichtigungen.md`` shows how.
"""
