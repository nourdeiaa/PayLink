"""Console-backed SMS, email and push providers.

The console providers keep the project self-contained; production gateways can be
registered through set_provider without changing notification orchestration.
"""

import logging
from typing import Protocol

log = logging.getLogger("paylink.notifications")


class Provider(Protocol):
    def send(self, to: str, message: str) -> None: ...


class ConsoleProvider:
    def __init__(self, channel: str):
        self.channel = channel

    def send(self, to: str, message: str) -> None:
        log.info("[%s to %s] %s", self.channel, to, message)


_providers: dict[str, Provider] = {
    "SMS": ConsoleProvider("SMS"),
    "EMAIL": ConsoleProvider("EMAIL"),
    "PUSH": ConsoleProvider("PUSH"),
}


def get_provider(channel: str) -> Provider:
    try:
        return _providers[channel]
    except KeyError:
        raise ValueError(f"Unsupported notification channel: {channel}") from None


def set_provider(channel: str, provider: Provider) -> None:
    if channel not in {"SMS", "EMAIL", "PUSH"}:
        raise ValueError(f"Unsupported notification channel: {channel}")
    _providers[channel] = provider


def reset_providers() -> None:
    _providers.update({
        "SMS": ConsoleProvider("SMS"),
        "EMAIL": ConsoleProvider("EMAIL"),
        "PUSH": ConsoleProvider("PUSH"),
    })
