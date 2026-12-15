"""Điều lệ tính km cho MỘT hoạt động (thiết kế mục 5.2, đã chốt với Cụ).

- Hoạt động dưới km tối thiểu -> LOẠI cả hoạt động.
- Có dữ liệu chi tiết (streams time + distance): chia từng 1 km, đoạn lẻ cuối tính
  theo tỉ lệ. Km đúng pace/tốc độ -> hợp lệ; sai -> không tính (cả Tổng lẫn Hợp lệ).
  Km nhanh phi thực tế (vượt ngưỡng nghi sai GPS) -> chờ BTC duyệt tay, tạm không tính.
- Không có dữ liệu chi tiết (máy chạy bộ, nhập tay): xét pace/tốc độ trung bình cả
  hoạt động: đúng thì tính hết, sai thì LOẠI.
- Không còn km hợp lệ nào và không có km chờ duyệt -> LOẠI, ghi rõ sai pace quy định.

Hàm ở đây thuần tính toán, không gọi mạng, không đụng DB.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from strava_pfg.giai import LuatMon

HOP_LE = "HOP_LE"
LOAI = "LOAI"
CHO_DUYET = "CHO_DUYET"   # có km nghi sai GPS chờ BTC duyệt

GHI_CHU_GPS = "Nghi sai GPS – cần kiểm tra tay"
_EPS = 1e-9


@dataclass
class DoanKm:
    tu_km: float
    den_km: float
    giay: float           # thời gian di chuyển của đoạn
    loai: str             # "hop_le" | "sai_pace" | "nghi_gps"

    @property
    def km(self) -> float:
        return self.den_km - self.tu_km


@dataclass
class KetQuaLuat:
    trang_thai: str
    km_tong: float            # quãng đường Strava của hoạt động
    km_hop_le: float = 0.0    # km đúng pace (chưa xét upload muộn / trùng)
    km_sai_pace: float = 0.0  # km sai pace, không tính
    km_nghi_gps: float = 0.0  # km chờ BTC duyệt tay, tạm không tính
    ghi_chu: str = "OK"
    co_streams: bool = False
    doan: list[DoanKm] = field(default_factory=list)


def _nhip(luat: LuatMon, km: float, giay: float) -> float | None:
    """Pace (phút/km) nếu môn tính theo pace, ngược lại tốc độ (km/h).

    Làm tròn như Strava hiển thị cho VĐV: pace tròn đến giây (13:00,2/km -> 13:00),
    tốc độ tròn 2 chữ số. Nhờ vậy VĐV thấy 13:00/km trên Strava thì được tính.
    """
    if km <= _EPS:
        return None
    if luat.theo_pace:
        return round(giay / km) / 60
    return float("inf") if giay <= 0 else round(km / (giay / 3600), 2)


def phan_loai_nhip(luat: LuatMon, km: float, giay: float) -> str:
    v = _nhip(luat, km, giay)
    if v is None:
        return "hop_le"
    if luat.theo_pace:
        if luat.nghi_gps_pace_duoi is not None and v < luat.nghi_gps_pace_duoi:
            return "nghi_gps"
        return "hop_le" if luat.pace_min <= v <= luat.pace_max else "sai_pace"
    if luat.nghi_gps_toc_do_tren is not None and v > luat.nghi_gps_toc_do_tren:
        return "nghi_gps"
    return "hop_le" if luat.toc_do_min <= v <= luat.toc_do_max else "sai_pace"


def _noi_suy(x: list[float], y: list[float], x0: float) -> float:
    """Nội suy tuyến tính y tại x0 trên dãy x tăng dần (không giảm)."""
    if x0 <= x[0]:
        return y[0]
    if x0 >= x[-1]:
        return y[-1]
    lo, hi = 0, len(x) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if x[mid] < x0:
            lo = mid
        else:
            hi = mid
    if x[hi] - x[lo] <= _EPS:
        return y[hi]
    return y[lo] + (y[hi] - y[lo]) * (x0 - x[lo]) / (x[hi] - x[lo])


def chia_km(time_s: list[float], distance_m: list[float], moving: list[bool] | None,
            km_hoat_dong: float) -> list[tuple[float, float, float]]:
    """Chia streams thành các đoạn 1 km: [(tu_km, den_km, giay_di_chuyen)].

    - Thời gian = thời gian di chuyển (bỏ lúc dừng nếu có stream `moving`).
    - Quãng đường stream được co giãn cho khớp quãng đường chính thức của Strava,
      để tổng các đoạn đúng bằng km của hoạt động.
    """
    n = min(len(time_s), len(distance_m))
    if n < 2 or distance_m[n - 1] <= 0 or km_hoat_dong <= 0:
        return []
    he_so = km_hoat_dong / (distance_m[n - 1] / 1000)
    km = [0.0] * n
    tg = [0.0] * n
    dmax = 0.0
    for i in range(n):
        dmax = max(dmax, float(distance_m[i]))       # distance stream không được giảm
        km[i] = dmax / 1000 * he_so
        if i:
            dt = max(0.0, float(time_s[i]) - float(time_s[i - 1]))
            dang_chay = True if moving is None or i >= len(moving) else bool(moving[i])
            tg[i] = tg[i - 1] + (dt if dang_chay else 0.0)
    doan = []
    tu = 0.0
    while tu < km_hoat_dong - _EPS:
        den = min(tu + 1.0, km_hoat_dong)
        giay = _noi_suy(km, tg, den) - _noi_suy(km, tg, tu)
        doan.append((tu, den, giay))
        tu = den
    return doan


def ap_dung_luat(luat: LuatMon, distance_m: float, moving_time_s: float,
                 streams: dict | None = None, mon: str = "",
                 doan_tho: list | None = None) -> KetQuaLuat:
    """Áp điều lệ cho một hoạt động.

    streams: {"time": [...], "distance": [...], "moving": [...] (tuỳ chọn)} hoặc None.
    doan_tho: các đoạn đã chia sẵn [(tu_km, den_km, giay)] lưu trong DB (chi_tiet_km),
    dùng để tính lại khi đổi luật mà không phải gọi lại Strava.
    """
    km_tong = round(float(distance_m or 0) / 1000, 3)
    kq = KetQuaLuat(trang_thai=HOP_LE, km_tong=km_tong)

    if km_tong < luat.km_toi_thieu:
        kq.trang_thai, kq.ghi_chu = LOAI, f"{mon} dưới {luat.km_toi_thieu:g} km".strip()
        return kq

    doan_tho = [tuple(d) for d in (doan_tho or [])]
    if not doan_tho and streams and streams.get("time") and streams.get("distance"):
        doan_tho = chia_km(streams["time"], streams["distance"], streams.get("moving"), km_tong)

    if doan_tho:
        kq.co_streams = True
        for tu, den, giay in doan_tho:
            kq.doan.append(DoanKm(tu, den, giay, phan_loai_nhip(luat, den - tu, giay)))
    else:
        # Không có dữ liệu chi tiết: xét trung bình cả hoạt động, không xét nghi GPS
        loai = phan_loai_nhip(luat, km_tong, float(moving_time_s or 0))
        kq.doan.append(DoanKm(0.0, km_tong, float(moving_time_s or 0),
                              "sai_pace" if loai == "nghi_gps" else loai))

    for d in kq.doan:
        if d.loai == "hop_le":
            kq.km_hop_le += d.km
        elif d.loai == "nghi_gps":
            kq.km_nghi_gps += d.km
        else:
            kq.km_sai_pace += d.km
    kq.km_hop_le = round(kq.km_hop_le, 3)
    kq.km_sai_pace = round(kq.km_sai_pace, 3)
    kq.km_nghi_gps = round(kq.km_nghi_gps, 3)

    ghi_chu = []
    if kq.km_hop_le <= _EPS and kq.km_nghi_gps <= _EPS:
        kq.trang_thai = LOAI
        ghi_chu.append(f"Sai pace quy định ({luat.mo_ta()}): toàn bộ hoạt động")
    elif kq.km_sai_pace > _EPS:
        ghi_chu.append(f"Sai pace quy định: {kq.km_sai_pace:g} km không tính")
    if kq.km_nghi_gps > _EPS:
        if kq.trang_thai != LOAI:
            kq.trang_thai = CHO_DUYET
        ghi_chu.append(f"{GHI_CHU_GPS}: {kq.km_nghi_gps:g} km")
    kq.ghi_chu = "; ".join(ghi_chu) or "OK"
    return kq
