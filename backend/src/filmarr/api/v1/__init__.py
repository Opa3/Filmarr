"""Version 1 of the API, below ``/api/v1``. Every module in this package is found by itself.

To add a resource, add a module here with a ``router`` that carries its own prefix and tags::

    router = APIRouter(prefix="/connections", tags=["connections"])

    @router.get("")
    async def list_connections(session: SessionDep) -> list[ConnectionOut]: ...

Nothing else has to change. Every route is for admins only (``api.security``); what the login
page needs before a login is listed there in ``PUBLIC_API_PATHS``.
"""

import sys

from fastapi import APIRouter, Security

from filmarr.api.deps import api_key_scheme
from filmarr.discovery import submodules


def build_router() -> APIRouter:
    """The routers of all modules in this package, in the order of their names.

    The login is enforced for all of ``/api`` by ``api.security.AuthMiddleware``. The
    dependency only documents the API key in OpenAPI, so "Authorize" in ``/api/docs`` works
    for every route.
    """
    router = APIRouter(dependencies=[Security(api_key_scheme)])
    for module in submodules(sys.modules[__name__]):
        module_router = getattr(module, "router", None)
        if isinstance(module_router, APIRouter):
            router.include_router(module_router)
    return router
