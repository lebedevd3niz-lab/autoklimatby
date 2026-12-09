from django.contrib import admin
from django.db import connection
from django.http import HttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET


def healthz(request):
    """Minimal readiness check for app and database, without leaking details."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return HttpResponse("ok", content_type="text/plain")


@require_GET
def admin_guide(request):
    """Staff-only, read-only instructions for routine catalogue work."""
    context = {
        **admin.site.each_context(request),
        "title": "Как работать с каталогом",
    }
    return render(request, "admin/catalog_guide.html", context)
