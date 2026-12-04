from django.contrib.sitemaps import Sitemap
from django.urls import reverse

from apps.catalog.models import Category, Product

from .views import visible_category_ids


class StaticSitemap(Sitemap):
    priority = 0.6

    def items(self):
        return ["home", "catalog", "services", "about", "contacts"]

    def location(self, item):
        return reverse(f"web:{item}")


class CategorySitemap(Sitemap):
    priority = 0.5

    def items(self):
        return Category.objects.filter(pk__in=visible_category_ids())

    def location(self, item):
        return reverse("web:category", kwargs={"slug": item.slug})


class ProductSitemap(Sitemap):
    priority = 0.7

    def items(self):
        return Product.objects.filter(
            category_id__in=visible_category_ids(), status=Product.Status.PUBLISHED
        )

    def location(self, item):
        return reverse("web:product", kwargs={"slug": item.slug})


sitemaps = {"pages": StaticSitemap, "categories": CategorySitemap, "products": ProductSitemap}
