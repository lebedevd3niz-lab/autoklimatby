import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class Ticket(models.Model):
    class Status(models.TextChoices):
        NEW = "new", "Новое"
        IN_PROGRESS = "in_progress", "В работе"
        WAITING_CUSTOMER = "waiting_customer", "Ожидает ответа клиента"
        CLOSED = "closed", "Закрыто"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="tickets"
    )
    subject = models.CharField("Тема", max_length=200)
    product = models.ForeignKey(
        "catalog.Product", on_delete=models.PROTECT, null=True, blank=True, related_name="tickets"
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.NEW)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-updated_at"]
        indexes = [models.Index(fields=["customer", "status"])]
        verbose_name = "Обращение"
        verbose_name_plural = "Обращения"

    @property
    def number(self) -> str:
        return f"AK-{self.pk:06d}" if self.pk else "AK-НОВОЕ"

    def close(self):
        self.status = self.Status.CLOSED
        self.closed_at = timezone.now()
        self.save(update_fields=["status", "closed_at", "updated_at"])

    def __str__(self):
        return f"{self.number} · {self.subject}"


class TicketMessage(models.Model):
    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    body = models.TextField("Сообщение", max_length=4000)
    created_at = models.DateTimeField(auto_now_add=True)
    customer_read_at = models.DateTimeField(null=True, blank=True)
    staff_read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at", "pk"]
        verbose_name = "Сообщение"
        verbose_name_plural = "Сообщения"

    def clean(self):
        if not self.body.strip():
            raise ValidationError({"body": "Введите текст сообщения."})
        if self.ticket_id and self.sender_id:
            if not self.sender.is_staff and self.sender_id != self.ticket.customer_id:
                raise ValidationError({"sender": "Отправитель не связан с обращением."})

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.ticket.number} · {self.sender}"
