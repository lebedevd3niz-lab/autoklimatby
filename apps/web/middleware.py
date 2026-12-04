from django.conf import settings


class NoIndexMiddleware:
    """Keep every non-approved deployment out of search indexes."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if not settings.PUBLIC_INDEXING_ENABLED:
            response["X-Robots-Tag"] = "noindex, nofollow, noarchive"
        return response
