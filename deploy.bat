@echo off
rem Deploy the committed code (HEAD) to Cloud Run.
rem Builds from a clean copy of HEAD so uncommitted work and local credential
rem files never reach production. All credentials come from Secret Manager.
rem
rem One-time setup before the first FastAPI deploy (session signing key):
rem   python -c "import secrets;print(secrets.token_hex(32))" | gcloud secrets create bachata-secret-key --data-file=-
cd /d "%~dp0"
set WT=%TEMP%\bachataai_deploy
if exist "%WT%" git worktree remove --force "%WT%" >nul 2>&1
git worktree prune
git worktree add -q "%WT%" HEAD || goto :error
pushd "%WT%"
call gcloud run deploy bachataai --source . --region us-central1 --allow-unauthenticated ^
  --memory 2Gi --cpu 2 --timeout 300 ^
  --add-cloudsql-instances leumeah:us-central1:leumeah ^
  --set-env-vars CLOUD_SQL_CONNECTION_NAME=leumeah:us-central1:leumeah,DB_USER=postgres,DB_NAME=postgres,POSE_SERVICE_URL=https://bachataai-pose-iznfsc3vta-uc.a.run.app ^
  --set-secrets DB_PASS=db-password:latest,SECRET_KEY=bachata-secret-key:latest
set RC=%errorlevel%
popd
git worktree remove --force "%WT%"
if not "%RC%"=="0" goto :error
echo === Deployed. ===
exit /b 0
:error
echo === Deploy FAILED. See output above. ===
exit /b 1
