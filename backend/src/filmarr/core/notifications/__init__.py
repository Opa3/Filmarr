"""Notifications: which events of the history are reported, in which group and with which
words, and how a pass reads the history and hands the messages to the channels.

- ``catalog.py``: what an area declares about its events (``EventSpec``) and how they are found.
- ``events/``: one module per area with its events. Found by itself, nobody edits a shared list.
- ``messages.py``: the message of an event in a language, with a link into Filmarr.
- ``dispatch.py``: reads the history, queues ``notify.send`` and sends over the channels.
- ``channel.py``: what a channel offers the dispatcher (the channels are in ``filmarr/channels``).

Nothing here is imported by this package itself, so the settings sections can use the catalog
without pulling in the rest.
"""
