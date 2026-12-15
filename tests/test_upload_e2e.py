from openpyxl import Workbook, load_workbook
from test_collector import TOKEN, Strava, act

from strava_pfg import collector, db, giai, members
from strava_pfg.cli import main
from helpers import streams_tu_doan


def _members(path):
    wb = Workbook()
    ws = wb.active
    ws.title = "members_clean"
    ws.append(["athlete_id", "full_name", "gender", "sport", "strava_name"])
    ws.append([9.0, "Nguyễn Văn A", "Nam", "Chạy bộ", "VĐV A"])      # id dạng số Excel
    ws.append([None, "Không ID", "Nữ", "Đạp xe", "khong id"])
    wb.save(path)


def test_doc_danh_sach_vdv(tmp_path):
    f = tmp_path / "m.xlsx"
    _members(f)
    ds = members.doc_danh_sach(f)
    assert ds[0].athlete_id == "9" and ds[0].mon == "Run"
    assert ds[1].athlete_id == "" and ds[1].mon == "Ride"


def test_collect_roi_upload_ra_excel(monkeypatch, tmp_path, capsys):
    data, gdir = tmp_path / "data", tmp_path / "giai"
    data.mkdir()
    monkeypatch.setenv("STRAVA_DATA_DIR", str(data))
    monkeypatch.setenv("STRAVA_GIAI_DIR", str(gdir))
    _members(data / "members.xlsx")
    assert main(["tao-giai", "--ma", "2027-tam-long", "--bat-dau", "2027-03-01 05:00:00",
                 "--ket-thuc", "2027-04-30 21:30:00", "--vdv", "members.xlsx"]) == 0
    assert main(["nang-cap-db"]) == 0

    g = giai.giai_hien_tai(gdir)
    sv = Strava([act(1, "2027-03-01T22:00:00Z", 4, 4 * 360 + 540),
                 act(2, "2027-03-01T22:05:00Z", 3, 1080)],
                {"1": streams_tu_doan([(1, 360)] * 3 + [(1, 900)])})
    conn = db.ket_noi(data / "activities.db")
    collector.thu_thap(conn, g, sv.client, [dict(TOKEN)], log=lambda m: None)
    conn.close()

    out = tmp_path / "xem_thu.xlsx"
    assert main(["upload", "--excel", str(out)]) == 0
    wb = load_workbook(out, read_only=True)
    assert len(wb.sheetnames) == 22 and "Duyet_Tay" in wb.sheetnames
    bxh = list(wb["Run_Male_Leaderboard"].iter_rows(values_only=True))
    h = dict(zip(bxh[0], bxh[1]))
    # hđ 1: 4 km, km 4 sai pace -> 3 km; hđ 2 trùng (cách 5 phút) 3 km -> hòa, giữ bản sớm hơn
    assert (h["full_name"], h["valid_km"], h["total_km"], h["activity_count"]) == ("Nguyễn Văn A", 3, 3, 1)


def test_run_ghi_log_va_kiem_tra_vdv(monkeypatch, tmp_path, capsys):
    data, gdir = tmp_path / "data", tmp_path / "giai"
    data.mkdir()
    monkeypatch.setenv("STRAVA_DATA_DIR", str(data))
    monkeypatch.setenv("STRAVA_GIAI_DIR", str(gdir))
    _members(data / "members.xlsx")
    main(["tao-giai", "--ma", "2020-cu", "--bat-dau", "2020-03-01", "--ket-thuc", "2020-03-02",
          "--vdv", "members.xlsx"])
    main(["nang-cap-db"])
    capsys.readouterr()
    # giải đã qua -> collect không gọi Strava; upload xuất Excel
    assert main(["run", "--excel", str(tmp_path / "x.xlsx")]) == 0
    log = next((data / "logs").glob("run_*.log")).read_text(encoding="utf-8")
    assert "không gọi Strava" in log and "Đã xuất 21 tab" in log
    assert main(["kiem-tra-vdv"]) == 1
    out = capsys.readouterr().out
    assert "Nguyễn Văn A (9, Chạy bộ): Chưa kết nối" in out and "Thiếu athlete_id" in out
