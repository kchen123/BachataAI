"""Offline movement lab: run the real PASO app locally with NO cloud access.

    venv/Scripts/python scripts/offline_lab.py            # then open http://127.0.0.1:5057/

- In-memory database (nothing is written to Cloud SQL); a single local admin session.
- Studio contains one SYNTHETIC demo video (rendered stick figures + synthetic pose data),
  so the Movement tab can be tried end to end.
- /testing has the synthetic scenario lab and the real-clip import/annotation tools.
- Binds to 127.0.0.1 only. Never deploy this script; it bypasses login on purpose.

Generated files go to .offline_lab/ (git-ignored).
"""

import itertools
import json
import os
import secrets
import sys
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
WORK = ROOT / ".offline_lab"
WORK.mkdir(exist_ok=True)

if os.environ.get("K_SERVICE"):
    sys.exit("offline_lab must never run on Cloud Run")
os.environ["SECRET_KEY"] = secrets.token_urlsafe(32)  # throwaway, per run

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from flask import redirect, request, send_file, session  # noqa: E402

from core.adapters import repository as repo_mod  # noqa: E402
from core.movement.schema import LAYOUTS, to_pose_json  # noqa: E402
from core.movement.synthetic import Dancer, generate  # noqa: E402

W, H, FPS, DUR = 960, 540, 30, 16.0
POSE = WORK / "studio_demo.pose.json"
VIDEO = WORK / "studio_demo.webm"


def build_studio_demo():
    lead = Dancer(x0=-0.5, yaw0=np.radians(40), segments=[("basic", 2), ("pause", 1.0), ("basic", 1)])
    follow = Dancer(x0=0.5, yaw0=np.radians(-40), height_scale=0.93, start=0.6,
                    segments=[("basic", 1), ("turn", 1.1, "right"), ("basic", 1), ("pause", 0.6), ("basic", 1)])
    seq, _ = generate([lead, follow], duration=DUR, fps=FPS, aspect=W / H, noise=0.0015, seed=7)
    pj = to_pose_json(seq)
    for f in pj["frames"]:
        for p in f["persons"]:
            p["label"] = "lead" if p["person_id"] == 0 else "follow"
    pj["frame_count"] = len(pj["frames"])
    POSE.write_text(json.dumps(pj))
    if VIDEO.exists():
        return
    ix = {n: i for i, n in enumerate(LAYOUTS["coco17"])}
    bones = [("left_shoulder", "right_shoulder"), ("left_hip", "right_hip"), ("left_shoulder", "left_hip"),
             ("right_shoulder", "right_hip"), ("left_shoulder", "left_elbow"), ("left_elbow", "left_wrist"),
             ("right_shoulder", "right_elbow"), ("right_elbow", "right_wrist"), ("left_hip", "left_knee"),
             ("left_knee", "left_ankle"), ("right_hip", "right_knee"), ("right_knee", "right_ankle")]
    vw = cv2.VideoWriter(str(VIDEO), cv2.VideoWriter_fourcc(*"VP80"), FPS, (W, H))
    for t in range(seq.n_frames):
        img = np.full((H, W, 3), (58, 52, 48), np.uint8)
        cv2.rectangle(img, (0, int(0.93 * H)), (W, H), (40, 60, 80), -1)
        for j, col in ((0, (120, 200, 230)), (1, (200, 150, 230))):
            def P(n):
                return int(seq.xy[t, j, ix[n], 0] / seq.aspect * W), int(seq.xy[t, j, ix[n], 1] * H)
            for a, b in bones:
                cv2.line(img, P(a), P(b), col, 9, cv2.LINE_AA)
            cv2.circle(img, P("nose"), 16, col, -1, cv2.LINE_AA)
        cv2.putText(img, f"SYNTHETIC DEMO  t={t / FPS:5.2f}s", (12, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 200, 255), 2)
        vw.write(img)
    vw.release()


def seed_synthetic_song(ins, user_id, video_id):
    """Musicality result for the demo video from SYNTHETIC audio at the demo's tempo (the demo
    video itself is silent). Lets the count overlay, timing, Coach, Arena and Academy run offline."""
    from core.musicality import audio, synthetic
    from core.shared.db import to_jsonb
    bpm = 130.0
    x, _ = synthetic.bachata_track(bpm=bpm, duration=DUR, start=60.0 / bpm)
    res = audio.analyse_audio(x, synthetic.SR)
    raw = synthetic.to_int16_bytes(x)
    ins("bachata.audio_analyses", user_id=user_id, video_id=video_id, source="video",
        title="SYNTHETIC demo rhythm (130 BPM)", audio_hash=audio.audio_hash_bytes(raw, synthetic.SR),
        algo_version=res["algo_version"], duration_sec=res["duration_sec"], bpm=res["bpm"], count_offset=0,
        result=to_jsonb(res))


def install_memory_db():
    tables, ids = {}, itertools.count(1)

    def T(n):
        return tables.setdefault(n, {})

    def ins(table, **row):
        row.setdefault("id", next(ids))
        T(table)[row["id"]] = dict(row)
        return dict(row)

    def sel(self, table, filters=None, order_by=None, limit=None, offset=None):
        rows = [dict(r) for r in T(table).values() if all(r.get(k) == v for k, v in (filters or {}).items())]
        rows = rows[(offset or 0):]
        return rows[:limit] if limit else rows

    repo_mod.DatabaseAdapter.get_conn = classmethod(lambda cls: MagicMock())
    repo_mod.DatabaseAdapter.put_conn = classmethod(lambda cls, c: None)
    repo_mod.Repository.add = lambda self, t, d: ins(t, **d)
    repo_mod.Repository.get = lambda self, t, i: dict(T(t)[i]) if i in T(t) else None
    repo_mod.Repository.select = sel
    repo_mod.Repository.update = lambda self, t, i, d: (T(t)[i].update(d) or dict(T(t)[i])) if i in T(t) else None
    repo_mod.Repository.delete = lambda self, t, i: T(t).pop(i, None) is not None
    repo_mod.Repository.execute = lambda self, sql, params=None, fetch=None: [] if fetch in ("all", "all_dicts") else None
    return ins


def main():
    build_studio_demo()
    ins = install_memory_db()
    admin = ins("bachata.users", username="local", display_name="Local lab", role="admin", password_hash="!")
    vid = ins("bachata.videos", title="SYNTHETIC demo couple", user_id=admin["id"], folder_id=None,
              filename="studio_demo.webm", gcs_url="https://storage.googleapis.com/bachataai-videos/offline-demo.webm",
              thumbnail_url=None, has_pose=True, role_labels={"0": "lead", "1": "follow"}, body_focus=None,
              created_at=None)
    ins("bachata.analyses", video_id=vid["id"], status="done", summary={"pose_gcs_path": "offline/demo.json"})
    # Second take (same synthetic clip) so Compare, Arena and Progress have two videos to work with.
    vid2 = ins("bachata.videos", title="SYNTHETIC demo couple (take 2)", user_id=admin["id"], folder_id=None,
               filename="studio_demo.webm", gcs_url="https://storage.googleapis.com/bachataai-videos/offline-demo.webm",
               thumbnail_url=None, has_pose=True, role_labels={"0": "lead", "1": "follow"}, body_focus=None,
               created_at=None)
    ins("bachata.analyses", video_id=vid2["id"], status="done", summary={"pose_gcs_path": "offline/demo.json"})
    seed_synthetic_song(ins, admin["id"], vid["id"])

    import core.api.analysis as analysis
    import core.api.media as media
    import core.api.movement as movement
    import core.api.videos as videos
    from core.app import create_app
    from core.movement.storage import MemoryCache

    class _Blob:
        def exists(self):
            return True

        def open(self, mode):
            return open(POSE, "rb")

        def download_as_bytes(self):
            return POSE.read_bytes()

    class _Client:
        def bucket(self, name):
            return type("B", (), {"blob": lambda self, n: _Blob()})()

    media.signed_url = lambda name: "/offline/video.webm"
    analysis._sync_db_if_done = lambda video_id: None
    analysis._gcs = lambda: _Client()
    movement._gcs = lambda: _Client()
    cache = MemoryCache()
    movement.GCSCache = lambda bucket: cache
    videos.VideosAdapter.list_unfiled = lambda self, user_id, limit=None, body_focus=None, **k: \
        [v for v in [self.get(vid["id"]), self.get(vid2["id"])] if v]

    app = create_app(init_db=False)

    def local_session():
        if request.remote_addr not in ("127.0.0.1", "::1"):
            return "offline lab is local-only", 403
        session.update(logged_in=True, user_id=admin["id"], username="local")
    app.before_request_funcs.setdefault(None, []).insert(0, local_session)

    # /studio?offline_open=1&t=6.5&overlays=feet,hip  → open the demo video on the Movement tab
    # (offline lab only: lets a headless browser screenshot Studio without clicking)
    auto_open = """<script>
window.addEventListener('load', () => setTimeout(async () => {
  const q = new URLSearchParams(location.search);
  const card = document.querySelector('[onclick^="playVideo"]');
  if (!card) return;
  card.click();
  await new Promise(r => setTimeout(r, 1500));
  const pose = document.getElementById('poseToggle');
  if (pose && !pose.checked) pose.click();
  await new Promise(r => setTimeout(r, 2000));
  const tab = [...document.querySelectorAll('.metrics-tab')].find(b => b.textContent.trim() === 'Movement');
  if (tab) tab.click();
  await new Promise(r => setTimeout(r, 2500));
  (q.get('overlays') || '').split(',').filter(Boolean).forEach(o => {
    const el = document.getElementById('ov' + o.charAt(0).toUpperCase() + o.slice(1));
    if (el && !el.checked) el.click();
  });
  if (q.get('t')) MovementHost.seek(parseFloat(q.get('t')));
  await new Promise(r => setTimeout(r, 800));
  document.getElementById('metricsPanel').scrollIntoView();
}, 300));
</script>"""

    @app.after_request
    def inject_auto_open(resp):
        if request.path == "/studio" and request.args.get("offline_open") and resp.mimetype == "text/html":
            resp.direct_passthrough = False
            resp.set_data(resp.get_data(as_text=True).replace("</body>", auto_open + "</body>"))
        return resp

    @app.route("/offline/video.webm")
    def offline_video():
        return send_file(VIDEO, mimetype="video/webm", conditional=True)

    @app.route("/offline")
    def offline_home():
        return redirect("/testing")

    print("Offline PASO lab (synthetic + local files only): http://127.0.0.1:5057/studio  "
          "(also /musicality /coach /repertoire /arena /pulse /progress /academy /testing)")
    app.run(host="127.0.0.1", port=int(os.environ.get("OFFLINE_LAB_PORT", 5057)), debug=False)


if __name__ == "__main__":
    main()
