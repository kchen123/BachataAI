"""Session secret and cookie flags.

Users and passwords live in bachata.users (core/adapters/users.py); this module only
holds the key that signs the login cookie.
"""
import os
import secrets

IN_CLOUD = bool(os.environ.get("K_SERVICE"))


def load_secret_key() -> str:
    """Session signing key. Required in production (from Secret Manager via env).

    Locally, falls back to a random per-process key (sessions reset on restart).
    """
    key = os.environ.get("SECRET_KEY")
    if key:
        return key
    if os.environ.get("K_SERVICE"):
        raise RuntimeError("SECRET_KEY must be set in production (mount it from Secret Manager).")
    print("WARNING: SECRET_KEY not set; using a random development key.")
    return secrets.token_urlsafe(64)


SECRET_KEY = load_secret_key()
SESSION_COOKIE_SECURE = IN_CLOUD
