from datetime import datetime

import pytest

from strava_pfg import canh_bao as cb
from strava_pfg.giai import VN


def t(s):
    return datetime.strptime(s, "%Y-%m-%d %H:%M:%S").replace(tzinfo=VN)


def hd(aid, gio, km, upload=None, trang_thai="HOP_LE", nghi=0.0, vdv="1", mon="Run"):
    return cb.HoatDong(aid, vdv, mon, t(gio), trang_thai, km, nghi,
                       t(upload) if upload else None)


def tong(ds):
    return round(sum(h.km_tong_dong_gop for h in ds), 3), round(sum(h.km_hop_le_dong_gop for h in ds), 3)


# ---- upload muộn ----
def test_han_upload_0h_ngay_sau():
    assert cb.han_upload(t("2027-03-01 22:00:00")) == t("2027-03-02 00:00:00")


@pytest.mark.parametrize("upload, muon", [
    ("2027-03-02 00:00:00", False), ("2027-03-02 00:00:01", True), (None, False)])
def test_upload_muon(upload, muon):
    ds = [hd("1", "2027-03-01 22:00:00", 5, upload)]
    cb.tinh_hoat_dong(ds, 10)
    assert ds[0].muon is muon
    # muộn: tính vào Tổng, không vào Hợp lệ; thiếu giờ upload = đúng hạn
    assert tong(ds) == ((5, 0) if muon else (5, 5))


def test_tre_phut():
    ds = [hd("1", "2027-03-01 22:00:00", 5, "2027-03-02 00:30:00")]
    cb.tinh_hoat_dong(ds, 10)
    assert ds[0].tre_phut == 30 and cb.CANH_BAO_MUON in ds[0].ghi_chu


# ---- trùng thiết bị ----
def test_trung_chi_lay_km_cao_nhat():
    ds = [hd("1", "2027-03-01 06:00:00", 10), hd("2", "2027-03-01 06:03:00", 9.5)]
    cb.tinh_hoat_dong(ds, 10)
    assert tong(ds) == (10, 10)
    assert ds[0].nhom_trung == ds[1].nhom_trung == "DUP_DEVICE_1"
    assert (ds[0].hanh_dong_trung, ds[1].hanh_dong_trung) == (cb.GIU, cb.BO)
    assert ds[1].lech_phut == 3


def test_trung_hoa_km_khong_cong_doi():
    ds = [hd("20", "2027-03-01 06:02:00", 10), hd("10", "2027-03-01 06:00:00", 10)]
    cb.tinh_hoat_dong(ds, 10)
    assert tong(ds) == (10, 10)
    chon = [h.activity_id for h in ds if h.chon_tong]
    assert chon == ["10"]                      # bản bắt đầu sớm hơn


def test_trung_hoa_km_cung_gio_lay_id_nho():
    ds = [hd("100", "2027-03-01 06:00:00", 10), hd("99", "2027-03-01 06:00:00", 10)]
    cb.tinh_hoat_dong(ds, 10)
    assert [h.activity_id for h in ds if h.chon_tong] == ["99"]


def test_ban_km_cao_bi_muon():
    ds = [hd("1", "2027-03-01 06:00:00", 10, upload="2027-03-03 08:00:00"),
          hd("2", "2027-03-01 06:05:00", 9, upload="2027-03-01 08:00:00")]
    cb.tinh_hoat_dong(ds, 10)
    assert tong(ds) == (10, 9)
    assert ds[0].chon_tong and not ds[0].chon_hop_le
    assert ds[1].chon_hop_le and not ds[1].chon_tong


def test_ca_nhom_muon_hop_le_bang_0():
    ds = [hd("1", "2027-03-01 06:00:00", 10, upload="2027-03-03 08:00:00"),
          hd("2", "2027-03-01 06:05:00", 9, upload="2027-03-03 08:00:00")]
    cb.tinh_hoat_dong(ds, 10)
    assert tong(ds) == (10, 0)


def test_trung_noi_chuoi():
    ds = [hd("1", "2027-03-01 06:00:00", 5), hd("2", "2027-03-01 06:08:00", 6),
          hd("3", "2027-03-01 06:16:00", 7), hd("4", "2027-03-01 06:27:00", 8)]
    cb.tinh_hoat_dong(ds, 10)
    assert {h.nhom_trung for h in ds[:3]} == {"DUP_DEVICE_1"}
    assert ds[3].nhom_trung == ""              # cách 11 phút -> riêng
    assert tong(ds) == (15, 15)


def test_khac_ngay_khac_mon_khac_vdv_khong_trung():
    ds = [hd("1", "2027-03-01 23:58:00", 5), hd("2", "2027-03-02 00:02:00", 5),
          hd("3", "2027-03-01 23:59:00", 20, mon="Ride"), hd("4", "2027-03-01 23:58:00", 5, vdv="2")]
    cb.tinh_hoat_dong(ds, 10)
    assert all(h.nhom_trung == "" for h in ds)


def test_ban_loai_khong_duoc_chon():
    ds = [hd("1", "2027-03-01 06:00:00", 0, trang_thai="LOAI"),
          hd("2", "2027-03-01 06:01:00", 4)]
    cb.tinh_hoat_dong(ds, 10)
    assert tong(ds) == (4, 4) and ds[1].chon_tong


def test_loai_dong_gop_0():
    ds = [hd("1", "2027-03-01 06:00:00", 0, trang_thai="LOAI")]
    cb.tinh_hoat_dong(ds, 10)
    assert tong(ds) == (0, 0) and not ds[0].chon_tong


# ---- duyệt tay GPS ----
def _cho_duyet():
    return [hd("1", "2027-03-01 06:00:00", 4, trang_thai="CHO_DUYET", nghi=1.0)]


def test_chua_duyet_km_gps_khong_tinh():
    ds = _cho_duyet()
    cb.tinh_hoat_dong(ds, 10)
    assert tong(ds) == (4, 4) and "Chờ BTC duyệt tay (Duyet_Tay)" in ds[0].ghi_chu


def test_chap_nhan_cong_km():
    qd, loi = cb.doc_duyet_tay([{"activity_id": "1", "quyet_dinh": "Chấp nhận",
                                 "km_chap_nhan": "1,0", "nguoi_duyet": "BTC"}])
    assert loi == []
    ds = _cho_duyet()
    cb.tinh_hoat_dong(ds, 10, qd)
    assert tong(ds) == (5, 5)


def test_chap_nhan_vuot_km_nghi_gps_bi_gioi_han():
    qd, _ = cb.doc_duyet_tay([{"activity_id": "1", "quyet_dinh": "CHAP_NHAN", "km_chap_nhan": 3}])
    ds = _cho_duyet()
    loi = cb.tinh_hoat_dong(ds, 10, qd)
    assert tong(ds) == (5, 5) and len(loi) == 1


def test_btc_loai():
    qd, _ = cb.doc_duyet_tay([{"activity_id": "1", "quyet_dinh": "LOAI"}])
    ds = _cho_duyet()
    cb.tinh_hoat_dong(ds, 10, qd)
    assert tong(ds) == (4, 4) and ds[0].duyet_tay == "LOAI"


def test_chap_nhan_nhung_upload_muon():
    qd, _ = cb.doc_duyet_tay([{"activity_id": "1", "quyet_dinh": "CHAP_NHAN", "km_chap_nhan": 1}])
    ds = [hd("1", "2027-03-01 06:00:00", 4, upload="2027-03-05 00:00:00",
             trang_thai="CHO_DUYET", nghi=1.0)]
    cb.tinh_hoat_dong(ds, 10, qd)
    assert tong(ds) == (5, 0)


def test_dong_duyet_tay_sai():
    qd, loi = cb.doc_duyet_tay([
        {"activity_id": "1", "quyet_dinh": "OK"},
        {"activity_id": "2", "quyet_dinh": "CHAP_NHAN", "km_chap_nhan": "abc"},
        {"activity_id": "3", "quyet_dinh": "CHAP_NHAN", "km_chap_nhan": ""},
        {"activity_id": "", "quyet_dinh": "LOAI"},
    ])
    assert qd == {} and len(loi) == 3
