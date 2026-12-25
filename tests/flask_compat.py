"""Test adapter: lets the Flask-style API tests (app.test_client(), get_json(), session_transaction())
run unchanged against the FastAPI app. Only the test harness is adapted; assertions stay as written."""
from contextlib import contextmanager

from fastapi.testclient import TestClient


class CompatClient:
    def __init__(self, fastapi_app):
        self.app = fastapi_app
        self._c = TestClient(fastapi_app, follow_redirects=False)
        self._session: dict = {}

    @staticmethod
    def _wrap(resp):
        def get_json(silent=False):
            try:
                return resp.json()
            except ValueError:
                if silent:
                    return None
                raise
        resp.get_json = get_json
        resp.data = resp.content
        resp.get_data = lambda as_text=False: resp.text if as_text else resp.content
        return resp

    def open(self, method, url, *, json=None, data=None, query_string=None, headers=None,
             follow_redirects=False, content_type=None, **kw):
        h = dict(headers or {})
        if content_type:
            h["Content-Type"] = content_type
        args = {}
        if json is not None:
            args["json"] = json
        elif data is not None:
            if isinstance(data, (bytes, str)):
                args["content"] = data
            else:
                files = {k: v for k, v in data.items() if isinstance(v, tuple)}
                form = {k: v for k, v in data.items() if not isinstance(v, tuple)}
                if files:
                    args["files"] = {k: (v[1], v[0]) if len(v) == 2 else v for k, v in files.items()}
                args["data"] = form
        if query_string:
            args["params"] = query_string
        resp = self._c.request(method.upper(), url, headers=h, follow_redirects=follow_redirects, **args, **kw)
        return self._wrap(resp)

    def get(self, url, **kw): return self.open("GET", url, **kw)
    def post(self, url, **kw): return self.open("POST", url, **kw)
    def put(self, url, **kw): return self.open("PUT", url, **kw)
    def patch(self, url, **kw): return self.open("PATCH", url, **kw)
    def delete(self, url, **kw): return self.open("DELETE", url, **kw)

    @contextmanager
    def session_transaction(self):
        s = dict(self._session)
        yield s
        self._session = s
        codec = self.app.state.sessions
        self._c.cookies.set(codec.cookie_name, codec._serializer.dumps(s))


class CompatApp:
    """Wraps the FastAPI app with the bits of Flask's app API the tests use."""

    def __init__(self, fastapi_app):
        self.fastapi = fastapi_app
        self.config = {"TESTING": True}

    def test_client(self):
        return CompatClient(self.fastapi)
