"""Replaceable SMS gateway interface. No undocumented provider API calls."""

from typing import Protocol

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


class SMSDeliveryError(Exception):
    pass


class SMSProvider(Protocol):
    def send_code(self, *, phone: str, code: str, idempotency_key: str) -> None: ...


class FakeSMSProvider:
    """In-memory delivery capture for automated tests only."""

    sent: list[tuple[str, str, str]] = []
    should_fail = False

    def send_code(self, *, phone: str, code: str, idempotency_key: str) -> None:
        if self.should_fail:
            raise SMSDeliveryError("test failure")
        self.sent.append((phone, code, idempotency_key))


def get_provider() -> SMSProvider:
    if settings.SMS_BACKEND == "fake":
        if not settings.TESTING:
            raise ImproperlyConfigured("Fake SMS is allowed only in automated tests.")
        return FakeSMSProvider()
    if settings.SMS_BACKEND == "disabled":
        raise SMSDeliveryError("SMS provider is not configured.")
    raise ImproperlyConfigured(
        "Unknown SMS_BACKEND. Real provider integration needs verified API docs."
    )
