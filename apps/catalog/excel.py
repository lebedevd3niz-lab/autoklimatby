"""Bounded, atomic Excel exchange for the product catalogue."""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from io import BytesIO
from pathlib import PurePath
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from django.core import signing
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.text import slugify
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils.exceptions import InvalidFileException

from .models import Category, Product

HEADERS = (
    "sku",
    "name",
    "category_slug",
    "brand",
    "price_byn",
    "stock_quantity",
    "status",
    "description",
)
MAX_IMPORT_BYTES = 2 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 24 * 1024 * 1024
MAX_ROWS = 2000


class ImportFileError(Exception):
    """The uploaded workbook cannot be used safely."""


class ImportConflict(Exception):
    """The catalogue changed between preview and application."""


@dataclass(frozen=True)
class RowError:
    row: int
    field: str
    message: str


@dataclass(frozen=True)
class ProductRow:
    row: int
    sku: str
    name: str
    category_id: int
    brand: str
    price: Decimal | None
    stock_quantity: int | None
    status: str
    description: str
    slug: str
    exists: bool
    updated_at: datetime | None


@dataclass
class ImportPlan:
    file_name: str
    digest: str
    rows: list[ProductRow] = field(default_factory=list)
    errors: list[RowError] = field(default_factory=list)

    @property
    def created_count(self):
        return sum(not row.exists for row in self.rows)

    @property
    def updated_count(self):
        return sum(row.exists for row in self.rows)

    @property
    def state_digest(self):
        state = sha256()
        for row in self.rows:
            state.update(row.sku.encode())
            state.update((row.updated_at.isoformat() if row.updated_at else "new").encode())
        return state.hexdigest()


def preview_token(plan):
    return signing.dumps(
        {"file": plan.digest, "state": plan.state_digest},
        salt="catalog-import-preview",
    )


def preview_token_matches(plan, token):
    try:
        payload = signing.loads(token, salt="catalog-import-preview", max_age=900)
    except signing.BadSignature:
        return False
    return payload == {"file": plan.digest, "state": plan.state_digest}


def _read_bounded(upload):
    if not upload.name.lower().endswith(".xlsx"):
        raise ImportFileError("Выберите файл .xlsx.")
    if upload.size > MAX_IMPORT_BYTES:
        raise ImportFileError("Файл слишком большой: предел 2 МБ.")
    content = upload.read(MAX_IMPORT_BYTES + 1)
    if len(content) > MAX_IMPORT_BYTES:
        raise ImportFileError("Файл слишком большой: предел 2 МБ.")
    try:
        with ZipFile(BytesIO(content)) as archive:
            parts = archive.infolist()
            if len(parts) > 200 or sum(part.file_size for part in parts) > MAX_UNCOMPRESSED_BYTES:
                raise ImportFileError("Файл Excel содержит слишком много данных.")
            if any(part.flag_bits & 1 for part in parts):
                raise ImportFileError("Зашифрованный файл Excel не поддерживается.")
    except BadZipFile as exc:
        raise ImportFileError("Файл не является корректной книгой .xlsx.") from exc
    return content


def _text(cell, field_name, row_number, errors, *, required=False, limit=None):
    if cell.data_type == "f":
        errors.append(RowError(row_number, field_name, "Формулы не допускаются."))
        return ""
    value = cell.value
    if value is None or value == "":
        if required:
            errors.append(RowError(row_number, field_name, "Заполните поле."))
        return ""
    if not isinstance(value, str):
        message = (
            "Используйте текстовый формат, чтобы сохранить ведущие нули."
            if field_name == "sku"
            else "Укажите текст."
        )
        errors.append(RowError(row_number, field_name, message))
        return ""
    value = value.strip()
    if required and not value:
        errors.append(RowError(row_number, field_name, "Заполните поле."))
    if limit is not None and len(value) > limit:
        errors.append(RowError(row_number, field_name, f"Не более {limit} символов."))
    return value


def _price(cell, row_number, errors):
    if cell.data_type == "f":
        errors.append(RowError(row_number, "price_byn", "Формулы не допускаются."))
        return None
    value = cell.value
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        errors.append(RowError(row_number, "price_byn", "Укажите число в BYN."))
        return None
    try:
        price = Decimal(str(value).strip().replace(",", "."))
    except (InvalidOperation, ValueError):
        errors.append(RowError(row_number, "price_byn", "Укажите число в BYN."))
        return None
    if (
        not price.is_finite()
        or price < 0
        or price > Decimal("9999999999.99")
        or price.as_tuple().exponent < -2
        and price != price.quantize(Decimal("0.01"))
    ):
        errors.append(
            RowError(
                row_number,
                "price_byn",
                "Цена должна быть от 0 до 9 999 999 999,99 BYN с точностью до копейки.",
            )
        )
        return None
    return price.quantize(Decimal("0.01"))


def _stock(cell, row_number, errors):
    if cell.data_type == "f":
        errors.append(RowError(row_number, "stock_quantity", "Формулы не допускаются."))
        return None
    value = cell.value
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        valid = False
    else:
        try:
            number = Decimal(str(value).strip())
            valid = number.is_finite() and number == int(number) and 0 <= number <= 2147483647
        except (InvalidOperation, ValueError, OverflowError):
            valid = False
    if not valid:
        errors.append(
            RowError(
                row_number,
                "stock_quantity",
                "Укажите целое число от 0 до 2 147 483 647 или оставьте пустым.",
            )
        )
        return None
    return int(number)


def prepare_import(upload):
    """Validate the entire workbook without writing any product."""
    content = _read_bounded(upload)
    plan = ImportPlan(
        file_name=PurePath(upload.name.replace("\\", "/")).name[:255],
        digest=sha256(content).hexdigest(),
    )
    try:
        workbook = load_workbook(
            BytesIO(content), read_only=True, data_only=False, keep_links=False
        )
    except (BadZipFile, InvalidFileException, OSError, ValueError, TypeError) as exc:
        raise ImportFileError(
            "Не удалось прочитать файл .xlsx. Сохраните его как книгу Excel и повторите попытку."
        ) from exc
    try:
        sheet = workbook["Товары"] if "Товары" in workbook else workbook.worksheets[0]
        if sheet.max_row > MAX_ROWS + 1:
            raise ImportFileError(f"В одном файле допускается не более {MAX_ROWS} строк товаров.")
        if sheet.max_column > len(HEADERS):
            raise ImportFileError("На листе товаров есть лишние столбцы. Используйте шаблон.")
        header = tuple(cell.value for cell in next(sheet.iter_rows(min_row=1, max_row=1)))
        if header != HEADERS:
            raise ImportFileError(
                "Заголовки столбцов не совпадают с шаблоном. "
                "Скачайте новый шаблон и не меняйте первую строку."
            )

        categories = {category.slug: category for category in Category.objects.all()}
        seen_skus = set()
        parsed = []
        for row_number, cells in enumerate(
            sheet.iter_rows(min_row=2, max_col=len(HEADERS)), start=2
        ):
            if all(cell.value is None or cell.value == "" for cell in cells):
                continue
            start_errors = len(plan.errors)
            sku = _text(cells[0], "sku", row_number, plan.errors, required=True, limit=80).upper()
            name = _text(cells[1], "name", row_number, plan.errors, required=True, limit=240)
            category_slug = _text(
                cells[2], "category_slug", row_number, plan.errors, required=True, limit=180
            )
            brand = _text(cells[3], "brand", row_number, plan.errors, limit=120)
            price = _price(cells[4], row_number, plan.errors)
            stock = _stock(cells[5], row_number, plan.errors)
            status = _text(cells[6], "status", row_number, plan.errors, required=True).lower()
            description = _text(cells[7], "description", row_number, plan.errors, limit=10000)
            if sku in seen_skus:
                plan.errors.append(RowError(row_number, "sku", "Артикул повторяется в файле."))
            seen_skus.add(sku)
            category = categories.get(category_slug)
            if category_slug and category is None:
                plan.errors.append(
                    RowError(
                        row_number,
                        "category_slug",
                        "Категория с таким адресом не найдена. Сначала добавьте её в Admin.",
                    )
                )
            if status and status not in Product.Status.values:
                plan.errors.append(
                    RowError(row_number, "status", "Используйте draft, published или archived.")
                )
            if len(plan.errors) == start_errors:
                parsed.append(
                    (row_number, sku, name, category, brand, price, stock, status, description)
                )

        existing = Product.objects.in_bulk([row[1] for row in parsed], field_name="sku")
        for row_number, sku, name, category, brand, price, stock, status, description in parsed:
            product = existing.get(sku)
            name_part = slugify(name, allow_unicode=True)[:180] or "tovar"
            slug = (
                product.slug if product else f"{name_part}-{sha256(sku.encode()).hexdigest()[:12]}"
            )
            candidate = product or Product(sku=sku, slug=slug)
            candidate.name = name
            candidate.category = category
            candidate.brand = brand
            candidate.price = price
            candidate.stock_quantity = stock
            candidate.status = status
            candidate.description = description
            try:
                candidate.full_clean()
            except ValidationError as exc:
                for field_name, messages in exc.message_dict.items():
                    for message in messages:
                        plan.errors.append(RowError(row_number, field_name, message))
                continue
            plan.rows.append(
                ProductRow(
                    row_number,
                    sku,
                    name,
                    category.pk,
                    brand,
                    price,
                    stock,
                    status,
                    description,
                    slug,
                    product is not None,
                    product.updated_at if product else None,
                )
            )
    except (
        BadZipFile,
        InvalidFileException,
        KeyError,
        OSError,
        ParseError,
        TypeError,
        ValueError,
    ) as exc:
        raise ImportFileError(
            "Не удалось прочитать файл .xlsx. Проверьте книгу и повторите попытку."
        ) from exc
    finally:
        workbook.close()
    return plan


@transaction.atomic
def apply_import(plan):
    """Apply a clean preview in a single transaction or roll everything back."""
    if plan.errors or not plan.rows:
        raise ImportFileError("Нет проверенных строк для импорта.")
    for row in plan.rows:
        product = Product.objects.select_for_update().filter(sku=row.sku).first()
        if (product is not None) != row.exists:
            raise ImportConflict("Каталог изменился после предпросмотра. Проверьте файл ещё раз.")
        if product is not None and product.updated_at != row.updated_at:
            raise ImportConflict("Товар изменился после предпросмотра. Проверьте файл ещё раз.")
        if product is None:
            product = Product(sku=row.sku, slug=row.slug)
        product.name = row.name
        product.category_id = row.category_id
        product.brand = row.brand
        product.price = row.price
        product.stock_quantity = row.stock_quantity
        product.status = row.status
        product.description = row.description
        product.save()
    return plan.created_count, plan.updated_count


def _excel_text(value):
    return str(value or "")


def make_workbook(products=(), *, template=False):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Товары"
    sheet.append(HEADERS)
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="243348")
        cell.alignment = Alignment(wrap_text=True)
    widths = (22, 38, 25, 24, 17, 20, 17, 60)
    for column, width in zip("ABCDEFGH", widths, strict=True):
        sheet.column_dimensions[column].width = width
    sheet.column_dimensions["A"].number_format = "@"
    sheet.freeze_panes = "A2"
    for product in products:
        sheet.append(
            (
                _excel_text(product.sku),
                _excel_text(product.name),
                _excel_text(product.category.slug),
                _excel_text(product.brand),
                product.price,
                product.stock_quantity,
                product.status,
                _excel_text(product.description),
            )
        )
        for column in (1, 2, 3, 4, 7, 8):
            sheet.cell(sheet.max_row, column).data_type = "s"
        sheet.cell(sheet.max_row, 1).number_format = "@"
    sheet.auto_filter.ref = f"A1:H{sheet.max_row}"
    instructions = workbook.create_sheet("Инструкция")
    instructions.column_dimensions["A"].width = 28
    instructions.column_dimensions["B"].width = 90
    for title, description in (
        (
            "Как пользоваться",
            "Заполните лист «Товары». Каждая строка — один товар. "
            "Первая строка и порядок столбцов неизменны.",
        ),
        (
            "sku",
            "Обязательный текстовый артикул. Сохраняйте ведущие нули: "
            "задайте ячейке формат «Текст». Повторный импорт обновляет товар по артикулу.",
        ),
        ("name", "Обязательное название товара."),
        (
            "category_slug",
            "Обязательный адрес уже созданной категории из Admin, например avtokonditsionery.",
        ),
        ("brand", "Бренд; пустая ячейка очищает поле."),
        (
            "price_byn",
            "Цена в BYN, максимум два знака после запятой. "
            "Пустая ячейка означает «цена не указана».",
        ),
        ("stock_quantity", "Целое число: 0 — нет в наличии, пустая ячейка — остаток неизвестен."),
        ("status", "Обязательно: draft — черновик, published — опубликован, archived — архив."),
        (
            "description",
            "Полное описание; пустая ячейка очищает поле. Фото загружаются отдельно в Admin.",
        ),
        (
            "Проверка",
            "Сначала нажмите «Проверить файл», прочитайте отчёт, "
            "затем «Применить импорт». При ошибке не сохраняется ни один товар.",
        ),
        (
            "Ограничения",
            f"Не более {MAX_ROWS} товаров и 2 МБ в одном файле. Формулы не допускаются.",
        ),
    ):
        instructions.append((title, description))
    instructions.freeze_panes = "A2"
    if template:
        instructions.append(
            (
                "Начните с категорий",
                "До импорта добавьте нужные категории в Admin и скопируйте их адреса (slug).",
            )
        )
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()
