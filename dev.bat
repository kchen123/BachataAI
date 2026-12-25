@echo off
set POSE_SERVICE_URL=https://bachataai-pose-1001979371056.us-central1.run.app
rem Service account used to sign short-lived media URLs (your Google account needs
rem roles/iam.serviceAccountTokenCreator on it; see docs/security/MINIMUM_SAFEGUARDS_RUNBOOK.md)
set SIGNING_SERVICE_ACCOUNT=1001979371056-compute@developer.gserviceaccount.com
echo Starting BachataAI dev server...
echo GPU Service: %POSE_SERVICE_URL%
echo.
venv\Scripts\python core\app.py
