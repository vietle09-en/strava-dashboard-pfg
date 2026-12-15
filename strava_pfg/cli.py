"""Lệnh dòng lệnh: python -m strava_pfg <lệnh>.

Bước 1 có: tao-giai, xem-giai, nang-cap-db. Các lệnh collect/build/upload/run
được thêm ở các bước sau.
"""

from __future__ import annotations

import argparse
import sys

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
