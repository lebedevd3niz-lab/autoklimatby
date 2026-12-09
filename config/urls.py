from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from apps.core.views import admin_guide, healthz

admin.site.login_template = "admin/login_help.html"

urlpatterns = [
    path("healthz/", healthz, name="healthz"),
    path("admin/guide/", admin.site.admin_view(admin_guide), name="admin_guide"),
    path("admin/", admin.site.urls),
    path("", include("apps.web.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
