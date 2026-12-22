"""What Filmarr and AudioARR share: settings entered once, and what a person watched or heard."""

from filmarr.core.companion.taste import Audiobooks, Entry, Offer
from filmarr.core.companion.taste import lines as taste_lines
from filmarr.core.companion.taste import offer as offer_taste
from filmarr.core.companion.transfer import (
    GROUPS,
    Applied,
    Group,
    Row,
    Shared,
    Status,
    TransferResult,
    apply,
    compare,
    offer,
)

__all__ = [
    "GROUPS",
    "Applied",
    "Audiobooks",
    "Entry",
    "Group",
    "Offer",
    "Row",
    "Shared",
    "Status",
    "TransferResult",
    "apply",
    "compare",
    "offer",
    "offer_taste",
    "taste_lines",
]
