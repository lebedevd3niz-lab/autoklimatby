"""Explicit, idempotent demo content for a local visual review only."""

from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.catalog.models import Category, Product


class Command(BaseCommand):
    help = "Добавить явно демонстрационные категории и товары только в локальную среду."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Демонстрационные данные разрешены только в development.")
        rows = [
            ("Автономные отопители", "avtonomnye-otopiteli", "Автономное тепло для автомобиля."),
            ("Жидкостные отопители", "zhidkostnye-otopiteli", "Подогрев охлаждающей жидкости."),
            ("Автокондиционеры", "avtokonditsionery", "Компоненты систем охлаждения."),
            (
                "Предпусковые подогреватели",
                "predpuskovye-podogrevateli",
                "Подготовка двигателя к запуску.",
            ),
            ("Запчасти и комплектующие", "zapchasti", "Детали для климатических систем."),
        ]
        categories = {}
        for index, (name, slug, description) in enumerate(rows):
            category, _ = Category.objects.get_or_create(
                slug=slug,
                defaults={"name": name, "description": description, "sort_order": index + 1},
            )
            categories[slug] = category
        products = [
            (
                "DEMO-HT-01",
                "Автономный воздушный отопитель",
                "avtonomnyy-vozdushnyy-otopitel",
                "avtonomnye-otopiteli",
                "840.00",
                6,
            ),
            (
                "DEMO-HT-02",
                "Компактный воздушный отопитель",
                "kompaktnyy-vozdushnyy-otopitel",
                "avtonomnye-otopiteli",
                "620.00",
                2,
            ),
            (
                "DEMO-LQ-01",
                "Жидкостный отопительный модуль",
                "zhidkostnyy-otopitelnyy-modul",
                "zhidkostnye-otopiteli",
                "1120.00",
                1,
            ),
            (
                "DEMO-AC-01",
                "Компрессор кондиционера",
                "kompressor-konditsionera",
                "avtokonditsionery",
                "530.00",
                4,
            ),
            (
                "DEMO-PH-01",
                "Предпусковой подогреватель",
                "predpuskovyy-podogrevatel",
                "predpuskovye-podogrevateli",
                "390.00",
                0,
            ),
            (
                "DEMO-PT-01",
                "Фильтр-осушитель кондиционера",
                "filtr-osushitel-konditsionera",
                "zapchasti",
                "75.00",
                12,
            ),
        ]
        for index, (sku, name, slug, category_slug, price, stock) in enumerate(products):
            Product.objects.get_or_create(
                sku=sku,
                defaults={
                    "name": name,
                    "slug": slug,
                    "category": categories[category_slug],
                    "price": Decimal(price),
                    "stock_quantity": stock,
                    "short_description": (
                        "Демонстрационная карточка для проверки интерфейса. "
                        "Характеристики и цена условные."
                    ),
                    "description": (
                        "Этот товар создан только для просмотра дизайна и проверки каталога. "
                        "Перед публикацией замените его реальными данными компании."
                    ),
                    "status": Product.Status.PUBLISHED,
                    "is_featured": index < 4,
                    "specifications": {"Тип данных": "Демонстрационный пример"},
                },
            )
        self.stdout.write(self.style.SUCCESS("Демонстрационные категории и товары готовы."))
