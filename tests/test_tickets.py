from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.test import TestCase

from apps.accounts.models import User
from apps.tickets.models import Ticket
from apps.tickets.services import create_ticket, reply_to_ticket, set_ticket_status


class TicketServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("bootstrap_roles", verbosity=0)
        cls.customer = User.objects.create_user("+375291234567")
        cls.other = User.objects.create_user("+375331234567")
        cls.manager = User.objects.create_user(
            "+375441234567", "strong-unique-password", is_staff=True
        )
        cls.manager.groups.add(Group.objects.get(name="MANAGER"))

    def test_customer_creates_ticket_and_manager_replies(self):
        ticket = create_ticket(customer=self.customer, subject="Помощь", body="Нужна консультация")
        self.assertRegex(ticket.number, r"^AK-\d{6,}$")
        self.assertEqual(ticket.messages.count(), 1)
        reply_to_ticket(ticket_id=ticket.pk, actor=self.manager, body="Уточните модель автомобиля")
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, Ticket.Status.WAITING_CUSTOMER)
        self.assertEqual(ticket.messages.count(), 2)

    def test_other_customer_cannot_read_or_reply_through_service(self):
        ticket = create_ticket(customer=self.customer, subject="Вопрос", body="Здравствуйте")
        with self.assertRaises(PermissionDenied):
            reply_to_ticket(ticket_id=ticket.pk, actor=self.other, body="Чужой ответ")
        self.assertEqual(ticket.messages.count(), 1)

    def test_closed_ticket_cannot_be_replied_to_by_customer(self):
        ticket = create_ticket(customer=self.customer, subject="Вопрос", body="Здравствуйте")
        set_ticket_status(ticket_id=ticket.pk, actor=self.manager, status=Ticket.Status.CLOSED)
        with self.assertRaises(ValidationError):
            reply_to_ticket(ticket_id=ticket.pk, actor=self.customer, body="Ещё вопрос")

    def test_unprivileged_staff_cannot_manage_ticket(self):
        ticket = create_ticket(customer=self.customer, subject="Вопрос", body="Здравствуйте")
        unprivileged = User.objects.create_user(
            "+375291234568", "strong-unique-password", is_staff=True
        )
        with self.assertRaises(PermissionDenied):
            set_ticket_status(ticket_id=ticket.pk, actor=unprivileged, status=Ticket.Status.CLOSED)
