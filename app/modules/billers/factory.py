"""Factory pattern: build the right adapter for a biller code.

Adding a biller = one new adapter file + one line in REGISTRY + a row in the catalog.
Nothing in payments, wallet, fees or notifications changes (NFR-4, hard case #8).
"""

from collections.abc import Callable

from app.config import settings
from app.core.errors import ValidationFailed
from app.modules.billers import electroco
from app.modules.billers.aquaco import AquaCoAdapter
from app.modules.billers.base import BillerAdapter
from app.modules.billers.topupnet import TopUpNetAdapter

Builder = Callable[[float], BillerAdapter]

REGISTRY: dict[str, Builder] = {
    "ELECTROCO": electroco.build,
    "AQUACO": lambda timeout: AquaCoAdapter(settings.aquaco_url, timeout),
    "TOPUPNET": lambda timeout: TopUpNetAdapter(settings.topupnet_url, timeout),
}


def register(code: str, builder: Builder) -> None:
    REGISTRY[code.upper()] = builder


def create(biller_code: str, timeout: float) -> BillerAdapter:
    try:
        return REGISTRY[biller_code.upper()](timeout)
    except KeyError:
        raise ValidationFailed(f"No integration exists for biller '{biller_code}'") from None
