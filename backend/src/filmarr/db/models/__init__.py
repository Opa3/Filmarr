"""ORM models, one module per area.

Every module in this package is imported together with the package. A new model file needs no
entry anywhere: Alembic's autogenerate, the migration tests and the application see its
tables by themselves (see ``filmarr.discovery``).

Import models from their own module (``from filmarr.db.models.jobs import Job``), never from
this package: it has no list of names to keep up to date.
"""

import sys

from filmarr.db.base import Base
from filmarr.discovery import submodules


def load_models() -> list[str]:
    """Import all model modules and return their names."""
    return [module.__name__ for module in submodules(sys.modules[__name__])]


load_models()

__all__ = ["Base", "load_models"]
