"""One-time setup for the local founder build (needs internet once).

Installs the local-only packages (requirements-local.txt, without dependency resolution so the
existing OpenCV stays untouched), the Chromium browser for the smoke test, and the pose model.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    py = sys.executable
    print("Installing local-only packages ...")
    subprocess.check_call([py, "-m", "pip", "install", "--quiet", "--no-deps", "-r", str(ROOT / "requirements-local.txt")])
    print("Installing the Chromium browser used by the smoke test ...")
    subprocess.call([py, "-m", "playwright", "install", "chromium"])
    sys.path.insert(0, str(ROOT / "scripts"))
    import paso_local
    paso_local.ensure_model()
    marker = paso_local.WORK / ".setup_done"
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text("ok\n")
    print("Setup complete.")


if __name__ == "__main__":
    main()
