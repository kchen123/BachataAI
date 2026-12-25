"""PASO local founder build: the real app on this computer, no cloud, data saved between runs.

    paso_local.bat                     (Windows, double-click or run in a terminal)
    venv/Scripts/python scripts/paso_local.py [--port 5057] [--no-browser]

Data: .offline_lab/local/ (git-ignored): data/paso_local.db, media/ (your uploads, poses),
models/ (pose model). If you delete the synthetic demo folder it is re-created on the next start. Never deploy this; it signs in a local founder account automatically
and only answers requests from this computer.
"""

import argparse
import os
import sys
import threading
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
WORK = ROOT / ".offline_lab" / "local"
MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
             "pose_landmarker_full/float16/latest/pose_landmarker_full.task")


def ensure_model():
    dst = WORK / "models" / "pose_landmarker_full.task"
    if dst.exists():
        return True
    legacy = ROOT / ".offline_lab" / "models" / "pose_landmarker_full.task"
    dst.parent.mkdir(parents=True, exist_ok=True)
    if legacy.exists():
        dst.write_bytes(legacy.read_bytes())
        return True
    try:
        print("Downloading the pose model (MediaPipe Pose Landmarker, Apache-2.0, ~9 MB) ...")
        urllib.request.urlretrieve(MODEL_URL, dst)
        return True
    except Exception as e:
        print(f"Could not download the pose model ({type(e).__name__}). Video analysis will be unavailable "
              "until it can be downloaded; everything else works.")
        return False


def main():
    if os.environ.get("K_SERVICE"):
        sys.exit("paso_local must never run on Cloud Run")
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=int(os.environ.get("PASO_LOCAL_PORT", 5057)))
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--data-dir", default=None, help="use another data folder (e.g. a throwaway one for testing)")
    args = ap.parse_args()
    global WORK
    if args.data_dir:
        WORK = Path(args.data_dir).resolve()
    # Never call a paid AI service from the local build (Coach and Pulse use the offline engine).
    os.environ["PASO_LLM_PROVIDER"] = "offline"
    ensure_model()

    import uvicorn

    from core.local_lab.app import create_local_app
    app = create_local_app(WORK)
    if not (ROOT / "frontend" / "dist" / "index.html").is_file():
        print("WARNING: the React app is not built (frontend/dist is missing), so pages will not load. "
              "Build it once with: cd frontend && npm install && npm run build")
    url = f"http://127.0.0.1:{args.port}/studio"
    print("\n  PASO local founder build is running:  " + url)
    print("  Data is saved in " + str(WORK) + "  (survives restarts)")
    print("  Close this window or press Ctrl+C to stop.\n")
    if not args.no_browser:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    # 127.0.0.1 only: the local build must never be reachable from the network
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
