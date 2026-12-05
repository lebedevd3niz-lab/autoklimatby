from decimal import Decimal
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.forms.models import inlineformset_factory
from django.test import TestCase, override_settings
from django.urls import reverse
from openpyxl import load_workbook
from PIL import Image

from apps.accounts.models import User
from apps.catalog.admin import ImageInlineForm, ImageInlineFormSet
from apps.catalog.excel import (
    MAX_IMPORT_BYTES,
    ImportConflict,
    ImportFileError,
    apply_import,
    make_workbook,
    prepare_import,
)
from apps.catalog.models import CatalogImportReport, Category, Product, ProductImage


def uploaded_workbook(rows, *, name="products.xlsx"):
    workbook = load_workbook(BytesIO(make_workbook(template=True)))
    sheet = workbook["Товары"]
    for row in rows:
        sheet.append(row)
    content = BytesIO()
    workbook.save(content)
    return SimpleUploadedFile(
        name,
        content.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


class ExcelServiceTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Отопители", slug="otopiteli")

    def row(self, sku="001-A", **changes):
        data = {
            "sku": sku,
            "name": "Тестовый отопитель",
            "category_slug": "otopiteli",
            "brand": "Марка",
            "price_byn": "123,45",
            "stock_quantity": 0,
            "status": "published",
            "description": "Описание",
        }
        data.update(changes)
        return tuple(
            data[key]
            for key in (
                "sku",
                "name",
                "category_slug",
                "brand",
                "price_byn",
                "stock_quantity",
                "status",
                "description",
            )
        )

    def test_preview_create_and_repeat_update_preserve_text_sku(self):
        first = prepare_import(uploaded_workbook([self.row()]))
        self.assertEqual((first.created_count, first.updated_count, first.errors), (1, 0, []))
        self.assertFalse(Product.objects.exists())
        self.assertEqual(apply_import(first), (1, 0))
        product = Product.objects.get(sku="001-A")
        self.assertEqual(product.price, Decimal("123.45"))
        self.assertEqual(product.stock_quantity, 0)
        self.assertEqual(product.status, Product.Status.PUBLISHED)

        second = prepare_import(
            uploaded_workbook([self.row(price_byn="150.00", stock_quantity=None, brand="")])
        )
        self.assertEqual((second.created_count, second.updated_count), (0, 1))
        self.assertEqual(apply_import(second), (0, 1))
        product.refresh_from_db()
        self.assertEqual(Product.objects.count(), 1)
        self.assertEqual(product.price, Decimal("150.00"))
        self.assertIsNone(product.stock_quantity)
        self.assertEqual(product.brand, "")

    def test_bad_row_blocks_every_product(self):
        plan = prepare_import(
            uploaded_workbook([self.row(), self.row("002-B", category_slug="missing")])
        )
        self.assertEqual(plan.created_count, 1)
        self.assertEqual(plan.errors[0].row, 3)
        with self.assertRaises(ImportFileError):
            apply_import(plan)
        self.assertFalse(Product.objects.exists())

    def test_numeric_sku_duplicate_formula_and_invalid_price_are_rejected(self):
        plan = prepare_import(
            uploaded_workbook(
                [
                    self.row(sku=12),
                    self.row("001-A"),
                    self.row("001-a", name="Дубликат"),
                    self.row("003-C", price_byn="=2+2"),
                    self.row("004-D", price_byn="1.234"),
                ]
            )
        )
        fields = {error.field for error in plan.errors}
        self.assertIn("sku", fields)
        self.assertIn("price_byn", fields)
        self.assertEqual(plan.created_count, 1)

    def test_apply_rolls_back_if_later_product_fails(self):
        plan = prepare_import(uploaded_workbook([self.row(), self.row("002-B")]))
        original_save = Product.save

        def fail_second(product, *args, **kwargs):
            if product.sku == "002-B":
                raise ValidationError("Тестовый отказ")
            return original_save(product, *args, **kwargs)

        with patch.object(Product, "save", fail_second), self.assertRaises(ValidationError):
            apply_import(plan)
        self.assertFalse(Product.objects.exists())

    def test_apply_rejects_product_changed_after_preview(self):
        product = Product.objects.create(
            sku="001-A",
            name="Старое название",
            slug="old",
            category=self.category,
        )
        plan = prepare_import(uploaded_workbook([self.row()]))
        product.name = "Другая правка сотрудника"
        product.save()
        with self.assertRaises(ImportConflict):
            apply_import(plan)
        product.refresh_from_db()
        self.assertEqual(product.name, "Другая правка сотрудника")

    def test_export_text_that_looks_like_formula_stays_text(self):
        Product.objects.create(
            sku="+001",
            name='=HYPERLINK("bad")',
            slug="suspicious",
            category=self.category,
            description="@danger",
            price=Decimal("10.00"),
        )
        data = make_workbook(Product.objects.select_related("category"))
        workbook = load_workbook(BytesIO(data), data_only=False)
        sheet = workbook["Товары"]
        self.assertEqual(sheet["A2"].value, "+001")
        self.assertEqual(sheet["B2"].value, '=HYPERLINK("bad")')
        self.assertEqual(sheet["H2"].value, "@danger")
        self.assertEqual(sheet["B2"].data_type, "s")
        self.assertEqual(sheet["H2"].data_type, "s")
        self.assertEqual(sheet["A2"].number_format, "@")

    def test_invalid_upload_and_wrong_headers(self):
        with self.assertRaises(ImportFileError):
            prepare_import(SimpleUploadedFile("bad.xlsx", b"not xlsx"))
        with self.assertRaises(ImportFileError):
            prepare_import(SimpleUploadedFile("bad.csv", b"csv"))
        workbook = load_workbook(BytesIO(make_workbook()))
        workbook["Товары"]["A1"] = "wrong"
        content = BytesIO()
        workbook.save(content)
        with self.assertRaises(ImportFileError):
            prepare_import(SimpleUploadedFile("bad.xlsx", content.getvalue()))

    def test_file_size_and_row_limit_are_enforced(self):
        with self.assertRaises(ImportFileError):
            prepare_import(SimpleUploadedFile("huge.xlsx", b"x" * (MAX_IMPORT_BYTES + 1)))
        workbook = load_workbook(BytesIO(make_workbook()))
        for number in range(2001):
            workbook["Товары"].append(self.row(str(number)))
        content = BytesIO()
        workbook.save(content)
        with self.assertRaises(ImportFileError):
            prepare_import(SimpleUploadedFile("too-many.xlsx", content.getvalue()))


class ExcelAdminTests(TestCase):
    def setUp(self):
        Category.objects.create(name="Отопители", slug="otopiteli")
        call_command("bootstrap_roles", verbosity=0)
        self.manager = User.objects.create_user(
            "+375291234567", "manager-test-password", is_staff=True
        )
        self.manager.groups.add(Group.objects.get(name="MANAGER"))
        self.client.force_login(self.manager)
        self.import_url = reverse("admin:catalog_product_import_excel")

    def row(self, price="123.45", sku="001-A"):
        return (sku, "Отопитель", "otopiteli", "Марка", price, 3, "draft", "Описание")

    def test_manager_preview_apply_report_and_repeat_import(self):
        response = self.client.get(self.import_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Проверить файл")
        template = self.client.get(reverse("admin:catalog_product_template_excel"))
        self.assertEqual(template.status_code, 200)
        self.assertIn("attachment", template["Content-Disposition"])

        first_content = uploaded_workbook([self.row()]).read()
        preview = self.client.post(
            self.import_url,
            {"file": SimpleUploadedFile("products.xlsx", first_content), "mode": "preview"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(preview.status_code, 200)
        self.assertTrue(preview.json()["can_apply"])
        self.assertEqual(Product.objects.count(), 0)
        digest = preview.json()["digest"]
        applied = self.client.post(
            self.import_url,
            {
                "file": SimpleUploadedFile("products.xlsx", first_content),
                "mode": "apply",
                "expected_digest": digest,
            },
        )
        self.assertRedirects(applied, reverse("admin:catalog_product_changelist"))
        self.assertEqual(Product.objects.count(), 1)
        self.assertEqual(CatalogImportReport.objects.count(), 1)
        self.assertEqual(CatalogImportReport.objects.get().created_count, 1)

        second_content = uploaded_workbook([self.row(price="140")]).read()
        second_preview = self.client.post(
            self.import_url,
            {"file": SimpleUploadedFile("products.xlsx", second_content), "mode": "preview"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        new_digest = second_preview.json()["digest"]
        applied = self.client.post(
            self.import_url,
            {
                "file": SimpleUploadedFile("products.xlsx", second_content),
                "mode": "apply",
                "expected_digest": new_digest,
            },
        )
        self.assertEqual(applied.status_code, 302)
        self.assertEqual(Product.objects.count(), 1)
        self.assertEqual(Product.objects.get().price, Decimal("140.00"))
        self.assertEqual(CatalogImportReport.objects.order_by("-id").first().updated_count, 1)

        export = self.client.get(reverse("admin:catalog_product_export_excel"))
        self.assertEqual(export.status_code, 200)
        self.assertEqual(load_workbook(BytesIO(export.content))["Товары"]["A2"].value, "001-A")

    def test_import_needs_preview_and_valid_rows(self):
        no_preview = self.client.post(
            self.import_url,
            {
                "file": uploaded_workbook([self.row()]),
                "mode": "apply",
            },
        )
        self.assertContains(no_preview, "Файл или каталог изменился после проверки")
        self.assertFalse(Product.objects.exists())

        bad = self.client.post(
            self.import_url,
            {
                "file": uploaded_workbook([self.row(), self.row(sku="bad", price="-1")]),
                "mode": "preview",
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertFalse(bad.json()["can_apply"])
        self.assertIn("Строка 3", bad.json()["html"])
        self.assertFalse(Product.objects.exists())

    def test_import_rechecks_catalog_after_preview(self):
        category = Category.objects.get()
        product = Product.objects.create(
            sku="001-A", name="Старая версия", slug="old", category=category
        )
        workbook = uploaded_workbook([self.row()])
        content = workbook.read()
        preview = self.client.post(
            self.import_url,
            {"file": SimpleUploadedFile("products.xlsx", content), "mode": "preview"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        token = preview.json()["digest"]
        product.name = "Правка другого сотрудника"
        product.save()
        response = self.client.post(
            self.import_url,
            {
                "file": SimpleUploadedFile("products.xlsx", content),
                "mode": "apply",
                "expected_digest": token,
            },
        )
        self.assertContains(response, "Файл или каталог изменился после проверки")
        product.refresh_from_db()
        self.assertEqual(product.name, "Правка другого сотрудника")
        self.assertFalse(CatalogImportReport.objects.exists())

    def test_staff_without_permissions_cannot_import_or_export(self):
        other = User.objects.create_user("+375291234568", "other-test-password", is_staff=True)
        self.client.force_login(other)
        for url in (
            self.import_url,
            reverse("admin:catalog_product_export_excel"),
            reverse("admin:catalog_product_template_excel"),
        ):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 403)

    def test_bulk_price_confirmation_and_atomic_rejection(self):
        category = Category.objects.get()
        first = Product.objects.create(
            sku="A", name="Первый", slug="first", category=category, price=Decimal("100.00")
        )
        second = Product.objects.create(
            sku="B", name="Второй", slug="second", category=category, price=Decimal("200.00")
        )
        url = reverse("admin:catalog_product_changelist")
        selected = [str(first.pk), str(second.pk)]
        preview = self.client.post(
            url,
            {
                "action": "change_prices",
                "_selected_action": selected,
                "select_across": "0",
            },
        )
        self.assertEqual(preview.status_code, 200)
        self.assertContains(preview, "Массовое изменение цен")

        applied = self.client.post(
            url,
            {
                "action": "change_prices",
                "_selected_action": selected,
                "select_across": "0",
                "confirm_bulk_price": "1",
                "operation": "increase",
                "amount": "10.00",
            },
        )
        self.assertEqual(applied.status_code, 302)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.price, Decimal("110.00"))
        self.assertEqual(second.price, Decimal("220.00"))

        second.price = None
        second.save()
        rejected = self.client.post(
            url,
            {
                "action": "change_prices",
                "_selected_action": selected,
                "select_across": "0",
                "confirm_bulk_price": "1",
                "operation": "increase",
                "amount": "10.00",
            },
        )
        self.assertEqual(rejected.status_code, 200)
        self.assertContains(rejected, "цена не указана")
        first.refresh_from_db()
        self.assertEqual(first.price, Decimal("110.00"))


class ImageAdminTests(TestCase):
    def test_staff_image_form_saves_checked_png(self):
        category = Category.objects.create(name="Отопители", slug="otopiteli")
        product = Product.objects.create(sku="A", name="Товар", slug="product", category=category)
        pixels = BytesIO()
        Image.new("RGB", (40, 30), "blue").save(pixels, format="PNG")
        upload = SimpleUploadedFile("photo.png", pixels.getvalue(), content_type="image/png")
        with TemporaryDirectory() as directory, override_settings(MEDIA_ROOT=directory):
            form = ImageInlineForm(
                data={"product": product.pk, "alt_text": "Синяя деталь", "sort_order": 0},
                files={"image": upload},
            )
            self.assertTrue(form.is_valid(), form.errors)
            image = form.save()
            self.assertTrue(image.image.storage.exists(image.image.name))
            self.assertEqual(image.alt_text, "Синяя деталь")

    def test_primary_image_can_be_switched_without_constraint_error(self):
        category = Category.objects.create(name="Отопители", slug="otopiteli")
        product = Product.objects.create(sku="A", name="Товар", slug="product", category=category)
        first = ProductImage.objects.create(
            product=product, image="products/one.png", alt_text="Первое фото", is_primary=True
        )
        second = ProductImage.objects.create(
            product=product, image="products/two.png", alt_text="Второе фото"
        )
        formset_class = inlineformset_factory(
            Product,
            ProductImage,
            form=ImageInlineForm,
            formset=ImageInlineFormSet,
            fields=("image", "alt_text", "sort_order", "is_primary"),
            extra=0,
            can_delete=True,
        )
        data = {
            "images-TOTAL_FORMS": "2",
            "images-INITIAL_FORMS": "2",
            "images-MIN_NUM_FORMS": "0",
            "images-MAX_NUM_FORMS": "12",
            "images-0-id": str(first.pk),
            "images-0-product": str(product.pk),
            "images-0-alt_text": "Первое фото",
            "images-0-sort_order": "0",
            "images-1-id": str(second.pk),
            "images-1-product": str(product.pk),
            "images-1-alt_text": "Второе фото",
            "images-1-sort_order": "0",
            "images-1-is_primary": "on",
        }
        formset = formset_class(data=data, instance=product, prefix="images")
        self.assertTrue(formset.is_valid(), formset.errors)
        formset.save()
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertFalse(first.is_primary)
        self.assertTrue(second.is_primary)

        data["images-0-is_primary"] = "on"
        self.assertFalse(formset_class(data=data, instance=product, prefix="images").is_valid())
