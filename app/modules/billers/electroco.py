"""Selects the ElectroCo API version. Switching versions never touches another module."""

from app.config import settings
from app.modules.billers.base import BillerAdapter
from app.modules.billers.electroco_v1 import ElectroCoV1Adapter
from app.modules.billers.electroco_v2 import ElectroCoV2Adapter


def build(timeout: float) -> BillerAdapter:
    adapter_cls = ElectroCoV2Adapter if settings.electroco_api_version == "v2" else ElectroCoV1Adapter
    return adapter_cls(settings.electroco_url, timeout)
