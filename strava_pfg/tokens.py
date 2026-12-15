"""Token Strava của VĐV, lưu trong bảng athlete_tokens của activities.db."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from strava_pfg.giai import VN

_COT = ["athlete_id", "athlete_name", "access_token", "refresh_token", "expires_at",
        "scope", "consent_at", "connected_at", "updated_at"]


def _bay_gio() -> str:
    return datetime.now(VN).strftime("%Y-%m-%d %H:%M:%S")


def danh_sach(conn: sqlite3.Connection) -> list[dict]:
    return [dict(zip(_COT, r)) for r in conn.execute(
        f"SELECT {','.join(_COT)} FROM athlete_tokens ORDER BY athlete_name, athlete_id")]


def luu_ket_noi(conn: sqlite3.Connection, tk: dict) -> None:
    """VĐV vừa kết nối (hoặc kết nối lại): ghi đè toàn bộ token + quyền + đồng ý."""
    now = _bay_gio()
    d = {c: tk.get(c) for c in _COT}
    d["athlete_id"] = str(d["athlete_id"])
    d["connected_at"] = d["connected_at"] or now
    d["updated_at"] = now
    conn.execute(
        f"INSERT INTO athlete_tokens ({','.join(_COT)}) VALUES ({','.join('?' * len(_COT))}) "
        "ON CONFLICT(athlete_id) DO UPDATE SET "
        + ",".join(f"{c}=excluded.{c}" for c in _COT if c != "athlete_id"),
        [d[c] for c in _COT])
    conn.commit()


def cap_nhat_lam_moi(conn: sqlite3.Connection, tk: dict) -> None:
    """Sau khi làm mới access_token: chỉ cập nhật 3 trường token."""
    conn.execute("UPDATE athlete_tokens SET access_token=?, refresh_token=?, expires_at=?, "
                 "updated_at=? WHERE athlete_id=?",
                 (tk["access_token"], tk["refresh_token"], tk["expires_at"], _bay_gio(),
                  str(tk["athlete_id"])))
    conn.commit()


def xoa(conn: sqlite3.Connection, athlete_id) -> bool:
    cur = conn.execute("DELETE FROM athlete_tokens WHERE athlete_id=?", (str(athlete_id),))
    conn.commit()
    return cur.rowcount > 0
