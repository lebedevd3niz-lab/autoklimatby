from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import OTPChallenge, User
from apps.catalog.models import Category, Product
from apps.integrations.sms.providers import FakeSMSProvider
from apps.tickets.models import Ticket, TicketMessage
from apps.tickets.services import create_ticket


class AccountFlowTests(TestCase):
    phone = "+375291234567"

    def setUp(self):
        FakeSMSProvider.sent = []

    def test_login_creates_customer_only_after_correct_one_time_code(self):
        response = self.client.post(reverse("accounts:login"), {"phone": self.phone})
        self.assertRedirects(response, reverse("accounts:verify"))
        self.assertFalse(User.objects.filter(phone=self.phone).exists())
        code = FakeSMSProvider.sent[-1][1]
        response = self.client.post(
            reverse("accounts:verify"), {"code": "000000" if code != "000000" else "111111"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(OTPChallenge.objects.get(phone=self.phone).attempts, 1)
        response = self.client.post(reverse("accounts:verify"), {"code": code})
        self.assertRedirects(response, reverse("accounts:cabinet"))
        self.assertContains(self.client.get(reverse("accounts:cabinet")), self.phone)
        self.client.post(reverse("accounts:logout"))
        self.assertRedirects(
            self.client.get(reverse("accounts:cabinet")),
            reverse("accounts:login") + "?next=/account/",
        )
        self.assertRedirects(self.client.get(reverse("accounts:verify")), reverse("accounts:login"))

    def test_staff_cannot_log_in_with_sms(self):
        User.objects.create_superuser(self.phone, "strong-unique-password")
        self.client.post(reverse("accounts:login"), {"phone": self.phone})
        response = self.client.post(
            reverse("accounts:verify"), {"code": FakeSMSProvider.sent[-1][1]}
        )
        self.assertContains(response, "Неверный или истёкший код")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_returns_to_question_page_but_rejects_external_redirect(self):
        target = reverse("tickets:new")
        self.client.get(reverse("accounts:login") + f"?next={target}")
        self.client.post(reverse("accounts:login"), {"phone": self.phone})
        response = self.client.post(
            reverse("accounts:verify"), {"code": FakeSMSProvider.sent[-1][1]}
        )
        self.assertRedirects(response, target)
        self.client.post(reverse("accounts:logout"))
        self.client.get(reverse("accounts:login") + "?next=//evil.example")
        self.assertNotIn("otp_next", self.client.session)

    @override_settings(SMS_BACKEND="disabled")
    def test_disabled_sms_does_not_claim_to_send_code(self):
        response = self.client.post(reverse("accounts:login"), {"phone": self.phone})
        self.assertContains(response, "пока недоступен")
        self.assertFalse(FakeSMSProvider.sent)
        self.assertFalse(OTPChallenge.objects.exists())

    @override_settings(SMS_BACKEND="disabled")
    def test_owner_can_enter_admin_with_password_when_sms_is_disabled(self):
        password = "strong-unique-password"
        User.objects.create_superuser(self.phone, password)
        client = Client(enforce_csrf_checks=True)
        login_url = reverse("admin:login")
        self.assertEqual(client.get(login_url).status_code, 200)
        response = client.post(
            login_url,
            {"username": self.phone, "password": password},
            HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
        )
        self.assertRedirects(response, reverse("admin:index"))
        self.assertEqual(client.get(reverse("admin:index")).status_code, 200)
        self.assertFalse(FakeSMSProvider.sent)


class TicketFlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("bootstrap_roles", verbosity=0)
        cls.customer = User.objects.create_user("+375291234567")
        cls.other = User.objects.create_user("+375331234567")
        cls.manager = User.objects.create_user(
            "+375441234567", "strong-unique-password", is_staff=True
        )
        cls.manager.groups.add(Group.objects.get(name="MANAGER"))
        cls.category = Category.objects.create(name="Отопители", slug="otopiteli")
        cls.product = Product.objects.create(
            sku="TEST-1",
            name="Тестовый отопитель",
            slug="test-heater",
            category=cls.category,
            status=Product.Status.PUBLISHED,
        )

    def test_customer_creates_ticket_manager_replies_and_customer_sees_reply(self):
        self.client.force_login(self.customer)
        url = reverse("tickets:new") + f"?product={self.product.pk}"
        response = self.client.post(url, {"subject": "Установка", "body": "Нужна консультация"})
        ticket = Ticket.objects.get(customer=self.customer)
        self.assertRedirects(response, reverse("tickets:detail", args=[ticket.public_id]))
        self.assertEqual(ticket.product, self.product)
        self.assertContains(
            self.client.get(reverse("tickets:detail", args=[ticket.public_id])),
            "Нужна консультация",
        )

        self.client.force_login(self.manager)
        response = self.client.post(
            reverse("admin:tickets_ticket_reply", args=[ticket.pk]),
            {"body": "Уточните автомобиль"},
        )
        self.assertRedirects(response, reverse("admin:tickets_ticket_change", args=[ticket.pk]))
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, Ticket.Status.WAITING_CUSTOMER)
        self.client.force_login(self.customer)
        detail = self.client.get(reverse("tickets:detail", args=[ticket.public_id]))
        self.assertContains(detail, "Уточните автомобиль")
        self.assertTrue(TicketMessage.objects.get(sender=self.manager).customer_read_at)
        response = self.client.post(
            reverse("tickets:detail", args=[ticket.public_id]), {"body": "Модель X"}
        )
        self.assertRedirects(response, reverse("tickets:detail", args=[ticket.public_id]))
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, Ticket.Status.IN_PROGRESS)

    def test_foreign_ticket_is_hidden_and_cannot_be_replied_to(self):
        ticket = create_ticket(customer=self.other, subject="Секрет", body="Чужие данные")
        self.client.force_login(self.customer)
        url = reverse("tickets:detail", args=[ticket.public_id])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {"body": "Попытка"}).status_code, 404)
        self.assertNotContains(self.client.get(reverse("tickets:list")), "Чужие данные")
        self.assertEqual(ticket.messages.count(), 1)

    def test_unprivileged_staff_cannot_use_ticket_admin_actions(self):
        ticket = create_ticket(customer=self.customer, subject="Вопрос", body="Текст")
        staff = User.objects.create_user("+375291234568", "strong-unique-password", is_staff=True)
        self.client.force_login(staff)
        self.assertEqual(
            self.client.get(reverse("admin:tickets_ticket_reply", args=[ticket.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                reverse("admin:tickets_ticket_status", args=[ticket.pk]), {"status": "closed"}
            ).status_code,
            404,
        )

    def test_manager_closes_ticket_and_customer_cannot_reply(self):
        ticket = create_ticket(customer=self.customer, subject="Вопрос", body="Текст")
        self.client.force_login(self.manager)
        response = self.client.post(
            reverse("admin:tickets_ticket_status", args=[ticket.pk]), {"status": "closed"}
        )
        self.assertRedirects(response, reverse("admin:tickets_ticket_change", args=[ticket.pk]))
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, Ticket.Status.CLOSED)
        self.client.force_login(self.customer)
        response = self.client.post(
            reverse("tickets:detail", args=[ticket.public_id]), {"body": "Ещё вопрос"}
        )
        self.assertEqual(response.status_code, 405)
        self.assertEqual(ticket.messages.count(), 1)

    def test_ticket_creation_limit_returns_form_error(self):
        for index in range(5):
            create_ticket(customer=self.customer, subject=f"Тема {index}", body="Текст")
        self.client.force_login(self.customer)
        response = self.client.post(reverse("tickets:new"), {"subject": "Ещё", "body": "Текст"})
        self.assertContains(response, "Лимит новых обращений")
        self.assertEqual(Ticket.objects.filter(customer=self.customer).count(), 5)

    def test_unpublished_product_cannot_be_attached(self):
        self.product.status = Product.Status.DRAFT
        self.product.save()
        self.client.force_login(self.customer)
        self.assertEqual(
            self.client.get(reverse("tickets:new") + f"?product={self.product.pk}").status_code, 404
        )
        self.assertEqual(
            self.client.get(reverse("tickets:new") + "?product=invalid").status_code, 404
        )

    def test_customer_text_is_escaped(self):
        self.client.force_login(self.customer)
        self.client.post(
            reverse("tickets:new"), {"subject": "<script>alert(1)</script>", "body": "<b>hi</b>"}
        )
        ticket = Ticket.objects.get(customer=self.customer)
        content = self.client.get(
            reverse("tickets:detail", args=[ticket.public_id])
        ).content.decode()
        self.assertNotIn("<script>", content)
        self.assertNotIn("<b>hi</b>", content)

    def test_csrf_required_for_ticket_and_admin_reply(self):
        ticket = create_ticket(customer=self.customer, subject="Вопрос", body="Текст")
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.customer)
        self.assertEqual(
            csrf_client.post(reverse("tickets:new"), {"subject": "X", "body": "Y"}).status_code, 403
        )
        csrf_client.force_login(self.manager)
        self.assertEqual(
            csrf_client.post(
                reverse("admin:tickets_ticket_reply", args=[ticket.pk]), {"body": "X"}
            ).status_code,
            403,
        )
