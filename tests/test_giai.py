from datetime import datetime

import pytest

from strava_pfg import giai
from strava_pfg.giai import LoiCauHinh, VN


@pytest.fixture
def g(tmp_path):
    moi, goc = giai.tao_giai(tmp_path, "2027-tam-long",
                             "2027-03-01 05:00:00", "2027-04-30 21:30:00",
                             ten="PFG 2027", file_vdv="members.xlsx", google_sheet_id="SHEET")
    assert goc is None
    return moi


# ---- biên thời gian đến giây (giờ VN = UTC+7) ----
@pytest.mark.parametrize("utc, ky_vong", [
    ("2027-02-28T22:00:00Z", True),   # 05:00:00 VN, đúng mốc bắt đầu
    ("2027-02-28T21:59:59Z", False),  # 04:59:59 VN
    ("2027-04-30T14:30:00Z", True),   # 21:30:00 VN, đúng mốc kết thúc
    ("2027-04-30T14:30:01Z", False),  # 21:30:01 VN
])
def test_bien_thoi_gian_den_giay(g, utc, ky_vong):
    assert g.trong_giai(utc) is ky_vong


def test_dung_gio_utc_khong_dung_gio_dia_phuong(g):
    # VĐV ở Nhật bắt đầu 06:59 giờ Nhật = 04:59 VN -> ngoài giải
    assert g.trong_giai("2027-03-01T06:59:00+09:00") is False
    assert g.trong_giai("2027-03-01T07:00:00+09:00") is True


def test_chi_ghi_ngay():
    assert giai.parse_moc("2027-03-01") == datetime(2027, 3, 1, 0, 0, 0, tzinfo=VN)
    assert giai.parse_moc("2027-04-30", la_ket_thuc=True) == datetime(2027, 4, 30, 23, 59, 59, tzinfo=VN)


@pytest.mark.parametrize("sai", ["2027/03/01", "01-03-2027 05:00:00", "2027-03-01 5h", "2027-13-01"])
def test_moc_sai_dinh_dang(sai):
    with pytest.raises(LoiCauHinh, match="sai định dạng"):
        giai.parse_moc(sai)


def test_quet_bu_3_ngay(g):
    assert g.dang_quet(datetime(2027, 5, 3, 21, 30, 0, tzinfo=VN))
    assert not g.dang_quet(datetime(2027, 5, 3, 21, 30, 1, tzinfo=VN))
    assert not g.dang_quet(datetime(2027, 3, 1, 4, 59, 59, tzinfo=VN))


# ---- tạo giải ----
def test_tao_giai_ghi_file_va_dat_hien_tai(tmp_path, g):
    assert (tmp_path / "2027-tam-long.toml").exists()
    assert (tmp_path / "HIEN_TAI").read_text().strip() == "2027-tam-long"
    doc_lai = giai.giai_hien_tai(tmp_path)
    assert doc_lai == g
    assert doc_lai.luat["Run"].pace_min == 4 and doc_lai.luat["Ride"].toc_do_max == 27


def test_giai_moi_ke_thua_luat_danh_sach_sheet(tmp_path, g):
    # Cụ sửa luật giải cũ, giải mới phải kế thừa
    p = tmp_path / "2027-tam-long.toml"
    p.write_text(p.read_text(encoding="utf-8").replace("pace_max = 13", "pace_max = 12"), encoding="utf-8")
    moi, goc = giai.tao_giai(tmp_path, "2027-thu", "2027-09-01 05:00:00", "2027-10-15 21:00:00")
    assert goc.ma == "2027-tam-long"
    assert moi.luat["Run"].pace_max == 12
    assert moi.file_vdv == "members.xlsx" and moi.google_sheet_id == "SHEET"
    assert giai.giai_hien_tai(tmp_path).ma == "2027-thu"


def test_giai_moi_doi_danh_sach(tmp_path, g):
    moi, _ = giai.tao_giai(tmp_path, "2027-thu", "2027-09-01", "2027-10-15", file_vdv="moi.xlsx")
    assert moi.file_vdv == "moi.xlsx"


def test_chan_chong_lan(tmp_path, g):
    with pytest.raises(LoiCauHinh, match="chồng lấn"):
        giai.tao_giai(tmp_path, "2027-x", "2027-04-30 21:30:00", "2027-05-10 00:00:00")
    # sát mốc 1 giây thì được
    giai.tao_giai(tmp_path, "2027-y", "2027-04-30 21:30:01", "2027-05-10 00:00:00")


def test_ket_thuc_truoc_bat_dau(tmp_path):
    with pytest.raises(LoiCauHinh, match="phải sau"):
        giai.tao_giai(tmp_path, "abc-1", "2027-03-01 05:00:00", "2027-03-01 05:00:00")
    assert not (tmp_path / "abc-1.toml").exists()


def test_trung_ma(tmp_path, g):
    with pytest.raises(LoiCauHinh, match="đã tồn tại"):
        giai.tao_giai(tmp_path, "2027-tam-long", "2028-01-01", "2028-02-01")


@pytest.mark.parametrize("ma", ["Giai 2027", "giải-2027", "-abc", "a"])
def test_ma_khong_hop_le(tmp_path, ma):
    with pytest.raises(LoiCauHinh, match="Mã giải"):
        giai.tao_giai(tmp_path, ma, "2027-03-01", "2027-04-01")


# ---- đọc file cấu hình sai ----
def _sua(tmp_path, cu, moi):
    p = tmp_path / "2027-tam-long.toml"
    p.write_text(p.read_text(encoding="utf-8").replace(cu, moi), encoding="utf-8")
    return p


def test_luat_pace_nguoc(tmp_path, g):
    p = _sua(tmp_path, "pace_min = 4", "pace_min = 14")
    with pytest.raises(LoiCauHinh, match="pace_min < pace_max"):
        giai.doc_giai(p)


def test_thieu_luat_ride(tmp_path, g):
    p = tmp_path / "2027-tam-long.toml"
    text = p.read_text(encoding="utf-8")
    text = text[:text.index("[luat.Ride]")] + text[text.index("[ung_ho]"):]
    p.write_text(text, encoding="utf-8")
    with pytest.raises(LoiCauHinh, match="luat.Ride"):
        giai.doc_giai(p)


def test_toml_sai_cu_phap(tmp_path):
    p = tmp_path / "x.toml"
    p.write_text("ma = ", encoding="utf-8")
    with pytest.raises(LoiCauHinh, match="cú pháp"):
        giai.doc_giai(p)


def test_thieu_muc_bat_buoc(tmp_path):
    p = tmp_path / "x.toml"
    p.write_text('ma = "x-1"\nbat_dau = "2027-03-01"\n', encoding="utf-8")
    with pytest.raises(LoiCauHinh, match="ket_thuc"):
        giai.doc_giai(p)


def test_chua_co_giai_hien_tai(tmp_path):
    with pytest.raises(LoiCauHinh, match="Chưa có giải hiện tại"):
        giai.giai_hien_tai(tmp_path)


def test_tom_tat_in_du_gio_phut_giay(g):
    t = giai.tom_tat(g)
    assert "2027-03-01 05:00:00" in t and "2027-04-30 21:30:00" in t
    assert "2027-05-03 21:30:00" in t  # quét bù
    assert "luật mặc định" in t
