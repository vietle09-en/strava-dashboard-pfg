"""Thu thập hoạt động của giải hiện tại từ Strava vào activities.db.

- Chỉ lấy môn có trong [luat] của giải (Run, Ride), chỉ hoạt động trong thời gian giải.
- Dữ liệu chi tiết (streams) chỉ tải khi hoạt động mới hoặc bị sửa km/thời gian.
- Áp điều lệ (rules.ap_dung_luat) và lưu km hợp lệ / sai pace / nghi GPS.
- Giờ upload lấy từ sự kiện webhook 'create' (bảng webhook_events).
- Liệt kê VĐV thiếu quyền activity:read_all.
"""

from __future__ import annotations

import json
import os
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import requests

from strava_pfg import rules
from strava_pfg.canh_bao import HoatDong
from strava_pfg.giai import VN, Giai, strava_utc_sang_vn
from strava_pfg.strava_client import HetLuotNgay, LoiStrava, StravaClient, thieu_quyen_doc_an

NGUON = "athlete_oauth"


@dataclass
class KetQuaThuThap:
    so_vdv: int = 0
    moi: int = 0
    cap_nhat: int = 0
    tai_streams: int = 0
    bo_qua_mon: int = 0
    bo_qua_ngoai_gio: int = 0
    thieu_quyen: list[str] = field(default_factory=list)
    loi: list[str] = field(default_factory=list)
    het_luot_ngay: bool = False


# ---------------------------------------------------------------- token VĐV
def doc_token(path: Path) -> list[dict]:
    path = Path(path)
    if not path.exists():
        raise RuntimeError(f"Không thấy {path}. VĐV cần kết nối Strava qua trang đăng ký.")
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, list) else list(data.values())


def ghi_token(path: Path, tokens: list[dict]) -> None:
    """Ghi an toàn: ghi ra file tạm rồi đổi tên (không làm hỏng file nếu mất điện)."""
    path = Path(path)
    tam = path.with_suffix(path.suffix + ".tmp")
    tam.write_text(json.dumps(tokens, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tam, path)


# ---------------------------------------------------------------- DB
def _gio_upload(conn: sqlite3.Connection, activity_id: str) -> str | None:
    r = conn.execute(
        "SELECT event_time FROM webhook_events WHERE object_id=? AND aspect_type='create'",
        (activity_id,)).fetchone()
    return r[0] if r and r[0] else None


def _ky(act: dict) -> str:
    return f"{float(act.get('distance') or 0):.1f}|{int(act.get('moving_time') or 0)}"


def luu_hoat_dong(conn: sqlite3.Connection, g: Giai, athlete: dict, act: dict,
                  client: StravaClient | None, access_token: str | None,
                  bay_gio: str) -> tuple[str, bool]:
    """Ghi/ cập nhật 1 hoạt động. Trả về ('moi'|'cap_nhat', đã_tải_streams)."""
    aid = str(act["id"])
    mon = act.get("type")
    luat = g.luat[mon]
    cu = conn.execute("SELECT streams_ky, chi_tiet_km, has_streams FROM activities "
                      "WHERE activity_id=?", (aid,)).fetchone()
    ky = _ky(act)
    doan_tho = None
    tai = False
    co_streams = 0
    if cu and cu[0] == ky:                       # không đổi -> dùng lại đoạn đã chia
        doan_tho = json.loads(cu[1]) if cu[1] else []
        co_streams = cu[2] or 0
    elif client is not None and access_token:
        streams = client.du_lieu_chi_tiet(access_token, aid)
        tai = True
        km = float(act.get("distance") or 0) / 1000
        doan_tho = rules.chia_km(streams["time"], streams["distance"], streams.get("moving"),
                                 round(km, 3)) if streams else []
        co_streams = 1 if doan_tho else 0
    kq = rules.ap_dung_luat(luat, act.get("distance") or 0, act.get("moving_time") or 0,
                            mon=mon, doan_tho=doan_tho)
    vn = strava_utc_sang_vn(act["start_date"])
    km = round(float(act.get("distance") or 0) / 1000, 2)
    mt = int(act.get("moving_time") or 0)
    pace = round(mt / 60 / km, 2) if mon == "Run" and km > 0 else None
    speed = round(km / (mt / 3600), 2) if mon == "Ride" and mt > 0 else None
    dong = {
        "activity_id": aid, "strava_activity_id": aid,
        "athlete_id": str(athlete.get("athlete_id")),
        "athlete": athlete.get("athlete_name", ""),
        "type": mon, "sport_type": act.get("sport_type", mon),
        "distance": km, "moving_time": mt, "elapsed_time": int(act.get("elapsed_time") or 0),
        "pace_min_per_km": pace, "speed_kmh": speed,
        "status": "INVALID" if kq.trang_thai == rules.LOAI else "VALID",
        "note": kq.ghi_chu, "activity_name": act.get("name", ""),
        "start_date": act["start_date"],
        "start_date_local": str(act.get("start_date_local", "")).replace("T", " ").replace("Z", ""),
        "activity_date": vn.strftime("%Y-%m-%d"), "activity_time": vn.strftime("%H:%M:%S"),
        "vietnam_time": vn.strftime("%Y-%m-%d %H:%M:%S"),
        "last_seen_at": bay_gio, "source": NGUON, "ma_giai": g.ma,
        "upload_time": _gio_upload(conn, aid),
        "km_hop_le": kq.km_hop_le, "km_sai_pace": kq.km_sai_pace, "km_nghi_gps": kq.km_nghi_gps,
        "has_streams": co_streams, "streams_ky": ky,
        "chi_tiet_km": json.dumps([[round(d.tu_km, 4), round(d.den_km, 4), round(d.giay, 1)]
                                   for d in kq.doan] if kq.co_streams else []),
        "ket_qua_luat": kq.trang_thai, "ghi_chu_luat": kq.ghi_chu,
    }
    cot = list(dong)
    conn.execute(
        f"INSERT INTO activities ({','.join(cot)}, first_seen_at) "
        f"VALUES ({','.join('?' * len(cot))}, ?) "
        f"ON CONFLICT(activity_id) DO UPDATE SET "
        + ",".join(f"{c}=excluded.{c}" for c in cot if c != "activity_id"),
        [dong[c] for c in cot] + [bay_gio])
    return ("cap_nhat" if cu else "moi"), tai


def thu_thap(conn: sqlite3.Connection, g: Giai, client: StravaClient, tokens: list[dict],
             luu_token=lambda: None, log=print) -> KetQuaThuThap:
    kq = KetQuaThuThap(so_vdv=len(tokens))
    after = int(g.bat_dau.timestamp()) - 1
    before = int(g.ket_thuc.timestamp()) + 1
    bay_gio = datetime.now(VN).strftime("%Y-%m-%d %H:%M:%S")
    for i, tk in enumerate(tokens, start=1):
        ten = f"{tk.get('athlete_name', '')} ({tk.get('athlete_id')})"
        log(f"[{i}/{len(tokens)}] {ten}")
        if thieu_quyen_doc_an(tk):
            kq.thieu_quyen.append(ten)
        try:
            if client.lam_moi_token(tk):
                luu_token()
            for act in client.danh_sach_hoat_dong(tk["access_token"], after, before):
                if act.get("type") not in g.luat:
                    kq.bo_qua_mon += 1
                    continue
                if not g.trong_giai(act["start_date"]):
                    kq.bo_qua_ngoai_gio += 1
                    continue
                loai, tai = luu_hoat_dong(conn, g, tk, act, client, tk["access_token"], bay_gio)
                kq.moi += loai == "moi"
                kq.cap_nhat += loai == "cap_nhat"
                kq.tai_streams += tai
            conn.commit()
        except HetLuotNgay as e:
            conn.commit()
            kq.het_luot_ngay = True
            kq.loi.append(str(e))
            break
        except (LoiStrava, KeyError, requests.RequestException) as e:
            conn.commit()
            kq.loi.append(f"{ten}: {e}")
    luu_token()
    return kq


def hoat_dong_tu_db(conn: sqlite3.Connection, ma_giai: str) -> list[HoatDong]:
    """Đọc hoạt động của giải để tính trùng / muộn / BXH (bước 3 dùng)."""
    ds = []
    for r in conn.execute(
            "SELECT activity_id, athlete_id, type, start_date, ket_qua_luat, km_hop_le, "
            "km_nghi_gps, upload_time FROM activities WHERE ma_giai=?", (ma_giai,)):
        up = datetime.strptime(r[7], "%Y-%m-%d %H:%M:%S").replace(tzinfo=VN) if r[7] else None
        ds.append(HoatDong(activity_id=r[0], athlete_id=r[1], mon=r[2],
                           bat_dau=strava_utc_sang_vn(r[3]), trang_thai=r[4] or rules.LOAI,
                           km_hop_le=r[5] or 0.0, km_nghi_gps=r[6] or 0.0, upload_time=up))
    return ds
