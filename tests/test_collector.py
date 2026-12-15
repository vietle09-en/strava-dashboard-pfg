import json
import sqlite3

import pytest
from fake_strava import FakeResp, FakeSession
from helpers import streams_tu_doan

from strava_pfg import canh_bao, collector, db, giai
from strava_pfg.strava_client import StravaClient


@pytest.fixture
def moi_truong(tmp_path):
    g, _ = giai.tao_giai(tmp_path / "giai", "2027-tam-long", "2027-03-01 05:00:00", "2027-04-30 21:30:00")
    f = tmp_path / "activities.db"
    db.nang_cap(f, tmp_path / "bk")
    conn = db.ket_noi(f)
    yield g, conn
    conn.close()


def act(aid, start_utc, km, giay, typ="Run"):
    return {"id": aid, "type": typ, "sport_type": typ, "name": f"hd {aid}",
            "distance": km * 1000, "moving_time": giay, "elapsed_time": giay,
            "start_date": start_utc, "start_date_local": start_utc}


class Strava:
    def __init__(self, acts, streams):
        self.acts, self.streams = acts, streams
        self.session = FakeSession(self.route)
        self.client = StravaClient("id", "sec", session=self.session, sleep=lambda s: None,
                                   now=lambda: 0, log=lambda m: None)

    def route(self, m, url, kw):
        if url.endswith("/athlete/activities"):
            return FakeResp(200, self.acts if kw["params"]["page"] == 1 else [])
        aid = url.split("/")[-2]
        s = self.streams.get(aid)
        if s is None:
            return FakeResp(404, {})
        return FakeResp(200, {k: {"data": v} for k, v in s.items()})

    def so_lan_streams(self):
        return sum(1 for c in self.session.calls if c[1].endswith("/streams"))


TOKEN = {"athlete_id": 9, "athlete_name": "VĐV A", "access_token": "A",
         "refresh_token": "R", "expires_at": 10**12, "scope": "read,activity:read_all"}


def test_thu_thap_ap_luat_va_luu_db(moi_truong):
    g, conn = moi_truong
    acts = [
        act(1, "2027-03-01T22:00:00Z", 4, 4 * 360 + 540),          # km 4 sai pace (15 phút)
        act(2, "2027-02-28T21:59:59Z", 5, 1800),                   # 04:59:59 VN -> ngoài giải
        act(3, "2027-03-02T00:00:00Z", 10, 2000, typ="Swim"),      # môn khác
        act(4, "2027-03-03T00:00:00Z", 5, 1800),                   # không streams (nhập tay)
    ]
    sv = Strava(acts, {"1": streams_tu_doan([(1, 360)] * 3 + [(1, 900)])})
    conn.execute("INSERT INTO webhook_events VALUES ('1','9','create','activity','2027-03-02 06:00:00','x')")
    conn.execute("INSERT INTO webhook_events VALUES ('4','9','update','activity','2027-03-09 06:00:00','x')")
    kq = collector.thu_thap(conn, g, sv.client, [dict(TOKEN)], log=lambda m: None)

    assert (kq.moi, kq.cap_nhat, kq.bo_qua_mon, kq.bo_qua_ngoai_gio, kq.loi) == (2, 0, 1, 1, [])
    r = conn.execute("SELECT km_hop_le, km_sai_pace, ket_qua_luat, ghi_chu_luat, has_streams, "
                     "upload_time, ma_giai, vietnam_time FROM activities WHERE activity_id='1'").fetchone()
    assert r == (3.0, 1.0, "HOP_LE", "Sai pace quy định: 1 km không tính", 1,
                 "2027-03-02 06:00:00", "2027-tam-long", "2027-03-02 05:00:00")
    r4 = conn.execute("SELECT km_hop_le, has_streams, upload_time FROM activities "
                      "WHERE activity_id='4'").fetchone()
    assert r4 == (5.0, 0, None)       # chỉ có event 'update' -> không coi là giờ upload

    # chạy lại: không tải lại streams
    n = sv.so_lan_streams()
    kq2 = collector.thu_thap(conn, g, sv.client, [dict(TOKEN)], log=lambda m: None)
    assert kq2.cap_nhat == 2 and kq2.tai_streams == 0 and sv.so_lan_streams() == n
    assert conn.execute("SELECT km_hop_le FROM activities WHERE activity_id='1'").fetchone()[0] == 3.0

    # VĐV sửa hoạt động -> tải lại streams
    acts[0]["moving_time"] += 1
    kq3 = collector.thu_thap(conn, g, sv.client, [dict(TOKEN)], log=lambda m: None)
    assert kq3.tai_streams == 1
    assert sv.so_lan_streams() > n


def test_thieu_quyen_va_loi_token_khong_chan_vdv_khac(moi_truong):
    g, conn = moi_truong
    sv = Strava([act(1, "2027-03-01T22:00:00Z", 5, 1800)], {})
    hong = {"athlete_id": 8, "athlete_name": "Hỏng", "scope": "read"}   # thiếu refresh_token
    kq = collector.thu_thap(conn, g, sv.client, [hong, dict(TOKEN)], log=lambda m: None)
    assert kq.thieu_quyen == ["Hỏng (8)"]
    assert len(kq.loi) == 1 and kq.moi == 1


def test_tu_db_sang_tinh_trung_muon(moi_truong):
    g, conn = moi_truong
    acts = [act(1, "2027-03-01T23:00:00Z", 10, 3600), act(2, "2027-03-01T23:04:00Z", 9, 3240)]
    sv = Strava(acts, {})
    conn.execute("INSERT INTO webhook_events VALUES ('1','9','create','activity','2027-03-04 06:00:00','x')")
    collector.thu_thap(conn, g, sv.client, [dict(TOKEN)], log=lambda m: None)
    ds = collector.hoat_dong_tu_db(conn, g.ma)
    canh_bao.tinh_hoat_dong(ds, g.trung_cach_phut)
    by = {h.activity_id: h for h in ds}
    assert by["1"].muon and by["1"].chon_tong and not by["1"].chon_hop_le
    assert by["2"].chon_hop_le
    assert sum(h.km_tong_dong_gop for h in ds) == 10
    assert sum(h.km_hop_le_dong_gop for h in ds) == 9


def test_token_trong_db_lam_moi_chi_cap_nhat_token(moi_truong):
    from strava_pfg import tokens as token_db
    g, conn = moi_truong
    tk = dict(TOKEN, expires_at=0, consent_at="2027-02-01 08:00:00")
    token_db.luu_ket_noi(conn, tk)
    lam_moi = FakeResp(200, {"access_token": "A2", "refresh_token": "R2", "expires_at": 10**12})
    sv = Strava([], {})
    sv.session.route = lambda m, u, kw: lam_moi if u.endswith("/oauth/token") else FakeResp(200, [])
    kq = collector.thu_thap(conn, g, sv.client, log=lambda m: None)   # đọc token từ DB
    assert kq.so_vdv == 1 and kq.loi == []
    d = token_db.danh_sach(conn)[0]
    assert (d["access_token"], d["refresh_token"], d["consent_at"]) == ("A2", "R2", "2027-02-01 08:00:00")
    assert token_db.xoa(conn, 9) and token_db.danh_sach(conn) == []
