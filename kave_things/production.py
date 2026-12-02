"""Production settings for KAVE Things (PythonAnywhere-friendly)."""
from .settings import *  # noqa: F401,F403

import os

DEBUG = False
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "replace-with-a-long-random-production-key")

ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get("DJANGO_ALLOWED_HOSTS", "yourusername.pythonanywhere.com").split(",")
    if host.strip()
]
CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "https://yourusername.pythonanywhere.com").split(",")
    if origin.strip()
]

SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_HSTS_SECONDS", "31536000"))
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"

ALLOWED_HOSTS.append("localhost")
ALLOWED_HOSTS.append("127.0.0.1")
