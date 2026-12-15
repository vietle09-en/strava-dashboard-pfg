from datetime import datetime

import pytest

from strava_pfg import bao_cao, giai, sheets
from strava_pfg.giai import VN
from strava_pfg.members import VanDongVien

# Cột của mẫu Strava_Club_Dashboard.xlsx (2026) – Looker đang nối vào các cột này
COT_MAU_2026 = {
    "Raw_Data": ["first_seen_at", "last_seen_at", "strava_event_time", "webhook_received_at", "athlete_id", "full_name", "gender", "registered_sport", "registered_strava_name", "athlete", "type", "distance", "moving_time", "pace_min_per_km", "speed_kmh", "status", "note", "activity_name", "start_date_local", "activity_date", "activity_time", "activity_id", "source", "warning_summary", "duplicate_warning", "duplicate_group", "duplicate_action", "duplicate_time_diff_minutes", "late_upload_warning", "deadline_time", "late_minutes", "late_hours"],
    "Athlete_Summary": ["Number", "athlete_id", "full_name", "gender", "type", "total_km", "total_moving_time"],
    "Duplicate_Device_Warnings": ["warning_type", "warning_note", "duplicate_group", "duplicate_action", "duplicate_time_diff_minutes", "athlete_id", "full_name", "registered_strava_name", "athlete", "type", "distance", "activity_name", "start_date_local", "strava_event_time", "webhook_received_at", "deadline_time", "late_minutes", "late_hours", "activity_id", "status", "note"],
    "Run_Male_Leaderboard": ["Rank", "athlete_id", "full_name", "gender", "type", "total_km", "total_moving_time", "activity_count", "first_activity", "last_activity", "last_updated"],
    "Daily_Run": ["activity_date", "full_name", "gender", "strava_name", "total_km", "activity_count"],
    "Daily_Ride": ["activity_date", "full_name", "gender", "strava_name", "total_km", "activity_count"],
    "Run_Leaderboard": ["Rank", "Full_name", "Gender", "Strava_name", "Total_km", "Activity_count", "First_activity", "Last_activity"],
    "Ride_Leaderboard": ["Rank", "Full_name", "Gender", "Strava_name", "Total_km", "Activity_count", "First_activity", "Last_activity"],
    "Summary_Table": ["Thứ tự", "Chỉ số", "Giá trị"],
    "Run_Female_Leaderboard": ["Rank", "athlete_id", "full_name", "gender", "type", "total_km", "total_moving_time", "activity_count", "first_activity", "last_activity", "last_updated"],
    "Ride_Male_Leaderboard": ["Rank", "athlete_id", "full_name", "gender", "type", "total_km", "total_moving_time", "activity_count", "first_activity", "last_activity", "last_updated"],
    "Ride_Female_Leaderboard": ["Rank", "athlete_id", "full_name", "gender", "type", "total_km", "total_moving_time", "activity_count", "first_activity", "last_activity", "last_updated"],
    "Unmatched_Activities": ["athlete", "type", "distance", "activity_name", "start_date_local", "activity_date", "activity_time", "status", "note"],
    "Daily_Summary": ["activity_date", "type", "total_km", "activity_count", "athlete_count"],
    "Wrong_Sport": ["full_name", "gender", "sport", "sport_normalized", "strava_name", "athlete", "type", "distance", "activity_name", "start_date_local", "activity_date", "activity_time", "status", "note"],
    "Invalid_Activities": ["athlete", "type", "distance", "moving_time", "pace_min_per_km", "speed_kmh", "activity_name", "start_date_local", "activity_date", "activity_time", "status", "note"],
    "Duplicate_Members": ["athlete_id", "strava_name", "full_name", "sport", "gender", "duplicate_type", "note"],
    "Overview": ["metric", "value"],
    "Dashboard_Data": ["metric", "value"],
}
CHI_SO_SUMMARY_2026 = ["Số VĐV tham gia", "Tổng km đạp xe", "Tổng giờ đạp xe", "Tổng hoạt động đạp xe", "Tổng km chạy bộ", "Tổng giờ chạy bộ", "Tổng hoạt động chạy bộ", "Lần cập nhật cuối"]


@pytest.fixture
def g(tmp_path):
    moi, _ = giai.tao_giai(tmp_path, "2027-tam-long", "2027-03-01 05:00:00", "2027-04-30 21:30:00")
    from dataclasses import replace
    return replace(moi, ung_ho={"Run": 1000, "Ride": 0})


VDV = [
    VanDongVien("1", "Nguyễn Văn A", "Nam", "Chạy bộ", "Run", "A Nguyen"),
    VanDongVien("2", "Trần Văn B", "Nam", "Chạy bộ", "Run", "B Tran"),
    VanDongVien("3", "Lê Thị C", "Nữ", "Đạp xe", "Ride", "C Le"),
    VanDongVien("4", "Phạm Văn D", "Nam", "Chạy bộ", "Run", "D Pham"),        # chưa kết nối
    VanDongVien("", "Hoàng E", "Nữ", "Chạy bộ", "Run", "E Hoang"),            # thiếu id
    VanDongVien("2", "Trần Văn B", "Nam", "Chạy bộ", "Run", "B Tran"),        # nhập trùng
]
TOKENS = [{"athlete_id": 1, "scope": "read,activity:read_all"},
          {"athlete_id": 2, "scope": "read,activity:read_all"},
          {"athlete_id": 3, "scope": "read,activity:read"}]


def row(aid, vdv, ten, start_utc, km, mon="Run", upload=None, kq="HOP_LE", hl=None,
        sai=0.0, gps=0.0, ghi_chu="OK"):
    return {"activity_id": aid, "athlete_id": vdv, "athlete": ten, "type": mon,
            "start_date": start_utc, "distance": km, "moving_time": int(km * 360),
            "km_hop_le": km if hl is None else hl, "km_sai_pace": sai, "km_nghi_gps": gps,
            "ket_qua_luat": kq, "ghi_chu_luat": ghi_chu, "upload_time": upload,
            "status": "INVALID" if kq == "LOAI" else "VALID", "note": ghi_chu,
            "activity_name": f"hd {aid}", "activity_date": start_utc[:10],
            "activity_time": start_utc[11:19], "source": "athlete_oauth",
            "first_seen_at": "x", "last_seen_at": "y", "pace_min_per_km": 6, "speed_kmh": None}


ROWS = [
    # A: 20 km nhưng upload muộn -> Tổng 20, Hợp lệ 0; + 10 km đúng hạn
    row("101", "1", "Tên Strava khác hẳn", "2027-03-01T23:00:00Z", 20, upload="2027-03-05 08:00:00"),
    row("102", "1", "Tên Strava khác hẳn", "2027-03-03T23:00:00Z", 10),
    # B: 15 km đúng hạn + bản trùng 14 km (2 thiết bị) + 2 km sai pace trong 1 hoạt động
    row("201", "2", "B Tran", "2027-03-02T00:00:00Z", 17, hl=15, sai=2, ghi_chu="Sai pace quy định: 2 km không tính"),
    row("202", "2", "B Tran", "2027-03-02T00:03:00Z", 14),
    # C đạp xe + 1 hoạt động Run sai môn
    row("301", "3", "C Le", "2027-03-02T00:00:00Z", 40, mon="Ride"),
    row("302", "3", "C Le", "2027-03-04T00:00:00Z", 5),
    # Người lạ
    row("901", "99", "Người lạ", "2027-03-02T00:00:00Z", 8),
    # A: hoạt động bị loại cả hoạt động
    row("103", "1", "x", "2027-03-05T00:00:00Z", 3, kq="LOAI", hl=0, sai=3,
        ghi_chu="Sai pace quy định (4–13 phút/km): toàn bộ hoạt động"),
    # B: nghi GPS 1 km chờ duyệt
    row("203", "2", "B Tran", "2027-03-06T00:00:00Z", 5, kq="CHO_DUYET", hl=4, gps=1),
]
BAY_GIO = datetime(2027, 3, 10, 8, 0, 0, tzinfo=VN)


def bc(g, duyet=()):
    return bao_cao.dung_bao_cao(g, [dict(r) for r in ROWS], VDV, TOKENS, list(duyet), BAY_GIO)


def tab(b, ten):
    header, rows = b.tabs[ten]
    return [dict(zip(header, r)) for r in rows]


def test_du_19_tab_va_giu_cot_cu(g):
    b = bc(g)
    assert set(bao_cao.TEN_TAB) == set(COT_MAU_2026)
    for ten, cot_cu in COT_MAU_2026.items():
        header = b.tabs[ten][0]
        thieu = [c for c in cot_cu if c not in header]
        assert thieu == [], f"{ten} thiếu cột {thieu}"
    chi_so = [r[1] for r in b.tabs["Summary_Table"][1]]
    assert chi_so[:8] == CHI_SO_SUMMARY_2026


def test_xep_hang_theo_km_hop_le_khong_theo_tong(g):
    bxh = tab(bc(g), "Run_Male_Leaderboard")
    assert [r["full_name"] for r in bxh] == ["Trần Văn B", "Nguyễn Văn A", "Phạm Văn D"]
    b_, a_ = bxh[0], bxh[1]
    assert (b_["valid_km"], b_["total_km"]) == (19, 19)     # 15 + 4 (km GPS chưa duyệt không tính)
    assert (a_["valid_km"], a_["total_km"]) == (10, 30)
    assert a_["late_km"] == 20 and a_["Rank"] == 2
    assert a_["invalid_pace_km"] == 3
    assert b_["pending_gps_km"] == 1
    assert a_["donation"] == 30000                           # Tổng × 1.000 đ/km


def test_ghep_theo_id_bxh_gioi_va_bxh_mon_khop_nhau(g):
    b = bc(g)
    ten_gioi = {r["full_name"] for r in tab(b, "Run_Male_Leaderboard") + tab(b, "Run_Female_Leaderboard")}
    ten_mon = {r["Full_name"] for r in tab(b, "Run_Leaderboard")}
    assert ten_gioi == ten_mon
    assert "Nguyễn Văn A" in ten_mon      # tên Strava khác hẳn vẫn ghép được nhờ ID


def test_trung_chi_tinh_mot_lan_va_km_la_so(g):
    b = bc(g)
    dup = [r for r in tab(b, "Duplicate_Device_Warnings") if r["duplicate_group"]]
    assert {r["activity_id"] for r in dup} == {"201", "202"}
    assert all(isinstance(r["distance"], float) for r in dup)
    giu = [r["activity_id"] for r in dup if r["duplicate_action"].startswith("Đề xuất giữ")]
    assert giu == ["201"]
    muon = [r for r in tab(b, "Duplicate_Device_Warnings") if r["warning_type"].endswith("muộn")]
    assert [r["activity_id"] for r in muon] == ["101"] and muon[0]["late_minutes"] > 0


def test_sai_mon_nguoi_la_hoat_dong_loai(g):
    b = bc(g)
    assert [r["type"] for r in tab(b, "Wrong_Sport")] == ["Run"]
    assert [r["athlete"] for r in tab(b, "Unmatched_Activities")] == ["Người lạ"]
    inv = tab(b, "Invalid_Activities")
    assert len(inv) == 1 and "toàn bộ hoạt động" in inv[0]["note"]
    ride = tab(b, "Ride_Female_Leaderboard")
    assert ride[0]["valid_km"] == 40


def test_raw_data_ghi_ro_km_duoc_tinh(g):
    raw = {r["activity_id"]: r for r in tab(bc(g), "Raw_Data")}
    assert (raw["101"]["counted_total_km"], raw["101"]["counted_valid_km"]) == (20, 0)
    assert raw["101"]["late_upload_warning"]
    assert (raw["202"]["counted_total_km"], raw["202"]["counted_valid_km"]) == (0, 0)
    assert raw["901"]["match_status"] == "KHONG_KHOP"
    assert raw["203"]["manual_review"] == "CHO_DUYET"


def test_duyet_tay_chap_nhan_cong_vao_bxh(g):
    b = bc(g, [{"activity_id": "203", "quyet_dinh": "CHAP_NHAN", "km_chap_nhan": "1",
                "nguoi_duyet": "BTC"}])
    b_ = tab(b, "Run_Male_Leaderboard")[0]
    assert (b_["valid_km"], b_["total_km"], b_["pending_gps_km"]) == (20, 20, 0)
    mr = tab(b, "Manual_Review")
    assert mr[0]["review_status"] == "CHAP_NHAN" and mr[0]["km_gps_accepted"] == 1


def test_quyen_va_danh_sach_trung(g):
    b = bc(g)
    perm = {r["full_name"]: r["permission_status"] for r in tab(b, "Athlete_Permissions")}
    assert perm == {"Lê Thị C": "Thiếu quyền activity:read_all", "Phạm Văn D": "Chưa kết nối",
                    "Hoàng E": "Thiếu athlete_id"}
    assert {r["full_name"] for r in tab(b, "Duplicate_Members")} == {"Trần Văn B"}


def test_tong_quan(g):
    ov = {r["metric"]: r["value"] for r in tab(bc(g), "Overview")}
    assert ov["challenge_start"] == "2027-03-01 05:00:00"
    assert ov["unmatched_activities"] == 1 and ov["wrong_sport_activities"] == 1
    assert ov["late_activities"] == 1 and ov["duplicate_groups"] == 1
    assert ov["activities_missing_upload_time"] == 6 and ov["pending_gps_review"] == 1


class SheetGia:
    def __init__(self, tabs=None):
        self.tabs = dict(tabs or {})
        self.so_lan_ghi = {}

    def doc_tab(self, ten):
        return self.tabs.get(ten)

    def ghi_tab(self, ten, values):
        self.tabs[ten] = values
        self.so_lan_ghi[ten] = self.so_lan_ghi.get(ten, 0) + 1


def test_ghi_sheet_gia_ghi_de_va_khong_dong_duyet_tay(g):
    s = SheetGia({"Raw_Data": [["cũ"], ["rác giải trước"]],
                  "Duyet_Tay": [bao_cao.COT_DUYET_TAY, ["203", "CHAP_NHAN", "1", "BTC", ""]]})
    duyet = sheets.doc_duyet_tay(s)
    b = bao_cao.dung_bao_cao(g, [dict(r) for r in ROWS], VDV, TOKENS, duyet, BAY_GIO)
    da_ghi = sheets.ghi_bao_cao(s, b)
    assert len(da_ghi) == 21 and "Duyet_Tay" not in da_ghi
    assert s.tabs["Raw_Data"][0] == bao_cao.COT_RAW          # giải mới ghi đè
    assert s.tabs["Duyet_Tay"][1][0] == "203" and "Duyet_Tay" not in s.so_lan_ghi
    assert all(c is not None for r in s.tabs["Raw_Data"] for c in r)


def test_chua_co_tab_duyet_tay_thi_tao_tieu_de():
    s = SheetGia()
    assert sheets.doc_duyet_tay(s) == []
    assert s.tabs["Duyet_Tay"] == [bao_cao.COT_DUYET_TAY]
