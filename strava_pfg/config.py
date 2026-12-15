"""Cấu hình chung của máy chạy (đọc từ .env).

Secret (Strava client secret, token, file service account) chỉ nằm trong .env
và thư mục dữ liệu, không bao giờ ghi vào code hay file cấu hình giải.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:  # python-dotenv có trong requirements; thiếu thì vẫn đọc biến môi trường
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None

REPO_DIR = Path(__file__).resolve().parent.parent
TIMEZONE = "Asia/Ho_Chi_Minh"


@dataclass(frozen=True)
class Settings:
    data_dir: Path      # chứa activities.db, token, danh sách VĐV, log
    giai_dir: Path      # chứa các file <ma>.toml và HIEN_TAI

    @property
    def db_file(self) -> Path:
        return self.data_dir / "activities.db"

    @property
    def backup_dir(self) -> Path:
        return self.data_dir / "backups"


def load_settings(env_file: Path | None = None) -> Settings:
    """Đọc .env (nếu có) rồi trả về Settings.

    STRAVA_DATA_DIR: thư mục dữ liệu, mặc định là thư mục repo.
    STRAVA_GIAI_DIR: thư mục cấu hình giải, mặc định <repo>/giai.
    """
    if load_dotenv is not None:
        load_dotenv(env_file or REPO_DIR / ".env", override=False)
    data_dir = Path(os.getenv("STRAVA_DATA_DIR") or REPO_DIR)
    giai_dir = Path(os.getenv("STRAVA_GIAI_DIR") or REPO_DIR / "giai")
    return Settings(data_dir=data_dir, giai_dir=giai_dir)
