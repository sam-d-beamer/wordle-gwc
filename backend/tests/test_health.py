import os
import unittest
from unittest.mock import MagicMock, patch

import mssql_python
from fastapi.testclient import TestClient

from database import get_connection as connect_to_database
from main import app


class HealthTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    @patch("main.get_connection")
    def test_liveness_does_not_contact_sql_server(self, get_connection):
        response = self.client.get("/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
        get_connection.assert_not_called()

    @patch("main.get_connection")
    def test_readiness_queries_sql_and_closes_the_connection(self, get_connection):
        connection = MagicMock()
        context = get_connection.return_value
        context.__enter__.return_value = connection
        cursor_context = connection.cursor.return_value
        cursor = cursor_context.__enter__.return_value

        response = self.client.get("/ready")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ready"})
        cursor.execute.assert_called_once_with("SELECT 1")
        cursor.fetchone.assert_called_once()
        cursor_context.__exit__.assert_called_once()
        context.__exit__.assert_called_once()

    @patch(
        "main.get_connection",
        side_effect=mssql_python.OperationalError("private diagnostic", "driver detail"),
    )
    def test_readiness_hides_driver_diagnostics(self, _get_connection):
        response = self.client.get("/ready")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"detail": "Database unavailable."})

    @patch.dict(os.environ, {"WORDLE_GWC_DB_PASSWORD": "", "WORDLE_GWC_DB_SERVER": ""})
    def test_readiness_reports_missing_local_credentials(self):
        response = self.client.get("/ready")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"detail": "Database unavailable."})

    @patch.dict(
        os.environ,
        {"WORDLE_GWC_DB_SERVER": "wordle-gwc.database.windows.net", "WORDLE_GWC_DB_PASSWORD": ""},
    )
    @patch("database.mssql_python.connect")
    def test_azure_connection_uses_managed_identity_and_validates_the_certificate(self, connect):
        self.assertIs(connect_to_database(), connect.return_value)
        connect.assert_called_once_with(
            server="wordle-gwc.database.windows.net",
            database="wordle-gwc",
            authentication="ActiveDirectoryMSI",
            encrypt="yes",
            trust_server_certificate="no",
            timeout=60,
        )
