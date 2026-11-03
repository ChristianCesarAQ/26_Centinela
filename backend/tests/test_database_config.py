"""Pruebas de configuración de conexión sin requerir un servidor PostgreSQL"""

import os
import unittest
from unittest.mock import patch

from app.db.database import database_url


class DatabaseConfigTests(unittest.TestCase):
    def test_builds_url_from_postgres_variables(self):
        with patch.dict(
            os.environ,
            {
                "POSTGRES_USER": "centinela",
                "POSTGRES_PASSWORD": "p@ss:word",
                "POSTGRES_DB": "centinela_db",
                "POSTGRES_HOST": "db",
                "POSTGRES_PORT": "5432",
            },
            clear=True,
        ):
            self.assertEqual(
                database_url(),
                "postgresql+psycopg://centinela:p%40ss%3Aword@db:5432/centinela_db",
            )

    def test_database_url_takes_precedence(self):
        with patch.dict(
            os.environ,
            {
                "DATABASE_URL": "postgresql+psycopg://user:password@custom/db",
                "POSTGRES_USER": "ignored",
                "POSTGRES_PASSWORD": "ignored",
                "POSTGRES_DB": "ignored",
            },
            clear=True,
        ):
            self.assertEqual(database_url(), os.environ["DATABASE_URL"])

    def test_missing_configuration_is_explicit(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "DATABASE_URL"):
                database_url()


if __name__ == "__main__":
    unittest.main()
