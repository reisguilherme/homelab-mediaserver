"""Run with python3 -B -m unittest discover -s scripts -p test_arr_auth.py."""

import base64
import hashlib
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "kubernetes/apps/config"))
import arr_auth


class ArrAuthTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.path = self.directory / "radarr.db"
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript("""
                CREATE TABLE Users (
                    Id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
                    Identifier TEXT NOT NULL, Username TEXT NOT NULL,
                    Password TEXT NOT NULL, Salt TEXT, Iterations INTEGER
                );
                INSERT INTO Users VALUES (
                    19, 'stable-id', 'root', 'zOdV3C5axubP2Kcnyk/k6Py4Tp9CHkG4LTDUmG65I3s=',
                    'AAECAwQFBgcICQoLDA0ODw==', 10000
                );
                CREATE TABLE Library (Title TEXT);
                INSERT INTO Library VALUES ('preserve');
                CREATE TABLE DownloadClients (Settings TEXT);
                INSERT INTO DownloadClients VALUES ('keep');
            """)

    def snapshot(self):
        with closing(sqlite3.connect(self.path)) as db:
            return list(db.iterdump())

    def test_utf8_reference_vector_does_not_rotate(self):
        # Fixed fixture independently derived using Node crypto.pbkdf2Sync.
        before = self.snapshot()
        self.assertFalse(arr_auth.reconcile("radarr", "teste não válido 📦", self.directory))
        self.assertEqual(self.snapshot(), before)

    def test_rotation_preserves_identity_and_other_tables_and_is_idempotent(self):
        salts = set()
        for app in ("radarr", "sonarr", "prowlarr"):
            with self.subTest(app=app):
                path = self.directory / f"{app}.db"
                self.path.rename(path)
                with closing(sqlite3.connect(path)) as db:
                    db.execute("PRAGMA journal_mode=WAL")
                    password = f"fixture-{app}"
                    self.assertTrue(arr_auth.reconcile(app, password, self.directory))
                    self.assertFalse(arr_auth.reconcile(app, password, self.directory))
                    row = db.execute("SELECT * FROM Users").fetchone()
                    self.assertEqual(row[:3], (19, "stable-id", "root"))
                    salt = base64.b64decode(row[4], validate=True)
                    self.assertEqual(len(salt), 16)
                    self.assertEqual(row[5], 10000)
                    digest = hashlib.pbkdf2_hmac("sha512", password.encode(), salt, 10000, 32)
                    self.assertEqual(base64.b64decode(row[3], validate=True), digest)
                    salts.add(salt)
                    self.assertEqual(db.execute("SELECT * FROM Library").fetchall(), [("preserve",)])
                    self.assertEqual(db.execute("SELECT * FROM DownloadClients").fetchall(), [("keep",)])
                path.rename(self.path)
        self.assertEqual(len(salts), 3)

    def assert_refused(self, statement):
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript(statement)
        before = self.snapshot()
        with self.assertRaises(RuntimeError):
            arr_auth.reconcile("radarr", "test", self.directory)
        self.assertEqual(self.snapshot(), before)

    def test_unknown_account(self):
        self.assert_refused("UPDATE Users SET Username='other'")

    def test_ambiguous_accounts(self):
        self.assert_refused("INSERT INTO Users SELECT 20,'other','root',Password,Salt,Iterations FROM Users")

    def test_empty_users(self):
        self.assert_refused("DELETE FROM Users")

    def test_unexpected_hash_format(self):
        self.assert_refused("UPDATE Users SET Iterations=1")

    def test_reject_malformed_base64(self):
        self.assert_refused("UPDATE Users SET Salt='?'")

    def test_unexpected_trigger_rolls_back_all_changes(self):
        self.assert_refused("CREATE TRIGGER side_effect AFTER UPDATE ON Users BEGIN DELETE FROM Library; END")

    def test_refuses_missing_database_unknown_application_and_blank_password(self):
        for app, value in (("prowlarr", "test"), ("../radarr", "test"), ("radarr", "  ")):
            with self.subTest(app=app), self.assertRaises(RuntimeError):
                arr_auth.reconcile(app, value, self.directory)
        self.assertFalse((self.directory / "prowlarr.db").exists())


class ManifestTest(unittest.TestCase):
    def test_forms_mode_and_secret_scope(self):
        for app in ("radarr", "sonarr", "prowlarr"):
            with self.subTest(app=app):
                contents = (ROOT / f"kubernetes/apps/{app}.yaml").read_text()
                init, main = contents.split("\n      containers:\n")
                self.assertIn("type: Recreate", init)
                self.assertIn(f"/run/arr-native-auth/arr_auth.py, {app}]", init)
                self.assertIn("name: mediaserver-secrets, key: ROOT_PASSWORD", init)
                self.assertNotIn("/data", init)
                self.assertNotIn("ROOT_PASSWORD", main)
                # Sonarr's legacy 'true' overrides METHOD and chooses Basic.
                enabled = "false" if app == "sonarr" else "true"
                prefix = app.upper() + "__AUTH__"
                for key, value in [("ENABLED", f'"{enabled}"'), ("METHOD", "Forms"), ("REQUIRED", "Enabled")]:
                    self.assertRegex(main, rf"{prefix}{key}\s+value: {value}\s")


if __name__ == "__main__":
    unittest.main()
