"""Danh sách VĐV đăng ký và ghép hoạt động với VĐV.

Ghép DUY NHẤT theo athlete_id Strava + môn đăng ký (thiết kế 5.6). Tên chỉ dùng dự
phòng cho dòng danh sách chưa có athlete_id, và luôn kèm cảnh báo.
File danh sách: .xlsx, tab "members_clean" (nếu có) hoặc tab đầu tiên, các cột:
athlete_id, full_name, gender, sport, strava_name.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from pathlib import Path

GHEP_ID = "ID"
GHEP_TEN = "TEN"            # ghép theo tên (dự phòng, có cảnh báo)
SAI_MON = "SAI_MON"         # VĐV có đăng ký nhưng khác môn
KHONG_KHOP = "KHONG_KHOP"   # không có trong danh sách


def khong_dau(text) -> str:
    s = "" if text is None else str(text).strip()
    s = s.replace("Đ", "D").replace("đ", "d")
    s = unicodedata.normalize("NFD", s)
    return " ".join("".join(c for c in s if unicodedata.category(c) != "Mn").split())


def chuan_hoa_mon(value) -> str:
    s = khong_dau(value).lower()
    if s in {"run", "running", "chay", "chay bo", "di bo", "jogging"}:
        return "Run"
    if s in {"ride", "cycling", "bike", "bicycle", "dap", "dap xe", "xe dap"}:
        return "Ride"
    return str(value or "").strip()


def chuan_hoa_id(value) -> str:
    s = "" if value is None else str(value).strip()
    if s.lower() in {"", "nan", "none"}:
        return ""
    if s.endswith(".0") and s[:-2].isdigit():
        s = s[:-2]
    return s


@dataclass(frozen=True)
class VanDongVien:
    athlete_id: str
    full_name: str
    gender: str
    sport: str          # như trong file
    mon: str            # Run | Ride
    strava_name: str


def doc_danh_sach(path: Path) -> list[VanDongVien]:
    from openpyxl import load_workbook

    path = Path(path)
    if not path.exists():
        raise RuntimeError(f"Không thấy file danh sách VĐV: {path}")
    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb["members_clean"] if "members_clean" in wb.sheetnames else wb.worksheets[0]
    rows = ws.iter_rows(values_only=True)
    header = [str(c or "").strip() for c in next(rows, [])]
    ds = []
    for r in rows:
        d = dict(zip(header, r))
        ten = str(d.get("full_name") or "").strip()
        if not ten:
            continue
        ds.append(VanDongVien(
            athlete_id=chuan_hoa_id(d.get("athlete_id")), full_name=ten,
            gender=str(d.get("gender") or "").strip(), sport=str(d.get("sport") or "").strip(),
            mon=chuan_hoa_mon(d.get("sport")), strava_name=str(d.get("strava_name") or "").strip()))
    wb.close()
    return ds


class BoGhep:
    def __init__(self, ds: list[VanDongVien]):
        self.ds = ds
        self.theo_id: dict[tuple[str, str], VanDongVien] = {}
        self.id_bat_ky: dict[str, VanDongVien] = {}
        self.theo_ten: dict[tuple[str, str], VanDongVien] = {}
        for v in ds:
            if v.athlete_id:
                self.theo_id.setdefault((v.athlete_id, v.mon), v)
                self.id_bat_ky.setdefault(v.athlete_id, v)
            elif v.strava_name:
                self.theo_ten.setdefault((khong_dau(v.strava_name).lower(), v.mon), v)

    def ghep(self, athlete_id: str, ten_strava: str, mon: str) -> tuple[str, VanDongVien | None]:
        aid = chuan_hoa_id(athlete_id)
        v = self.theo_id.get((aid, mon))
        if v:
            return GHEP_ID, v
        v = self.theo_ten.get((khong_dau(ten_strava).lower(), mon))
        if v:
            return GHEP_TEN, v
        v = self.id_bat_ky.get(aid)
        if v:
            return SAI_MON, v
        return KHONG_KHOP, None

    def trung_lap(self) -> list[tuple[VanDongVien, str]]:
        """Dòng danh sách nhập trùng (cùng athlete_id + môn, hoặc cùng tên Strava + môn)."""
        out = []
        dem_id: dict[tuple, list] = {}
        dem_ten: dict[tuple, list] = {}
        for v in self.ds:
            if v.athlete_id:
                dem_id.setdefault((v.athlete_id, v.mon), []).append(v)
            if v.strava_name:
                dem_ten.setdefault((khong_dau(v.strava_name).lower(), v.mon), []).append(v)
        for nhom in dem_id.values():
            if len(nhom) > 1:
                out += [(v, "Trùng athlete_id + sport") for v in nhom]
        for nhom in dem_ten.values():
            if len(nhom) > 1:
                out += [(v, "Trùng strava_name + sport") for v in nhom]
        return out
