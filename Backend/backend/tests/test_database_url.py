"""Connection strings from hosts such as Neon must end up on the psycopg2 driver this app installs."""

import unittest

from sqlalchemy.engine import make_url

from app.core.config import database_url


class DatabaseUrlTests(unittest.TestCase):
    def test_plain_and_newer_driver_names_become_psycopg2(self):
        for scheme in ("postgres", "postgresql", "postgresql+psycopg", "postgresql+psycopg2"):
            url = database_url(f"{scheme}://user:p%40ss@host.neon.tech/db?sslmode=require")
            self.assertEqual(make_url(url).get_dialect().driver, "psycopg2", scheme)
            self.assertTrue(url.endswith("user:p%40ss@host.neon.tech/db?sslmode=require"))

    def test_other_urls_are_left_alone(self):
        for url in ("sqlite://", "mysql://u@h/d"):
            self.assertEqual(database_url(url), url)


if __name__ == "__main__":
    unittest.main()
