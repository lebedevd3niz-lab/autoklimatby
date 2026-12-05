from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase

from config.database import from_url


class DatabaseUrlTests(SimpleTestCase):
    def test_postgres_url_with_encoded_credentials_and_ssl(self):
        connection = from_url(
            "postgresql://demo:p%40ss%2Fword@db.example.org:6432/catalog?sslmode=require"
        )
        self.assertEqual(connection["NAME"], "catalog")
        self.assertEqual(connection["USER"], "demo")
        self.assertEqual(connection["PASSWORD"], "p@ss/word")
        self.assertEqual(connection["HOST"], "db.example.org")
        self.assertEqual(connection["PORT"], 6432)
        self.assertEqual(connection["OPTIONS"], {"sslmode": "require"})

    def test_rejects_non_postgres_and_unexpected_options(self):
        for value in (
            "sqlite:///data.sqlite3",
            "postgresql://demo@db.example.org/catalog?unknown=1",
            "postgresql://demo@db.example.org/",
        ):
            with self.subTest(value=value), self.assertRaises(ImproperlyConfigured):
                from_url(value)
