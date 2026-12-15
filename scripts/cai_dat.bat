@echo off
REM Cài đặt lần đầu: tạo môi trường Python riêng, cài thư viện, tạo/nâng cấp DB.
chcp 65001 >nul
cd /d "%~dp0.."
python -m venv .venv || goto :loi
.venv\Scripts\python.exe -m pip install -r requirements.txt || goto :loi
if not exist .env copy .env.example .env
.venv\Scripts\python.exe -m strava_pfg nang-cap-db || goto :loi
echo.
echo XONG. Mở file .env để điền thông tin, rồi tạo giải bằng lệnh tao-giai (xem README).
pause
exit /b 0
:loi
echo LỖI cài đặt, xem thông báo ở trên.
pause
exit /b 1
