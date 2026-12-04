"""Isolated automated tests; never deploy this module."""

from .base import *  # noqa: F403

SECRET_KEY = "automated-tests-only-not-a-production-secret"
ALLOWED_HOSTS = ["testserver"]
TESTING = True
SMS_BACKEND = "fake"
OTP_SECRET = "automated-tests-only-otp-secret"
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
