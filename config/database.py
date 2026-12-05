"""PostgreSQL connection settings for local and hosted environments."""

from urllib.parse import parse_qsl, unquote, urlsplit

from django.core.exceptions import ImproperlyConfigured


def from_url(value):
    """Read a PostgreSQL URL without changing the project's database engine."""
    try:
        parsed = urlsplit(value)
        if parsed.scheme not in {"postgres", "postgresql"}:
            raise ValueError("unsupported scheme")
        if not parsed.hostname or not parsed.path.lstrip("/"):
            raise ValueError("missing host or database name")
        options = dict(parse_qsl(parsed.query, keep_blank_values=False))
        allowed_options = {"sslmode", "channel_binding", "connect_timeout"}
        if options.keys() - allowed_options:
            raise ValueError("unsupported connection option")
        return {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": unquote(parsed.path.lstrip("/")),
            "USER": unquote(parsed.username or ""),
            "PASSWORD": unquote(parsed.password or ""),
            "HOST": parsed.hostname,
            "PORT": parsed.port or 5432,
            "CONN_MAX_AGE": 60,
            "OPTIONS": options,
        }
    except ValueError as exc:
        raise ImproperlyConfigured("DATABASE_URL must be a valid PostgreSQL URL.") from exc
