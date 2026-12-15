"""Cơ sở dữ liệu SQLite: tạo mới và nâng cấp DB cũ (năm 2026) có sao lưu.

Nguyên tắc nâng cấp: sao lưu trước, chỉ THÊM cột/bảng, không xóa, không sửa dữ liệu.
Phiên bản schema ghi trong PRAGMA user_version.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

SCHEMA_VERSION = 2

_BANG_ACTIVITIES = """
CREATE TABLE IF NOT EXISTS activities (
    activity_id TEXT PRIMARY KEY,
    strava_activity_id TEXT,
    athlete_id TEXT,
    athlete TEXT,
    type TEXT,
    sport_type TEXT,
    distance REAL,
    moving_time INTEGER,
    elapsed_time INTEGER,
    pace_min_per_km REAL,
    speed_kmh REAL,
    status TEXT,
    note TEXT,
    activity_name TEXT,
    start_date TEXT,
    start_date_local TEXT,
    activity_date TEXT,
    activity_time TEXT,
    vietnam_time TEXT,
    first_seen_at TEXT,
    last_seen_at TEXT,
    source TEXT
)
"""

_BANG_WEBHOOK = """
CREATE TABLE IF NOT EXISTS webhook_events (
    object_id TEXT PRIMARY KEY,
    owner_id TEXT,
    aspect_type TEXT,
    object_type TEXT,
    event_time TEXT,
    received_at TEXT
)
"""

# Sự kiện webhook khác 'create' (sửa, xóa, ngắt kết nối): chỉ để tra cứu, không ghi đè
# giờ upload gốc trong webhook_events.
_BANG_WEBHOOK_LOG = """
CREATE TABLE IF NOT EXISTS webhook_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    object_id TEXT,
    owner_id TEXT,
    aspect_type TEXT,
    object_type TEXT,
    updates TEXT,
    event_time TEXT,
    received_at TEXT
)
"""

# Token VĐV (thay file athlete_tokens.json): an toàn khi trang kết nối và collect
# cùng ghi một lúc.
_BANG_TOKEN = """
CREATE TABLE IF NOT EXISTS athlete_tokens (
    athlete_id TEXT PRIMARY KEY,
    athlete_name TEXT,
    access_token TEXT,
    refresh_token TEXT,
    expires_at INTEGER,
    scope TEXT,
    consent_at TEXT,
    connected_at TEXT,
    updated_at TEXT
)
"""

# Cột thêm ở bản 2 (thiết kế mục 6.5)
COT_V2 = {
    "ma_giai": "TEXT",           # giải mà hoạt động thuộc về
    "upload_time": "TEXT",       # giờ VN Strava báo tạo hoạt động (webhook)
    "km_hop_le": "REAL",         # km đúng pace (trước xét upload muộn/trùng)
    "km_sai_pace": "REAL",       # km sai pace/tốc độ
    "km_nghi_gps": "REAL",       # km nghi sai GPS, chờ BTC duyệt tay
    "has_streams": "INTEGER DEFAULT 0",  # có dữ liệu chi tiết (streams) không
    "streams_ky": "TEXT",        # "km|moving_time" lúc tải streams; đổi -> tải lại
    "chi_tiet_km": "TEXT",       # JSON [[tu_km, den_km, giay], ...] để tính lại luật
    "ket_qua_luat": "TEXT",      # HOP_LE | LOAI | CHO_DUYET
    "ghi_chu_luat": "TEXT",      # ví dụ "Sai pace quy định: 1.2 km không tính"
}

# Cột cũ có thể thiếu ở DB rất cũ (collector cũ cũng tự thêm các cột này)
_COT_CU = {
    "strava_activity_id": "TEXT",
    "athlete_id": "TEXT",
    "sport_type": "TEXT",
    "elapsed_time": "INTEGER",
    "start_date_local": "TEXT",
    "activity_date": "TEXT",
    "activity_time": "TEXT",
    "first_seen_at": "TEXT",
    "last_seen_at": "TEXT",
    "source": "TEXT",
}


def _cac_cot(conn: sqlite3.Connection, bang: str) -> set[str]:
    return {r[1] for r in conn.execute(f"PRAGMA table_info({bang})")}


def _co_bang(conn: sqlite3.Connection, bang: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (bang,)
    ).fetchone() is not None


def _dem_dong(conn: sqlite3.Connection) -> dict[str, int]:
    bangs = [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    )]
    return {b: conn.execute(f'SELECT COUNT(*) FROM "{b}"').fetchone()[0] for b in bangs}


def sao_luu(db_file: Path, backup_dir: Path, nhan: str = "") -> Path:
    """Sao lưu DB bằng backup API của SQLite (an toàn cả khi đang mở WAL)."""
    backup_dir = Path(backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dich = backup_dir / f"{Path(db_file).stem}_{stamp}{('_' + nhan) if nhan else ''}.db"
    i = 1
    while dich.exists():
        dich = dich.with_name(f"{dich.stem}_{i}.db")
        i += 1
    src = sqlite3.connect(db_file)
    dst = sqlite3.connect(dich)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return dich


def nang_cap(db_file: Path, backup_dir: Path) -> dict:
    """Tạo DB mới hoặc nâng cấp DB cũ lên SCHEMA_VERSION.

    Trả về dict: phien_ban_cu, phien_ban_moi, sao_luu (Path|None), cot_them, so_dong.
    Báo lỗi và KHÔNG commit nếu số dòng sau nâng cấp khác trước nâng cấp.
    """
    db_file = Path(db_file)
    db_file.parent.mkdir(parents=True, exist_ok=True)
    da_co = db_file.exists() and db_file.stat().st_size > 0

    conn = sqlite3.connect(db_file)
    try:
        cu = conn.execute("PRAGMA user_version").fetchone()[0]
        if cu > SCHEMA_VERSION:
            raise RuntimeError(
                f"DB đang ở phiên bản {cu}, mới hơn code ({SCHEMA_VERSION}). "
                "Cập nhật code trước khi chạy."
            )
        if cu == SCHEMA_VERSION:
            return {"phien_ban_cu": cu, "phien_ban_moi": cu, "sao_luu": None,
                    "cot_them": [], "so_dong": _dem_dong(conn)}

        truoc = _dem_dong(conn)
        ban_sao = None
        if da_co and any(truoc.values()):
            conn.close()
            ban_sao = sao_luu(db_file, backup_dir, nhan=f"truoc-v{SCHEMA_VERSION}")
            conn = sqlite3.connect(db_file)

        cot_them: list[str] = []
        conn.execute("BEGIN")
        conn.execute(_BANG_ACTIVITIES)
        conn.execute(_BANG_WEBHOOK)
        conn.execute(_BANG_WEBHOOK_LOG)
        conn.execute(_BANG_TOKEN)
        co = _cac_cot(conn, "activities")
        for ten, kieu in {**_COT_CU, **COT_V2}.items():
            if ten not in co:
                conn.execute(f"ALTER TABLE activities ADD COLUMN {ten} {kieu}")
                cot_them.append(ten)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_act_giai_athlete "
            "ON activities(ma_giai, athlete_id)"
        )
        sau = _dem_dong(conn)
        for bang, n in truoc.items():
            if sau.get(bang) != n:
                conn.rollback()
                raise RuntimeError(
                    f"Nâng cấp hủy: bảng {bang} có {n} dòng trước, {sau.get(bang)} sau."
                )
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        conn.commit()
        return {"phien_ban_cu": cu, "phien_ban_moi": SCHEMA_VERSION,
                "sao_luu": ban_sao, "cot_them": cot_them, "so_dong": sau}
    finally:
        conn.close()


def ket_noi(db_file: Path) -> sqlite3.Connection:
    """Mở DB đã ở đúng phiên bản; báo lỗi nếu cần chạy nâng cấp trước."""
    conn = sqlite3.connect(db_file)
    v = conn.execute("PRAGMA user_version").fetchone()[0]
    if v != SCHEMA_VERSION:
        conn.close()
        raise RuntimeError(
            f"DB ở phiên bản {v}, cần {SCHEMA_VERSION}. "
            "Chạy: python -m strava_pfg nang-cap-db"
        )
    conn.execute("PRAGMA journal_mode=WAL")
    return conn
