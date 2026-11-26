"""Deployment settings must be testable without hosted credentials or a database."""
import os
import runpy
from pathlib import Path
from unittest.mock import patch

from django.test import SimpleTestCase


class DeploymentSettingsTests(SimpleTestCase):
    def load(self, **environment):
        with patch.dict(os.environ, environment, clear=True):
            return runpy.run_path(str(Path(__file__).resolve().parents[1] / "weekend_hikes/settings.py"))

    def test_production_requires_a_secret(self):
        with self.assertRaisesRegex(RuntimeError, "DJANGO_SECRET_KEY"):
            self.load()

    def test_render_hostname_tls_and_cookie_settings(self):
        settings = self.load(
            DJANGO_SECRET_KEY="test-only", RENDER_EXTERNAL_HOSTNAME="api-example.onrender.com",
            DJANGO_ALLOWED_HOSTS=" custom.example, ,",
            DJANGO_CSRF_TRUSTED_ORIGINS=" https://web.example, ,",
            DJANGO_TRUST_PROXY="1", PGSSLMODE="require",
        )
        self.assertFalse(settings["DEBUG"])
        self.assertEqual(settings["ALLOWED_HOSTS"], ["custom.example", "api-example.onrender.com"])
        self.assertEqual(settings["CSRF_TRUSTED_ORIGINS"], ["https://web.example"])
        self.assertEqual(settings["DATABASES"]["default"]["OPTIONS"], {"sslmode": "require"})
        self.assertEqual(settings["SECURE_PROXY_SSL_HEADER"], ("HTTP_X_FORWARDED_PROTO", "https"))
        self.assertTrue(settings["SESSION_COOKIE_SECURE"])
        self.assertTrue(settings["CSRF_COOKIE_SECURE"])

    def test_no_empty_csrf_origin_and_proxy_trust_is_opt_in(self):
        settings = self.load(DJANGO_SECRET_KEY="test-only")
        self.assertEqual(settings["CSRF_TRUSTED_ORIGINS"], [])
        self.assertNotIn("SECURE_PROXY_SSL_HEADER", settings)
        local = self.load(DJANGO_DEBUG="1")
        self.assertIn("http://localhost:4321", local["CSRF_TRUSTED_ORIGINS"])
        self.assertFalse(local["SESSION_COOKIE_SECURE"])


class DeploymentStartupTests(SimpleTestCase):
    def test_successful_migration_precedes_server_and_uses_render_port(self):
        import subprocess
        import sys
        from unittest.mock import Mock
        from weekend_hikes import deploy

        calls = Mock()
        with patch.dict(os.environ, {"PORT": "10000"}, clear=True), \
                patch.object(subprocess, "run", calls.migrate), \
                patch.object(os, "execvp", calls.serve):
            deploy.main()
        self.assertEqual([call[0] for call in calls.mock_calls], ["migrate", "serve"])
        calls.migrate.assert_called_once_with(
            [sys.executable, "manage.py", "migrate", "--noinput"], check=True,
        )
        command, args = calls.serve.call_args.args
        self.assertEqual(command, "gunicorn")
        self.assertIn("0.0.0.0:10000", args)
        self.assertNotIn("sh", args)

    def test_failed_migration_does_not_start_server(self):
        import subprocess
        from weekend_hikes import deploy
        with patch.object(subprocess, "run", side_effect=subprocess.CalledProcessError(1, "migrate")), \
                patch.object(os, "execvp") as serve:
            with self.assertRaises(subprocess.CalledProcessError):
                deploy.main()
        serve.assert_not_called()

    def test_default_local_port(self):
        from weekend_hikes import deploy
        with patch.dict(os.environ, {}, clear=True), \
                patch.object(deploy.subprocess, "run"), \
                patch.object(os, "execvp") as serve:
            deploy.main()
        self.assertIn("0.0.0.0:8000", serve.call_args.args[1])
