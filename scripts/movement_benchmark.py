"""Run the movement-intelligence benchmark locally (no cloud access needed).

    venv/Scripts/python scripts/movement_benchmark.py                   # synthetic only
    venv/Scripts/python scripts/movement_benchmark.py --clips benchmarks/clips
    venv/Scripts/python scripts/movement_benchmark.py --no-synthetic --clips benchmarks/clips

Adding a real clip: export its pose JSON (Studio → logged in → /api/videos/<id>/pose-data)
to benchmarks/clips/<name>.pose.json and create <name>.meta.json:
    {"authorised": true, "aspect": 1.7778, "description": "founders, studio, basic + turns",
     "annotations": {"dancers": [{"steps": [1.23, 1.70], "taps": [2.1], "turns": [{"t": 4.0, "t_end": 5.1, "direction": "right"}]}]}}
Only use footage you are authorised to use (never quarantined/scraped content).
Results are written to benchmarks/results/ (git-ignored).
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.movement.benchmark import run, to_markdown  # noqa: E402


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--clips", default="benchmarks/clips")
    ap.add_argument("--no-synthetic", action="store_true")
    ap.add_argument("--out", default="benchmarks/results")
    ap.add_argument("--config", help="JSON overrides for the analysis config")
    a = ap.parse_args()
    report = run(clips_dir=a.clips, config=json.loads(a.config) if a.config else None, synthetic=not a.no_synthetic)
    os.makedirs(a.out, exist_ok=True)
    stamp = report["generated_at"].replace(":", "").replace("-", "")
    path = os.path.join(a.out, f"benchmark_{stamp}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1, default=str)
    md = to_markdown(report)
    with open(path[:-5] + ".md", "w", encoding="utf-8") as f:
        f.write(md + "\n")
    print(md)
    print(f"\nFull report: {path}")


if __name__ == "__main__":
    main()
