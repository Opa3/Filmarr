"""The shared overview of AudioARR and Filmarr (``docs/gesamtuebersicht.md``).

Both apps serve the same small feed (``GET /api/v1/dashboard/feed``): what is stuck, what
loads and what is new. Each app's page asks its own feed and the other app's, and puts them
together (``merge``). The models in ``feed.py`` are the contract between the two apps; they are
the same in both repositories.
"""
