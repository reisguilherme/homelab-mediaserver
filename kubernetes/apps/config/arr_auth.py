"""Reconcile the existing local root account before the application starts."""

import base64
import binascii
from contextlib import closing
import hashlib
import hmac
import os
from pathlib import Path
import secrets
import sqlite3
import sys


# NzbDrone.Core/Authentication/UserService.cs in Radarr 6.4.4.10685,
# Sonarr 4.0.20.3014 and Prowlarr 3.1.0.5799.
ITERATIONS = 10_000


def derive(password, salt):
    return hashlib.pbkdf2_hmac("sha512", password.encode("utf-8"), salt, ITERATIONS, 32)


def reconcile(app, password, directory=Path("/config")):
    if app not in {"radarr", "sonarr", "prowlarr"} or not password.strip():
        raise RuntimeError("Invalid application or empty password")
    path = directory / f"{app}.db"
    if path.is_symlink() or not path.is_file():
        raise RuntimeError("Expected an existing local database")

    # Recreate stops the main process first. Open rw to avoid creating an
    # empty DB on an unexpected PVC, and serialize the read and update.
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=30)) as db, db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN IMMEDIATE")
        rows = db.execute(
            "SELECT Id, Username, Password, Salt, Iterations FROM Users LIMIT 2"
        ).fetchall()
        if len(rows) != 1 or rows[0][1] != "root":
            raise RuntimeError("Expected exactly one existing root account")
        user_id, _, stored, encoded_salt, iterations = rows[0]
        try:
            salt = base64.b64decode(encoded_salt, validate=True)
            digest = base64.b64decode(stored, validate=True)
        except (TypeError, ValueError, binascii.Error):
            raise RuntimeError("Unexpected credential encoding") from None
        if iterations != ITERATIONS or len(salt) != 16 or len(digest) != 32:
            raise RuntimeError("Unexpected credential format")
        if hmac.compare_digest(digest, derive(password, salt)):
            return False

        salt = secrets.token_bytes(16)
        new_hash = base64.b64encode(derive(password, salt)).decode("ascii")
        new_salt = base64.b64encode(salt).decode("ascii")
        change = db.execute(
            "UPDATE Users SET Password=?, Salt=? WHERE Id=? AND Username='root'",
            (new_hash, new_salt, user_id),
        )
        if change.rowcount != 1 or db.total_changes != 1:
            raise RuntimeError("Unexpected write count, rolling back")
        return True


if __name__ == "__main__":
    try:
        changed = reconcile(sys.argv[1], os.environ.pop("ROOT_PASSWORD", ""))
    except sqlite3.Error as exc:
        code = getattr(exc, "sqlite_errorname", type(exc).__name__)
        raise SystemExit(f"Native login database error: {code}") from None
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from None
    print("Native root credential updated" if changed else "Native root credential verified")
