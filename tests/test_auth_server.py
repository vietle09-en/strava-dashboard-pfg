import base64
from urllib.parse import parse_qs, urlparse

import pytest
from fake_strava import FakeResp

from strava_pfg import db, tokens as token_db
from strava_pfg.auth_server import tao_app
from strava_pfg.config import Settings


class Http:
    def __init__(self, resp):
        self.resp, self.calls = resp, []

    def post(self, url, data=None, timeout=None):
        self.calls.append((url, data))
        return self.resp


TOKEN_OK = FakeResp(200, {"access_token": "A", "refresh_token": "R", "expires_at": 123,
                          "athlete": {"id": 555, "firstname": "Văn", "lastname": "<b>An</b>"}})


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    for k, v in {"FLASK_SECRET_KEY": "k" * 32, "STRAVA_CLIENT_ID": "cid", "STRAVA_CLIENT_SECRET": "sec",
                 "PUBLIC_BASE_URL": "https://pfg.example", "STRAVA_WEBHOOK_VERIFY_TOKEN": "vt",
                 "ADMIN_PASSWORD": "matkhau"}.items():
        monkeypatch.setenv(k, v)
    st = Settings(data_dir=tmp_path, giai_dir=tmp_path / "giai")
    db.nang_cap(st.db_file, tmp_path / "bk")
    http = Http(TOKEN_OK)
    app = tao_app(st, http=http)
    return app.test_client(), st, http


def _tokens(st):
    conn = db.ket_noi(st.db_file)
    try:
        return token_db.danh_sach(conn)
    finally:
        conn.close()


def _connect(c):
    r = c.post("/connect", data={"dong_y": "1"})
    assert r.status_code == 302
    q = parse_qs(urlparse(r.headers["Location"]).query)
    assert q["scope"] == ["read,activity:read_all"]
    assert q["redirect_uri"] == ["https://pfg.example/strava/callback"]
    return q["state"][0]


def test_trang_chu_va_privacy(ctx):
    c, _, _ = ctx
    html = c.get("/").get_data(as_text=True)
    assert "Connect with Strava" in html and "Powered by Strava" in html and 'name="dong_y"' in html
    p = c.get("/privacy").get_data(as_text=True)
    assert "Privacy policy" in p and "explicit consent" in p


def test_khong_tick_dong_y_khong_cho_ket_noi(ctx):
    c, _, _ = ctx
    r = c.post("/connect", data={})
    assert r.status_code == 400 and "Location" not in r.headers


def test_ket_noi_thanh_cong_luu_token_va_dong_y(ctx):
    c, st, http = ctx
    state = _connect(c)
    r = c.get(f"/strava/callback?state={state}&code=abc&scope=read,activity:read_all")
    html = r.get_data(as_text=True)
    assert r.status_code == 200 and "Kết nối thành công" in html
    assert "<b>An</b>" not in html and "&lt;b&gt;An&lt;/b&gt;" in html     # chống chèn HTML
    t = _tokens(st)[0]
    assert t["athlete_id"] == "555" and "activity:read_all" in t["scope"] and t["consent_at"]
    assert http.calls[0][1]["code"] == "abc"


def test_state_sai_bi_chan(ctx):
    c, st, http = ctx
    _connect(c)
    r = c.get("/strava/callback?state=gia-mao&code=abc&scope=read,activity:read_all")
    assert r.status_code == 400 and http.calls == [] and _tokens(st) == []


def test_khong_qua_trang_dong_y_bi_chan(ctx):
    c, st, _ = ctx
    r = c.get("/strava/callback?state=x&code=abc&scope=read,activity:read_all")
    assert r.status_code == 400 and _tokens(st) == []


def test_bo_tick_quyen_read_all_bao_ket_noi_lai(ctx):
    c, st, _ = ctx
    state = _connect(c)
    r = c.get(f"/strava/callback?state={state}&code=abc&scope=read,activity:read")
    assert "cần kết nối lại" in r.get_data(as_text=True)
    assert "activity:read_all" not in _tokens(st)[0]["scope"]


def test_tu_choi_tren_strava(ctx):
    c, st, _ = ctx
    state = _connect(c)
    r = c.get(f"/strava/callback?state={state}&error=access_denied")
    assert r.status_code == 400 and _tokens(st) == []


def test_webhook_xac_minh(ctx):
    c, _, _ = ctx
    ok = c.get("/strava/webhook?hub.mode=subscribe&hub.verify_token=vt&hub.challenge=xyz")
    assert ok.get_json() == {"hub.challenge": "xyz"}
    assert c.get("/strava/webhook?hub.mode=subscribe&hub.verify_token=sai&hub.challenge=x").status_code == 403


def test_webhook_giu_gio_upload_goc_khi_vdv_sua(ctx):
    c, st, _ = ctx
    c.post("/strava/webhook", json={"object_type": "activity", "aspect_type": "create",
                                    "object_id": 77, "owner_id": 555, "event_time": 1800000000})
    c.post("/strava/webhook", json={"object_type": "activity", "aspect_type": "update",
                                    "object_id": 77, "owner_id": 555, "event_time": 1800090000,
                                    "updates": {"title": "Tên mới"}})
    conn = db.ket_noi(st.db_file)
    ev = conn.execute("SELECT aspect_type, event_time FROM webhook_events WHERE object_id='77'").fetchall()
    n_log = conn.execute("SELECT COUNT(*) FROM webhook_log").fetchone()[0]
    conn.close()
    assert ev == [("create", "2027-01-15 15:00:00")] and n_log == 2


def test_vdv_ngat_ket_noi_xoa_token(ctx):
    c, st, _ = ctx
    state = _connect(c)
    c.get(f"/strava/callback?state={state}&code=abc&scope=read,activity:read_all")
    assert len(_tokens(st)) == 1
    c.post("/strava/webhook", json={"object_type": "athlete", "aspect_type": "update",
                                    "object_id": 555, "owner_id": 555, "event_time": 1800000000,
                                    "updates": {"authorized": "false"}})
    assert _tokens(st) == []


def test_health_khong_lo_thong_tin(ctx):
    c, _, _ = ctx
    assert c.get("/health").get_json() == {"ok": True}


def test_admin_can_mat_khau(ctx):
    c, _, _ = ctx
    assert c.get("/admin").status_code == 401
    sai = base64.b64encode(b"admin:sai").decode()
    assert c.get("/admin", headers={"Authorization": f"Basic {sai}"}).status_code == 401
    dung = base64.b64encode(b"admin:matkhau").decode()
    r = c.get("/admin", headers={"Authorization": f"Basic {dung}"})
    assert r.status_code == 200 and "VĐV đã kết nối" in r.get_data(as_text=True)


def test_thieu_secret_key_khong_chay(tmp_path, monkeypatch):
    monkeypatch.delenv("FLASK_SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError, match="FLASK_SECRET_KEY"):
        tao_app(Settings(tmp_path, tmp_path))
