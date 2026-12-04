from django.test import TestCase


class HealthTests(TestCase):
    def test_readiness_checks_database(self):
        self.assertEqual(self.client.get("/healthz/").status_code, 200)
