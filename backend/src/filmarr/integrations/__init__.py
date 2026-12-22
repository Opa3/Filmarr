"""Adapters: everything that talks to another system.

Adapters know neither the database nor ``core``. The contract all service adapters share is in
``base.py``, how they are built in ``registry.py``, HTTP in ``http.py``.
"""
