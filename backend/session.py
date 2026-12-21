"""Read and write the login cookie.

The format is the one Flask used (itsdangerous URLSafeTimedSerializer, salt
"cookie-session", HMAC-SHA1, compact JSON, cookie "session", 31-day max age), so
cookies issued before Flask was removed stay valid.
"""
import hashlib
import json

from itsdangerous import BadSignature, URLSafeTimedSerializer
from starlette.requests import Request
from starlette.responses import Response

from core import security

COOKIE_NAME = "session"
MAX_AGE = 31 * 24 * 3600


class _CompactJSON:
    @staticmethod
    def dumps(obj) -> str:
        return json.dumps(obj, separators=(",", ":"))

    @staticmethod
    def loads(s):
        return json.loads(s)


class SessionCodec:
    def __init__(self, secret_key: str | bytes | None = None):
        self.cookie_name = COOKIE_NAME
        self.max_age = MAX_AGE
        self._serializer = URLSafeTimedSerializer(
            secret_key or security.SECRET_KEY,
            salt="cookie-session",
            serializer=_CompactJSON,
            signer_kwargs={"key_derivation": "hmac", "digest_method": hashlib.sha1},
        )

    def load(self, request: Request) -> dict:
        raw = request.cookies.get(self.cookie_name)
        if not raw:
            return {}
        try:
            data = self._serializer.loads(raw, max_age=self.max_age)
        except (BadSignature, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def save(self, response: Response, data: dict) -> None:
        response.set_cookie(
            self.cookie_name, self._serializer.dumps(dict(data)),
            httponly=True, samesite="lax", secure=security.SESSION_COOKIE_SECURE, path="/",
        )

    def clear(self, response: Response) -> None:
        response.delete_cookie(self.cookie_name, path="/", httponly=True, samesite="lax",
                               secure=security.SESSION_COOKIE_SECURE)
