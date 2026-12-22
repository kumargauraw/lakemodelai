@echo off
echo Starting LakeModel AI (Backend on :8000, Frontend on :3000)...

set "ROOT=%~dp0"
set "BACKEND=%ROOT%backend"
set "FRONTEND=%ROOT%frontend"

start "LakeModel AI Backend" cmd /k "cd /d "%BACKEND%" && .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000"
start "LakeModel AI Frontend" cmd /k "cd /d "%FRONTEND%" && npm.cmd run dev"

echo.
echo Both servers are starting in separate windows!
echo Open http://localhost:3000 in your browser (API docs at http://localhost:8000/docs).
pause
