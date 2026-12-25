"""A folder on disk that behaves like the parts of the GCS bucket API PASO uses.

Blob names map to files under the root (path traversal is rejected). `public_url` keeps the
canonical bucket URL shape so stored rows look like production rows; the browser never sees
it because /media/* routes redirect to /local-media/<name> in local mode.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

BUCKET = "bachataai-videos"
PREFIX = f"https://storage.googleapis.com/{BUCKET}/"


class LocalBlob:
    def __init__(self, root: Path, name: str):
        p = (root / name).resolve()
        if root.resolve() not in p.parents and p != root.resolve():
            raise ValueError("blob name escapes the local bucket")
        self.root, self.name, self.path = root, name, p
        self.generation = None

    @property
    def public_url(self):
        return PREFIX + self.name

    def exists(self):
        return self.path.is_file()

    def reload(self):
        if not self.exists():
            raise FileNotFoundError(self.name)
        self.generation = int(self.path.stat().st_mtime_ns)

    def download_as_bytes(self, **_):
        return self.path.read_bytes()

    def download_as_text(self, encoding="utf-8", **_):
        return self.path.read_text(encoding=encoding)

    def upload_from_file(self, fileobj, content_type=None, rewind=False, **_):
        if rewind:
            fileobj.seek(0)
        self.upload_from_string(fileobj.read())

    def download_to_filename(self, filename, **_):
        shutil.copyfile(self.path, filename)

    def upload_from_string(self, data, content_type=None, **_):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".part")
        tmp.write_bytes(data.encode() if isinstance(data, str) else data)
        os.replace(tmp, self.path)

    def upload_from_filename(self, filename, content_type=None, **_):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(filename, self.path)

    def open(self, mode="rb"):
        if "w" in mode:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        return open(self.path, mode)

    def delete(self):
        self.path.unlink(missing_ok=False)


class LocalBucket:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.name = BUCKET

    def blob(self, name):
        return LocalBlob(self.root, name)

    def get_blob(self, name):
        b = self.blob(name)
        return b if b.exists() else None


class LocalClient:
    def __init__(self, root: Path):
        self._bucket = LocalBucket(root)

    def bucket(self, name):
        return self._bucket
