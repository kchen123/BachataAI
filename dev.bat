@echo off
rem Local dev: FastAPI on :8000 (serves the built React app too).
rem For hot-reload of the React app, also run in another terminal:
rem   cd frontend ^&^& npm run dev      (then open http://localhost:5173)
cd /d "%~dp0"

if not exist "venv" (
    echo Creating virtual environment...
    python -m venv venv
)
call venv\Scripts\activate.bat
pip install -q -r requirements.txt

if not exist "frontend\node_modules" (
    pushd frontend
    call npm install
    popd
)
pushd frontend
call npm run build
popd

set POSE_SERVICE_URL=https://bachataai-pose-1001979371056.us-central1.run.app
rem Service account used to sign short-lived media URLs (your Google account needs
rem roles/iam.serviceAccountTokenCreator on it; see docs/security/MINIMUM_SAFEGUARDS_RUNBOOK.md)
set SIGNING_SERVICE_ACCOUNT=1001979371056-compute@developer.gserviceaccount.com
echo.
echo   BachataAI running at http://localhost:8000
echo   GPU Service: %POSE_SERVICE_URL%
echo   Press Ctrl+C to stop
echo.
python -m uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
