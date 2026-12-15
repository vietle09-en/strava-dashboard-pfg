"""Trang web kết nối Strava + nhận webhook (chạy trên máy công ty, Cloudflare Tunnel).

Trang:
  /                 Giới thiệu giải, ô đồng ý hiển thị trên BXH, nút "Connect with Strava"
  /privacy          Chính sách quyền riêng tư (tiếng Việt + English cho Strava xét duyệt)
  /connect (POST)   Bắt buộc tick đồng ý -> chuyển sang Strava (có `state` chống giả mạo)
  /strava/callback  Kiểm tra state, kiểm tra quyền activity:read_all, lưu token vào DB
  /strava/webhook   GET: Strava xác minh đăng ký; POST: sự kiện hoạt động / ngắt kết nối
  /health           Chỉ trả {"ok": true}, không lộ token hay cấu hình
  /admin            Xem VĐV đã kết nối và sự kiện webhook (cần mật khẩu ADMIN_PASSWORD)

Biến .env: STRAVA_CLIENT_ID, STRAVA_CLIENT_SECRET, PUBLIC_BASE_URL,
STRAVA_WEBHOOK_VERIFY_TOKEN, FLASK_SECRET_KEY, ADMIN_PASSWORD, CONTACT_EMAIL, TEN_DON_VI.
"""

from __future__ import annotations

import hmac
import json
import os
import secrets
from datetime import datetime, timezone
from urllib.parse import urlencode

import requests
from flask import Flask, Response, abort, jsonify, redirect, render_template_string, request, session

from strava_pfg import db, tokens as token_db
from strava_pfg.config import Settings
from strava_pfg.giai import VN
from strava_pfg.strava_client import QUYEN_DOC_AN, TOKEN_URL

AUTHORIZE_URL = "https://www.strava.com/oauth/authorize"
SCOPE = f"read,{QUYEN_DOC_AN}"

_KHUNG = """<!doctype html><html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{{ tieu_de }}</title>
<style>
body{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;max-width:720px;margin:0 auto;
padding:24px 16px;color:#1f2933;line-height:1.55}
h1{font-size:1.6rem;margin:.2em 0 .6em}h2{font-size:1.15rem;margin-top:1.6em}
.hop{border:1px solid #d9dee3;border-radius:10px;padding:16px 18px;margin:16px 0}
.loi{border-color:#e0a3a3;background:#fdf3f3}.ok{border-color:#9fd3b0;background:#f2fbf5}
.nut{background:#FC5200;color:#fff;border:0;border-radius:6px;padding:12px 22px;font-size:1rem;
font-weight:600;cursor:pointer}.nut:disabled{background:#f3b49a;cursor:not-allowed}
label{display:flex;gap:10px;align-items:flex-start}footer{margin-top:40px;font-size:.85rem;color:#616e7c}
table{border-collapse:collapse;width:100%;font-size:.85rem}td,th{border:1px solid #d9dee3;padding:4px 6px;text-align:left}
a{color:#c2410c}
</style></head><body>{{ noi_dung|safe }}
<footer>{{ don_vi }} · <a href="/privacy">Chính sách quyền riêng tư / Privacy</a> ·
<strong>Powered by Strava</strong></footer></body></html>"""

_TRANG_CHU = """
<h1>{{ ten_giai }}</h1>
<p>Đây là trang đăng ký của giải thể thao nội bộ <strong>{{ don_vi }}</strong>. Sau khi kết nối
Strava một lần, hệ thống tự lấy các hoạt động <strong>Chạy bộ (Run)</strong> và
<strong>Đạp xe (Ride)</strong> của bạn <strong>trong thời gian giải</strong>, kiểm tra theo điều lệ
(quãng đường tối thiểu, pace/tốc độ, hạn upload, hoạt động trùng do 2 thiết bị) và cộng km cho bạn.
Tổng km của toàn giải được dùng để tính số tiền công ty ủng hộ từ thiện.</p>
<div class="hop">
<h2 style="margin-top:0">Trước khi kết nối</h2>
<ul>
<li>Strava sẽ hỏi quyền xem hoạt động, <strong>kể cả hoạt động để "Chỉ mình tôi"</strong>.
Hãy giữ tick ô này, nếu bỏ tick thì các hoạt động riêng tư sẽ không được tính.</li>
<li>Hệ thống <strong>không</strong> lấy bản đồ, vị trí GPS, nhịp tim hay ảnh của bạn.</li>
<li>Bạn có thể ngắt kết nối bất cứ lúc nào trong Strava: Cài đặt → Ứng dụng của tôi.</li>
</ul>
<form method="post" action="/connect">
<label><input type="checkbox" name="dong_y" value="1" id="dong_y" required>
<span>Tôi đồng ý cho <strong>tên, số km thành tích và số hoạt động</strong> của tôi trong giải được
hiển thị trên bảng xếp hạng nội bộ cho các VĐV tham gia và Ban tổ chức xem, theo
<a href="/privacy">chính sách quyền riêng tư</a>.</span></label>
<p><button class="nut" type="submit" id="nut">Connect with Strava</button></p>
</form>
</div>
"""

_PRIVACY = """
<h1>Chính sách quyền riêng tư / Privacy policy</h1>
<h2>Tiếng Việt</h2>
<ul>
<li><strong>Ai dùng:</strong> chỉ nhân viên {{ don_vi }} đăng ký giải thể thao nội bộ. Đây là công cụ
nội bộ, phi thương mại.</li>
<li><strong>Dữ liệu lấy:</strong> loại hoạt động, quãng đường, thời gian di chuyển, giờ bắt đầu, tên
hoạt động, dữ liệu thời gian/quãng đường chi tiết từng hoạt động (để kiểm tra pace từng km) và
thời điểm upload. Chỉ lấy hoạt động trong thời gian giải.</li>
<li><strong>Không lấy:</strong> bản đồ, toạ độ GPS, nhịp tim, ảnh, người theo dõi, segment.</li>
<li><strong>Hiển thị:</strong> tên, số km thành tích và số hoạt động hiện trên bảng xếp hạng nội bộ
(Google Sheet / Looker Studio chỉ chia sẻ trong công ty), <strong>chỉ khi bạn đã tick đồng ý</strong>.
Ban tổ chức xem thêm chi tiết hoạt động khi cần xác minh khiếu nại.</li>
<li><strong>Không</strong> bán, không quảng cáo, không chia sẻ cho bên ngoài {{ don_vi }}, không dùng để
huấn luyện AI.</li>
<li><strong>Lưu trữ:</strong> trên một máy tính của công ty; token Strava không nằm trong mã nguồn.</li>
<li><strong>Ngắt kết nối và xoá dữ liệu:</strong> khi bạn ngắt kết nối trên Strava, hệ thống xoá token
và dừng lấy dữ liệu. Muốn xoá toàn bộ dữ liệu, liên hệ {{ lien_he }}; Ban tổ chức xoá trong 7 ngày.</li>
</ul>
<h2>English</h2>
<ul>
<li><strong>Who:</strong> employees of {{ don_vi }} taking part in the internal sports challenge.
Private, non-commercial tool.</li>
<li><strong>Data read:</strong> activity type, distance, moving time, start time, activity name,
time/distance streams (to check pace per kilometre) and upload time, for the challenge period
only.</li>
<li><strong>Not read:</strong> maps, GPS coordinates, heart rate, photos, followers, segments.</li>
<li><strong>Display:</strong> name, challenge kilometres and activity count are shown on an internal
leaderboard (Google Sheet / Looker Studio shared within the company only) <strong>only with the
athlete's explicit consent</strong> given on this page.</li>
<li>Never sold, never used for advertising, never shared outside {{ don_vi }}, never used to train
AI/ML models.</li>
<li><strong>Storage:</strong> one company computer; Strava tokens are never stored in source code.</li>
<li><strong>Disconnect and deletion:</strong> when an athlete deauthorizes the app on Strava, tokens are
deleted and collection stops. Full deletion on request to {{ lien_he }} within 7 days.</li>
</ul>
"""


def _bay_gio() -> str:
    return datetime.now(VN).strftime("%Y-%m-%d %H:%M:%S")


def _unix_sang_vn(ts) -> str:
    try:
        return datetime.fromtimestamp(int(ts), tz=timezone.utc).astimezone(VN).strftime(
            "%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return ""


def tao_app(st: Settings, http: requests.Session | None = None) -> Flask:
    app = Flask(__name__)
    secret_key = os.getenv("FLASK_SECRET_KEY")
    if not secret_key:
        raise RuntimeError("Thiếu FLASK_SECRET_KEY trong .env (chuỗi ngẫu nhiên dài, giữ bí mật).")
    app.secret_key = secret_key
    app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                      SESSION_COOKIE_SECURE=os.getenv("PUBLIC_BASE_URL", "").startswith("https"))
    http = http or requests.Session()
    cfg = {
        "client_id": os.getenv("STRAVA_CLIENT_ID", ""),
        "client_secret": os.getenv("STRAVA_CLIENT_SECRET", ""),
        "base": os.getenv("PUBLIC_BASE_URL", "").rstrip("/"),
        "verify": os.getenv("STRAVA_WEBHOOK_VERIFY_TOKEN", ""),
        "admin": os.getenv("ADMIN_PASSWORD", ""),
        "don_vi": os.getenv("TEN_DON_VI", "PFG"),
        "lien_he": os.getenv("CONTACT_EMAIL", "Ban tổ chức giải"),
        "ten_giai": os.getenv("TEN_GIAI", "PFG vận động từ tấm lòng"),
    }

    def trang(tieu_de, noi_dung, ma=200, **kw):
        body = render_template_string(noi_dung, **cfg, **kw)
        html = render_template_string(_KHUNG, tieu_de=tieu_de, noi_dung=body, **cfg)
        return Response(html, status=ma, mimetype="text/html")

    def thong_bao(tieu_de, html, ma=200, loai="ok"):
        # html chỉ chứa giá trị đã escape bằng _esc; truyền như biến, không ghép vào template
        return trang(tieu_de, '<h1>{{ t }}</h1><div class="hop {{ loai }}">{{ html|safe }}</div>'
                     '<p><a href="/">← Về trang đăng ký</a></p>', ma, t=tieu_de, loai=loai,
                     html=html)

    def ket_noi_db():
        return db.ket_noi(st.db_file)

    @app.after_request
    def _bao_mat(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        return resp

    @app.get("/")
    def trang_chu():
        return trang(cfg["ten_giai"], _TRANG_CHU)

    @app.get("/privacy")
    def privacy():
        return trang("Chính sách quyền riêng tư", _PRIVACY)

    @app.post("/connect")
    def connect():
        if request.form.get("dong_y") != "1":
            return thong_bao("Chưa đồng ý", "Bạn cần tick ô đồng ý trước khi kết nối Strava.",
                             400, "loi")
        state = secrets.token_urlsafe(24)
        session["state"] = state
        session["consent_at"] = _bay_gio()
        q = {"client_id": cfg["client_id"], "response_type": "code",
             "redirect_uri": f"{cfg['base']}/strava/callback", "approval_prompt": "force",
             "scope": SCOPE, "state": state}
        return redirect(f"{AUTHORIZE_URL}?{urlencode(q)}")

    @app.get("/strava/callback")
    def callback():
        state = session.pop("state", None)
        consent_at = session.pop("consent_at", None)
        if not state or not hmac.compare_digest(state, request.args.get("state", "")):
            return thong_bao("Phiên kết nối không hợp lệ",
                             "Phiên đã hết hạn hoặc không hợp lệ. Hãy quay lại trang đăng ký và "
                             "bấm kết nối lại.", 400, "loi")
        if request.args.get("error"):
            return thong_bao("Chưa kết nối", "Bạn đã từ chối cấp quyền trên Strava, nên chưa "
                             "được ghi nhận vào giải.", 400, "loi")
        code = request.args.get("code", "")
        scope_duoc_cap = {s.strip() for s in request.args.get("scope", "").split(",")}
        r = http.post(TOKEN_URL, data={"client_id": cfg["client_id"],
                                       "client_secret": cfg["client_secret"],
                                       "code": code, "grant_type": "authorization_code"},
                      timeout=30)
        if r.status_code != 200:
            return thong_bao("Kết nối lỗi", "Strava không xác nhận được kết nối. Hãy thử lại.",
                             502, "loi")
        d = r.json()
        ath = d.get("athlete") or {}
        ten = " ".join(x for x in (ath.get("firstname"), ath.get("lastname")) if x).strip()
        conn = ket_noi_db()
        try:
            token_db.luu_ket_noi(conn, {
                "athlete_id": ath.get("id"), "athlete_name": ten,
                "access_token": d.get("access_token"), "refresh_token": d.get("refresh_token"),
                "expires_at": d.get("expires_at"), "scope": ",".join(sorted(scope_duoc_cap)),
                "consent_at": consent_at, "connected_at": _bay_gio()})
        finally:
            conn.close()
        if QUYEN_DOC_AN not in scope_duoc_cap:
            return thong_bao(
                "Thiếu quyền – cần kết nối lại",
                f"Đã ghi nhận <strong>{_esc(ten)}</strong>, nhưng bạn đã <strong>bỏ tick</strong> ô "
                "quyền xem hoạt động \"Chỉ mình tôi\". Các hoạt động riêng tư sẽ <strong>không "
                "được tính</strong>. Hãy quay lại trang đăng ký, bấm kết nối lại và giữ tick "
                "đủ các ô quyền.", 200, "loi")
        return thong_bao("Kết nối thành công",
                         f"Cảm ơn <strong>{_esc(ten)}</strong>! Strava ID <strong>{_esc(ath.get('id'))}"
                         "</strong> đã được ghi nhận vào giải. Bạn không cần làm gì thêm, cứ tập "
                         "và upload lên Strava trước 00:00 ngày hôm sau.")

    @app.get("/strava/webhook")
    def webhook_verify():
        if (request.args.get("hub.mode") == "subscribe" and cfg["verify"]
                and hmac.compare_digest(request.args.get("hub.verify_token", ""), cfg["verify"])):
            return jsonify({"hub.challenge": request.args.get("hub.challenge", "")})
        abort(403)

    @app.post("/strava/webhook")
    def webhook_event():
        ev = request.get_json(silent=True) or {}
        luu_su_kien(ev)
        return jsonify({"ok": True})

    def luu_su_kien(ev: dict) -> None:
        oid, owner = str(ev.get("object_id", "")), str(ev.get("owner_id", ""))
        aspect, otype = str(ev.get("aspect_type", "")), str(ev.get("object_type", ""))
        t_su_kien, nhan = _unix_sang_vn(ev.get("event_time")), _bay_gio()
        if not oid:
            return
        conn = ket_noi_db()
        try:
            if otype == "activity" and aspect == "create":
                # Giữ sự kiện 'create' ĐẦU TIÊN: đây là giờ upload dùng cho luật upload muộn
                conn.execute("INSERT OR IGNORE INTO webhook_events (object_id, owner_id, "
                             "aspect_type, object_type, event_time, received_at) "
                             "VALUES (?,?,?,?,?,?)", (oid, owner, aspect, otype, t_su_kien, nhan))
            conn.execute("INSERT INTO webhook_log (object_id, owner_id, aspect_type, object_type, "
                         "updates, event_time, received_at) VALUES (?,?,?,?,?,?,?)",
                         (oid, owner, aspect, otype, json.dumps(ev.get("updates") or {},
                                                                ensure_ascii=False),
                          t_su_kien, nhan))
            conn.commit()
            upd = ev.get("updates") or {}
            if otype == "athlete" and str(upd.get("authorized", "")).lower() == "false":
                token_db.xoa(conn, oid)          # VĐV ngắt kết nối -> xoá token
        finally:
            conn.close()

    @app.get("/health")
    def health():
        return jsonify({"ok": True})

    @app.get("/admin")
    def admin():
        if not cfg["admin"]:
            abort(404)
        auth = request.authorization
        if not auth or not hmac.compare_digest(auth.password or "", cfg["admin"]):
            return Response("Cần đăng nhập", 401,
                            {"WWW-Authenticate": 'Basic realm="admin", charset="UTF-8"'})
        conn = ket_noi_db()
        try:
            vdv = token_db.danh_sach(conn)
            su_kien = conn.execute("SELECT object_id, owner_id, aspect_type, object_type, "
                                   "event_time, received_at FROM webhook_log "
                                   "ORDER BY id DESC LIMIT 200").fetchall()
        finally:
            conn.close()
        return trang("Quản trị", """
<h1>Quản trị</h1><h2>VĐV đã kết nối ({{ vdv|length }})</h2>
<table><tr><th>ID</th><th>Tên</th><th>Quyền</th><th>Đồng ý lúc</th><th>Kết nối lúc</th></tr>
{% for v in vdv %}<tr><td>{{ v.athlete_id }}</td><td>{{ v.athlete_name }}</td><td>{{ v.scope }}</td>
<td>{{ v.consent_at }}</td><td>{{ v.connected_at }}</td></tr>{% endfor %}</table>
<h2>200 sự kiện webhook gần nhất</h2>
<table><tr><th>object_id</th><th>owner</th><th>loại</th><th>đối tượng</th><th>Strava báo</th><th>nhận lúc</th></tr>
{% for e in su_kien %}<tr>{% for c in e %}<td>{{ c }}</td>{% endfor %}</tr>{% endfor %}</table>
""", vdv=vdv, su_kien=su_kien)

    return app


def _esc(s) -> str:
    from markupsafe import escape
    return str(escape("" if s is None else s))
