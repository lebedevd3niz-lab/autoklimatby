"""Database-backed OTP lifecycle. Real SMS integration is intentionally unavailable."""

import hashlib
import hmac
import secrets
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import OTPChallenge, OTPRateLock, User
from apps.accounts.phones import normalize_by_mobile
from apps.integrations.sms.providers import SMSDeliveryError, get_provider


class OTPError(Exception):
    """Public callers should display a generic message, not account existence."""


class OTPRateLimited(OTPError):
    pass


class OTPInvalid(OTPError):
    pass


def _secret() -> bytes:
    if not settings.OTP_SECRET:
        raise ImproperlyConfigured("OTP_SECRET is required before OTP can be used.")
    return settings.OTP_SECRET.encode("utf-8")


def _digest(challenge_id, phone: str, code: str) -> str:
    message = f"{challenge_id}:{phone}:{code}".encode()
    return hmac.new(_secret(), message, hashlib.sha256).hexdigest()


def _ip_digest(ip_address: str) -> str:
    return hmac.new(_secret(), ip_address.encode(), hashlib.sha256).hexdigest()


def _lock_limits(phone: str, ip_digest: str) -> None:
    keys = sorted(["global", f"ip:{ip_digest}", f"phone:{phone}"])
    for key in keys:
        OTPRateLock.objects.get_or_create(key=key)
    list(OTPRateLock.objects.select_for_update().filter(key__in=keys).order_by("key"))


@transaction.atomic
def request_code(phone_input: str, ip_address: str) -> None:
    """Send a code without creating a User. Only configured non-public test SMS may be fake."""
    phone = normalize_by_mobile(phone_input)
    ip_digest = _ip_digest(ip_address)
    try:
        provider = get_provider()
    except SMSDeliveryError as exc:
        raise OTPError("Отправка SMS временно недоступна.") from exc
    now = timezone.now()
    _lock_limits(phone, ip_digest)

    sent = OTPChallenge.objects.filter(status=OTPChallenge.Status.SENT)
    latest = sent.filter(phone=phone).order_by("-sent_at").first()
    if latest and latest.sent_at > now - timedelta(seconds=settings.OTP_RESEND_SECONDS):
        raise OTPRateLimited("Повторная отправка пока недоступна.")
    if sent.filter(phone=phone, sent_at__gte=now - timedelta(hours=1)).count() >= (
        settings.OTP_MAX_SENDS_PER_HOUR
    ):
        raise OTPRateLimited("Лимит отправок временно исчерпан.")
    if sent.filter(ip_digest=ip_digest, sent_at__gte=now - timedelta(hours=1)).count() >= (
        settings.OTP_MAX_SENDS_PER_IP_HOUR
    ):
        raise OTPRateLimited("Лимит отправок временно исчерпан.")
    if sent.filter(sent_at__gte=now - timedelta(days=1)).count() >= settings.OTP_GLOBAL_DAILY_LIMIT:
        raise OTPRateLimited("Отправка временно недоступна.")

    code = f"{secrets.randbelow(1_000_000):06d}"
    challenge = OTPChallenge(
        phone=phone,
        ip_digest=ip_digest,
        created_at=now,
        expires_at=now + timedelta(seconds=settings.OTP_TTL_SECONDS),
    )
    challenge.code_digest = _digest(challenge.id, phone, code)
    challenge.save()
    try:
        provider.send_code(phone=phone, code=code, idempotency_key=str(challenge.id))
    except SMSDeliveryError:
        challenge.status = OTPChallenge.Status.FAILED
        challenge.save(update_fields=["status"])
        raise OTPError("Не удалось отправить код. Попробуйте позже.") from None

    OTPChallenge.objects.filter(
        phone=phone, status=OTPChallenge.Status.SENT, consumed_at__isnull=True
    ).update(consumed_at=now)
    challenge.status = OTPChallenge.Status.SENT
    challenge.sent_at = now
    challenge.save(update_fields=["status", "sent_at"])


def verify_code(phone_input: str, code: str) -> User:
    """Raise only after the transaction commits failed-attempt counters."""
    phone = normalize_by_mobile(phone_input)
    user = _verify_once(phone, code)
    if user is None:
        raise OTPInvalid("Неверный или истёкший код.")
    return user


@transaction.atomic
def _verify_once(phone: str, code: str) -> User | None:
    now = timezone.now()
    challenge = (
        OTPChallenge.objects.select_for_update()
        .filter(phone=phone, status=OTPChallenge.Status.SENT, consumed_at__isnull=True)
        .order_by("-sent_at")
        .first()
    )
    if (
        not challenge
        or challenge.expires_at <= now
        or challenge.attempts >= settings.OTP_MAX_ATTEMPTS
        or len(code) != 6
        or not code.isascii()
        or not code.isdigit()
    ):
        return None
    if not hmac.compare_digest(challenge.code_digest, _digest(challenge.id, phone, code)):
        challenge.attempts += 1
        challenge.save(update_fields=["attempts"])
        return None

    challenge.consumed_at = now
    challenge.save(update_fields=["consumed_at"])
    user = User.objects.filter(phone=phone).first()
    if user and (user.is_staff or not user.is_active):
        return None
    if user is None:
        user = User.objects.create_user(phone=phone)
    return user
