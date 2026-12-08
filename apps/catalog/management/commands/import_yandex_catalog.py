"""One-off, create-only import of verified public Yandex Maps catalogue entries."""

from hashlib import sha256

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.catalog.models import Category, Product
from apps.catalog.yandex_catalog import CATEGORIES, PRODUCTS, SERVICES, SOURCE_URL


class Command(BaseCommand):
    help = "Показать план или добавить отсутствующие позиции Яндекс Карт в Admin."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Создать отсутствующие записи")

    def handle(self, *args, **options):
        rows = [
            *PRODUCTS,
            *((sku, name, "uslugi", "", description) for sku, name, description in SERVICES),
        ]
        existing = set(
            Product.objects.filter(sku__in=[row[0] for row in rows]).values_list("sku", flat=True)
        )
        category_slugs = [row[0] for row in CATEGORIES]
        existing_categories = set(
            Category.objects.filter(slug__in=category_slugs).values_list("slug", flat=True)
        )
        self.stdout.write(f"Источник: {SOURCE_URL}")
        self.stdout.write(f"Категории: создать {len(CATEGORIES) - len(existing_categories)}.")
        self.stdout.write(
            f"Позиции: создать {len(rows) - len(existing)}, "
            f"пропустить существующие {len(existing)}."
        )
        self.stdout.write(
            "Цены, остатки и фотографии не импортируются. Существующие записи не меняются."
        )
        if not options["apply"]:
            self.stdout.write("Проверка без изменений. Для записи нужна команда с --apply.")
            return
        with transaction.atomic():
            categories = {}
            for index, (slug, name, description) in enumerate(CATEGORIES):
                categories[slug], _ = Category.objects.get_or_create(
                    slug=slug,
                    defaults={"name": name, "description": description, "sort_order": index + 1},
                )
            for sku, name, category_slug, brand, description in rows:
                Product.objects.get_or_create(
                    sku=sku,
                    defaults={
                        "slug": f"yandex-{sha256(sku.encode()).hexdigest()[:16]}",
                        "name": name,
                        "category": categories[category_slug],
                        "brand": brand,
                        "description": description,
                        "short_description": description[:500],
                        "price": None,
                        "stock_quantity": None,
                        "status": Product.Status.PUBLISHED,
                        "specifications": {"Источник сведений": SOURCE_URL},
                    },
                )
        self.stdout.write(
            self.style.SUCCESS("Импорт завершён. Проверьте записи в Admin и на сайте.")
        )
