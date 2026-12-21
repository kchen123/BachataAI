"""Session secret and cookie flags.

Users and passwords live in bachata.users (core/adapters/users.py); this module only
holds the key that signs the login cookie.
"""
import os

IN_CLOUD = bool(os.environ.get("K_SERVICE"))

# Production (Cloud Run) must get SECRET_KEY from Secret Manager. Locally a fixed dev
# key is used so logins survive `--reload` restarts.
SECRET_KEY = os.environ.get("SECRET_KEY") or (None if IN_CLOUD else "bachata-dev-key")
if not SECRET_KEY:
    raise RuntimeError("SECRET_KEY is not set")

SESSION_COOKIE_SECURE = IN_CLOUD
