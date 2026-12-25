"""Build the real PASO FastAPI app wired for local founder testing (no cloud, no production).

- Data: persistent LocalStore file (survives restarts).
- Media: a local folder acting as the bucket; /media/* redirects to /local-media/<name>.
- Uploads: the Studio upload button stores files on this computer.
- Pose: "Analyse" runs MediaPipe on this computer's CPU (one job at a time).
- A single local founder account, auto-signed-in, reachable from 127.0.0.1 only.
- First run seeds a clearly labelled SYNTHETIC demo (video, pose and rhythm) in its own folder.

Production code is untouched: this module only monkeypatches it inside the local process, and
its routes are passed to backend.main.create_app(override_routers=...), so they are matched
before the cloud versions and before the React catch-all.
"""

import json
import os
import queue
import sys
import threading
import time
import traceback
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SYNTHETIC_FOLDER = "SYNTHETIC DEMO (not real dancing)"
LOCAL_USERNAME = "founder"
LOOPBACK = ("127.0.0.1", "::1")

BANNER = """<div id="pasoLocalBadge" style="position:fixed;left:10px;bottom:10px;z-index:40;
background:rgba(20,20,24,.88);color:#ffb86b;border:1px solid #ffb86b55;border-radius:8px;
padding:5px 10px;font:12px/1.3 system-ui,sans-serif;pointer-events:none">
PASO local founder build · data stays on this computer</div>"""


def _pose_model(work: Path) -> Path:
    return work / "models" / "pose_landmarker_full.task"


class LocalOnlyMiddleware:
    """Answer requests from this computer only."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            host = (scope.get("client") or ("", 0))[0]
            if host not in LOOPBACK:
                from starlette.responses import PlainTextResponse
                return await PlainTextResponse("PASO local build is reachable from this computer only",
                                               403)(scope, receive, send)
        await self.app(scope, receive, send)


class BadgeMiddleware:
    """Add the 'local founder build' badge to HTML pages."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "GET":
            return await self.app(scope, receive, send)
        start: dict = {}
        chunks: list[bytes] = []

        async def wrapped(message):
            if message["type"] == "http.response.start":
                ctype = dict(message.get("headers") or []).get(b"content-type", b"")
                if message["status"] == 200 and ctype.startswith(b"text/html"):
                    start.update(message)
                    return
                return await send(message)
            if message["type"] == "http.response.body" and start:
                chunks.append(message.get("body", b""))
                if message.get("more_body"):
                    return
                body = b"".join(chunks)
                if b"</body>" in body and b"pasoLocalBadge" not in body:
                    body = body.replace(b"</body>", BANNER.encode() + b"</body>", 1)
                headers = [(k, v) for k, v in start.get("headers", []) if k.lower() != b"content-length"]
                headers.append((b"content-length", str(len(body)).encode()))
                await send({**start, "headers": headers})
                return await send({"type": "http.response.body", "body": body})
            return await send(message)

        await self.app(scope, receive, wrapped)


def _patch_storage(client) -> None:
    """Point every loaded module's GCS client at the local bucket."""
    from core.adapters import storage as storage_mod
    original = storage_mod._get_client
    local = lambda: client  # noqa: E731
    storage_mod._get_client = local
    for name, mod in list(sys.modules.items()):
        if mod is None or not name.startswith(("backend", "core")) or name == "core.adapters.storage":
            continue
        for attr in ("_gcs", "_gcs_client", "_get_client"):
            if getattr(mod, attr, None) is original:
                setattr(mod, attr, local)
    storage_mod.signed_url = lambda name: f"/local-media/{name}"


def create_local_app(work: Path, seed_demo: bool = True):
    if os.environ.get("K_SERVICE"):
        raise RuntimeError("The PASO local build must never run on Cloud Run")
    work = Path(work)
    for d in ("data", "media", "models"):
        (work / d).mkdir(parents=True, exist_ok=True)

    from unittest.mock import MagicMock

    from core.adapters import repository as repo_mod
    from core.local_lab.bucket import LocalClient
    from core.local_lab.store import LocalStore

    # ── data store ─────────────────────────────────────────────────────────
    store = LocalStore(work / "data" / "paso_local.db", ROOT / "migrations")
    def _no_database(cls):
        raise RuntimeError("PASO local build never connects to a real database")
    repo_mod.DatabaseAdapter._get_pool = classmethod(_no_database)
    repo_mod.DatabaseAdapter.get_conn = classmethod(lambda cls: MagicMock())
    repo_mod.DatabaseAdapter.put_conn = classmethod(lambda cls, c: None)
    repo_mod.Repository.add = lambda self, t, d: store.add(t, d)
    repo_mod.Repository.get = lambda self, t, i: store.get(t, i)
    repo_mod.Repository.select = lambda self, t, filters=None, order_by=None, limit=None, offset=None: \
        store.select(t, filters, order_by, limit, offset)
    repo_mod.Repository.update = lambda self, t, i, d: store.update(t, i, d)
    repo_mod.Repository.delete = lambda self, t, i: store.delete(t, i)
    repo_mod.Repository.execute = lambda self, sql, params=None, fetch=None: store.execute(sql, params, fetch)

    from core.adapters.folders import FoldersAdapter

    def breadcrumbs(self, folder_id):
        out, seen = [], set()
        while folder_id and folder_id not in seen:
            seen.add(folder_id)
            f = store.get("bachata.folders", folder_id)
            if not f:
                break
            out.append({"id": f["id"], "name": f["name"]})
            folder_id = f.get("parent_id")
        return list(reversed(out))
    FoldersAdapter.get_breadcrumbs = breadcrumbs

    # ── app (imported only now, so the patches above are in place first) ──
    os.environ.setdefault("SECRET_KEY", uuid.uuid4().hex + uuid.uuid4().hex)
    from fastapi import APIRouter, Body, Depends, HTTPException, Request
    from fastapi.responses import FileResponse, JSONResponse

    from backend.main import create_app
    from backend.ownership import current_user, owned_folder_or_404, owned_video_or_404
    from backend.routers import analysis
    from backend.routers import videos
    from backend.session import SessionCodec

    # ── media ──────────────────────────────────────────────────────────────
    client = LocalClient(work / "media")
    bucket = client.bucket("bachataai-videos")
    import core.pose_features  # noqa: F401  (loaded so its client is patched too)
    _patch_storage(client)
    cfg_blob = bucket.blob("config/app_config.json")
    if not cfg_blob.exists() and (ROOT / "default_app_config.json").exists():
        cfg_blob.upload_from_string((ROOT / "default_app_config.json").read_bytes())

    # ── local founder account, auto-signed-in ──────────────────────────────
    founder = next(iter(store.select("bachata.users", {"username": LOCAL_USERNAME})), None)
    if not founder:
        founder = store.add("bachata.users", {"username": LOCAL_USERNAME, "display_name": "Founder (local)",
                                               "role": "admin", "password_hash": "!local-only-no-login"})
    founder_id = founder["id"]

    class LocalSessions(SessionCodec):
        def load(self, request):
            data = super().load(request)
            if not data.get("logged_in"):
                data = {"logged_in": True, "user_id": founder_id, "username": LOCAL_USERNAME}
            return data

    local = APIRouter(include_in_schema=False)

    @local.get("/local-media/{name:path}")
    def local_media(name: str, user: dict = Depends(current_user)):
        # Only reachable through /media/* redirects, which already checked ownership.
        # Re-check here so a guessed name can't bypass it.
        _check_media_owner(store, name, user["id"])
        try:
            blob = bucket.blob(name)
        except ValueError:
            raise HTTPException(status_code=404, detail="not found")
        if not blob.exists():
            raise HTTPException(status_code=404, detail="not found")
        return FileResponse(blob.path, headers={"Cache-Control": "no-cache"})

    # ── uploads (Studio upload button) ─────────────────────────────────────
    @local.post("/api/videos/upload-url")
    def upload_url(body: dict | None = Body(default=None), user: dict = Depends(current_user)):
        body = body or {}
        owned_folder_or_404(body.get("folder_id"), user)
        original = body.get("filename") or "video.mp4"
        ext, ct = videos.upload_type(original)
        filename = f"uploads/{uuid.uuid4().hex}{ext}"
        title = os.path.splitext(original)[0]
        v = videos.VideosAdapter(videos.get_repo()).create(
            title, user["id"], body.get("folder_id"), filename=filename,
            gcs_url=bucket.blob(filename).public_url)
        return {"upload_url": f"/local-upload/{v['id']}", "content_type": ct, "video": videos._row(v)}

    @local.put("/local-upload/{video_id}")
    async def local_upload(video_id: int, request: Request, user: dict = Depends(current_user)):
        v = owned_video_or_404(video_id, user)
        blob = bucket.blob(v["filename"])
        blob.path.parent.mkdir(parents=True, exist_ok=True)
        part = blob.path.with_name(blob.path.name + ".part")
        with open(part, "wb") as f:
            async for chunk in request.stream():
                f.write(chunk)
        os.replace(part, blob.path)
        _probe(store, video_id, blob.path)
        return {"ok": True}

    # ── pose analysis on this computer ─────────────────────────────────────
    jobs: "queue.Queue[tuple]" = queue.Queue()

    @local.post("/api/videos/{video_id}/analyze", status_code=202)
    def run_analysis(video_id: int, body: dict | None = Body(default=None), user: dict = Depends(current_user)):
        video = owned_video_or_404(video_id, user)
        if not video.get("filename") or not bucket.blob(video["filename"]).exists():
            return JSONResponse({"error": "video has no file"}, status_code=400)
        if not _pose_model(work).exists():
            return JSONResponse({"error": "pose model missing: run paso_local.bat once with internet to download it"},
                                status_code=503)
        body = body or {}
        for name in (f"cancel/{video_id}", f"progress/{video_id}.json", f"poses/{video_id}.json"):
            b = bucket.blob(name)
            if b.exists():
                b.delete()
        aa = analysis.AnalysesAdapter(analysis.get_repo())
        for old in aa.select(video_id=video_id):
            aa.delete(old["id"])
        from core.local_lab.pose import MODEL_ID
        row = aa.create(video_id=video_id, model=MODEL_ID)
        aa.set_status(row["id"], "running")
        roles = body.get("person_roles")
        if roles:
            store.update("bachata.videos", video_id, {"role_labels": json.dumps(roles)})
        store.update("bachata.videos", video_id, {"has_pose": False})
        _progress(bucket, video_id, "running", 0, "Queued for pose estimation on this computer")
        jobs.put((video_id, row["id"], int(body.get("max_persons") or 2), int(body.get("sample_every_n") or 2),
                  int(body.get("resolution") or 640), roles))
        return {"status": "started", "analysis_id": row["id"], "local_cpu": True}

    @local.post("/api/videos/{video_id}/detect")
    def detect(video_id: int, user: dict = Depends(current_user)):
        owned_video_or_404(video_id, user)
        return JSONResponse({"error": "person detection preview is not available in the local build"},
                            status_code=501)

    def worker():
        from core.local_lab.pose import Cancelled, analyse_video
        while True:
            video_id, analysis_id, max_p, every, res, roles = jobs.get()
            try:
                v = store.get("bachata.videos", video_id)
                if not v or not store.get("bachata.analyses", analysis_id):
                    continue  # deleted or cancelled while queued
                pose = analyse_video(
                    bucket.blob(v["filename"]).path, _pose_model(work), max_persons=max_p, sample_every_n=every,
                    max_width=res, role_labels=roles,
                    on_progress=lambda pct, step, eta: _progress(bucket, video_id, "running", int(pct), step),
                    should_cancel=lambda: bucket.blob(f"cancel/{video_id}").exists())
                data = json.dumps(pose, separators=(",", ":")).encode()
                bucket.blob(f"poses/{video_id}.json").upload_from_string(data)
                _progress(bucket, video_id, "done", 100, "Complete (local CPU pose)",
                          pose_gcs_path=f"poses/{video_id}.json", pose_size_kb=round(len(data) / 1024, 1))
                analysis._sync_db_if_done(video_id)
            except Cancelled:
                for name in (f"cancel/{video_id}", f"progress/{video_id}.json"):
                    b = bucket.blob(name)
                    if b.exists():
                        b.delete()
            except Exception as e:  # report, never crash the worker
                traceback.print_exc()
                _progress(bucket, video_id, "error", 0, f"Local pose failed: {type(e).__name__}: {e}"[:200])
                if store.get("bachata.analyses", analysis_id):
                    store.update("bachata.analyses", analysis_id, {"status": "error"})
            finally:
                jobs.task_done()
    threading.Thread(target=worker, daemon=True, name="paso-local-pose").start()

    app = create_app(run_startup=False, override_routers=[local])
    app.state.sessions = LocalSessions()
    app.add_middleware(BadgeMiddleware)
    app.add_middleware(LocalOnlyMiddleware)  # outermost: checked before anything else

    # Analyses left "running" by a previous session can't finish: mark them as errors.
    for a in store.select("bachata.analyses", {"status": "running"}):
        store.update("bachata.analyses", a["id"], {"status": "error"})
        _progress(bucket, a["video_id"], "error", 0, "Stopped when PASO local was closed. Run the analysis again.")

    if seed_demo and not store.select("bachata.folders", {"name": SYNTHETIC_FOLDER, "user_id": founder_id}):
        seed_synthetic_demo(store, bucket, founder_id, work)
    app.state.paso_local = True
    app.state.paso_local_store = store
    app.state.paso_local_founder_id = founder_id
    app.state.paso_local_jobs = jobs
    return app


# ── helpers ───────────────────────────────────────────────────────────────

def _check_media_owner(store, name: str, user_id):
    from fastapi import HTTPException

    from core.local_lab.bucket import PREFIX
    if not user_id:
        raise HTTPException(status_code=404, detail="not found")
    user = store.get("bachata.users", user_id)
    if user and user.get("role") == "admin":
        return
    url = PREFIX + name
    rows = store.select("bachata.videos", {"gcs_url": url}) + store.select("bachata.videos", {"thumbnail_url": url})
    if not any(r["user_id"] == user_id for r in rows):
        raise HTTPException(status_code=404, detail="not found")


def _progress(bucket, video_id, status, percent, step, **extra):
    bucket.blob(f"progress/{video_id}.json").upload_from_string(
        json.dumps({"status": status, "percent": percent, "step": step, "updated": time.time(), **extra}))


def _probe(store, video_id, path: Path):
    try:
        import cv2
        cap = cv2.VideoCapture(str(path))
        fps = cap.get(cv2.CAP_PROP_FPS) or 0
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        cap.release()
        if fps > 0 and n > 0:
            store.update("bachata.videos", video_id, {"fps": fps, "frame_count": n, "duration_sec": round(n / fps, 2)})
    except Exception:
        pass


def seed_synthetic_demo(store, bucket, user_id, work: Path):
    """Labelled synthetic demo: rendered stick-figure couple + synthetic pose + synthetic rhythm."""
    from core.local_lab.demo import build_demo_files
    from core.musicality import audio, synthetic

    video_path, pose_path, dur, bpm = build_demo_files(work)
    # One synthetic soundtrack, aligned with the dancers, attached to both takes (so Compare can align them)
    x, _ = synthetic.bachata_track(bpm=bpm, duration=dur, start=2 * 60.0 / bpm)
    res = audio.analyse_audio(x, synthetic.SR)
    song_hash = audio.audio_hash_bytes(synthetic.to_int16_bytes(x), synthetic.SR)
    folder = store.add("bachata.folders", {"name": SYNTHETIC_FOLDER, "user_id": user_id, "parent_id": None})
    for n, title in ((1, "SYNTHETIC DEMO couple (take 1)"), (2, "SYNTHETIC DEMO couple (take 2)")):
        name = f"demo/synthetic_demo_{n}.webm"
        bucket.blob(name).upload_from_filename(str(video_path))
        v = store.add("bachata.videos", {
            "title": title, "user_id": user_id, "folder_id": folder["id"], "filename": name,
            "gcs_url": bucket.blob(name).public_url, "has_pose": True, "fps": 30.0,
            "duration_sec": dur, "role_labels": {"0": "lead", "1": "follow"}})
        bucket.blob(f"poses/{v['id']}.json").upload_from_filename(str(pose_path))
        try:  # pose features for "Find variations" (same step the real analysis runs on completion)
            from core.pose_features import compute_and_store_features
            if compute_and_store_features(v["id"], json.loads(Path(pose_path).read_text())):
                store.update("bachata.videos", v["id"], {"has_features": True})
        except Exception:
            traceback.print_exc()
        store.add("bachata.analyses", {"video_id": v["id"], "status": "done", "model": "synthetic",
                                       "summary": {"pose_gcs_path": f"poses/{v['id']}.json"}})
        store.add("bachata.audio_analyses", {
            "user_id": user_id, "video_id": v["id"], "source": "video",
            "title": f"SYNTHETIC DEMO rhythm ({int(bpm)} BPM)" + ("" if n == 1 else " - take 2"),
            "audio_hash": song_hash, "algo_version": res["algo_version"], "duration_sec": res["duration_sec"],
            "bpm": res["bpm"], "count_offset": 0, "result": res})
