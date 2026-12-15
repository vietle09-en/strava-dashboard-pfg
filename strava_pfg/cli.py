"""Lệnh dòng lệnh: python -m strava_pfg <lệnh>.

Có: tao-giai, xem-giai, nang-cap-db, collect, upload.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime

from strava_pfg import db, giai
from strava_pfg.config import load_settings


def _tao_giai(args, st) -> int:
    moi, goc = giai.tao_giai(
        st.giai_dir, ma=args.ma, bat_dau=args.bat_dau, ket_thuc=args.ket_thuc,
        ten=args.ten, file_vdv=args.vdv, google_sheet_id=args.sheet,
    )
    print("ĐÃ TẠO GIẢI MỚI và đặt làm giải hiện tại:\n")
    print(giai.tom_tat(moi, goc))
    print(f"\nFile cấu hình: {st.giai_dir / (moi.ma + '.toml')}")
    print("Muốn đổi luật km/pace/tốc độ: sửa file cấu hình ở trên.")
    return 0


def _xem_giai(args, st) -> int:
    g = giai.giai_hien_tai(st.giai_dir)
    print(giai.tom_tat(g))
    return 0


def _nang_cap_db(args, st) -> int:
    kq = db.nang_cap(st.db_file, st.backup_dir)
    if kq["phien_ban_cu"] == kq["phien_ban_moi"]:
        print(f"DB đã ở phiên bản {kq['phien_ban_moi']}, không cần nâng cấp.")
        return 0
    print(f"Nâng cấp DB {st.db_file}: v{kq['phien_ban_cu']} → v{kq['phien_ban_moi']}")
    print(f"Bản sao lưu: {kq['sao_luu'] or '(DB mới/trống, không cần sao lưu)'}")
    print(f"Cột thêm   : {', '.join(kq['cot_them']) or '(không)'}")
    for bang, n in kq["so_dong"].items():
        print(f"  {bang}: {n} dòng (giữ nguyên)")
    return 0


def _collect(args, st) -> int:
    from strava_pfg import collector
    from strava_pfg.strava_client import StravaClient

    g = giai.giai_hien_tai(st.giai_dir)
    if not args.bat_ke_thoi_gian and not g.dang_quet(datetime.now(giai.VN)):
        print(f"Ngoài thời gian giải {g.ma} (kể cả {g.quet_bu_sau_ket_thuc_ngay} ngày "
              "quét bù): không gọi Strava.")
        return 0
    cid, secret = os.getenv("STRAVA_CLIENT_ID"), os.getenv("STRAVA_CLIENT_SECRET")
    if not cid or not secret:
        raise RuntimeError("Thiếu STRAVA_CLIENT_ID / STRAVA_CLIENT_SECRET trong .env")
    tk_file = st.data_dir / "athlete_tokens.json"
    tokens = collector.doc_token(tk_file)
    conn = db.ket_noi(st.db_file)
    try:
        kq = collector.thu_thap(conn, g, StravaClient(cid, secret), tokens,
                                luu_token=lambda: collector.ghi_token(tk_file, tokens))
    finally:
        conn.close()
    print(f"\nGiải {g.ma}: {kq.so_vdv} VĐV | mới {kq.moi} | cập nhật {kq.cap_nhat} | "
          f"tải chi tiết {kq.tai_streams} | bỏ qua môn khác {kq.bo_qua_mon} | "
          f"ngoài giờ giải {kq.bo_qua_ngoai_gio}")
    if kq.thieu_quyen:
        print(f"VĐV THIẾU QUYỀN xem hoạt động 'Chỉ mình tôi' ({len(kq.thieu_quyen)}), "
              "cần kết nối lại và tick ô quyền:")
        for t in kq.thieu_quyen:
            print("  -", t)
    for e in kq.loi:
        print("LỖI:", e)
    return 1 if kq.loi else 0


def _upload(args, st) -> int:
    import json
    from pathlib import Path

    from strava_pfg import bao_cao, members, sheets

    g = giai.giai_hien_tai(st.giai_dir)
    if not g.file_vdv:
        raise RuntimeError(f"Giải {g.ma} chưa khai file_vdv (danh sách VĐV).")
    f_vdv = Path(g.file_vdv)
    ds_vdv = members.doc_danh_sach(f_vdv if f_vdv.is_absolute() else st.data_dir / f_vdv)
    tk_file = st.data_dir / "athlete_tokens.json"
    tokens = json.loads(tk_file.read_text(encoding="utf-8")) if tk_file.exists() else []
    if args.excel:
        dich = sheets.FileExcel(Path(args.excel))
    else:
        if not g.google_sheet_id:
            raise RuntimeError(f"Giải {g.ma} chưa khai google_sheet_id.")
        sa = os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE") or "service_account.json"
        sa_path = Path(sa) if Path(sa).is_absolute() else st.data_dir / sa
        dich = sheets.GoogleSheet(g.google_sheet_id, sa_path)
    duyet = sheets.doc_duyet_tay(dich)
    conn = db.ket_noi(st.db_file)
    try:
        rows = bao_cao.doc_db(conn, g.ma)
    finally:
        conn.close()
    bc = bao_cao.dung_bao_cao(g, rows, ds_vdv, tokens, duyet)
    tabs = sheets.ghi_bao_cao(dich, bc)
    if args.excel:
        dich.luu()
        print(f"Đã xuất {len(tabs)} tab ra {args.excel}")
    else:
        print(f"Đã ghi {len(tabs)} tab vào Google Sheet {g.google_sheet_id}")
    for e in bc.loi:
        print("CẢNH BÁO:", e)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m strava_pfg",
                                description="Strava Dashboard PFG")
    sub = p.add_subparsers(dest="lenh", required=True)

    t = sub.add_parser("tao-giai", help="Tạo giải mới (kế thừa luật, danh sách giải trước)")
    t.add_argument("--ma", required=True, help="Mã giải, ví dụ 2027-tam-long")
    t.add_argument("--bat-dau", required=True, help='"YYYY-MM-DD HH:MM:SS" giờ VN')
    t.add_argument("--ket-thuc", required=True, help='"YYYY-MM-DD HH:MM:SS" giờ VN')
    t.add_argument("--ten", help="Tên giải hiển thị")
    t.add_argument("--vdv", help="File danh sách VĐV (.xlsx); bỏ trống = dùng của giải trước")
    t.add_argument("--sheet", help="Google Sheet ID; bỏ trống = dùng của giải trước")
    t.set_defaults(func=_tao_giai)

    x = sub.add_parser("xem-giai", help="In tóm tắt giải hiện tại")
    x.set_defaults(func=_xem_giai)

    n = sub.add_parser("nang-cap-db", help="Tạo/nâng cấp activities.db (tự sao lưu trước)")
    n.set_defaults(func=_nang_cap_db)

    c = sub.add_parser("collect", help="Lấy hoạt động giải hiện tại từ Strava vào DB")
    c.add_argument("--bat-ke-thoi-gian", action="store_true",
                   help="Chạy cả khi ngoài thời gian giải (để thử)")
    c.set_defaults(func=_collect)

    u = sub.add_parser("upload", help="Tính BXH và ghi các tab vào Google Sheet của giải")
    u.add_argument("--excel", help="Xuất ra file .xlsx để xem thử, không ghi Google Sheet")
    u.set_defaults(func=_upload)
    return p


def main(argv: list[str] | None = None) -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    args = build_parser().parse_args(argv)
    st = load_settings()
    try:
        return args.func(args, st)
    except (giai.LoiCauHinh, RuntimeError) as e:
        print(f"LỖI: {e}", file=sys.stderr)
        return 2
