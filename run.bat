@echo off
chcp 65001 >nul
cd /d "%~dp0"
if exist VietHoaGame.exe (start "" VietHoaGame.exe & exit /b)
where py >nul 2>nul && (set PY=py -3) || (set PY=python)
if not exist .venv\Scripts\python.exe (
  %PY% -m venv .venv || (echo Chua co Python. Tai tai https://www.python.org/downloads/ & pause & exit /b 1)
  .venv\Scripts\python -m pip install -r requirements.txt || (pause & exit /b 1)
)
.venv\Scripts\python -m viethoa %*
if errorlevel 1 pause
