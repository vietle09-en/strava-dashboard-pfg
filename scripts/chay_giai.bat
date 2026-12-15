@echo off
REM Lấy dữ liệu Strava + ghi Google Sheet cho giải hiện tại. Task Scheduler gọi file này.
REM Ngoài thời gian giải (kể cả 3 ngày quét bù) lệnh tự bỏ qua, không gọi Strava.
chcp 65001 >nul
cd /d "%~dp0.."
if exist .venv\Scripts\python.exe (set PY=.venv\Scripts\python.exe) else (set PY=python)
%PY% -m strava_pfg run
exit /b %ERRORLEVEL%
