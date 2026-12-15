"""Tính bảng xếp hạng và dựng dữ liệu các tab Google Sheet.

Giữ đúng tên 19 tab của mẫu Strava_Club_Dashboard.xlsx (Looker nối theo tên), giữ
các cột cũ và thêm cột mới. Thêm 3 tab: Manual_Review, Duyet_Tay (BTC nhập, hệ thống
chỉ đọc), Athlete_Permissions.

Xếp hạng theo valid_km (Thành tích hợp lệ); total_km (Tổng thành tích) dùng tính
tiền ủng hộ = total_km × hệ số [ung_ho] của giải.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import datetime

from strava_pfg import canh_bao as cb
from strava_pfg import rules
from strava_pfg.giai import VN, Giai, in_moc, strava_utc_sang_vn
from strava_pfg.members import GHEP_ID, GHEP_TEN, KHONG_KHOP, SAI_MON, BoGhep, VanDongVien
from strava_pfg.strava_client import thieu_quyen_doc_an

GENDER_NAM, GENDER_NU = "Nam", "Nữ"

COT_DUYET_TAY = ["activity_id", "quyet_dinh", "km_chap_nhan", "nguoi_duyet", "ghi_chu"]

COT_RAW = [
    "first_seen_at", "last_seen_at", "strava_event_time", "webhook_received_at",
    "athlete_id", "full_name", "gender", "registered_sport", "registered_strava_name",
    "athlete", "type", "distance", "moving_time", "pace_min_per_km", "speed_kmh",
    "status", "note", "activity_name", "start_date_local", "activity_date", "activity_time",
    "activity_id", "source", "warning_summary", "duplicate_warning", "duplicate_group",
    "duplicate_action", "duplicate_time_diff_minutes", "late_upload_warning",
    "deadline_time", "late_minutes", "late_hours",
    # cột mới
    "rule_result", "km_valid_pace", "km_wrong_pace", "km_gps_suspect", "km_gps_accepted",
    "manual_review", "match_status", "counted_total_km", "counted_valid_km",
]
COT_BXH_GIOI = ["Rank", "athlete_id", "full_name", "gender", "type", "valid_km", "total_km",
                "total_moving_time", "activity_count", "first_activity", "last_activity",
                "last_updated", "invalid_pace_km", "late_km", "pending_gps_km", "donation"]
COT_BXH_MON = ["Rank", "Full_name", "Gender", "Strava_name", "Valid_km", "Total_km",
               "Activity_count", "First_activity", "Last_activity"]
COT_ATHLETE_SUMMARY = ["Number", "athlete_id", "full_name", "gender", "type", "valid_km",
                       "total_km", "total_moving_time", "invalid_pace_km", "late_km",
                       "pending_gps_km", "donation"]
COT_DUP = ["warning_type", "warning_note", "duplicate_group", "duplicate_action",
           "duplicate_time_diff_minutes", "athlete_id", "full_name", "registered_strava_name",
           "athlete", "type", "distance", "activity_name", "start_date_local",
           "strava_event_time", "webhook_received_at", "deadline_time", "late_minutes",
           "late_hours", "activity_id", "status", "note"]
COT_DAILY = ["activity_date", "full_name", "gender", "strava_name", "total_km",
             "activity_count", "valid_km"]
COT_UNMATCHED = ["athlete", "type", "distance", "activity_name", "start_date_local",
                 "activity_date", "activity_time", "status", "note", "athlete_id"]
COT_WRONG = ["full_name", "gender", "sport", "sport_normalized", "strava_name", "athlete",
             "type", "distance", "activity_name", "start_date_local", "activity_date",
             "activity_time", "status", "note"]
COT_INVALID = ["athlete", "type", "distance", "moving_time", "pace_min_per_km", "speed_kmh",
               "activity_name", "start_date_local", "activity_date", "activity_time",
               "status", "note", "athlete_id", "full_name"]
COT_DUP_MEMBERS = ["athlete_id", "strava_name", "full_name", "sport", "gender",
                   "duplicate_type", "note"]
COT_MANUAL = ["activity_id", "athlete_id", "full_name", "type", "distance",
              "start_date_local", "km_valid_pace", "km_gps_suspect", "review_status",
              "km_gps_accepted", "note", "strava_link"]
COT_PERM = ["athlete_id", "full_name", "sport", "permission_status", "note"]

TEN_TAB = [
    "Raw_Data", "Athlete_Summary", "Duplicate_Device_Warnings", "Run_Male_Leaderboard",
    "Daily_Run", "Daily_Ride", "Run_Leaderboard", "Ride_Leaderboard", "Summary_Table",
    "Run_Female_Leaderboard", "Ride_Male_Leaderboard", "Ride_Female_Leaderboard",
    "Unmatched_Activities", "Daily_Summary", "Wrong_Sport", "Invalid_Activities",
    "Duplicate_Members", "Overview", "Dashboard_Data",
]
TAB_MOI = ["Manual_Review", "Athlete_Permissions"]   # Duyet_Tay: chỉ tạo nếu chưa có


@dataclass
class Dong:
    """Một hoạt động trong DB + kết quả ghép VĐV + kết quả tính."""
    db: dict
    hd: cb.HoatDong
    ghep: str
    vdv: VanDongVien | None


@dataclass
class TongVdv:
    vdv: VanDongVien
    mon: str
    valid_km: float = 0.0
    total_km: float = 0.0
    sai_pace_km: float = 0.0
    cho_gps_km: float = 0.0
    giay: int = 0
    so_hd: int = 0
    dau: datetime | None = None
    cuoi: datetime | None = None
    theo_ngay: dict = field(default_factory=dict)   # ngày -> [total, valid, số hđ]


@dataclass
class BaoCao:
    tabs: dict[str, tuple[list[str], list[list]]]
    loi: list[str]
    bxh: dict[str, list[TongVdv]]          # "Run"/"Ride" -> đã xếp hạng


def _r(x: float) -> float:
    return round(x + 0.0, 2)


def hhmmss(giay: int) -> str:
    giay = int(giay or 0)
    return f"{giay // 3600}:{giay % 3600 // 60:02d}:{giay % 60:02d}"


def doc_db(conn: sqlite3.Connection, ma_giai: str) -> list[dict]:
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM activities WHERE ma_giai=? ORDER BY start_date, activity_id",
            (ma_giai,))]
    finally:
        conn.row_factory = None


def _hd_tu_dong(d: dict) -> cb.HoatDong:
    up = d.get("upload_time")
    return cb.HoatDong(
        activity_id=str(d["activity_id"]), athlete_id=str(d.get("athlete_id") or ""),
        mon=d.get("type") or "", bat_dau=strava_utc_sang_vn(d["start_date"]),
        trang_thai=d.get("ket_qua_luat") or rules.LOAI,
        km_hop_le=float(d.get("km_hop_le") or 0), km_nghi_gps=float(d.get("km_nghi_gps") or 0),
        upload_time=datetime.strptime(up, "%Y-%m-%d %H:%M:%S").replace(tzinfo=VN) if up else None)


def tinh(g: Giai, rows: list[dict], ds_vdv: list[VanDongVien],
         duyet_tay: list[dict]) -> tuple[list[Dong], list[str]]:
    bo = BoGhep(ds_vdv)
    dongs = []
    for d in rows:
        hd = _hd_tu_dong(d)
        ghep, vdv = bo.ghep(hd.athlete_id, d.get("athlete") or "", hd.mon)
        if ghep not in (GHEP_ID, GHEP_TEN):
            hd.trang_thai = rules.LOAI      # không tính, nhưng vẫn báo cáo
        if ghep == GHEP_TEN:
            hd.ghi_chu.append("Ghép VĐV theo tên (danh sách thiếu athlete_id)")
        if vdv and not hd.athlete_id:
            hd.athlete_id = vdv.athlete_id
        dongs.append(Dong(d, hd, ghep, vdv))
    qd, loi = cb.doc_duyet_tay(duyet_tay)
    loi += cb.tinh_hoat_dong([x.hd for x in dongs], g.trung_cach_phut, qd)
    return dongs, loi


def tong_hop(dongs: list[Dong]) -> dict[str, list[TongVdv]]:
    tong: dict[tuple, TongVdv] = {}
    for x in dongs:
        if x.ghep not in (GHEP_ID, GHEP_TEN):
            continue
        k = (x.vdv.athlete_id or x.vdv.full_name, x.hd.mon)
        t = tong.setdefault(k, TongVdv(x.vdv, x.hd.mon))
        bi_loai_trung = x.hd.nhom_trung and not x.hd.chon_tong
        if not bi_loai_trung:
            t.sai_pace_km += float(x.db.get("km_sai_pace") or 0)
            if not x.hd.duyet_tay:
                t.cho_gps_km += x.hd.km_nghi_gps
        if x.hd.chon_tong:
            t.total_km += x.hd.km_tong_dong_gop
            t.giay += int(x.db.get("moving_time") or 0)
            t.so_hd += 1
            t.dau = min(filter(None, [t.dau, x.hd.bat_dau]))
            t.cuoi = max(filter(None, [t.cuoi, x.hd.bat_dau]))
        t.valid_km += x.hd.km_hop_le_dong_gop
        if x.hd.chon_tong or x.hd.chon_hop_le:
            n = t.theo_ngay.setdefault(x.hd.bat_dau.strftime("%Y-%m-%d"), [0.0, 0.0, 0])
            n[0] += x.hd.km_tong_dong_gop
            n[1] += x.hd.km_hop_le_dong_gop
            n[2] += 1 if x.hd.chon_tong else 0
    # Mọi VĐV đã đăng ký đều có tên trong BXH (kể cả 0 km)
    out: dict[str, list[TongVdv]] = {"Run": [], "Ride": []}
    for t in tong.values():
        out.setdefault(t.mon, []).append(t)
    for mon in out:
        out[mon].sort(key=lambda t: (-_r(t.valid_km), -_r(t.total_km), t.vdv.full_name))
    return out


def _them_vdv_chua_co_hd(bxh: dict[str, list[TongVdv]], ds_vdv: list[VanDongVien]) -> None:
    co = {(t.vdv.athlete_id or t.vdv.full_name, t.mon) for ds in bxh.values() for t in ds}
    for v in ds_vdv:
        if v.mon in bxh and (v.athlete_id or v.full_name, v.mon) not in co:
            bxh[v.mon].append(TongVdv(v, v.mon))
            co.add((v.athlete_id or v.full_name, v.mon))


def _tien(g: Giai, mon: str, km: float):
    he_so = g.ung_ho.get(mon, 0)
    return round(km * he_so) if he_so else ""


def dung_bao_cao(g: Giai, rows: list[dict], ds_vdv: list[VanDongVien], tokens: list[dict],
                 duyet_tay: list[dict], bay_gio: datetime | None = None) -> BaoCao:
    bay_gio = bay_gio or datetime.now(VN)
    now = bay_gio.strftime("%Y-%m-%d %H:%M:%S")
    dongs, loi = tinh(g, rows, ds_vdv, duyet_tay)
    bxh = tong_hop(dongs)
    _them_vdv_chua_co_hd(bxh, ds_vdv)
    tabs: dict[str, tuple[list[str], list[list]]] = {}

    # ---------------- Raw_Data
    raw = []
    for x in dongs:
        d, hd, v = x.db, x.hd, x.vdv
        canh = [c for c in (cb.CANH_BAO_TRUNG if hd.nhom_trung else "",
                            cb.CANH_BAO_MUON if hd.muon else "") if c]
        tre = hd.tre_phut
        raw.append([
            d.get("first_seen_at"), d.get("last_seen_at"), d.get("upload_time") or "", "",
            hd.athlete_id, v.full_name if v else "", v.gender if v else "",
            v.sport if v else "", v.strava_name if v else "",
            d.get("athlete"), hd.mon, d.get("distance"), d.get("moving_time"),
            d.get("pace_min_per_km") or "", d.get("speed_kmh") or "",
            d.get("status"), d.get("note"), d.get("activity_name"),
            hd.bat_dau.strftime("%Y-%m-%d %H:%M:%S"), d.get("activity_date"),
            d.get("activity_time"), hd.activity_id, d.get("source"),
            " | ".join(canh), cb.CANH_BAO_TRUNG if hd.nhom_trung else "", hd.nhom_trung,
            hd.hanh_dong_trung, _r(hd.lech_phut) if hd.lech_phut is not None else "",
            cb.CANH_BAO_MUON if hd.muon else "", in_moc(hd.han_upload),
            tre if tre is not None else "", _r(tre / 60) if tre is not None else "",
            d.get("ket_qua_luat"), d.get("km_hop_le") or 0, d.get("km_sai_pace") or 0,
            hd.km_nghi_gps, hd.km_gps_chap_nhan, hd.duyet_tay or ("CHO_DUYET" if hd.km_nghi_gps else ""),
            x.ghep, _r(hd.km_tong_dong_gop), _r(hd.km_hop_le_dong_gop),
        ])
    tabs["Raw_Data"] = (COT_RAW, raw)

    # ---------------- BXH
    def dong_gioi(i, t):
        return [i, t.vdv.athlete_id, t.vdv.full_name, t.vdv.gender, t.mon, _r(t.valid_km),
                _r(t.total_km), hhmmss(t.giay), t.so_hd,
                t.dau.strftime("%Y-%m-%d %H:%M:%S") if t.dau else "",
                t.cuoi.strftime("%Y-%m-%d %H:%M:%S") if t.cuoi else "", now,
                _r(t.sai_pace_km), _r(t.total_km - t.valid_km), _r(t.cho_gps_km),
                _tien(g, t.mon, t.total_km)]

    for mon in ("Run", "Ride"):
        ds = bxh.get(mon, [])
        for gioi, ten in ((GENDER_NAM, "Male"), (GENDER_NU, "Female")):
            loc = [t for t in ds if t.vdv.gender == gioi]
            tabs[f"{mon}_{ten}_Leaderboard"] = (COT_BXH_GIOI,
                                                [dong_gioi(i, t) for i, t in enumerate(loc, 1)])
        tabs[f"{mon}_Leaderboard"] = (COT_BXH_MON, [
            [i, t.vdv.full_name, t.vdv.gender, t.vdv.strava_name, _r(t.valid_km),
             _r(t.total_km), t.so_hd,
             t.dau.strftime("%Y-%m-%d %H:%M:%S") if t.dau else "",
             t.cuoi.strftime("%Y-%m-%d %H:%M:%S") if t.cuoi else ""]
            for i, t in enumerate(ds, 1)])
        daily = []
        for t in ds:
            for ngay, (tot, val, n) in t.theo_ngay.items():
                daily.append([ngay, t.vdv.full_name, t.vdv.gender, t.vdv.strava_name,
                              _r(tot), n, _r(val)])
        daily.sort(key=lambda r: (r[0], -r[6], -r[4], r[1]))
        tabs[f"Daily_{mon}"] = (COT_DAILY, daily)

    tat_ca = sorted([t for ds in bxh.values() for t in ds],
                    key=lambda t: (-_r(t.valid_km), -_r(t.total_km), t.vdv.full_name))
    tabs["Athlete_Summary"] = (COT_ATHLETE_SUMMARY, [
        [i, t.vdv.athlete_id, t.vdv.full_name, t.vdv.gender, t.mon, _r(t.valid_km),
         _r(t.total_km), hhmmss(t.giay), _r(t.sai_pace_km), _r(t.total_km - t.valid_km),
         _r(t.cho_gps_km), _tien(g, t.mon, t.total_km)] for i, t in enumerate(tat_ca, 1)])

    # ---------------- Duplicate_Device_Warnings (trùng + muộn, như Apps Script)
    dup = []
    for x in sorted(dongs, key=lambda x: (x.hd.nhom_trung == "", _so_nhom(x.hd.nhom_trung),
                                          x.hd.bat_dau)):
        d, hd, v = x.db, x.hd, x.vdv
        chung = [hd.athlete_id, v.full_name if v else "", v.strava_name if v else "",
                 d.get("athlete"), hd.mon, float(d.get("distance") or 0),
                 d.get("activity_name"), hd.bat_dau.strftime("%Y-%m-%d %H:%M:%S"),
                 d.get("upload_time") or "", ""]
        if hd.nhom_trung:
            dup.append([cb.CANH_BAO_TRUNG, "", hd.nhom_trung, hd.hanh_dong_trung,
                        _r(hd.lech_phut)] + chung + ["", "", "", hd.activity_id,
                                                     d.get("status"), d.get("note")])
    for x in dongs:
        d, hd, v = x.db, x.hd, x.vdv
        if hd.muon:
            note = (f"VĐV bắt đầu hoạt động lúc: {hd.bat_dau.strftime('%Y-%m-%d %H:%M:%S')} | "
                    f"Hạn upload: {in_moc(hd.han_upload)} | Strava ghi nhận: {d.get('upload_time')}")
            dup.append([cb.CANH_BAO_MUON, note, "", "", "", hd.athlete_id,
                        v.full_name if v else "", v.strava_name if v else "", d.get("athlete"),
                        hd.mon, float(d.get("distance") or 0), d.get("activity_name"),
                        hd.bat_dau.strftime("%Y-%m-%d %H:%M:%S"), d.get("upload_time"), "",
                        in_moc(hd.han_upload), hd.tre_phut, _r(hd.tre_phut / 60),
                        hd.activity_id, d.get("status"), d.get("note")])
    tabs["Duplicate_Device_Warnings"] = (COT_DUP, dup)

    # ---------------- Unmatched / Wrong_Sport / Invalid
    tabs["Unmatched_Activities"] = (COT_UNMATCHED, [
        [x.db.get("athlete"), x.hd.mon, x.db.get("distance"), x.db.get("activity_name"),
         x.hd.bat_dau.strftime("%Y-%m-%d %H:%M:%S"), x.db.get("activity_date"),
         x.db.get("activity_time"), x.db.get("status"), x.db.get("note"), x.hd.athlete_id]
        for x in dongs if x.ghep == KHONG_KHOP])
    tabs["Wrong_Sport"] = (COT_WRONG, [
        [x.vdv.full_name, x.vdv.gender, x.vdv.sport, x.vdv.mon, x.vdv.strava_name,
         x.db.get("athlete"), x.hd.mon, x.db.get("distance"), x.db.get("activity_name"),
         x.hd.bat_dau.strftime("%Y-%m-%d %H:%M:%S"), x.db.get("activity_date"),
         x.db.get("activity_time"), "INVALID",
         f"Đăng ký {x.vdv.mon}, hoạt động {x.hd.mon}: không tính"]
        for x in dongs if x.ghep == SAI_MON])
    tabs["Invalid_Activities"] = (COT_INVALID, [
        [x.db.get("athlete"), x.hd.mon, x.db.get("distance"), x.db.get("moving_time"),
         x.db.get("pace_min_per_km") or "", x.db.get("speed_kmh") or "",
         x.db.get("activity_name"), x.hd.bat_dau.strftime("%Y-%m-%d %H:%M:%S"),
         x.db.get("activity_date"), x.db.get("activity_time"), "INVALID",
         x.db.get("ghi_chu_luat") or x.db.get("note"), x.hd.athlete_id,
         x.vdv.full_name if x.vdv else ""]
        for x in dongs if x.db.get("ket_qua_luat") == rules.LOAI])
    tabs["Duplicate_Members"] = (COT_DUP_MEMBERS, [
        [v.athlete_id, v.strava_name, v.full_name, v.sport, v.gender, loai,
         "Kiểm tra lại vì có thể nhập trùng VĐV cùng môn"]
        for v, loai in BoGhep(ds_vdv).trung_lap()])

    # ---------------- Manual_Review
    tabs["Manual_Review"] = (COT_MANUAL, [
        [x.hd.activity_id, x.hd.athlete_id, x.vdv.full_name if x.vdv else x.db.get("athlete"),
         x.hd.mon, x.db.get("distance"), x.hd.bat_dau.strftime("%Y-%m-%d %H:%M:%S"),
         x.db.get("km_hop_le") or 0, x.hd.km_nghi_gps, x.hd.duyet_tay or "CHO_DUYET",
         x.hd.km_gps_chap_nhan, x.db.get("ghi_chu_luat"),
         f"https://www.strava.com/activities/{x.hd.activity_id}"]
        for x in dongs if x.hd.km_nghi_gps > 0])

    # ---------------- Athlete_Permissions
    tk_theo_id = {str(t.get("athlete_id")): t for t in tokens}
    perm, da = [], set()
    for v in ds_vdv:
        if (v.athlete_id, v.mon) in da:
            continue
        da.add((v.athlete_id, v.mon))
        tk = tk_theo_id.get(v.athlete_id) if v.athlete_id else None
        if not v.athlete_id:
            perm.append([v.athlete_id, v.full_name, v.sport, "Thiếu athlete_id",
                         "Danh sách VĐV chưa có athlete_id Strava"])
        elif tk is None:
            perm.append([v.athlete_id, v.full_name, v.sport, "Chưa kết nối",
                         "VĐV chưa đăng nhập trang kết nối Strava"])
        elif thieu_quyen_doc_an(tk):
            perm.append([v.athlete_id, v.full_name, v.sport, "Thiếu quyền activity:read_all",
                         "Mất hoạt động 'Chỉ mình tôi'; cần kết nối lại và tick ô quyền"])
    tabs["Athlete_Permissions"] = (COT_PERM, perm)

    # ---------------- Tổng quan
    tinh_duoc = [x for x in dongs if x.ghep in (GHEP_ID, GHEP_TEN)]

    def sum_mon(mon, attr):
        return _r(sum(getattr(t, attr) for t in bxh.get(mon, [])))

    def gio_mon(mon):
        return _r(sum(t.giay for t in bxh.get(mon, [])) / 3600)

    def so_hd_mon(mon):
        return sum(t.so_hd for t in bxh.get(mon, []))

    so_vdv = len({(t.vdv.athlete_id or t.vdv.full_name) for ds in bxh.values()
                  for t in ds if t.so_hd})
    tabs["Summary_Table"] = (["Thứ tự", "Chỉ số", "Giá trị"], [
        [1, "Số VĐV tham gia", so_vdv],
        [2, "Tổng km đạp xe", sum_mon("Ride", "total_km")],
        [3, "Tổng giờ đạp xe", gio_mon("Ride")],
        [4, "Tổng hoạt động đạp xe", so_hd_mon("Ride")],
        [5, "Tổng km chạy bộ", sum_mon("Run", "total_km")],
        [6, "Tổng giờ chạy bộ", gio_mon("Run")],
        [7, "Tổng hoạt động chạy bộ", so_hd_mon("Run")],
        [8, "Lần cập nhật cuối", bay_gio.strftime("%d/%m/%Y %H:%M:%S")],
        [9, "Km hợp lệ đạp xe", sum_mon("Ride", "valid_km")],
        [10, "Km hợp lệ chạy bộ", sum_mon("Run", "valid_km")],
    ])
    co_upload = sum(1 for x in tinh_duoc if x.hd.upload_time is not None)
    tabs["Overview"] = (["metric", "value"], [
        ["challenge_start", in_moc(g.bat_dau)], ["challenge_end", in_moc(g.ket_thuc)],
        ["total_activities_in_period", len(dongs)],
        ["valid_activities", sum(1 for x in dongs if x.db.get("ket_qua_luat") != rules.LOAI)],
        ["invalid_activities", sum(1 for x in dongs if x.db.get("ket_qua_luat") == rules.LOAI)],
        ["matched_activities", len(tinh_duoc)],
        ["unmatched_activities", sum(1 for x in dongs if x.ghep == KHONG_KHOP)],
        ["wrong_sport_activities", sum(1 for x in dongs if x.ghep == SAI_MON)],
        ["run_athletes", sum(1 for t in bxh.get("Run", []) if t.so_hd)],
        ["ride_athletes", sum(1 for t in bxh.get("Ride", []) if t.so_hd)],
        ["last_calculated_at", now],
        ["tournament", f"{g.ten} ({g.ma})"],
        ["duplicate_groups", len({x.hd.nhom_trung for x in dongs if x.hd.nhom_trung})],
        ["late_activities", sum(1 for x in tinh_duoc if x.hd.muon)],
        ["activities_missing_upload_time", len(tinh_duoc) - co_upload],
        ["pending_gps_review", sum(1 for x in dongs if x.hd.km_nghi_gps > 0 and not x.hd.duyet_tay)],
        ["athletes_permission_issues", len(perm)],
    ])
    top = {m: (bxh[m][0] if bxh.get(m) and bxh[m][0].so_hd else None) for m in ("Run", "Ride")}
    tabs["Dashboard_Data"] = (["metric", "value"], [
        ["last_updated", now],
        ["run_athletes", sum(1 for t in bxh.get("Run", []) if t.so_hd)],
        ["ride_athletes", sum(1 for t in bxh.get("Ride", []) if t.so_hd)],
        ["total_run_km", sum_mon("Run", "total_km")], ["total_ride_km", sum_mon("Ride", "total_km")],
        ["total_run_activities", so_hd_mon("Run")], ["total_ride_activities", so_hd_mon("Ride")],
        ["top_run_athlete", top["Run"].vdv.full_name if top["Run"] else ""],
        ["top_run_km", _r(top["Run"].valid_km) if top["Run"] else 0],
        ["top_ride_athlete", top["Ride"].vdv.full_name if top["Ride"] else ""],
        ["top_ride_km", _r(top["Ride"].valid_km) if top["Ride"] else 0],
        ["valid_run_km", sum_mon("Run", "valid_km")], ["valid_ride_km", sum_mon("Ride", "valid_km")],
    ])
    daily_sum: dict[tuple, list] = {}
    for x in tinh_duoc:
        if not (x.hd.chon_tong or x.hd.chon_hop_le):
            continue
        k = (x.hd.bat_dau.strftime("%Y-%m-%d"), x.hd.mon)
        s = daily_sum.setdefault(k, [0.0, 0, set(), 0.0])
        s[0] += x.hd.km_tong_dong_gop
        s[1] += 1 if x.hd.chon_tong else 0
        s[2].add(x.hd.athlete_id)
        s[3] += x.hd.km_hop_le_dong_gop
    tabs["Daily_Summary"] = (["activity_date", "type", "total_km", "activity_count",
                              "athlete_count", "valid_km"],
                             [[k[0], k[1], _r(s[0]), s[1], len(s[2]), _r(s[3])]
                              for k, s in sorted(daily_sum.items())])
    return BaoCao(tabs=tabs, loi=loi, bxh=bxh)


def _so_nhom(ma: str) -> int:
    try:
        return int(ma.rsplit("_", 1)[1])
    except (IndexError, ValueError):
        return 0
