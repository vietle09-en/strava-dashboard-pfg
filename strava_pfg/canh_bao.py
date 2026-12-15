"""Cảnh báo trùng thiết bị, upload muộn, duyệt tay GPS và chọn bản ghi được tính.

Chuyển từ Apps Script cũ (updateDuplicateDeviceWarningsAll) sang Python, kèm các
điều chỉnh đã chốt với Cụ:
- Mốc giờ dùng giờ VN đổi từ start_date UTC (không dùng giờ địa phương VĐV).
- Hạn upload = 00:00 ngày sau ngày bắt đầu (giờ VN). Thiếu giờ upload = đúng hạn.
- Nhóm trùng: cùng VĐV, cùng môn, cùng ngày, giờ bắt đầu cách nhau ≤ N phút (nối chuỗi).
  Tổng: lấy bản km tính được cao nhất; hòa -> bản bắt đầu sớm hơn, rồi id nhỏ hơn
  (sửa lỗi cũ giữ cả 2 bản hòa km).
  Hợp lệ: lấy bản km cao nhất trong các bản ĐÚNG HẠN và đúng pace; không có -> 0.
- Km sai pace không tính vào cả Tổng lẫn Hợp lệ. Km nghi sai GPS chỉ được tính
  khi BTC ghi CHAP_NHAN ở tab Duyet_Tay.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from strava_pfg.giai import VN
from strava_pfg.rules import LOAI

CANH_BAO_TRUNG = "Hoạt động trùng lặp"
CANH_BAO_MUON = "Hoạt động upload lên Strava muộn"
GIU = "Đề xuất giữ bản ghi km cao hơn"
BO = "Đề xuất loại bản ghi km thấp hơn"
_EPS = 1e-9


@dataclass
class HoatDong:
    activity_id: str
    athlete_id: str
    mon: str                      # "Run" | "Ride"
    bat_dau: datetime             # giờ VN, có múi giờ
    trang_thai: str               # HOP_LE | LOAI | CHO_DUYET (từ rules)
    km_hop_le: float
    km_nghi_gps: float = 0.0
    upload_time: datetime | None = None   # giờ VN Strava báo tạo hoạt động

    # ---- kết quả tính ----
    km_gps_chap_nhan: float = 0.0
    duyet_tay: str = ""           # "", CHAP_NHAN, LOAI
    han_upload: datetime | None = None
    muon: bool = False
    tre_phut: int | None = None
    nhom_trung: str = ""
    lech_phut: float | None = None
    hanh_dong_trung: str = ""
    chon_tong: bool = False
    chon_hop_le: bool = False
    km_tong_dong_gop: float = 0.0
    km_hop_le_dong_gop: float = 0.0
    ghi_chu: list[str] = field(default_factory=list)

    @property
    def km_tinh(self) -> float:
        """Km được tính (đúng pace + km GPS đã được BTC chấp nhận)."""
        if self.trang_thai == LOAI:
            return 0.0
        return round(self.km_hop_le + self.km_gps_chap_nhan, 3)


# ---------------------------------------------------------------- duyệt tay
@dataclass(frozen=True)
class QuyetDinh:
    activity_id: str
    quyet_dinh: str               # CHAP_NHAN | LOAI
    km_chap_nhan: float
    nguoi_duyet: str = ""
    ghi_chu: str = ""


def _khong_dau(s: str) -> str:
    s = unicodedata.normalize("NFD", str(s)).replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def doc_duyet_tay(dong: list[dict]) -> tuple[dict[str, QuyetDinh], list[str]]:
    """Đọc các dòng tab Duyet_Tay -> ({activity_id: QuyetDinh}, [lỗi]).

    Cột: activity_id, quyet_dinh (CHAP_NHAN/LOAI), km_chap_nhan, nguoi_duyet, ghi_chu.
    Dòng sai được bỏ qua và báo lỗi; dòng sau ghi đè dòng trước cùng activity_id.
    """
    kq: dict[str, QuyetDinh] = {}
    loi: list[str] = []
    for i, d in enumerate(dong, start=2):
        aid = str(d.get("activity_id", "")).strip()
        if not aid:
            continue
        qd = _khong_dau(d.get("quyet_dinh", "")).strip().upper().replace(" ", "_")
        if qd not in ("CHAP_NHAN", "LOAI"):
            loi.append(f"Duyet_Tay dòng {i}: quyet_dinh phải là CHAP_NHAN hoặc LOAI")
            continue
        km_raw = str(d.get("km_chap_nhan", "")).strip().replace(",", ".")
        try:
            km = float(km_raw) if km_raw else 0.0
        except ValueError:
            loi.append(f"Duyet_Tay dòng {i}: km_chap_nhan '{km_raw}' không phải số")
            continue
        if qd == "CHAP_NHAN" and km <= 0:
            loi.append(f"Duyet_Tay dòng {i}: CHAP_NHAN cần km_chap_nhan > 0")
            continue
        kq[aid] = QuyetDinh(aid, qd, km if qd == "CHAP_NHAN" else 0.0,
                            str(d.get("nguoi_duyet", "")).strip(),
                            str(d.get("ghi_chu", "")).strip())
    return kq, loi


def ap_duyet_tay(hds: list[HoatDong], quyet_dinh: dict[str, QuyetDinh]) -> list[str]:
    """Gắn quyết định BTC vào hoạt động. Km chấp nhận không vượt km nghi GPS."""
    loi = []
    for hd in hds:
        qd = quyet_dinh.get(hd.activity_id)
        if qd is None:
            if hd.km_nghi_gps > _EPS:
                hd.ghi_chu.append("Chờ BTC duyệt tay (Duyet_Tay)")
            continue
        hd.duyet_tay = qd.quyet_dinh
        if qd.quyet_dinh == "CHAP_NHAN":
            km = min(qd.km_chap_nhan, hd.km_nghi_gps)
            if qd.km_chap_nhan > hd.km_nghi_gps + _EPS:
                loi.append(f"Duyet_Tay {hd.activity_id}: chấp nhận {qd.km_chap_nhan:g} km "
                           f"> km nghi GPS {hd.km_nghi_gps:g} km, chỉ tính {km:g} km")
            hd.km_gps_chap_nhan = round(km, 3)
            hd.ghi_chu.append(f"BTC chấp nhận {km:g} km ({qd.nguoi_duyet})")
        else:
            hd.ghi_chu.append(f"BTC loại km nghi sai GPS ({qd.nguoi_duyet})")
    return loi


# ---------------------------------------------------------------- upload muộn
def han_upload(bat_dau: datetime) -> datetime:
    """00:00 ngày sau ngày bắt đầu hoạt động (giờ VN)."""
    ngay = bat_dau.astimezone(VN).date() + timedelta(days=1)
    return datetime(ngay.year, ngay.month, ngay.day, tzinfo=VN)


def danh_dau_muon(hds: list[HoatDong]) -> None:
    for hd in hds:
        hd.han_upload = han_upload(hd.bat_dau)
        if hd.upload_time is None:      # webhook lỡ -> coi là đúng hạn
            continue
        if hd.upload_time > hd.han_upload:
            hd.muon = True
            hd.tre_phut = round((hd.upload_time - hd.han_upload).total_seconds() / 60)
            hd.ghi_chu.append(CANH_BAO_MUON)


# ---------------------------------------------------------------- trùng + chọn
def _khoa_id(aid: str):
    return (0, int(aid), "") if aid.isdigit() else (1, 0, aid)


def _thu_tu_chon(hd: HoatDong):
    # km cao trước, rồi bắt đầu sớm hơn, rồi id nhỏ hơn
    return (-hd.km_tinh, hd.bat_dau, _khoa_id(hd.activity_id))


def nhom_trung(hds: list[HoatDong], cach_phut: int) -> list[list[HoatDong]]:
    """Nhóm (kể cả nhóm 1 phần tử): cùng VĐV, môn, ngày VN; nối chuỗi ≤ cach_phut."""
    theo_khoa: dict[tuple, list[HoatDong]] = {}
    for hd in hds:
        k = (hd.athlete_id, hd.mon, hd.bat_dau.astimezone(VN).date())
        theo_khoa.setdefault(k, []).append(hd)
    nhom: list[list[HoatDong]] = []
    for k in sorted(theo_khoa, key=lambda k: (str(k[0]), k[1], k[2])):
        ds = sorted(theo_khoa[k], key=lambda h: (h.bat_dau, _khoa_id(h.activity_id)))
        cur = [ds[0]]
        for hd in ds[1:]:
            if (hd.bat_dau - cur[-1].bat_dau).total_seconds() / 60 <= cach_phut:
                cur.append(hd)
            else:
                nhom.append(cur)
                cur = [hd]
        nhom.append(cur)
    return nhom


def tinh_hoat_dong(hds: list[HoatDong], cach_phut: int,
                   quyet_dinh: dict[str, QuyetDinh] | None = None) -> list[str]:
    """Chạy đủ: duyệt tay -> upload muộn -> trùng -> chọn bản ghi được tính.

    Ghi kết quả vào từng HoatDong. Trả về danh sách lỗi Duyet_Tay (nếu có).
    """
    loi = ap_duyet_tay(hds, quyet_dinh or {})
    danh_dau_muon(hds)
    so_nhom = 0
    for nhom in nhom_trung(hds, cach_phut):
        if len(nhom) > 1:
            so_nhom += 1
            ma = f"DUP_DEVICE_{so_nhom}"
            for h in nhom:
                h.nhom_trung = ma
                h.lech_phut = min(abs((h.bat_dau - o.bat_dau).total_seconds()) / 60
                                  for o in nhom if o is not h)
                h.ghi_chu.append(CANH_BAO_TRUNG)

        ung_vien_tong = [h for h in nhom if h.km_tinh > _EPS]
        if ung_vien_tong:
            chon = min(ung_vien_tong, key=_thu_tu_chon)
            chon.chon_tong = True
            chon.km_tong_dong_gop = chon.km_tinh
        ung_vien_hl = [h for h in ung_vien_tong if not h.muon]
        if ung_vien_hl:
            chon = min(ung_vien_hl, key=_thu_tu_chon)
            chon.chon_hop_le = True
            chon.km_hop_le_dong_gop = chon.km_tinh
        if len(nhom) > 1:
            for h in nhom:
                h.hanh_dong_trung = GIU if h.chon_tong else BO
    return loi
