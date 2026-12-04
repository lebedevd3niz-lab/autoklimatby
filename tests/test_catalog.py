from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.catalog.models import Category, Product


class CatalogModelTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Отопители", slug="otopiteli")

    def product(self, **overrides):
        data = {
            "sku": "001-A",
            "name": "Тестовый отопитель",
            "slug": "test-otopitel",
            "category": self.category,
            "price": Decimal("123.45"),
            "stock_quantity": 0,
        }
        data.update(overrides)
        return Product.objects.create(**data)

    def test_product_keeps_text_sku_and_distinguishes_unknown_stock(self):
        product = self.product(stock_quantity=None)
        self.assertEqual(product.sku, "001-A")
        self.assertIsNone(product.stock_quantity)
        product.stock_quantity = 0
        product.save()
        self.assertEqual(Product.objects.get(pk=product.pk).stock_quantity, 0)

    def test_duplicate_sku_case_is_rejected(self):
        self.product()
        with self.assertRaises(ValidationError):
            self.product(sku="001-a", slug="another-product")

    def test_negative_price_and_stock_are_rejected(self):
        with self.assertRaises(ValidationError):
            self.product(price=Decimal("-1.00"))
        with self.assertRaises(ValidationError):
            self.product(stock_quantity=-1)

    def test_archive_timestamp_and_category_cycle(self):
        product = self.product(status=Product.Status.ARCHIVED)
        self.assertIsNotNone(product.archived_at)
        child = Category.objects.create(name="Жидкостные", slug="liquid", parent=self.category)
        self.category.parent = child
        with self.assertRaises(ValidationError):
            self.category.save()

    def test_category_with_products_cannot_be_deleted(self):
        from django.db.models import ProtectedError

        self.product()
        with self.assertRaises(ProtectedError):
            self.category.delete()
