import uuid

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from .phones import normalize_by_mobile


class UserManager(BaseUserManager):
    def create_user(self, phone: str, password: str | None = None, **extra_fields):
        phone = normalize_by_mobile(phone)
        user = self.model(phone=phone, **extra_fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.full_clean()
        user.save(using=self._db)
        return user

    def create_superuser(self, phone: str, password: str, **extra_fields):
        if not password:
            raise ValueError("Укажите пароль владельца.")
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        if not extra_fields["is_staff"] or not extra_fields["is_superuser"]:
            raise ValueError("Владелец должен иметь права staff и superuser.")
        return self.create_user(phone, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    """Phone is the unique login name; staff also use a password."""

    phone = models.CharField("Телефон", max_length=16, unique=True)
    full_name = models.CharField("Имя", max_length=160, blank=True)
    is_staff = models.BooleanField("Сотрудник", default=False)
    is_active = models.BooleanField("Активен", default=True)
    date_joined = models.DateTimeField("Создан", default=timezone.now)

    objects = UserManager()
    USERNAME_FIELD = "phone"
    REQUIRED_FIELDS = []

    class Meta:
        verbose_name = "Пользователь"
        verbose_name_plural = "Пользователи"

    def clean(self):
        super().clean()
        self.phone = normalize_by_mobile(self.phone)

    def __str__(self):
        return self.full_name or self.phone


class OTPChallenge(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Отправляется"
        SENT = "sent", "Отправлено"
        FAILED = "failed", "Ошибка отправки"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    phone = models.CharField("Телефон", max_length=16, db_index=True)
    ip_digest = models.CharField("Отпечаток IP", max_length=64, db_index=True)
    code_digest = models.CharField("HMAC кода", max_length=64)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    sent_at = models.DateTimeField(null=True, blank=True, db_index=True)
    expires_at = models.DateTimeField(db_index=True)
    consumed_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)

    class Meta:
        indexes = [models.Index(fields=["phone", "sent_at"])]
        verbose_name = "Одноразовый код"
        verbose_name_plural = "Одноразовые коды"

    def clean(self):
        if self.expires_at <= self.created_at:
            raise ValidationError("Время окончания должно быть позже создания.")


class OTPRateLock(models.Model):
    """Persistent rows serialized with SELECT FOR UPDATE during SMS limit checks."""

    key = models.CharField(max_length=110, primary_key=True)

    class Meta:
        verbose_name = "Блокировка лимита SMS"
        verbose_name_plural = "Блокировки лимитов SMS"
