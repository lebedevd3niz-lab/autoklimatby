from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User
from apps.catalog.models import Category, Product


class AdminGuideTests(TestCase):
    def test_staff_only_guide_and_login_hint(self):
        guide_url = reverse("admin_guide")
        response = self.client.get(guide_url)
        self.assertRedirects(
            response,
            f"{reverse('admin:login')}?next={guide_url}",
            fetch_redirect_response=False,
        )
        self.assertContains(self.client.get(reverse("admin:login")), "Пошаговая помощь")

        user = User.objects.create_superuser("+375291234599", "local-test-password")
        self.client.force_login(user)
        response = self.client.get(guide_url)
        self.assertEqual(response.status_code, 200)
        for text in (
            "Первый товар: от входа до публикации",
            "Сохраните копию каталога",
            "Сначала проверьте, потом примените",
            "Услуги и готовые позиции",
        ):
            self.assertContains(response, text)
        self.assertContains(response, reverse("admin:catalog_product_export_excel"))
        self.assertContains(
            self.client.get(reverse("admin:catalog_product_add")),
            "Сначала сохраните товар как черновик",
        )
        self.assertContains(
            self.client.get(reverse("admin:catalog_category_add")),
            "Смотрите шаг 2 инструкции",
        )
        self.assertFalse(Category.objects.exists())
        self.assertFalse(Product.objects.exists())
