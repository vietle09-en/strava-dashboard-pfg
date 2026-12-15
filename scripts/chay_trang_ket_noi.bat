@echo off
REM Trang web kết nối Strava + nhận webhook. Phải chạy liên tục suốt mùa giải,
REM cùng với Cloudflare Tunnel trỏ vào http://127.0.0.1:5000
chcp 65001 >nul
cd /d "%~dp0.."
if exist .venv\Scripts\python.exe (set PY=.venv\Scripts\python.exe) else (set PY=python)
%PY% -m strava_pfg auth-server --port 5000
pause
