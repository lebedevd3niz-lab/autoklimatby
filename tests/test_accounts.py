from datetime import timedelta

from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import OTPChallenge, User
from apps.accounts.phones import normalize_by_mobile
from apps.accounts.services.otp import (
    OTPError,
    OTPInvalid,
    OTPRateLimited,
    request_code,
    verify_code,
)
from apps.integrations.sms.providers import FakeSMSProvider


class PhoneTests(TestCase):
    def test_mobile_normalization_and_unique_phone(self):
        self.assertEqual(normalize_by_mobile("8 029 123-45-67"), "+375291234567")
        User.objects.create_user("+375291234567")
        with self.assertRaises(ValidationError):
            User.objects.create_user("8 029 123-45-67")

    def test_non_mobile_and_non_belarus_number_rejected(self):
        for value in ("+375171234567", "+14155552671", "not a phone"):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                normalize_by_mobile(value)


class OTPTests(TestCase):
    phone = "+375291234567"

    def setUp(self):
        FakeSMSProvider.sent = []
        FakeSMSProvider.should_fail = False

    def tearDown(self):
        FakeSMSProvider.should_fail = False

    def send(self):
        request_code(self.phone, "127.0.0.1")
        return FakeSMSProvider.sent[-1][1]

    def test_account_created_only_after_valid_code_and_code_is_one_time(self):
        code = self.send()
        self.assertFalse(User.objects.filter(phone=self.phone).exists())
        challenge = OTPChallenge.objects.get(phone=self.phone)
        self.assertNotEqual(challenge.code_digest, code)
        user = verify_code(self.phone, code)
        self.assertEqual(user.phone, self.phone)
        self.assertFalse(user.has_usable_password())
        with self.assertRaises(OTPInvalid):
            verify_code(self.phone, code)

    def test_wrong_code_attempts_are_persisted_and_limited(self):
        code = self.send()
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(5):
            with self.assertRaises(OTPInvalid):
                verify_code(self.phone, wrong)
        self.assertEqual(OTPChallenge.objects.get(phone=self.phone).attempts, 5)
        with self.assertRaises(OTPInvalid):
            verify_code(self.phone, code)

    def test_expired_code_rejected(self):
        code = self.send()
        OTPChallenge.objects.filter(phone=self.phone).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        with self.assertRaises(OTPInvalid):
            verify_code(self.phone, code)

    @override_settings(OTP_RESEND_SECONDS=0)
    def test_resend_invalidates_previous_code(self):
        old = self.send()
        new = self.send()
        self.assertEqual(OTPChallenge.objects.filter(phone=self.phone).count(), 2)
        with self.assertRaises(OTPInvalid):
            verify_code(self.phone, old)
        self.assertEqual(verify_code(self.phone, new).phone, self.phone)

    @override_settings(OTP_RESEND_SECONDS=0, OTP_MAX_SENDS_PER_HOUR=1)
    def test_hourly_limit(self):
        self.send()
        with self.assertRaises(OTPRateLimited):
            self.send()
        self.assertEqual(len(FakeSMSProvider.sent), 1)

    def test_provider_failure_never_creates_account(self):
        FakeSMSProvider.should_fail = True
        with self.assertRaises(OTPError):
            self.send()
        self.assertFalse(User.objects.filter(phone=self.phone).exists())

    def test_sms_does_not_log_in_staff(self):
        staff = User.objects.create_superuser(self.phone, "strong-unique-password")
        code = self.send()
        with self.assertRaises(OTPInvalid):
            verify_code(self.phone, code)
        self.assertEqual(User.objects.filter(phone=self.phone).count(), 1)
        self.assertTrue(staff.is_superuser)


class RoleTests(TestCase):
    @override_settings(SMS_BACKEND="disabled")
    def test_owner_can_enter_admin_directly_without_sms(self):
        phone = "+375291234567"
        password = "strong-unique-password"
        User.objects.create_superuser(phone, password)
        client = Client(enforce_csrf_checks=True)
        login_url = reverse("admin:login")
        self.assertEqual(client.get(login_url).status_code, 200)
        response = client.post(
            login_url,
            {"username": phone, "password": password},
            HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
        )
        self.assertRedirects(response, reverse("admin:index"))
        self.assertEqual(client.get(reverse("admin:index")).status_code, 200)

    def test_manager_has_no_user_permission_or_admin_access_to_user(self):
        call_command("bootstrap_roles", verbosity=0)
        call_command("bootstrap_roles", verbosity=0)
        manager = User.objects.create_user("+375291234567", "strong-unique-password", is_staff=True)
        manager.groups.add(Group.objects.get(name="MANAGER"))
        self.assertTrue(manager.has_perm("catalog.change_product"))
        self.assertFalse(manager.has_perm("accounts.change_user"))
        self.client.force_login(manager)
        response = self.client.get(f"/admin/accounts/user/{manager.pk}/change/")
        self.assertEqual(response.status_code, 403)

    def test_customer_cannot_open_admin(self):
        customer = User.objects.create_user("+375291234567")
        self.client.force_login(customer)
        response = self.client.get("/admin/")
        self.assertEqual(response.status_code, 302)
