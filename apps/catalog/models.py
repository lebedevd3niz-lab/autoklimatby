import uuid

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone


class Category(models.Model):
    name = models.CharField("Название", max_length=160)
    slug = models.SlugField("Адрес", max_length=180, unique=True, allow_unicode=True)
    description = models.TextField("Описание", blank=True)
    image = models.ImageField("Изображение", upload_to="categories/", blank=True)
    parent = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="children",
        verbose_name="Родитель",
    )
    sort_order = models.PositiveIntegerField("Порядок", default=0)
    is_active = models.BooleanField("Показывать", default=True)

    class Meta:
        ordering = ["sort_order", "name"]
        verbose_name = "Категория"
        verbose_name_plural = "Категории"

    def clean(self):
        seen = {self.pk} if self.pk else set()
        current = self.parent
        while current:
            if current.pk in seen:
                raise ValidationError({"parent": "Категория не может быть своим потомком."})
            seen.add(current.pk)
            current = current.parent

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Product(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Черновик"
        PUBLISHED = "published", "Опубликован"
        ARCHIVED = "archived", "Архив"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    sku = models.CharField("Артикул", max_length=80, unique=True)
    external_1c_id = models.CharField(
        "Внешний ID 1С", max_length=120, unique=True, null=True, blank=True
    )
    name = models.CharField("Название", max_length=240)
    slug = models.SlugField("Адрес", max_length=260, unique=True, allow_unicode=True)
    category = models.ForeignKey(
        Category, on_delete=models.PROTECT, related_name="products", verbose_name="Категория"
    )
    brand = models.CharField("Бренд", max_length=120, blank=True)
    short_description = models.CharField("Краткое описание", max_length=500, blank=True)
    description = models.TextField("Описание", blank=True)
    price = models.DecimalField("Цена BYN", max_digits=12, decimal_places=2, null=True, blank=True)
    stock_quantity = models.PositiveIntegerField("Остаток", null=True, blank=True)
    specifications = models.JSONField("Характеристики", default=dict, blank=True)
    status = models.CharField("Статус", max_length=9, choices=Status.choices, default=Status.DRAFT)
    is_featured = models.BooleanField("Рекомендуемый", default=False)
    created_at = models.DateTimeField("Создан", auto_now_add=True)
    updated_at = models.DateTimeField("Обновлён", auto_now=True)
    archived_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["name"]
        indexes = [models.Index(fields=["status", "category", "brand"])]
        constraints = [
            models.CheckConstraint(
                condition=Q(price__gte=0) | Q(price__isnull=True), name="product_price_nonnegative"
            ),
            models.CheckConstraint(
                condition=Q(stock_quantity__gte=0) | Q(stock_quantity__isnull=True),
                name="product_stock_nonnegative",
            ),
        ]
        verbose_name = "Товар"
        verbose_name_plural = "Товары"

    def clean(self):
        self.sku = self.sku.strip().upper()
        self.external_1c_id = self.external_1c_id or None
        if not self.sku:
            raise ValidationError({"sku": "Укажите артикул."})
        if not isinstance(self.specifications, dict) or any(
            not isinstance(key, str) or not isinstance(value, str)
            for key, value in self.specifications.items()
        ):
            raise ValidationError(
                {"specifications": "Характеристики должны быть текстовыми парами."}
            )

    def save(self, *args, **kwargs):
        if self.status == self.Status.ARCHIVED and not self.archived_at:
            self.archived_at = timezone.now()
        elif self.status != self.Status.ARCHIVED:
            self.archived_at = None
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.sku} · {self.name}"

    @property
    def cover_image(self):
        images = list(self.images.all())
        return next((image for image in images if image.is_primary), images[0] if images else None)


class ProductImage(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField("Фотография", upload_to="products/%Y/%m/")
    alt_text = models.CharField("Описание изображения", max_length=240)
    sort_order = models.PositiveIntegerField("Порядок", default=0)
    is_primary = models.BooleanField("Главное", default=False)

    class Meta:
        ordering = ["sort_order", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["product"],
                condition=Q(is_primary=True),
                name="one_primary_image_per_product",
            )
        ]
        verbose_name = "Фотография товара"
        verbose_name_plural = "Фотографии товаров"

    def __str__(self):
        return self.alt_text


class CatalogImportReport(models.Model):
    """A durable summary of a successful Excel import, without the workbook itself."""

    created_at = models.DateTimeField("Время импорта", default=timezone.now)
    uploaded_by = models.ForeignKey(
        "accounts.User", on_delete=models.PROTECT, verbose_name="Сотрудник"
    )
    file_name = models.CharField("Имя файла", max_length=255)
    file_sha256 = models.CharField("SHA-256 файла", max_length=64)
    created_count = models.PositiveIntegerField("Создано товаров")
    updated_count = models.PositiveIntegerField("Обновлено товаров")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Отчёт об импорте"
        verbose_name_plural = "Отчёты об импорте"

    def __str__(self):
        return f"{self.file_name} · {self.created_at:%d.%m.%Y %H:%M}"
