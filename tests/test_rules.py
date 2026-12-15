import pytest
from helpers import streams_tu_doan

from strava_pfg import rules
from strava_pfg.giai import LUAT_MAC_DINH

RUN, RIDE = LUAT_MAC_DINH["Run"], LUAT_MAC_DINH["Ride"]


def run(doan, streams=True):
    km = sum(k for k, _ in doan)
    giay = sum(s for _, s in doan)
    return rules.ap_dung_luat(RUN, km * 1000, giay,
                              streams_tu_doan(doan) if streams else None, mon="Run")


def test_tat_ca_dung_pace():
    kq = run([(1, 360)] * 5)
    assert (kq.trang_thai, kq.km_hop_le, kq.km_sai_pace, kq.ghi_chu) == ("HOP_LE", 5, 0, "OK")
    assert kq.co_streams and len(kq.doan) == 5


def test_km_sai_pace_khong_tinh_doan_le_theo_ti_le():
    # 3 km đúng, km 4 đi bộ 15 phút/km, 0,5 km cuối 6 phút/km
    kq = run([(1, 360)] * 3 + [(1, 900), (0.5, 180)])
    assert kq.trang_thai == "HOP_LE"
    assert kq.km_hop_le == pytest.approx(3.5)
    assert kq.km_sai_pace == pytest.approx(1.0)
    assert kq.ghi_chu == "Sai pace quy định: 1 km không tính"
    assert kq.doan[-1].km == pytest.approx(0.5)


def test_doan_le_cuoi_sai_pace():
    kq = run([(1, 360)] * 2 + [(0.4, 400)])   # 0,4 km mất 400 giây = 16,7 phút/km
    assert kq.km_hop_le == pytest.approx(2) and kq.km_sai_pace == pytest.approx(0.4)


def test_ca_hoat_dong_sai_pace_gan_co_loai():
    kq = run([(1, 14 * 60)] * 3)
    assert kq.trang_thai == "LOAI"
    assert kq.ghi_chu == "Sai pace quy định (4–13 phút/km): toàn bộ hoạt động"
    assert kq.km_hop_le == 0


def test_bien_pace_4_va_13_hop_le():
    assert run([(1, 240), (1, 780)]).km_hop_le == pytest.approx(2)


def test_duoi_km_toi_thieu_loai_ca_hoat_dong():
    kq = run([(0.9, 360)])
    assert (kq.trang_thai, kq.ghi_chu, kq.km_hop_le) == ("LOAI", "Run dưới 1 km", 0)


def test_khong_streams_dung_pace_trung_binh():
    # trung bình 6 phút/km dù có km chậm -> tính hết
    kq = run([(1, 300), (1, 420)], streams=False)
    assert (kq.trang_thai, kq.km_hop_le, kq.co_streams) == ("HOP_LE", 2, False)


def test_khong_streams_sai_pace_loai():
    kq = run([(2, 2 * 14 * 60)], streams=False)
    assert kq.trang_thai == "LOAI" and "toàn bộ hoạt động" in kq.ghi_chu


def test_khong_streams_qua_nhanh_la_sai_pace_khong_phai_gps():
    kq = run([(5, 5 * 120)], streams=False)
    assert kq.trang_thai == "LOAI" and kq.km_nghi_gps == 0


def test_nghi_sai_gps_cho_duyet():
    kq = run([(1, 360), (1, 100), (1, 360)])   # km 2: 1:40/km
    assert kq.trang_thai == "CHO_DUYET"
    assert kq.km_hop_le == pytest.approx(2) and kq.km_nghi_gps == pytest.approx(1)
    assert "Nghi sai GPS – cần kiểm tra tay: 1 km" in kq.ghi_chu


def test_ca_hoat_dong_nghi_gps_khong_loai_ma_cho_duyet():
    kq = run([(1, 60)] * 3)
    assert kq.trang_thai == "CHO_DUYET" and kq.km_nghi_gps == pytest.approx(3)


def test_ride_toc_do_tung_km():
    # 20 km/h hợp lệ (180 s/km), 30 km/h sai (120 s/km), 70 km/h nghi GPS
    doan = [(1, 180)] * 3 + [(1, 120), (1, 3600 / 70)]
    kq = rules.ap_dung_luat(RIDE, 5000, sum(s for _, s in doan), streams_tu_doan(doan), "Ride")
    assert kq.km_hop_le == pytest.approx(3)
    assert kq.km_sai_pace == pytest.approx(1)
    assert kq.km_nghi_gps == pytest.approx(1)
    assert kq.trang_thai == "CHO_DUYET"


def test_ride_duoi_3km():
    kq = rules.ap_dung_luat(RIDE, 2900, 600, None, "Ride")
    assert kq.trang_thai == "LOAI" and kq.ghi_chu == "Ride dưới 3 km"


def test_bo_thoi_gian_dung_theo_stream_moving():
    s = streams_tu_doan([(1, 360), (0, 600), (1, 360)])   # dừng 10 phút giữa chừng
    s["moving"] = [True, True, False, True]
    kq = rules.ap_dung_luat(RUN, 2000, 720, s, "Run")
    assert kq.km_hop_le == pytest.approx(2)


def test_khong_co_moving_thi_tinh_ca_luc_dung():
    s = streams_tu_doan([(1, 360), (0, 600), (1, 360)])
    kq = rules.ap_dung_luat(RUN, 2000, 720, s, "Run")
    assert kq.km_sai_pace == pytest.approx(1)   # km 2 mất 16 phút


def test_stream_duoc_co_gian_theo_km_strava():
    s = streams_tu_doan([(1, 360)] * 5)          # stream 5 km, Strava báo 5,2 km
    kq = rules.ap_dung_luat(RUN, 5200, 1800, s, "Run")
    assert sum(d.km for d in kq.doan) == pytest.approx(5.2)
    assert kq.km_hop_le == pytest.approx(5.2)


def test_tinh_lai_tu_doan_luu_trong_db():
    kq1 = run([(1, 360)] * 3 + [(1, 900)])
    doan = [[d.tu_km, d.den_km, d.giay] for d in kq1.doan]
    kq2 = rules.ap_dung_luat(RUN, 4000, 1980, None, "Run", doan_tho=doan)
    assert (kq2.km_hop_le, kq2.km_sai_pace, kq2.co_streams) == (kq1.km_hop_le, kq1.km_sai_pace, True)


def test_pace_lam_tron_den_giay_nhu_strava():
    # 5,05 km trong 3940 giây = 13:00,2/km -> Strava hiện 13:00 -> hợp lệ (ca thật giải 2026)
    kq = rules.ap_dung_luat(RUN, 5050, 3940, None, "Run")
    assert kq.trang_thai == "HOP_LE"
    # 13:01/km -> sai pace
    assert rules.ap_dung_luat(RUN, 1000, 781, None, "Run").trang_thai == "LOAI"
