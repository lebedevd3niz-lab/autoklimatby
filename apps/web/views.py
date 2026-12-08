"""Read-only public pages. Catalog data always comes from PostgreSQL."""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.conf import settings
from django.core.paginator import Paginator
from django.db.models import F, Prefetch, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse

from apps.catalog.models import Category, Product, ProductImage

from .quiz import EquipmentQuizForm, recommend_equipment


def visible_category_ids() -> set[int]:
    """A hidden ancestor hides its entire subtree, regardless of depth."""
    categories = list(Category.objects.values_list("pk", "parent_id", "is_active"))
    parents = {pk: (parent_id, active) for pk, parent_id, active in categories}
    memo = {}

    def visible(pk, path=frozenset()):
        if pk in memo:
            return memo[pk]
        if pk in path or pk not in parents:
            return False
        parent_id, active = parents[pk]
        result = active and (parent_id is None or visible(parent_id, path | {pk}))
        memo[pk] = result
        return result

    return {pk for pk in parents if visible(pk)}


def public_products():
    images = ProductImage.objects.order_by("-is_primary", "sort_order", "pk")
    return (
        Product.objects.filter(
            status=Product.Status.PUBLISHED, category_id__in=visible_category_ids()
        )
        .select_related("category")
        .prefetch_related(Prefetch("images", queryset=images))
    )


def _base_context(request, *, title, description, canonical_path=None):
    canonical = request.build_absolute_uri(canonical_path or request.path)
    return {
        "page_title": title,
        "page_description": description,
        "canonical_url": canonical,
        "indexing_enabled": settings.PUBLIC_INDEXING_ENABLED,
        "is_preview": settings.DEBUG,
    }


def home(request):
    categories = Category.objects.filter(pk__in=visible_category_ids(), parent__isnull=True)[:5]
    featured = list(public_products().filter(is_featured=True).order_by("-created_at")[:4])
    context = _base_context(
        request,
        title="АвтоклиматБай — оборудование для комфорта в дороге",
        description=(
            "Каталог автомобильных кондиционеров, отопителей и комплектующих. "
            "Услуги по установке, ремонту и обслуживанию."
        ),
    )
    context.update(categories=categories, featured=featured)
    return render(request, "web/home.html", context)


def _descendant_ids(root_id: int) -> set[int]:
    rows = Category.objects.values_list("pk", "parent_id")
    children = {}
    for pk, parent_id in rows:
        children.setdefault(parent_id, []).append(pk)
    found = set()
    pending = [root_id]
    while pending:
        pk = pending.pop()
        if pk not in found:
            found.add(pk)
            pending.extend(children.get(pk, []))
    return found


def _decimal_filter(value):
    if not value:
        return None
    try:
        result = Decimal(value.replace(",", "."))
    except (InvalidOperation, AttributeError):
        return None
    if not result.is_finite() or result < 0 or result > Decimal("9999999999.99"):
        return None
    return result


def _catalog_context(request, current_category=None):
    base = public_products()
    if current_category:
        base = base.filter(category_id__in=_descendant_ids(current_category.pk))
    brands = list(
        base.exclude(brand="").order_by("brand").values_list("brand", flat=True).distinct()
    )
    query = request.GET.get("q", "").strip()[:100]
    brand = request.GET.get("brand", "").strip()[:120]
    price_min = _decimal_filter(request.GET.get("price_min"))
    price_max = _decimal_filter(request.GET.get("price_max"))
    in_stock = request.GET.get("in_stock") == "1"
    sort = request.GET.get("sort", "newest")
    if query:
        base = base.filter(
            Q(name__icontains=query) | Q(brand__icontains=query) | Q(sku__icontains=query)
        )
    if brand and brand in brands:
        base = base.filter(brand=brand)
    if price_min is not None:
        base = base.filter(price__gte=price_min)
    if price_max is not None:
        base = base.filter(price__lte=price_max)
    if in_stock:
        base = base.filter(stock_quantity__gt=0)
    orderings = {
        "newest": ("-created_at", "-pk"),
        "price_asc": (F("price").asc(nulls_last=True), "name", "pk"),
        "price_desc": (F("price").desc(nulls_last=True), "name", "pk"),
        "name": ("name", "pk"),
    }
    if sort not in orderings:
        sort = "newest"
    base = base.order_by(*orderings[sort])
    page = Paginator(base, 12).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    query_prefix = f"?{params.urlencode()}&" if params else "?"
    categories = Category.objects.filter(pk__in=visible_category_ids(), parent__isnull=True)
    return {
        "page": page,
        "brands": brands,
        "categories": categories,
        "current_category": current_category,
        "filters": {
            "q": query,
            "brand": brand,
            "price_min": request.GET.get("price_min", ""),
            "price_max": request.GET.get("price_max", ""),
            "in_stock": in_stock,
            "sort": sort,
        },
        "query_prefix": query_prefix,
    }


def catalog(request):
    context = _base_context(
        request,
        title="Каталог оборудования — АвтоклиматБай",
        description="Автономные отопители, автокондиционеры, подогреватели и комплектующие.",
        canonical_path=reverse("web:catalog"),
    )
    context.update(_catalog_context(request))
    return render(request, "web/catalog.html", context)


def categories(request):
    available = Category.objects.filter(pk__in=visible_category_ids(), parent__isnull=True)
    context = _base_context(
        request,
        title="Категории оборудования — АвтоклиматБай",
        description="Разделы каталога автомобильного климатического оборудования.",
    )
    context["categories"] = available
    return render(request, "web/categories.html", context)


def brands(request):
    names = (
        public_products()
        .exclude(brand="")
        .order_by("brand")
        .values_list("brand", flat=True)
        .distinct()
    )
    context = _base_context(
        request,
        title="Бренды оборудования — АвтоклиматБай",
        description="Производители оборудования в каталоге АвтоклиматБай.",
    )
    context["brands"] = names
    return render(request, "web/brands.html", context)


def equipment_quiz(request):
    form = EquipmentQuizForm(request.GET or None)
    context = _base_context(
        request,
        title="Подбор оборудования — АвтоклиматБай",
        description="Ответьте на восемь вопросов и получите направление для подбора оборудования.",
    )
    context["form"] = form
    if request.GET and form.is_valid():
        recommendation = recommend_equipment(form.cleaned_data)
        recommendation["products"] = list(
            public_products()
            .filter(category__slug__in=recommendation["category_slugs"])
            .order_by("name")[:3]
        )
        context["recommendation"] = recommendation
        context["answers"] = [
            (field.label, dict(field.choices)[form.cleaned_data[name]])
            for name, field in form.fields.items()
        ]
    return render(request, "web/equipment_quiz.html", context)


def category(request, slug):
    selected = get_object_or_404(Category, slug=slug, pk__in=visible_category_ids())
    context = _base_context(
        request,
        title=f"{selected.name} — каталог АвтоклиматБай",
        description=selected.description or f"Товары категории {selected.name}.",
        canonical_path=reverse("web:category", kwargs={"slug": selected.slug}),
    )
    context.update(_catalog_context(request, current_category=selected))
    return render(request, "web/catalog.html", context)


def product(request, slug):
    item = get_object_or_404(public_products(), slug=slug)
    related = public_products().filter(category=item.category).exclude(pk=item.pk)[:3]
    context = _base_context(
        request,
        title=f"{item.name} — АвтоклиматБай",
        description=item.short_description or f"{item.name}. Артикул {item.sku}.",
        canonical_path=reverse("web:product", kwargs={"slug": item.slug}),
    )
    context.update(item=item, related=related)
    return render(request, "web/product.html", context)


def services(request):
    context = _base_context(
        request,
        title="Услуги — АвтоклиматБай",
        description="Установка, обслуживание и ремонт автомобильного климатического оборудования.",
    )
    context["service_items"] = public_products().filter(category__slug="uslugi").order_by("name")
    return render(request, "web/services.html", context)


def commercial_proposal(request):
    # A dated quote stays reproducible even when the official daily rate changes.
    usd_rate = Decimal("3.0338")
    packages = (
        {
            "name": "Базовый",
            "usd": 890,
            "lead": "Сайт-каталог и самостоятельное управление товарами.",
            "features": (
                "Главная, каталог, карточки товаров, услуги и страницы компании",
                "Поиск и фильтры по каталогу",
                "Админ-панель для товаров, категорий и фотографий",
                "Импорт и экспорт Excel с проверкой файла до записи",
                "Адаптивный тёмный интерфейс и инструкция по работе с каталогом",
            ),
        },
        {
            "name": "Развитие",
            "usd": 1190,
            "lead": "Подготовка каталога к запуску с согласованным содержимым.",
            "features": (
                "Всё из тарифа «Базовый»",
                "Расширенные описания товаров и страниц услуг на материалах заказчика",
                "Размещение на согласованном VPS с HTTPS",
                "Резервное копирование и проверка восстановления",
                "Подготовка страниц к индексации после согласования содержания",
            ),
        },
        {
            "name": "Максимум",
            "usd": 1590,
            "lead": "Дополнительные инструменты для выбора оборудования и развития каталога.",
            "features": (
                "Всё из тарифа «Развитие»",
                "Сравнение характеристик товаров",
                "Квиз из восьми вопросов с предварительной рекомендацией",
                "Блоки для акций и тематических подборок",
                "Подключение веб-аналитики к аккаунту заказчика",
            ),
        },
    )
    for package in packages:
        amount = (Decimal(package["usd"]) * usd_rate).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        package["byn"] = f"{amount:,.2f}".replace(",", " ").replace(".", ",")
    context = _base_context(
        request,
        title="Коммерческое предложение — АвтоклиматБай",
        description="Три варианта разработки сайта-каталога АвтоклиматБай.",
    )
    context.update(
        packages=packages,
        usd_rate="3,0338",
        rate_date="08.12.2026",
        rate_source="https://api.nbrb.by/exrates/rates/USD?parammode=2&ondate=2026-12-08",
        indexing_enabled=False,
        is_preview=False,
    )
    response = render(request, "web/commercial_proposal.html", context)
    response["X-Robots-Tag"] = "noindex, nofollow, noarchive"
    return response


def about(request):
    return render(
        request,
        "web/about.html",
        _base_context(
            request,
            title="О компании — АвтоклиматБай",
            description=(
                "Направления работы АвтоклиматБай: климатическое оборудование "
                "и обслуживание автомобилей."
            ),
        ),
    )


def contacts(request):
    return render(
        request,
        "web/contacts.html",
        _base_context(
            request,
            title="Контакты — АвтоклиматБай",
            description=(
                "Предварительная карточка АвтоклиматБай на Яндекс Картах. "
                "Контактные данные уточняются."
            ),
        ),
    )


def privacy(request):
    return render(
        request,
        "web/privacy.html",
        _base_context(
            request,
            title="Персональные данные — АвтоклиматБай",
            description="Информация о подготовке политики обработки персональных данных.",
        ),
    )


def robots(request):
    if settings.PUBLIC_INDEXING_ENABLED:
        sitemap_url = request.build_absolute_uri(reverse("web:sitemap"))
        content = f"User-agent: *\nAllow: /\nSitemap: {sitemap_url}\n"
    else:
        content = "User-agent: *\nDisallow: /\n"
    return HttpResponse(content, content_type="text/plain; charset=utf-8")
