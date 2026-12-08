"""Add an AUTHORISED real clip to the local benchmark (benchmarks/clips/, git-ignored).

    venv/Scripts/python scripts/import_benchmark_clip.py NAME POSE_JSON --authorised \
        [--video LOCAL_VIDEO] [--aspect 1.7778] [--description "..."] [--annotations ann.json]

- POSE_JSON: pose data exported from Studio (/api/videos/<id>/pose-data) or produced by the
  pose service for a clip you are allowed to use. The video itself is never copied; it is only
  opened (if given) to read its width/height for the aspect ratio.
- --annotations: a meta.json downloaded from the Testing page, or a file with
  {"dancers": [{"steps": [...], "taps": [...], "turns": [...]}]}.
- Scraped or quarantined content (core/one_off/ig_*, imported creator videos) must not be used.

Then run: venv/Scripts/python scripts/movement_benchmark.py
"""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLIPS = ROOT / "benchmarks" / "clips"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name")
    ap.add_argument("pose_json")
    ap.add_argument("--authorised", action="store_true", help="confirm you are allowed to use this footage")
    ap.add_argument("--video")
    ap.add_argument("--aspect", type=float)
    ap.add_argument("--description", default="")
    ap.add_argument("--annotations")
    ap.add_argument("--overwrite", action="store_true")
    a = ap.parse_args(argv)

    if not a.authorised:
        sys.exit("Refusing: pass --authorised to confirm you may use this footage.")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", a.name):
        sys.exit("NAME must be 1-64 letters, digits, - or _")
    pose = json.loads(Path(a.pose_json).read_text(encoding="utf-8"))
    if not isinstance(pose, dict) or not isinstance(pose.get("frames"), list) or not pose["frames"]:
        sys.exit("POSE_JSON must contain a non-empty 'frames' list")

    aspect = a.aspect
    if aspect is None and a.video:
        import cv2
        cap = cv2.VideoCapture(a.video)
        w, h = cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
        cap.release()
        aspect = round(w / h, 4) if w and h else None
    if aspect is None:
        print("warning: aspect ratio unknown; angles will be distorted. Use --video or --aspect.")

    annotations = None
    if a.annotations:
        ann = json.loads(Path(a.annotations).read_text(encoding="utf-8"))
        annotations = ann.get("annotations", ann)
        if not isinstance(annotations, dict) or not isinstance(annotations.get("dancers"), list):
            sys.exit("annotations must contain a 'dancers' list")

    CLIPS.mkdir(parents=True, exist_ok=True)
    pose_out, meta_out = CLIPS / f"{a.name}.pose.json", CLIPS / f"{a.name}.meta.json"
    if (pose_out.exists() or meta_out.exists()) and not a.overwrite:
        sys.exit(f"{a.name} already exists (use --overwrite)")
    meta = {"authorised": True, "aspect": aspect, "description": a.description, "source": "import script"}
    if annotations:
        meta["annotations"] = annotations
    pose_out.write_text(json.dumps(pose), encoding="utf-8")
    meta_out.write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print(f"saved {pose_out.relative_to(ROOT)} and {meta_out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
