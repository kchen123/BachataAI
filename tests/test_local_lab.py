"""Local founder build: schema-driven persistent store, disk bucket, and the local (FastAPI) app
(persistence across restarts, upload, synthetic labelling, no database or paid AI).
Offline; the app test runs in a subprocess so its monkeypatching can't leak into other tests."""

import json
import subprocess
import sys
import textwrap
from datetime import date, datetime
from pathlib import Path

import pytest

from core.local_lab.bucket import LocalBucket
from core.local_lab.schema import load_schema
from core.local_lab.store import LocalStore

ROOT = Path(__file__).resolve().parent.parent
MIGRATIONS = ROOT / "migrations"


def test_schema_reads_columns_defaults_and_foreign_keys():
    s = load_schema(MIGRATIONS)
    v = s["bachata.videos"].columns
    assert v["has_pose"].default is False and v["role_labels"].type == "jsonb" and v["created_at"].default == "now"
    m = s["bachata.repertoire_moves"].columns
    assert m["status"].default == "learning" and m["ease"].default == 2.5
    mi = s["bachata.move_instances"].columns
    assert (mi["video_id"].ref_table, mi["video_id"].on_delete) == ("bachata.videos", "cascade")
    runs = s["bachata.arena_runs"].columns
    assert runs["video_id"].on_delete == "set null"
    assert "scorecards" not in " ".join(s)  # dropped by migration 017


@pytest.fixture
def store(tmp_path):
    return LocalStore(tmp_path / "db", MIGRATIONS)


def test_store_behaves_like_postgres(store):
    u = store.add("bachata.users", {"username": "a", "role": "user"})
    v = store.add("bachata.videos", {"title": "b", "user_id": u["id"], "role_labels": '{"0": "lead"}'})
    assert v["has_pose"] is False and v["folder_id"] is None and isinstance(v["created_at"], datetime)
    assert v["role_labels"] == {"0": "lead"}  # JSON string decoded like psycopg2 does
    g = store.add("bachata.user_goals", {"user_id": u["id"], "skill_key": "timing", "target": 70, "deadline": "2027-01-31"})
    assert g["deadline"] == date(2027, 1, 31) and g["status"] == "active"
    store.add("bachata.videos", {"title": "a", "user_id": u["id"]})
    assert [r["title"] for r in store.select("bachata.videos", {"user_id": u["id"]}, order_by="title")] == ["a", "b"]
    assert [r["title"] for r in store.select("bachata.videos", None, order_by="id DESC", limit=1)] == ["a"]
    assert len(store.select("bachata.videos", {"id": [v["id"], 999]})) == 1
    before = v["updated_at"]
    assert store.update("bachata.videos", v["id"], {"title": "c"})["updated_at"] >= before


def test_store_cascades_and_sets_null(store):
    u = store.add("bachata.users", {"username": "a"})
    v = store.add("bachata.videos", {"title": "x", "user_id": u["id"]})
    mv = store.add("bachata.repertoire_moves", {"user_id": u["id"], "move_key": "k", "name": "n"})
    inst = store.add("bachata.move_instances", {"user_id": u["id"], "repertoire_move_id": mv["id"], "video_id": v["id"], "start_sec": 1})
    s = store.add("bachata.arena_sessions", {"user_id": u["id"]})
    run = store.add("bachata.arena_runs", {"session_id": s["id"], "user_id": u["id"], "round_no": 1, "video_id": v["id"]})
    assert store.delete("bachata.videos", v["id"])
    assert store.get("bachata.move_instances", inst["id"]) is None          # ON DELETE CASCADE
    assert store.get("bachata.arena_runs", run["id"])["video_id"] is None  # ON DELETE SET NULL
    assert store.get("bachata.repertoire_moves", mv["id"])                 # unrelated rows kept


def test_store_persists_across_restarts(tmp_path):
    a = LocalStore(tmp_path / "db", MIGRATIONS)
    u = a.add("bachata.users", {"username": "keep"})
    b = LocalStore(tmp_path / "db", MIGRATIONS)
    assert b.get("bachata.users", u["id"])["username"] == "keep"
    assert b.add("bachata.users", {"username": "next"})["id"] == u["id"] + 1  # ids continue


def test_bucket_roundtrip_and_rejects_path_escape(tmp_path):
    bk = LocalBucket(tmp_path / "media")
    b = bk.blob("poses/1.json")
    assert not b.exists()
    b.upload_from_string('{"a": 1}')
    assert b.exists() and json.loads(b.download_as_bytes()) == {"a": 1}
    assert b.public_url.endswith("/bachataai-videos/poses/1.json")
    b.reload()
    assert b.generation
    with pytest.raises(ValueError):
        bk.blob("../outside.txt")
    b.delete()
    assert not b.exists()


APP_SCRIPT = textwrap.dedent("""
    import json, os, sys, warnings
    warnings.simplefilter("ignore")
    sys.path.insert(0, {root!r})
    os.environ.pop("PASO_LLM_PROVIDER", None)
    os.environ["PASO_LLM_PROVIDER"] = "offline"
    os.environ.pop("K_SERVICE", None)
    from fastapi.testclient import TestClient
    from core.local_lab.app import create_local_app
    from core.adapters import repository as repo_mod
    app = create_local_app({work!r})
    c = TestClient(app, client=("127.0.0.1", 50000), follow_redirects=False)
    out = {{}}
    lib = c.get("/api/studio/library").json()["videos"]
    out["titles"] = sorted(v["title"] for v in lib)
    if {step!r} == "first":
        vid = [v["id"] for v in lib if v["title"] == "SYNTHETIC DEMO couple (take 1)"][0]
        r = c.post(f"/api/videos/{{vid}}/markers", json={{"t_sec": 1.5, "kind": "note", "label": "keep me"}})
        out["marker"] = r.status_code
        up = c.post("/api/videos/upload-url", json={{"filename": "my clip.mp4"}}).json()
        out["upload_url"] = up["upload_url"]
        out["upload_video_url"] = up["video"]["gcs_url"]
        out["bad_type"] = c.post("/api/videos/upload-url", json={{"filename": "notes.exe"}}).status_code
        r = c.put(up["upload_url"], content=b"\\x00\\x00\\x00\\x18ftypmp42" + b"0" * 64)
        out["put"] = r.status_code
        out["served"] = c.get(f"/media/video/{{up['video']['id']}}").headers.get("location")
        out["file"] = c.get(out["served"]).status_code
        out["guessed"] = c.get("/local-media/..%2Fdata%2Fpaso_local.db").status_code
        remote = TestClient(app, client=("10.0.0.5", 50000), follow_redirects=False)
        out["remote"] = remote.get("/studio").status_code
        out["remote_api"] = remote.get("/api/studio/library").status_code
        try:
            repo_mod.DatabaseAdapter._get_pool()
            out["db"] = "connected"
        except RuntimeError as e:
            out["db"] = str(e)
        out["llm"] = c.get("/api/coach/status").json()
    else:
        vids = {{v["title"]: v["id"] for v in lib}}
        m = c.get(f"/api/videos/{{vids['SYNTHETIC DEMO couple (take 1)']}}/markers").json()
        out["labels"] = [x["label"] for x in m["markers"]]
    print("RESULT" + json.dumps(out, default=str))
""")


def _run(work, step):
    p = subprocess.run([sys.executable, "-c", APP_SCRIPT.format(root=str(ROOT), work=str(work), step=step)],
                       capture_output=True, text=True, timeout=300, cwd=str(ROOT))
    line = next((l for l in p.stdout.splitlines() if l.startswith("RESULT")), None)
    assert line, p.stdout[-2000:] + p.stderr[-4000:]
    return json.loads(line[6:])


def test_local_app_seeds_labelled_demo_uploads_and_persists(tmp_path):
    work = tmp_path / "paso_local"
    first = _run(work, "first")
    assert {"SYNTHETIC DEMO couple (take 1)", "SYNTHETIC DEMO couple (take 2)"} <= set(first["titles"])
    assert first["marker"] == 201 and first["put"] == 200
    assert first["upload_url"].startswith("/local-upload/")
    assert first["served"].startswith("/local-media/uploads/") and "storage.googleapis.com" not in first["served"]
    assert first["upload_video_url"] == f"/media/video/{first['upload_url'].rsplit('/', 1)[1]}"
    assert first["bad_type"] == 400                    # only supported video types
    assert first["file"] == 200 and first["guessed"] == 404
    assert first["remote"] == 403 and first["remote_api"] == 403  # local build answers this computer only
    assert "never connects" in first["db"]             # no real database, ever
    second = _run(work, "second")                      # restart: same data folder
    assert "keep me" in second["labels"]
    assert "my clip" in second["titles"]
    assert sum(t.startswith("SYNTHETIC DEMO") for t in second["titles"]) == 2  # demo not seeded twice
