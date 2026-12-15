import sqlite3

import pytest

from strava_pfg import db


def _db_cu_2026(path):
    """DB kiểu năm 2026: bảng activities cũ (thiếu vài cột) + webhook_events + dữ liệu."""
    c = sqlite3.connect(path)
    c.execute("""CREATE TABLE activities (activity_id TEXT PRIMARY KEY, athlete TEXT,
                 type TEXT, distance REAL, moving_time INTEGER, status TEXT,
                 start_date TEXT, vietnam_time TEXT)""")
    c.executemany("INSERT INTO activities VALUES (?,?,?,?,?,?,?,?)", [
        ("1", "A", "Run", 5.2, 1800, "VALID", "2026-06-01T00:00:00Z", "2026-06-01 07:00:00"),
        ("2", "B", "Ride", 20.0, 3600, "VALID", "2026-06-02T00:00:00Z", "2026-06-02 07:00:00"),
    ])
    c.execute("""CREATE TABLE webhook_events (object_id TEXT PRIMARY KEY, owner_id TEXT,
                 aspect_type TEXT, object_type TEXT, event_time TEXT, received_at TEXT)""")
    c.execute("INSERT INTO webhook_events VALUES ('1','9','create','activity','t','r')")
    c.commit()
    c.close()


def test_nang_cap_db_cu_co_sao_luu_giu_du_lieu(tmp_path):
    f, bk = tmp_path / "activities.db", tmp_path / "backups"
    _db_cu_2026(f)
    kq = db.nang_cap(f, bk)

    assert kq["phien_ban_cu"] == 0 and kq["phien_ban_moi"] == db.SCHEMA_VERSION
    assert kq["sao_luu"] is not None and kq["sao_luu"].exists()
    # bản sao lưu là DB cũ nguyên vẹn
    s = sqlite3.connect(kq["sao_luu"])
    assert s.execute("SELECT COUNT(*) FROM activities").fetchone()[0] == 2
    assert "ma_giai" not in {r[1] for r in s.execute("PRAGMA table_info(activities)")}
    s.close()

    c = sqlite3.connect(f)
    cols = {r[1] for r in c.execute("PRAGMA table_info(activities)")}
    assert set(db.COT_V2) <= cols and "athlete_id" in cols
    assert c.execute("SELECT activity_id, distance FROM activities ORDER BY 1").fetchall() == [("1", 5.2), ("2", 20.0)]
    assert c.execute("SELECT COUNT(*) FROM webhook_events").fetchone()[0] == 1
    assert c.execute("SELECT has_streams FROM activities WHERE activity_id='1'").fetchone()[0] == 0
    c.close()
    assert kq["so_dong"] == {"activities": 2, "webhook_events": 1, "webhook_log": 0, "athlete_tokens": 0}


def test_nang_cap_lan_hai_khong_lam_gi(tmp_path):
    f, bk = tmp_path / "activities.db", tmp_path / "backups"
    _db_cu_2026(f)
    db.nang_cap(f, bk)
    kq = db.nang_cap(f, bk)
    assert kq["sao_luu"] is None and kq["cot_them"] == []
    assert len(list(bk.iterdir())) == 1


def test_db_moi_khong_can_sao_luu(tmp_path):
    f, bk = tmp_path / "sub" / "activities.db", tmp_path / "backups"
    kq = db.nang_cap(f, bk)
    assert kq["sao_luu"] is None and not bk.exists()
    conn = db.ket_noi(f)
    assert set(db.COT_V2) <= {r[1] for r in conn.execute("PRAGMA table_info(activities)")}
    conn.close()


def test_ket_noi_db_chua_nang_cap_bao_loi(tmp_path):
    f = tmp_path / "activities.db"
    _db_cu_2026(f)
    with pytest.raises(RuntimeError, match="nang-cap-db"):
        db.ket_noi(f)


def test_db_moi_hon_code_bao_loi(tmp_path):
    f = tmp_path / "activities.db"
    c = sqlite3.connect(f)
    c.execute(f"PRAGMA user_version = {db.SCHEMA_VERSION + 1}")
    c.close()
    with pytest.raises(RuntimeError, match="mới hơn code"):
        db.nang_cap(f, tmp_path / "bk")
