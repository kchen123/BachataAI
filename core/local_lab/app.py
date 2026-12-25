"""Build the real PASO Flask app wired for local founder testing (no cloud, no production).

- Data: persistent LocalStore file (survives restarts).
- Media: a local folder acting as the bucket; /media/* redirects to /local-media/<name>.
- Uploads: the Studio upload button stores files on this computer.
- Pose: "Analyse" runs MediaPipe on this computer's CPU (one job at a time).
- A single local founder account, auto-signed-in, reachable from 127.0.0.1 only.
- First run seeds a clearly labelled SYNTHETIC demo (video, pose and rhythm) in its own folder.

Production code is untouched: this module only monkeypatches it inside the local process.
"""

from __future__ import annotations

import json
import os
import queue
import shutil
import threading
import time
import traceback
import uuid
from pathlib import Path

from flask import abort, jsonify, request, send_from_directory, session

ROOT = Path(__file__).resolve().parents[2]
SYNTHETIC_FOLDER = "SYNTHETIC DEMO (not real dancing)"
LOCAL_USERNAME = "founder"

BANNER = """<div id="pasoLocalBadge" style="position:fixed;left:10px;bottom:10px;z-index:40;
background:rgba(20,20,24,.88);color:#ffb86b;border:1px solid #ffb86b55;border-radius:8px;
padding:5px 10px;font:12px/1.3 system-ui,sans-serif;pointer-events:none">
PASO local founder build · data stays on this computer</div>"""


def _pose_model(work: Path) -> Path:
    return work / "models" / "pose_landmarker_full.task"


def create_local_app(work: Path, seed_demo: bool = True):
    work = Path(work)
    for d in ("data", "media", "models"):
        (work / d).mkdir(parents=True, exist_ok=True)

    from unittest.mock import MagicMock

    from core.adapters import repository as repo_mod
    from core.adapters import storage as storage_mod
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

    # ── media ──────────────────────────────────────────────────────────────
    client = LocalClient(work / "media")
    bucket = client.bucket("bachataai-videos")
    import core.api.admin as admin_api
    import core.api.analysis as analysis
    import core.api.media as media
    import core.api.movement as movement
    import core.api.poc as poc
    import core.api.videos as videos
    import core.pose_features as pose_features
    storage_mod._get_client = lambda: client
    for mod in (admin_api, analysis, movement, poc, pose_features):
        mod._gcs = lambda: client
    videos._gcs_client = lambda: client
    media.signed_url = lambda name: f"/local-media/{name}"
    cfg_blob = bucket.blob("config/app_config.json")
    if not cfg_blob.exists() and (ROOT / "default_app_config.json").exists():
        cfg_blob.upload_from_string((ROOT / "default_app_config.json").read_bytes())

    os.environ.setdefault("SECRET_KEY", uuid.uuid4().hex + uuid.uuid4().hex)
    from core.app import create_app
    app = create_app(init_db=False)
    app.config["PASO_LOCAL"] = True
    app.config["PASO_LOCAL_STORE"] = store
    app.config["MAX_CONTENT_LENGTH"] = None
    app.config["TEMPLATES_AUTO_RELOAD"] = True
    app.jinja_env.auto_reload = True

    # ── local founder account and session ──────────────────────────────────
    founder = next(iter(store.select("bachata.users", {"username": LOCAL_USERNAME})), None)
    if not founder:
        founder = store.add("bachata.users", {"username": LOCAL_USERNAME, "display_name": "Founder (local)",
                                               "role": "admin", "password_hash": "!local-only-no-login"})
    founder_id = founder["id"]

    def local_session():
        if request.remote_addr not in ("127.0.0.1", "::1"):
            return "PASO local build is reachable from this computer only", 403
        if not session.get("logged_in"):
            session.update(logged_in=True, user_id=founder_id, username=LOCAL_USERNAME)
    app.before_request_funcs.setdefault(None, []).insert(0, local_session)

    @app.after_request
    def badge(resp):
        if resp.mimetype == "text/html" and resp.status_code == 200 and not resp.direct_passthrough:
            body = resp.get_data(as_text=True)
            if "</body>" in body and "pasoLocalBadge" not in body:
                resp.set_data(body.replace("</body>", BANNER + "</body>", 1))
        return resp

    @app.route("/local-media/<path:name>")
    def local_media(name):
        # Only reachable through /media/* redirects, which already checked ownership.
        # Re-check here so a guessed name can't bypass it.
        _check_media_owner(store, name, session.get("user_id"))
        return send_from_directory(work / "media", name, conditional=True, max_age=0)

    # ── uploads (Studio upload button) ─────────────────────────────────────
    def upload_url():
        body = request.get_json(silent=True) or {}
        videos._owned_folder_or_404(body.get("folder_id"))
        original = body.get("filename", "video.mp4")
        ext = os.path.splitext(original)[1].lower()
        if ext not in videos.ALLOWED_EXTS:
            return jsonify({"error": f"Unsupported format: {ext}"}), 400
        filename = f"uploads/{uuid.uuid4().hex}{ext}"
        title = os.path.splitext(original)[0]
        v = videos.VideosAdapter(videos.get_repo()).create(
            title, session["user_id"], body.get("folder_id"), filename=filename,
            gcs_url=bucket.blob(filename).public_url)
        return jsonify({"upload_url": f"/local-upload/{v['id']}", "content_type": videos.CONTENT_TYPES.get(ext, "video/mp4"),
                        "video": videos.serialize(v)}), 200
    app.view_functions["videos.api_get_upload_url"] = upload_url

    @app.route("/local-upload/<int:video_id>", methods=["PUT"])
    def local_upload(video_id):
        v = media._owned_video_or_404(video_id)
        blob = bucket.blob(v["filename"])
        blob.path.parent.mkdir(parents=True, exist_ok=True)
        part = blob.path.with_name(blob.path.name + ".part")
        with open(part, "wb") as f:
            shutil.copyfileobj(request.stream, f, 1024 * 1024)
        os.replace(part, blob.path)
        _probe(store, video_id, blob.path)
        return jsonify({"ok": True})

    # ── pose analysis on this computer ─────────────────────────────────────
    jobs: "queue.Queue[tuple]" = queue.Queue()

    def run_analysis(video_id):
        video = media._owned_video_or_404(video_id)
        if not video.get("filename") or not bucket.blob(video["filename"]).exists():
            return jsonify({"error": "video has no file"}), 400
        if not _pose_model(work).exists():
            return jsonify({"error": "pose model missing: run paso_local.bat once with internet to download it"}), 503
        body = request.get_json(silent=True) or {}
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
        return jsonify({"status": "started", "analysis_id": row["id"], "local_cpu": True}), 202
    app.view_functions["analysis.api_run_analysis"] = run_analysis

    def detect(video_id):
        media._owned_video_or_404(video_id)
        return jsonify({"error": "person detection preview is not available in the local build"}), 501
    app.view_functions["analysis.api_detect_first_frame"] = detect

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

    # Analyses left "running" by a previous session can't finish: mark them as errors.
    for a in store.select("bachata.analyses", {"status": "running"}):
        store.update("bachata.analyses", a["id"], {"status": "error"})
        _progress(bucket, a["video_id"], "error", 0, "Stopped when PASO local was closed. Run the analysis again.")

    if seed_demo and not store.select("bachata.folders", {"name": SYNTHETIC_FOLDER, "user_id": founder_id}):
        seed_synthetic_demo(store, bucket, founder_id, work)
    app.config["PASO_LOCAL_FOUNDER_ID"] = founder_id
    app.config["PASO_LOCAL_JOBS"] = jobs
    return app


# ── helpers ───────────────────────────────────────────────────────────────

def _check_media_owner(store, name: str, user_id):
    from core.local_lab.bucket import PREFIX
    if not user_id:
        abort(404)
    user = store.get("bachata.users", user_id)
    if user and user.get("role") == "admin":
        return
    url = PREFIX + name
    rows = store.select("bachata.videos", {"gcs_url": url}) + store.select("bachata.videos", {"thumbnail_url": url})
    if not any(r["user_id"] == user_id for r in rows):
        abort(404)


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
