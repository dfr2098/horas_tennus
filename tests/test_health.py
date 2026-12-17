import json
import unittest
from unittest.mock import patch
from urllib.request import urlopen

import psycopg
from fastapi import HTTPException

from app.main import database_health


class HealthTests(unittest.TestCase):
    def test_endpoints(self):
        for path, expected in [
            ("/health", {"status": "ok"}),
            ("/health/db", {"status": "ok", "postgis": True}),
        ]:
            with urlopen("http://127.0.0.1:8000" + path, timeout=7) as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(json.load(response), expected)

    def test_probe_role(self):
        with psycopg.connect(connect_timeout=3) as db:
            self.assertEqual(db.execute(
                "SELECT current_user, rolsuper FROM pg_roles WHERE rolname=current_user"
            ).fetchone(), ("attendance_probe", False))

    def test_failure_is_sanitized(self):
        with patch("app.main.psycopg.connect", side_effect=psycopg.Error("private")):
            with self.assertRaises(HTTPException) as error:
                database_health()
        self.assertEqual(error.exception.status_code, 503)
        self.assertNotIn("private", error.exception.detail)
