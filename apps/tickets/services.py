"""Ticket rules live outside HTTP views and admin actions."""

from datetime import timedelta

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from .models import Ticket, TicketMessage


def can_manage_tickets(user) -> bool:
    return bool(
        user.is_authenticated
        and user.is_active
        and user.is_staff
        and (user.is_superuser or user.groups.filter(name__in=["OWNER", "MANAGER"]).exists())
    )


def _validate_body(body: str) -> str:
    body = body.strip()
    if not body or len(body) > 4000:
        raise ValidationError("Сообщение должно содержать от 1 до 4000 символов.")
    return body


@transaction.atomic
def create_ticket(*, customer, subject: str, body: str, product=None) -> Ticket:
    if not customer.is_authenticated or not customer.is_active or customer.is_staff:
        raise PermissionDenied("Создавать обращения могут только клиенты.")
    subject = subject.strip()
    if not subject or len(subject) > 200:
        raise ValidationError("Тема должна содержать от 1 до 200 символов.")
    body = _validate_body(body)
    recent = Ticket.objects.filter(
        customer=customer, created_at__gte=timezone.now() - timedelta(hours=1)
    ).count()
    if recent >= 5:
        raise ValidationError("Лимит новых обращений временно исчерпан.")
    ticket = Ticket.objects.create(customer=customer, subject=subject, product=product)
    TicketMessage.objects.create(ticket=ticket, sender=customer, body=body)
    return ticket


@transaction.atomic
def reply_to_ticket(*, ticket_id: int, actor, body: str) -> TicketMessage:
    ticket = Ticket.objects.select_for_update().get(pk=ticket_id)
    if not actor.is_authenticated or not actor.is_active:
        raise PermissionDenied("Требуется вход.")
    staff = can_manage_tickets(actor)
    if not staff and actor.pk != ticket.customer_id:
        raise PermissionDenied("Нет доступа к этому обращению.")
    if ticket.status == Ticket.Status.CLOSED and not staff:
        raise ValidationError("Закрытое обращение доступно только для просмотра.")
    message = TicketMessage.objects.create(ticket=ticket, sender=actor, body=_validate_body(body))
    ticket.status = Ticket.Status.WAITING_CUSTOMER if staff else Ticket.Status.IN_PROGRESS
    ticket.closed_at = None
    ticket.save(update_fields=["status", "closed_at", "updated_at"])
    return message


@transaction.atomic
def set_ticket_status(*, ticket_id: int, actor, status: str) -> Ticket:
    if not can_manage_tickets(actor):
        raise PermissionDenied("Только сотрудник может менять статус.")
    if status not in Ticket.Status.values:
        raise ValidationError("Неизвестный статус обращения.")
    ticket = Ticket.objects.select_for_update().get(pk=ticket_id)
    ticket.status = status
    ticket.closed_at = timezone.now() if status == Ticket.Status.CLOSED else None
    ticket.save(update_fields=["status", "closed_at", "updated_at"])
    return ticket
