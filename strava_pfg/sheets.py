"""Ghi báo cáo vào Google Sheet (hoặc file Excel để xem thử).

- Ghi đè từng tab trong TEN_TAB + TAB_MOI (giải mới ghi đè số liệu cũ, đã chốt).
- Tab Duyet_Tay do BTC nhập: hệ thống chỉ ĐỌC; chưa có thì tạo với dòng tiêu đề,
  không bao giờ xóa hay ghi đè nội dung.
- Giá trị số ghi dạng số (sửa lỗi km hiện thành ngày giờ ở Apps Script cũ).
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Protocol

from strava_pfg.bao_cao import COT_DUYET_TAY, TAB_MOI, TEN_TAB, BaoCao

TAB_DUYET_TAY = "Duyet_Tay"


class Dich(Protocol):
    def doc_tab(self, ten: str) -> list[list] | None: ...      # None = chưa có tab
    def ghi_tab(self, ten: str, values: list[list]) -> None: ...


def _o(v):
    if v is None:
        return ""
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return ""
    return v


def doc_duyet_tay(dich: Dich) -> list[dict]:
    """Đọc tab Duyet_Tay -> list dict. Chưa có tab thì tạo tab trống có tiêu đề."""
    values = dich.doc_tab(TAB_DUYET_TAY)
    if values is None:
        dich.ghi_tab(TAB_DUYET_TAY, [COT_DUYET_TAY])
        return []
    if not values:
        return []
    header = [str(h).strip() for h in values[0]]
    return [dict(zip(header, r)) for r in values[1:]]


def ghi_bao_cao(dich: Dich, bc: BaoCao) -> list[str]:
    da_ghi = []
    for ten in TEN_TAB + TAB_MOI:
        header, rows = bc.tabs[ten]
        dich.ghi_tab(ten, [header] + [[_o(c) for c in r] for r in rows])
        da_ghi.append(ten)
    return da_ghi


class GoogleSheet:
    def __init__(self, sheet_id: str, file_service_account: Path):
        import gspread

        self._gspread = gspread
        gc = gspread.service_account(filename=str(file_service_account))
        self.ss = gc.open_by_key(sheet_id)

    def doc_tab(self, ten):
        try:
            ws = self.ss.worksheet(ten)
        except self._gspread.exceptions.WorksheetNotFound:
            return None
        return ws.get_all_values()

    def ghi_tab(self, ten, values):
        if ten == TAB_DUYET_TAY and self.doc_tab(ten) is not None:
            return                                   # không bao giờ ghi đè Duyet_Tay
        so_dong, so_cot = max(len(values), 2), max(len(values[0]), 1)
        try:
            ws = self.ss.worksheet(ten)
        except self._gspread.exceptions.WorksheetNotFound:
            ws = self.ss.add_worksheet(title=ten, rows=so_dong, cols=so_cot)
        ws.clear()
        ws.resize(rows=so_dong, cols=so_cot)
        ws.update(values, "A1", raw=True)


class FileExcel:
    """Xuất ra .xlsx để Cụ xem thử mà không chạm Google Sheet."""

    def __init__(self, path: Path, duyet_tay: list[list] | None = None):
        from openpyxl import Workbook

        self.path = Path(path)
        self.wb = Workbook()
        self.wb.remove(self.wb.active)
        self._duyet_tay = duyet_tay

    def doc_tab(self, ten):
        return self._duyet_tay if ten == TAB_DUYET_TAY else None

    def ghi_tab(self, ten, values):
        ws = self.wb.create_sheet(ten[:31])
        for r in values:
            ws.append(r)
        ws.freeze_panes = "A2"

    def luu(self):
        if TAB_DUYET_TAY not in self.wb.sheetnames:
            self.ghi_tab(TAB_DUYET_TAY, self._duyet_tay or [COT_DUYET_TAY])
        self.wb.save(self.path)
