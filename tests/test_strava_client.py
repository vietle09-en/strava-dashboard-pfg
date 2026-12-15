import pytest
from fake_strava import FakeResp, FakeSession

from strava_pfg.strava_client import HetLuotNgay, StravaClient, thieu_quyen_doc_an


def client(route, now=1000.0):
    ngu = []
    s = FakeSession(route)
    c = StravaClient("id", "secret", session=s, sleep=ngu.append, now=lambda: now, log=lambda m: None)
    return c, s, ngu


def test_429_cho_sang_cua_so_moi_roi_thu_lai():
    lan = iter([FakeResp(429, {}, {"X-ReadRateLimit-Limit": "100,1000",
                                   "X-ReadRateLimit-Usage": "101,300"}),
                FakeResp(200, [])])
    c, s, ngu = client(lambda *a: next(lan), now=900 * 10 + 100)
    assert list(c.danh_sach_hoat_dong("tk", 0, 1)) == []
    assert ngu == [900 - 100 + 5] and len(s.calls) == 2


def test_het_luot_ngay_dung_lai():
    c, _, _ = client(lambda *a: FakeResp(429, {}, {"X-ReadRateLimit-Limit": "100,1000",
                                                    "X-ReadRateLimit-Usage": "100,1000"}))
    with pytest.raises(HetLuotNgay):
        list(c.danh_sach_hoat_dong("tk", 0, 1))


def test_sap_cham_gioi_han_thi_cho_truoc():
    c, _, ngu = client(lambda *a: FakeResp(200, [], {"X-ReadRateLimit-Limit": "100,1000",
                                                      "X-ReadRateLimit-Usage": "98,500"}))
    list(c.danh_sach_hoat_dong("tk", 0, 1))
    assert len(ngu) == 1


def test_loi_5xx_thu_lai():
    lan = iter([FakeResp(503), FakeResp(200, [])])
    c, s, ngu = client(lambda *a: next(lan))
    list(c.danh_sach_hoat_dong("tk", 0, 1))
    assert len(s.calls) == 2 and ngu == [10]


def test_phan_trang():
    trang = {1: [{"id": i} for i in range(100)], 2: [{"id": 100}]}
    c, s, _ = client(lambda m, u, kw: FakeResp(200, trang[kw["params"]["page"]]))
    assert len(list(c.danh_sach_hoat_dong("tk", 0, 1))) == 101 and len(s.calls) == 2


def test_streams_404_la_khong_co_chi_tiet():
    c, _, _ = client(lambda *a: FakeResp(404, {}))
    assert c.du_lieu_chi_tiet("tk", "1") is None


def test_streams_key_by_type():
    data = {"time": {"data": [0, 360]}, "distance": {"data": [0, 1000]}}
    c, s, _ = client(lambda *a: FakeResp(200, data))
    assert c.du_lieu_chi_tiet("tk", "1") == {"time": [0, 360], "distance": [0, 1000], "moving": None}
    assert s.calls[0][2]["params"]["keys"] == "time,distance,moving"


def test_lam_moi_token_khi_het_han():
    c, s, _ = client(lambda *a: FakeResp(200, {"access_token": "A2", "refresh_token": "R2",
                                               "expires_at": 99999}), now=5000)
    tk = {"access_token": "A1", "refresh_token": "R1", "expires_at": 5050}
    assert c.lam_moi_token(tk) is True and tk["access_token"] == "A2"
    tk2 = {"access_token": "A1", "refresh_token": "R1", "expires_at": 99999}
    assert c.lam_moi_token(tk2) is False and len(s.calls) == 1


@pytest.mark.parametrize("scope, thieu", [
    ("read,activity:read_all", False), ("read activity:read_all", False),
    ("read,activity:read", True), ("", True), (None, True)])
def test_thieu_quyen_doc_an(scope, thieu):
    assert thieu_quyen_doc_an({"scope": scope}) is thieu
