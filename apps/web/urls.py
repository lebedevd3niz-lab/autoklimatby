from django.contrib.sitemaps.views import sitemap
from django.http import Http404
from django.urls import path

from . import views
from .sitemaps import sitemaps

app_name = "web"


def sitemap_if_enabled(request):
    from django.conf import settings

    if not settings.PUBLIC_INDEXING_ENABLED:
        raise Http404
    return sitemap(request, sitemaps=sitemaps)


urlpatterns = [
    path("", views.home, name="home"),
    path("catalog/", views.catalog, name="catalog"),
    path("categories/", views.categories, name="categories"),
    path("brands/", views.brands, name="brands"),
    path("selection/", views.equipment_quiz, name="equipment_quiz"),
    path("catalog/category/<str:slug>/", views.category, name="category"),
    path("product/<str:slug>/", views.product, name="product"),
    path("services/", views.services, name="services"),
    path("commercial-proposal/", views.commercial_proposal, name="commercial_proposal"),
    path("about/", views.about, name="about"),
    path("contacts/", views.contacts, name="contacts"),
    path("privacy/", views.privacy, name="privacy"),
    path("robots.txt", views.robots, name="robots"),
    path("sitemap.xml", sitemap_if_enabled, name="sitemap"),
]
