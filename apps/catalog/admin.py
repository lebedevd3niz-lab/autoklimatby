"""Catalogue editing for staff without database or command-line work."""

from decimal import ROUND_HALF_UP, Decimal
from io import StringIO

from django import forms
from django.conf import settings
from django.contrib import admin, messages
from django.contrib.admin import helpers
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import UploadedFile
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.forms.models import BaseInlineFormSet
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.template.loader import render_to_string
from django.urls import path, reverse
from django.utils.html import format_html

from .excel import (
    ImportConflict,
    ImportFileError,
    apply_import,
    make_workbook,
    prepare_import,
    preview_token,
    preview_token_matches,
)
from .models import CatalogImportReport, Category, Product, ProductImage
from .yandex_catalog import PRODUCTS as YANDEX_PRODUCTS
from .yandex_catalog import SERVICES as YANDEX_SERVICES
from .yandex_catalog import SOURCE_URL as YANDEX_SOURCE_URL


def validate_image_size(image):
    if isinstance(image, UploadedFile) and image.size > settings.MAX_IMAGE_UPLOAD_BYTES:
        limit_mb = settings.MAX_IMAGE_UPLOAD_BYTES // (1024 * 1024)
        raise ValidationError(f"Фотография должна быть не больше {limit_mb} МБ.")
    return image


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = "__all__"
        help_texts = {
            "name": "Название раздела, которое увидят посетители сайта.",
            "slug": "Адрес раздела. Подставляется из названия; после публикации лучше не менять.",
            "is_active": "Если выключить, категория и её товары исчезнут с сайта.",
        }

    def clean_image(self):
        return validate_image_size(self.cleaned_data.get("image"))


class ImageInlineForm(forms.ModelForm):
    class Meta:
        model = ProductImage
        fields = "__all__"
        help_texts = {
            "alt_text": (
                "Коротко опишите, что видно на фото. "
                "Это помогает посетителям с экранным диктором."
            ),
            "is_primary": "Отметьте только одну фотографию как главную.",
        }

    def clean_image(self):
        image = validate_image_size(self.cleaned_data.get("image"))
        if isinstance(image, UploadedFile) and getattr(image, "image", None):
            if image.image.format not in {"JPEG", "PNG", "WEBP"}:
                raise ValidationError("Загрузите JPEG, PNG или WebP.")
            if max(image.image.size) > 6000:
                raise ValidationError("Сторона фотографии не должна превышать 6000 пикселей.")
        return image


class ImageInlineFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        primary = [
            form
            for form in self.forms
            if form.cleaned_data
            and not form.cleaned_data.get("DELETE")
            and form.cleaned_data.get("is_primary")
        ]
        if len(primary) > 1:
            raise ValidationError("Выберите только одну главную фотографию.")

    def save(self, commit=True):
        if commit and self.instance.pk:
            chosen = next(
                (
                    form.instance.pk
                    for form in self.forms
                    if form.cleaned_data
                    and not form.cleaned_data.get("DELETE")
                    and form.cleaned_data.get("is_primary")
                ),
                None,
            )
            current = ProductImage.objects.filter(product=self.instance, is_primary=True).first()
            if current and current.pk != chosen:
                ProductImage.objects.filter(pk=current.pk).update(is_primary=False)
        return super().save(commit=commit)


class ImportUploadForm(forms.Form):
    file = forms.FileField(
        label="Файл Excel (.xlsx)",
        widget=forms.FileInput(attrs={"accept": ".xlsx"}),
        help_text="До 2 МБ и 2000 товаров. Сначала проверьте файл, затем примените импорт.",
    )
    expected_digest = forms.CharField(widget=forms.HiddenInput, required=False)


class BulkPriceForm(forms.Form):
    operation = forms.ChoiceField(
        label="Действие",
        choices=(
            ("set", "Установить цену в BYN"),
            ("increase", "Повысить на процент"),
            ("decrease", "Снизить на процент"),
        ),
    )
    amount = forms.DecimalField(
        label="Новая цена или процент",
        min_value=Decimal("0"),
        max_digits=12,
        decimal_places=2,
        help_text="Например: 120,00 BYN или 5,00 %.",
    )

    def clean(self):
        data = super().clean()
        amount = data.get("amount")
        if amount is not None and data.get("operation") == "decrease" and amount > 100:
            self.add_error("amount", "Снижение не может быть больше 100 %.")
        return data


class ProductForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = "__all__"
        help_texts = {
            "sku": "Уникальный артикул. При импорте Excel по нему находят товар для обновления.",
            "slug": "Адрес карточки. Подставляется из названия; после публикации лучше не менять.",
            "price": "Цена в BYN. Оставьте пустым, если цена ещё не подтверждена.",
            "stock_quantity": "Пусто — наличие неизвестно; 0 — товара нет в наличии.",
            "status": "Начните с «Черновик». «Опубликован» покажет товар на сайте.",
            "short_description": "Короткий текст на карточке товара и в результатах подбора.",
        }


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    form = CategoryForm
    change_form_template = "admin/catalog/category/change_form.html"
    list_display = ("name", "slug", "parent", "sort_order", "is_active")
    list_display_links = ("name",)
    list_editable = ("sort_order", "is_active")
    list_filter = ("is_active", "parent")
    search_fields = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}
    autocomplete_fields = ("parent",)
    ordering = ("sort_order", "name")
    fieldsets = (
        (
            "Категория",
            {
                "description": (
                    "Начните с названия. Адрес подставится автоматически; "
                    "родителя можно не выбирать."
                ),
                "fields": ("name", "slug", "parent", "description"),
            },
        ),
        ("Оформление", {"fields": ("image", "sort_order", "is_active")}),
    )


class ProductImageInline(admin.TabularInline):
    model = ProductImage
    form = ImageInlineForm
    formset = ImageInlineFormSet
    extra = 0
    max_num = 12
    fields = ("image", "preview", "alt_text", "sort_order", "is_primary")
    readonly_fields = ("preview",)
    verbose_name = "Фотография"
    verbose_name_plural = "Фотографии — добавьте описание для доступности"

    @admin.display(description="Просмотр")
    def preview(self, obj):
        if obj.pk and obj.image:
            return format_html(
                '<img src="{}" alt="" width="80" height="60" style="object-fit:cover">',
                obj.image.url,
            )
        return "—"


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    form = ProductForm
    change_list_template = "admin/catalog/product/change_list.html"
    change_form_template = "admin/catalog/product/change_form.html"
    list_display = (
        "thumbnail",
        "sku",
        "name",
        "category",
        "price",
        "stock_quantity",
        "status",
        "updated_at",
    )
    list_display_links = ("sku", "name")
    list_editable = ("price", "stock_quantity", "status")
    list_filter = ("status", "category", "brand", "is_featured")
    search_fields = ("sku", "name", "brand")
    autocomplete_fields = ("category",)
    list_select_related = ("category",)
    list_per_page = 50
    ordering = ("-updated_at",)
    inlines = (ProductImageInline,)
    prepopulated_fields = {"slug": ("name",)}
    readonly_fields = ("created_at", "updated_at")
    fieldsets = (
        (
            "Главное",
            {
                "description": (
                    "Для первого сохранения выберите «Черновик». "
                    "После проверки откройте товар снова и опубликуйте."
                ),
                "fields": ("sku", "name", "slug", "category", "status"),
            },
        ),
        (
            "Цена и наличие",
            {
                "description": (
                    "Неподтверждённые значения оставьте пустыми, "
                    "чтобы сайт показал «уточняется»."
                ),
                "fields": ("price", "stock_quantity"),
            },
        ),
        ("Описание", {"fields": ("brand", "short_description", "description", "is_featured")}),
        (
            "Для интеграции и истории",
            {"classes": ("collapse",), "fields": ("external_1c_id", "created_at", "updated_at")},
        ),
    )
    actions = ("publish_products", "draft_products", "archive_products", "change_prices")

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("images")

    @admin.display(description="Фото")
    def thumbnail(self, obj):
        image = obj.cover_image
        if image:
            return format_html(
                '<img src="{}" alt="" width="48" height="48" style="object-fit:cover">',
                image.image.url,
            )
        return "—"

    def has_delete_permission(self, request, obj=None):
        return False  # Archive preserves references from future customer tickets.

    def changelist_view(self, request, extra_context=None):
        extra_context = {
            **(extra_context or {}),
            "can_import_excel": self.has_add_permission(request)
            and self.has_change_permission(request),
            "can_export_excel": self.has_view_or_change_permission(request),
            "can_import_yandex": request.user.has_perms(
                ("catalog.add_category", "catalog.add_product")
            ),
        }
        return super().changelist_view(request, extra_context=extra_context)

    def get_urls(self):
        own_urls = [
            path(
                "import-yandex/",
                self.admin_site.admin_view(self.import_yandex_view),
                name="catalog_product_import_yandex",
            ),
            path(
                "import-excel/",
                self.admin_site.admin_view(self.import_excel_view),
                name="catalog_product_import_excel",
            ),
            path(
                "export-excel/",
                self.admin_site.admin_view(self.export_excel_view),
                name="catalog_product_export_excel",
            ),
            path(
                "template-excel/",
                self.admin_site.admin_view(self.template_excel_view),
                name="catalog_product_template_excel",
            ),
        ]
        return own_urls + super().get_urls()

    def import_yandex_view(self, request):
        if not request.user.has_perms(("catalog.add_category", "catalog.add_product")):
            raise PermissionDenied
        rows = [*YANDEX_PRODUCTS, *YANDEX_SERVICES]
        existing = set(
            Product.objects.filter(sku__in=[row[0] for row in rows]).values_list("sku", flat=True)
        )
        if request.method == "POST":
            call_command("import_yandex_catalog", apply=True, stdout=StringIO())
            self.message_user(
                request,
                f"Добавлено до {len(rows) - len(existing)} позиций. Проверьте товары и услуги.",
                messages.SUCCESS,
            )
            return redirect(reverse("admin:catalog_product_changelist"))
        if request.method != "GET":
            raise PermissionDenied
        context = {
            **self.admin_site.each_context(request),
            "title": "Позиции из Яндекс Карт",
            "source_url": YANDEX_SOURCE_URL,
            "products": YANDEX_PRODUCTS,
            "services": YANDEX_SERVICES,
            "new_count": len(rows) - len(existing),
            "existing_count": len(existing),
        }
        return render(request, "admin/catalog/product/import_yandex.html", context)

    def _excel_response(self, products, filename, *, template=False):
        response = HttpResponse(
            make_workbook(products, template=template),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        response["Cache-Control"] = "no-store"
        return response

    def export_excel_view(self, request):
        if not self.has_view_or_change_permission(request) or request.method != "GET":
            raise PermissionDenied
        products = Product.objects.select_related("category").order_by("sku")
        return self._excel_response(products, "autoklimatby-products.xlsx")

    def template_excel_view(self, request):
        if (
            not (self.has_add_permission(request) and self.has_change_permission(request))
            or request.method != "GET"
        ):
            raise PermissionDenied
        return self._excel_response((), "autoklimatby-template.xlsx", template=True)

    def import_excel_view(self, request):
        if not (self.has_add_permission(request) and self.has_change_permission(request)):
            raise PermissionDenied
        form = ImportUploadForm(request.POST or None, request.FILES or None)
        plan = None
        error = None
        mode = request.POST.get("mode") if request.method == "POST" else None
        if mode not in (None, "preview", "apply"):
            error = "Неизвестное действие."
        elif request.method == "POST" and form.is_valid():
            try:
                plan = prepare_import(form.cleaned_data["file"])
            except ImportFileError as exc:
                error = str(exc)
            else:
                if mode == "apply":
                    if not preview_token_matches(plan, form.cleaned_data["expected_digest"]):
                        error = (
                            "Файл или каталог изменился после проверки. "
                            "Нажмите «Проверить файл» снова."
                        )
                    elif plan.errors or not plan.rows:
                        error = "Импорт не применён: исправьте ошибки и снова проверьте файл."
                    else:
                        try:
                            with transaction.atomic():
                                created, updated = apply_import(plan)
                                CatalogImportReport.objects.create(
                                    uploaded_by=request.user,
                                    file_name=plan.file_name,
                                    file_sha256=plan.digest,
                                    created_count=created,
                                    updated_count=updated,
                                )
                        except (
                            ImportConflict,
                            ImportFileError,
                            IntegrityError,
                            ValidationError,
                        ) as exc:
                            error = f"Импорт отменён целиком: {exc}"
                        else:
                            self.message_user(
                                request,
                                f"Импорт завершён: создано {created}, "
                                f"обновлено {updated}. Отчёт сохранён.",
                                messages.SUCCESS,
                            )
                            return redirect(reverse("admin:catalog_product_changelist"))
        elif request.method == "POST":
            error = "Выберите файл .xlsx."

        context = {
            **self.admin_site.each_context(request),
            "title": "Импорт товаров из Excel",
            "opts": self.model._meta,
            "form": form,
            "plan": plan,
            "error": error,
            "can_apply": bool(
                plan and plan.rows and not plan.errors and not error and mode == "preview"
            ),
            "expected_digest": preview_token(plan) if plan and mode == "preview" else "",
        }
        if request.headers.get("X-Requested-With") == "XMLHttpRequest" and mode == "preview":
            return JsonResponse(
                {
                    "html": render_to_string(
                        "admin/catalog/product/import_result.html", context, request
                    ),
                    "digest": context["expected_digest"],
                    "can_apply": context["can_apply"],
                }
            )
        return render(request, "admin/catalog/product/import_excel.html", context)

    def _set_status(self, request, queryset, status):
        count = queryset.count()
        with transaction.atomic():
            for product in Product.objects.select_for_update().filter(
                pk__in=queryset.values_list("pk", flat=True)
            ):
                product.status = status
                product.save(update_fields=("status", "archived_at", "updated_at"))
        self.message_user(request, f"Обновлено товаров: {count}.", messages.SUCCESS)

    @admin.action(description="Опубликовать выбранные товары", permissions=["change"])
    def publish_products(self, request, queryset):
        self._set_status(request, queryset, Product.Status.PUBLISHED)

    @admin.action(description="Перевести выбранные товары в черновики", permissions=["change"])
    def draft_products(self, request, queryset):
        self._set_status(request, queryset, Product.Status.DRAFT)

    @admin.action(description="Перенести выбранные товары в архив", permissions=["change"])
    def archive_products(self, request, queryset):
        self._set_status(request, queryset, Product.Status.ARCHIVED)

    @admin.action(description="Изменить цены выбранных товаров", permissions=["change"])
    def change_prices(self, request, queryset):
        if queryset.count() > 2000:
            self.message_user(
                request, "За один раз можно изменить не более 2000 товаров.", messages.ERROR
            )
            return None
        form = BulkPriceForm(request.POST if "confirm_bulk_price" in request.POST else None)
        if "confirm_bulk_price" in request.POST and form.is_valid():
            operation = form.cleaned_data["operation"]
            amount = form.cleaned_data["amount"]
            try:
                with transaction.atomic():
                    products = list(
                        Product.objects.select_for_update()
                        .filter(pk__in=queryset.values_list("pk", flat=True))
                        .order_by("pk")
                    )
                    changed = []
                    for product in products:
                        if operation == "set":
                            price = amount
                        else:
                            if product.price is None:
                                raise ValidationError(
                                    f"У товара {product.sku} цена не указана. "
                                    "Установите её отдельно или выберите фиксированную цену."
                                )
                            multiplier = (
                                Decimal("100") + amount
                                if operation == "increase"
                                else Decimal("100") - amount
                            ) / Decimal("100")
                            price = (product.price * multiplier).quantize(
                                Decimal("0.01"), rounding=ROUND_HALF_UP
                            )
                        if price > Decimal("9999999999.99"):
                            raise ValidationError(
                                f"Цена товара {product.sku} превышает допустимый предел."
                            )
                        changed.append((product, price))
                    for product, price in changed:
                        product.price = price
                        product.save(update_fields=("price", "updated_at"))
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                self.message_user(
                    request, f"Цены изменены у {len(changed)} товаров.", messages.SUCCESS
                )
                return None
        context = {
            **self.admin_site.each_context(request),
            "title": "Массовое изменение цен",
            "opts": self.model._meta,
            "products": queryset[:10],
            "product_count": queryset.count(),
            "form": form,
            "selected_ids": request.POST.getlist(helpers.ACTION_CHECKBOX_NAME),
            "select_across": request.POST.get("select_across", "0"),
            "action_name": "change_prices",
        }
        return render(request, "admin/catalog/product/bulk_prices.html", context)


@admin.register(CatalogImportReport)
class CatalogImportReportAdmin(admin.ModelAdmin):
    list_display = ("created_at", "file_name", "uploaded_by", "created_count", "updated_count")
    readonly_fields = (
        "created_at",
        "uploaded_by",
        "file_name",
        "file_sha256",
        "created_count",
        "updated_count",
    )
    search_fields = ("file_name", "uploaded_by__phone")
    list_select_related = ("uploaded_by",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.site_header = "АвтоклиматБай · управление"
admin.site.site_title = "АвтоклиматБай"
admin.site.index_title = "Управление каталогом"
