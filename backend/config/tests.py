import json
import os
import subprocess
import sys
from pathlib import Path

from django.test import SimpleTestCase, TestCase
from django.urls import reverse


BACKEND_DIR = Path(__file__).resolve().parent.parent
PRODUCTION_ENV_KEYS = {
    "DJANGO_DEBUG",
    "DJANGO_SECRET_KEY",
    "DJANGO_ALLOWED_HOSTS",
    "DJANGO_CSRF_TRUSTED_ORIGINS",
    "DJANGO_DATABASE_ENGINE",
    "DJANGO_SECURE_SSL_REDIRECT",
    "DJANGO_SESSION_COOKIE_SECURE",
    "DJANGO_CSRF_COOKIE_SECURE",
    "DJANGO_SECURE_HSTS_SECONDS",
    "DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS",
    "DJANGO_SECURE_HSTS_PRELOAD",
    "DJANGO_LOG_LEVEL",
    "POSTGRES_DB",
    "POSTGRES_USER",
    "POSTGRES_PASSWORD",
    "POSTGRES_HOST",
    "POSTGRES_PORT",
    "POSTGRES_CONN_MAX_AGE",
    "WECHAT_MINIPROGRAM_APP_ID",
    "WECHAT_MINIPROGRAM_APP_SECRET",
    "WECHAT_BOT_API_TOKEN",
    "WECHAT_BOT_LEASE_SECONDS",
}


class HealthEndpointTests(TestCase):
    def test_health_endpoint_is_public_and_healthy(self):
        response = self.client.get(reverse("api-health"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "status": "ok",
                "service": "jyansou-api",
            },
        )


class ProductionSettingsTests(SimpleTestCase):
    maxDiff = None

    def run_settings_import(self, overrides):
        process_env = os.environ.copy()
        for key in PRODUCTION_ENV_KEYS:
            process_env.pop(key, None)
        process_env.update(overrides)
        code = """
import json
from config import settings
print(json.dumps({
    "debug": settings.DEBUG,
    "allowed_hosts": settings.ALLOWED_HOSTS,
    "csrf_origins": settings.CSRF_TRUSTED_ORIGINS,
    "database": settings.DATABASES["default"],
    "ssl_redirect": settings.SECURE_SSL_REDIRECT,
    "session_cookie_secure": settings.SESSION_COOKIE_SECURE,
    "csrf_cookie_secure": settings.CSRF_COOKIE_SECURE,
}))
"""
        return subprocess.run(
            [sys.executable, "-c", code],
            cwd=BACKEND_DIR,
            env=process_env,
            capture_output=True,
            text=True,
            check=False,
        )

    def production_env(self):
        return {
            "DJANGO_DEBUG": "false",
            "DJANGO_SECRET_KEY": "test-only-production-secret-key",
            "DJANGO_ALLOWED_HOSTS": "api.example.com,admin.example.com",
            "DJANGO_CSRF_TRUSTED_ORIGINS": "https://admin.example.com",
            "DJANGO_DATABASE_ENGINE": "postgresql",
            "POSTGRES_DB": "jyansou",
            "POSTGRES_USER": "jyansou",
            "POSTGRES_PASSWORD": "test-only-database-password",
            "POSTGRES_HOST": "127.0.0.1",
            "POSTGRES_PORT": "5433",
            "WECHAT_MINIPROGRAM_APP_ID": "test-app-id",
            "WECHAT_MINIPROGRAM_APP_SECRET": "test-app-secret",
            "WECHAT_BOT_API_TOKEN": "test-only-bot-token",
        }

    def test_production_uses_postgresql_and_secure_defaults(self):
        result = self.run_settings_import(self.production_env())

        self.assertEqual(result.returncode, 0, result.stderr)
        imported = json.loads(result.stdout)
        self.assertFalse(imported["debug"])
        self.assertEqual(
            imported["allowed_hosts"],
            ["api.example.com", "admin.example.com"],
        )
        self.assertEqual(imported["csrf_origins"], ["https://admin.example.com"])
        self.assertEqual(
            imported["database"]["ENGINE"],
            "django.db.backends.postgresql",
        )
        self.assertEqual(imported["database"]["PORT"], 5433)
        self.assertTrue(imported["ssl_redirect"])
        self.assertTrue(imported["session_cookie_secure"])
        self.assertTrue(imported["csrf_cookie_secure"])

    def test_production_rejects_sqlite(self):
        production_env = self.production_env()
        production_env["DJANGO_DATABASE_ENGINE"] = "sqlite"

        result = self.run_settings_import(production_env)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("SQLite is only supported", result.stderr)

    def test_production_requires_all_database_credentials(self):
        production_env = self.production_env()
        del production_env["POSTGRES_PASSWORD"]

        result = self.run_settings_import(production_env)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("POSTGRES_PASSWORD is required", result.stderr)

    def test_production_requires_allowed_hosts(self):
        production_env = self.production_env()
        del production_env["DJANGO_ALLOWED_HOSTS"]

        result = self.run_settings_import(production_env)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("DJANGO_ALLOWED_HOSTS is required", result.stderr)

    def test_production_requires_bot_token(self):
        production_env = self.production_env()
        del production_env["WECHAT_BOT_API_TOKEN"]

        result = self.run_settings_import(production_env)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("WECHAT_BOT_API_TOKEN is required", result.stderr)
