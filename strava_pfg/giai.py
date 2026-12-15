"""Cấu hình giải: đọc/ghi file giai/<ma>.toml, mốc thời gian, tạo giải mới.

Quy ước mốc giờ (đã chốt với Cụ):
- Mốc bắt đầu/kết thúc tính đến giây, theo giờ Việt Nam, BAO GỒM cả hai mốc.
- Chỉ ghi ngày: bắt đầu = 00:00:00, kết thúc = 23:59:59.
- Giờ hoạt động lấy từ `start_date` (UTC) của Strava rồi đổi sang giờ VN,
  không dùng giờ địa phương của VĐV.
"""

from __future__ import annotations

import json
import re
import tomllib
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from strava_pfg.config import TIMEZONE

VN = ZoneInfo(TIMEZONE)
FILE_HIEN_TAI = "HIEN_TAI"
_MA_HOP_LE = re.compile(r"^[a-z0-9][a-z0-9-]{1,49}$")
_DINH_DANG_GIO = "%Y-%m-%d %H:%M:%S"


class LoiCauHinh(ValueError):
    """Lỗi cấu hình giải, thông báo bằng tiếng Việt để Cụ đọc được."""


# ---------------------------------------------------------------- mốc giờ
def parse_moc(text: str, la_ket_thuc: bool = False) -> datetime:
    """'YYYY-MM-DD HH:MM:SS' hoặc 'YYYY-MM-DD' -> datetime giờ VN (có múi giờ)."""
    s = str(text).strip()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
            d = datetime.strptime(s, "%Y-%m-%d")
            if la_ket_thuc:
                d = d.replace(hour=23, minute=59, second=59)
        else:
            d = datetime.strptime(s, _DINH_DANG_GIO)
    except ValueError:
        raise LoiCauHinh(
            f"Mốc thời gian '{text}' sai định dạng. "
            "Ghi dạng \"YYYY-MM-DD HH:MM:SS\" (ví dụ \"2027-03-01 05:00:00\") "
            "hoặc chỉ ngày \"YYYY-MM-DD\"."
        ) from None
    return d.replace(tzinfo=VN)


def strava_utc_sang_vn(start_date: str) -> datetime:
    """'2027-03-01T22:00:00Z' (start_date UTC của Strava) -> datetime giờ VN."""
    s = str(start_date).strip().replace("Z", "+00:00")
    d = datetime.fromisoformat(s)
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(VN)


def in_moc(d: datetime) -> str:
    return d.astimezone(VN).strftime(_DINH_DANG_GIO)


# ---------------------------------------------------------------- luật
@dataclass(frozen=True)
class LuatMon:
    km_toi_thieu: float
    pace_min: float | None = None     # phút/km (Run)
    pace_max: float | None = None
    toc_do_min: float | None = None   # km/h (Ride)
    toc_do_max: float | None = None
    # Ngưỡng nghi sai GPS: km nhanh phi thực tế -> BTC duyệt tay (tab Duyet_Tay)
    nghi_gps_pace_duoi: float | None = None    # Run: pace < ngưỡng (phút/km)
    nghi_gps_toc_do_tren: float | None = None  # Ride: tốc độ > ngưỡng (km/h)

    @property
    def theo_pace(self) -> bool:
        return self.pace_min is not None

    def mo_ta(self) -> str:
        if self.theo_pace:
            return f"{self.pace_min:g}–{self.pace_max:g} phút/km"
        return f"{self.toc_do_min:g}–{self.toc_do_max:g} km/h"


LUAT_MAC_DINH = {
    "Run": LuatMon(km_toi_thieu=1, pace_min=4, pace_max=13, nghi_gps_pace_duoi=2.5),
    "Ride": LuatMon(km_toi_thieu=3, toc_do_min=10, toc_do_max=27, nghi_gps_toc_do_tren=60),
}


def _kiem_tra_luat(mon: str, luat: LuatMon) -> None:
    if luat.km_toi_thieu < 0:
        raise LoiCauHinh(f"[luat.{mon}] km_toi_thieu không được âm.")
    co_pace = luat.pace_min is not None or luat.pace_max is not None
    co_toc_do = luat.toc_do_min is not None or luat.toc_do_max is not None
    if co_pace == co_toc_do:
        raise LoiCauHinh(
            f"[luat.{mon}] phải khai đúng một loại: pace_min/pace_max (phút/km) "
            "hoặc toc_do_min/toc_do_max (km/h)."
        )
    lo, hi, ten = (
        (luat.pace_min, luat.pace_max, "pace")
        if co_pace
        else (luat.toc_do_min, luat.toc_do_max, "toc_do")
    )
    if lo is None or hi is None or not (0 < lo < hi):
        raise LoiCauHinh(f"[luat.{mon}] cần 0 < {ten}_min < {ten}_max.")
    if co_pace and luat.nghi_gps_toc_do_tren is not None:
        raise LoiCauHinh(f"[luat.{mon}] môn tính theo pace dùng nghi_gps_pace_duoi.")
    if co_toc_do and luat.nghi_gps_pace_duoi is not None:
        raise LoiCauHinh(f"[luat.{mon}] môn tính theo tốc độ dùng nghi_gps_toc_do_tren.")
    if luat.nghi_gps_pace_duoi is not None and not (0 < luat.nghi_gps_pace_duoi < lo):
        raise LoiCauHinh(f"[luat.{mon}] cần 0 < nghi_gps_pace_duoi < pace_min.")
    if luat.nghi_gps_toc_do_tren is not None and not (luat.nghi_gps_toc_do_tren > hi):
        raise LoiCauHinh(f"[luat.{mon}] cần nghi_gps_toc_do_tren > toc_do_max.")


# ---------------------------------------------------------------- giải
@dataclass(frozen=True)
class Giai:
    ma: str
    ten: str
    bat_dau: datetime
    ket_thuc: datetime
    file_vdv: str = ""
    google_sheet_id: str = ""
    quet_bu_sau_ket_thuc_ngay: int = 3
    trung_cach_phut: int = 10
    luat: dict[str, LuatMon] = field(default_factory=lambda: dict(LUAT_MAC_DINH))
    ung_ho: dict[str, float] = field(default_factory=lambda: {"Run": 0, "Ride": 0})

    def trong_giai(self, start_date_utc: str) -> bool:
        """Hoạt động có nằm trong thời gian giải không (bao gồm 2 mốc)."""
        return self.bat_dau <= strava_utc_sang_vn(start_date_utc) <= self.ket_thuc

    def het_quet(self) -> datetime:
        """Mốc cuối cùng còn gọi Strava (kết thúc + số ngày quét bù)."""
        return self.ket_thuc + timedelta(days=self.quet_bu_sau_ket_thuc_ngay)

    def dang_quet(self, bay_gio: datetime) -> bool:
        """Lệnh run chỉ gọi Strava trong khoảng [bat_dau, ket_thuc + quét bù]."""
        return self.bat_dau <= bay_gio.astimezone(VN) <= self.het_quet()

    def chong_lan(self, khac: "Giai") -> bool:
        return self.bat_dau <= khac.ket_thuc and khac.bat_dau <= self.ket_thuc


def _kiem_tra_giai(g: Giai) -> None:
    if not _MA_HOP_LE.match(g.ma):
        raise LoiCauHinh(
            f"Mã giải '{g.ma}' không hợp lệ: chỉ dùng chữ thường không dấu, số, "
            "dấu gạch ngang (ví dụ 2027-tam-long)."
        )
    if g.ket_thuc <= g.bat_dau:
        raise LoiCauHinh(
            f"Mốc kết thúc ({in_moc(g.ket_thuc)}) phải sau mốc bắt đầu "
            f"({in_moc(g.bat_dau)})."
        )
    if g.quet_bu_sau_ket_thuc_ngay < 0 or g.trung_cach_phut < 0:
        raise LoiCauHinh("quet_bu_sau_ket_thuc_ngay và trung_cach_phut không được âm.")
    for mon in ("Run", "Ride"):
        if mon not in g.luat:
            raise LoiCauHinh(f"Thiếu mục [luat.{mon}] trong cấu hình giải.")
    for mon, luat in g.luat.items():
        _kiem_tra_luat(mon, luat)
    for mon, he_so in g.ung_ho.items():
        if he_so < 0:
            raise LoiCauHinh(f"Hệ số ủng hộ [ung_ho] {mon} không được âm.")


def doc_giai(path: Path) -> Giai:
    path = Path(path)
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise LoiCauHinh(f"Không thấy file cấu hình giải: {path}") from None
    except tomllib.TOMLDecodeError as e:
        raise LoiCauHinh(f"File {path.name} sai cú pháp TOML: {e}") from None
    try:
        luat = {
            mon: LuatMon(**{k: float(v) for k, v in cfg.items()})
            for mon, cfg in data.get("luat", {}).items()
        }
        g = Giai(
            ma=str(data["ma"]),
            ten=str(data.get("ten", data["ma"])),
            bat_dau=parse_moc(data["bat_dau"]),
            ket_thuc=parse_moc(data["ket_thuc"], la_ket_thuc=True),
            file_vdv=str(data.get("file_vdv", "")),
            google_sheet_id=str(data.get("google_sheet_id", "")),
            quet_bu_sau_ket_thuc_ngay=int(data.get("quet_bu_sau_ket_thuc_ngay", 3)),
            trung_cach_phut=int(data.get("trung_cach_phut", 10)),
            luat=luat,
            ung_ho={k: float(v) for k, v in data.get("ung_ho", {}).items()},
        )
    except KeyError as e:
        raise LoiCauHinh(f"File {path.name} thiếu mục bắt buộc: {e.args[0]}") from None
    except TypeError as e:
        raise LoiCauHinh(f"File {path.name} có mục luật không hợp lệ: {e}") from None
    _kiem_tra_giai(g)
    return g


def _toml_gia_tri(v) -> str:
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def giai_sang_toml(g: Giai) -> str:
    dong = [
        f"# Cấu hình giải {g.ten}. Mốc giờ: giờ Việt Nam, tính đến giây, gồm cả 2 mốc.",
        f"ma = {_toml_gia_tri(g.ma)}",
        f"ten = {_toml_gia_tri(g.ten)}",
        f"bat_dau = {_toml_gia_tri(in_moc(g.bat_dau))}",
        f"ket_thuc = {_toml_gia_tri(in_moc(g.ket_thuc))}",
        f"file_vdv = {_toml_gia_tri(g.file_vdv)}",
        f"google_sheet_id = {_toml_gia_tri(g.google_sheet_id)}",
        f"quet_bu_sau_ket_thuc_ngay = {g.quet_bu_sau_ket_thuc_ngay}",
        f"trung_cach_phut = {g.trung_cach_phut}",
    ]
    for mon, luat in g.luat.items():
        dong.append("")
        dong.append(f"[luat.{mon}]")
        for k, v in vars(luat).items():
            if v is not None:
                dong.append(f"{k} = {_toml_gia_tri(v)}")
    dong.append("")
    dong.append("[ung_ho]  # hệ số tiền ủng hộ (đồng/km); 0 = chưa áp dụng")
    for mon, he_so in g.ung_ho.items():
        dong.append(f"{mon} = {_toml_gia_tri(he_so)}")
    return "\n".join(dong) + "\n"


def ghi_giai(g: Giai, path: Path) -> None:
    _kiem_tra_giai(g)
    Path(path).write_text(giai_sang_toml(g), encoding="utf-8")


# ---------------------------------------------------------------- thư mục giải
def danh_sach_giai(giai_dir: Path) -> list[Giai]:
    giai_dir = Path(giai_dir)
    if not giai_dir.exists():
        return []
    ds = [doc_giai(p) for p in sorted(giai_dir.glob("*.toml"))]
    return sorted(ds, key=lambda g: g.bat_dau)


def giai_hien_tai(giai_dir: Path) -> Giai:
    f = Path(giai_dir) / FILE_HIEN_TAI
    if not f.exists():
        raise LoiCauHinh(
            "Chưa có giải hiện tại. Tạo giải bằng lệnh: python -m strava_pfg tao-giai ..."
        )
    ma = f.read_text(encoding="utf-8").strip()
    return doc_giai(Path(giai_dir) / f"{ma}.toml")


def tao_giai(
    giai_dir: Path,
    ma: str,
    bat_dau: str,
    ket_thuc: str,
    ten: str | None = None,
    file_vdv: str | None = None,
    google_sheet_id: str | None = None,
) -> tuple[Giai, Giai | None]:
    """Tạo giai/<ma>.toml, kế thừa luật + danh sách + Sheet của giải gần nhất.

    Trả về (giải mới, giải được kế thừa hoặc None). Đặt giải mới làm giải hiện tại.
    """
    giai_dir = Path(giai_dir)
    giai_dir.mkdir(parents=True, exist_ok=True)
    path = giai_dir / f"{ma}.toml"
    if path.exists():
        raise LoiCauHinh(f"Giải '{ma}' đã tồn tại ({path}). Chọn mã khác.")

    cac_giai = danh_sach_giai(giai_dir)
    goc = cac_giai[-1] if cac_giai else None
    mau = goc or Giai(ma=ma, ten=ma, bat_dau=parse_moc("2000-01-01"),
                      ket_thuc=parse_moc("2000-01-02"))
    moi = replace(
        mau,
        ma=ma,
        ten=ten or ma,
        bat_dau=parse_moc(bat_dau),
        ket_thuc=parse_moc(ket_thuc, la_ket_thuc=True),
        file_vdv=file_vdv if file_vdv is not None else mau.file_vdv,
        google_sheet_id=(
            google_sheet_id if google_sheet_id is not None else mau.google_sheet_id
        ),
    )
    _kiem_tra_giai(moi)
    for cu in cac_giai:
        if moi.chong_lan(cu):
            raise LoiCauHinh(
                f"Thời gian giải mới chồng lấn giải '{cu.ma}' "
                f"({in_moc(cu.bat_dau)} → {in_moc(cu.ket_thuc)})."
            )
    ghi_giai(moi, path)
    (giai_dir / FILE_HIEN_TAI).write_text(ma + "\n", encoding="utf-8")
    return moi, goc


def tom_tat(g: Giai, goc: Giai | None = None) -> str:
    dong = [
        f"Giải            : {g.ten} ({g.ma})",
        f"Bắt đầu (giờ VN): {in_moc(g.bat_dau)}  (tính cả mốc này)",
        f"Kết thúc        : {in_moc(g.ket_thuc)}  (tính cả mốc này)",
        f"Quét bù đến     : {in_moc(g.het_quet())}",
        f"Danh sách VĐV   : {g.file_vdv or '(chưa khai)'}",
        f"Google Sheet ID : {g.google_sheet_id or '(chưa khai)'}",
        f"Trùng thiết bị  : cách nhau ≤ {g.trung_cach_phut} phút",
    ]
    for mon, l in g.luat.items():
        gps = (f"; nghi sai GPS nếu pace < {l.nghi_gps_pace_duoi:g}"
               if l.nghi_gps_pace_duoi else
               f"; nghi sai GPS nếu > {l.nghi_gps_toc_do_tren:g} km/h"
               if l.nghi_gps_toc_do_tren else "")
        loai = "pace" if l.theo_pace else "tốc độ"
        dong.append(f"Luật {mon:<10} : ≥ {l.km_toi_thieu:g} km, {loai} {l.mo_ta()}{gps}")
    for mon, he_so in g.ung_ho.items():
        dong.append(f"Ủng hộ {mon:<8} : {he_so:g} đồng/km" if he_so else
                    f"Ủng hộ {mon:<8} : chưa áp dụng")
    dong.append(f"Kế thừa từ      : {goc.ma if goc else 'luật mặc định (giải đầu tiên)'}")
    return "\n".join(dong)
