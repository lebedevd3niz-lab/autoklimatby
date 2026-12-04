from django.db import connection
from django.http import HttpResponse


def healthz(request):
    """Minimal readiness check for app and database, without leaking details."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return HttpResponse("ok", content_type="text/plain")
