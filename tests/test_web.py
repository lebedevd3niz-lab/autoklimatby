from decimal import Decimal

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import User
from apps.catalog.models import Category, Product


class CommercialProposalTests(SimpleTestCase):
    def test_proposal_shows_official_rate_and_three_converted_prices(self):
        response = self.client.get(reverse("web:commercial_proposal"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Коммерческое предложение")
        self.assertContains(response, "(Заказ-наряд)")
        self.assertEqual(
            [(package["usd"], package["byn"]) for package in response.context["packages"]],
            [(890, "2 700,08"), (1190, "3 610,22"), (1590, "4 823,74")],
        )
        self.assertContains(response, "08.12.2026")
        self.assertContains(response, "1 USD = 3,0338 BYN")
        self.assertContains(response, 'aria-current="page"')

    @override_settings(PUBLIC_INDEXING_ENABLED=True)
    def test_proposal_is_not_indexed_even_if_public_site_is_indexed(self):
        response = self.client.get(reverse("web:commercial_proposal"))
        self.assertContains(response, '<meta name="robots" content="noindex, nofollow, noarchive">')
        self.assertEqual(response["X-Robots-Tag"], "noindex, nofollow, noarchive")


class PublicCatalogTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.parent = Category.objects.create(name="Отопители", slug="heaters")
        cls.child = Category.objects.create(name="Дизельные", slug="diesel", parent=cls.parent)
        cls.other = Category.objects.create(name="Кондиционеры", slug="ac")
        cls.visible = Product.objects.create(
            sku="ABC-001",
            name="Воздушный отопитель",
            slug="air-heater",
            category=cls.child,
            brand="ТестБренд",
            price=Decimal("250.00"),
            stock_quantity=3,
            status=Product.Status.PUBLISHED,
            is_featured=True,
        )
        cls.out_of_stock = Product.objects.create(
            sku="ABC-002",
            name="Жидкостный отопитель",
            slug="liquid-heater",
            category=cls.child,
            price=Decimal("400.00"),
            stock_quantity=0,
            status=Product.Status.PUBLISHED,
        )
        cls.archived = Product.objects.create(
            sku="ABC-003",
            name="Архивный товар",
            slug="old-heater",
            category=cls.child,
            brand="СкрытыйБренд",
            status=Product.Status.ARCHIVED,
        )
        cls.draft = Product.objects.create(
            sku="ABC-004",
            name="Черновик товара",
            slug="draft-heater",
            category=cls.other,
        )

    def test_home_and_catalog_show_only_published_items(self):
        home = self.client.get(reverse("web:home"))
        catalog = self.client.get(reverse("web:catalog"))
        self.assertContains(home, self.visible.name)
        self.assertContains(catalog, self.visible.name)
        self.assertContains(catalog, self.out_of_stock.name)
        for item in (self.archived, self.draft):
            self.assertNotContains(catalog, item.name)
            self.assertEqual(
                self.client.get(reverse("web:product", args=[item.slug])).status_code, 404
            )

    def test_category_includes_descendants_and_hides_inactive_ancestor(self):
        response = self.client.get(reverse("web:category", args=[self.parent.slug]))
        self.assertContains(response, self.visible.name)
        self.parent.is_active = False
        self.parent.save()
        self.assertEqual(
            self.client.get(reverse("web:category", args=[self.child.slug])).status_code, 404
        )
        self.assertNotContains(self.client.get(reverse("web:catalog")), self.visible.name)

    def test_unicode_slug_is_reachable(self):
        category = Category.objects.create(name="Запчасти", slug="запчасти")
        path = reverse("web:category", args=[category.slug])
        self.assertEqual(self.client.get(path).status_code, 200)

    def test_search_brand_price_stock_and_url_filters(self):
        path = reverse("web:catalog")
        self.assertEqual(self.client.get(path, {"q": "ABC-001"}).context["page"].paginator.count, 1)
        self.assertEqual(
            self.client.get(path, {"q": "ТестБренд"}).context["page"].paginator.count, 1
        )
        self.assertEqual(
            self.client.get(path, {"brand": "ТестБренд"}).context["page"].paginator.count, 1
        )
        self.assertEqual(
            self.client.get(path, {"price_max": "300"}).context["page"].paginator.count, 1
        )
        self.assertEqual(
            self.client.get(path, {"in_stock": "1"}).context["page"].paginator.count, 1
        )
        response = self.client.get(path, {"q": "отопитель", "page": "2"})
        self.assertIn("q=%D0%BE", response.context["query_prefix"])
        self.assertNotIn("page=", response.context["query_prefix"])

    def test_pagination_and_ordering(self):
        for index in range(13):
            Product.objects.create(
                sku=f"EXTRA-{index:02d}",
                slug=f"extra-{index}",
                name=f"Товар {index:02d}",
                category=self.other,
                status=Product.Status.PUBLISHED,
                price=Decimal(index + 1),
            )
        response = self.client.get(reverse("web:catalog"), {"sort": "price_asc"})
        self.assertEqual(len(response.context["page"].object_list), 12)
        self.assertEqual(response.context["page"].paginator.num_pages, 2)
        self.assertEqual(response.context["page"].object_list[0].name, "Товар 00")
        page_two = self.client.get(reverse("web:catalog"), {"page": "2"})
        self.assertEqual(len(page_two.context["page"].object_list), 3)

    def test_public_pages_and_noindex(self):
        for name in (
            "services",
            "about",
            "contacts",
            "privacy",
            "categories",
            "brands",
            "equipment_quiz",
        ):
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(f"web:{name}")).status_code, 200)
        self.assertContains(self.client.get(reverse("web:brands")), "ТестБренд")
        self.assertNotContains(self.client.get(reverse("web:brands")), "СкрытыйБренд")
        response = self.client.get(reverse("web:home"))
        self.assertIn("noindex", response["X-Robots-Tag"])
        self.assertContains(response, 'rel="canonical"')
        self.assertContains(self.client.get(reverse("web:robots")), "Disallow: /")
        self.assertEqual(self.client.get(reverse("web:sitemap")).status_code, 404)
        missing = self.client.get("/no-such-page/")
        self.assertEqual(missing.status_code, 404)
        self.assertContains(missing, "Страница не найдена", status_code=404)

    def test_quiz_requires_eight_answers_and_suggests_published_category(self):
        category = Category.objects.create(name="Воздушные отопители", slug="avtonomnye-otopiteli")
        product = Product.objects.create(
            sku="QUIZ-001",
            name="Воздушный отопитель 12В",
            slug="quiz-air-heater",
            category=category,
            status=Product.Status.PUBLISHED,
        )
        path = reverse("web:equipment_quiz")
        self.assertEqual(len(self.client.get(path).context["form"].fields), 8)
        incomplete = self.client.get(path, {"purpose": "cabin_heat"})
        self.assertNotIn("recommendation", incomplete.context)
        response = self.client.get(
            path,
            {
                "purpose": "cabin_heat",
                "vehicle": "car",
                "power": "12v",
                "engine_off": "yes",
                "use_case": "parking",
                "system": "no",
                "priority": "comfort",
                "installation": "yes",
            },
        )
        self.assertEqual(response.context["recommendation"]["title"], "Автономный отопитель")
        self.assertIn(product, response.context["recommendation"]["products"])
        self.assertIn("12V", " ".join(response.context["recommendation"]["notes"]))

    def test_curated_import_is_create_only_and_services_are_admin_managed(self):
        call_command("import_yandex_catalog")
        self.assertFalse(Product.objects.filter(sku="YDX-AIRPRO").exists())
        call_command("import_yandex_catalog", apply=True)
        self.assertEqual(Product.objects.filter(sku__startswith="YDX-").count(), 17)
        self.assertEqual(
            Product.objects.filter(sku__startswith="YDX-", price__isnull=True).count(), 17
        )
        service_page = self.client.get(reverse("web:services"))
        self.assertContains(service_page, "Дезинфекция автокондиционеров")
        product = Product.objects.get(sku="YDX-AIRPRO")
        product.name = "Название из Admin"
        product.save()
        call_command("import_yandex_catalog", apply=True)
        product.refresh_from_db()
        self.assertEqual(product.name, "Название из Admin")
        self.assertEqual(Product.objects.filter(sku__startswith="YDX-").count(), 17)

    def test_curated_import_in_admin_requires_staff_and_post(self):
        path = reverse("admin:catalog_product_import_yandex")
        self.assertEqual(self.client.get(path).status_code, 302)
        staff = User.objects.create_superuser("+375291234599", "local-test-password")
        self.client.force_login(staff)
        self.assertContains(self.client.get(path), "Добавить 17 позиций")
        self.assertFalse(Product.objects.filter(sku="YDX-AIRPRO").exists())
        self.assertEqual(self.client.post(path).status_code, 302)
        self.assertTrue(Product.objects.filter(sku="YDX-AIRPRO").exists())
        self.assertContains(self.client.get(path), "Добавить 0 позиций")

    @override_settings(PUBLIC_INDEXING_ENABLED=True)
    def test_sitemap_includes_only_public_content(self):
        response = self.client.get(reverse("web:sitemap"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "/product/air-heater/")
        self.assertNotContains(response, "/product/old-heater/")
        self.assertContains(self.client.get(reverse("web:robots")), "Sitemap:")
