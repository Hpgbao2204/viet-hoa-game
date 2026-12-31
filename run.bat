@echo off
chcp 65001 >nul
cd /d "%~dp0"
if exist VietHoaGame.exe (start "" VietHoaGame.exe & exit /b)
where py >nul 2>nul && (set PY=py -3) || (set PY=python)
if not exist .venv\Scripts\python.exe (%PY% -m venv .venv || (echo Chua co Python. Tai tai https://www.python.org/downloads/ & pause & exit /b 1))
fc /b requirements.txt .venv\da_cai.txt >nul 2>nul || (
  echo Dang cai thu vien, cho mot chut...
  .venv\Scripts\python -m pip install -q -r requirements.txt || (pause & exit /b 1)
  copy /y requirements.txt .venv\da_cai.txt >nul
)
if "%~1"=="" (start "" .venv\Scripts\pythonw.exe -m viethoa & exit /b)
.venv\Scripts\python -m viethoa %*
if errorlevel 1 pause
