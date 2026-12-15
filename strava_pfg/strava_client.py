"""Gọi Strava API: làm mới token, lấy danh sách hoạt động, lấy dữ liệu chi tiết.

Giới hạn Strava (developers.strava.com/docs/rate-limits, xem 12/2026):
- Đọc: 100 lượt/15 phút, 1.000 lượt/ngày (mặc định); cửa sổ 15 phút làm mới ở
  phút 0/15/30/45, giới hạn ngày làm mới lúc 00:00 UTC.
- Header: X-ReadRateLimit-Limit / X-ReadRateLimit-Usage ("15phút,ngày").
- Vượt giới hạn -> 429.
Cách xử lý: gần chạm giới hạn 15 phút hoặc gặp 429 thì chờ sang cửa sổ mới;
hết lượt ngày thì dừng (HetLuotNgay), lần chạy sau quét tiếp.
"""

from __future__ import annotations

import time
from typing import Callable, Iterator

import requests

API = "https://www.strava.com/api/v3"
TOKEN_URL = "https://www.strava.com/oauth/token"
QUYEN_DOC_AN = "activity:read_all"
PER_PAGE = 100
MAX_PAGES = 50


class HetLuotNgay(RuntimeError):
    """Đã hết lượt gọi Strava trong ngày (UTC). Chạy lại sau 07:00 sáng giờ VN."""


class LoiStrava(RuntimeError):
    pass


def thieu_quyen_doc_an(token: dict) -> bool:
    """True nếu VĐV chưa cấp quyền activity:read_all (mất hoạt động 'Chỉ mình tôi')."""
    scope = str(token.get("scope") or "")
    return QUYEN_DOC_AN not in {s.strip() for s in scope.replace(" ", ",").split(",")}


def _cap_so(gia_tri: str | None) -> tuple[int, int] | None:
    try:
        a, b = str(gia_tri).split(",")[:2]
        return int(a), int(b)
    except (ValueError, AttributeError):
        return None


class StravaClient:
    def __init__(self, client_id: str, client_secret: str,
                 session: requests.Session | None = None,
                 sleep: Callable[[float], None] = time.sleep,
                 now: Callable[[], float] = time.time,
                 du_tru: int = 3, log: Callable[[str], None] = print):
        self.client_id = client_id
        self.client_secret = client_secret
        self.s = session or requests.Session()
        self.sleep = sleep
        self.now = now
        self.du_tru = du_tru          # chừa lại vài lượt trước khi chạm trần 15 phút
        self.log = log
        self.so_luot = 0

    # ------------------------------------------------------------ giới hạn
    def _cho_cua_so_moi(self, ly_do: str) -> None:
        t = self.now()
        cho = 900 - (t % 900) + 5
        self.log(f"  {ly_do}: chờ {int(cho)} giây sang cửa sổ 15 phút mới...")
        self.sleep(cho)

    def _xet_header(self, r: requests.Response) -> None:
        lim = _cap_so(r.headers.get("X-ReadRateLimit-Limit")) or \
            _cap_so(r.headers.get("X-RateLimit-Limit"))
        use = _cap_so(r.headers.get("X-ReadRateLimit-Usage")) or \
            _cap_so(r.headers.get("X-RateLimit-Usage"))
        if not lim or not use:
            return
        if use[1] >= lim[1]:
            raise HetLuotNgay("Hết lượt gọi Strava trong ngày; lần chạy sau sẽ quét tiếp.")
        if use[0] >= lim[0] - self.du_tru:
            self._cho_cua_so_moi(f"Sắp chạm giới hạn 15 phút ({use[0]}/{lim[0]})")

    def _goi(self, method: str, url: str, **kw) -> requests.Response:
        for lan in range(1, 6):
            r = self.s.request(method, url, timeout=30, **kw)
            self.so_luot += 1
            if r.status_code == 429:
                lim = _cap_so(r.headers.get("X-ReadRateLimit-Limit"))
                use = _cap_so(r.headers.get("X-ReadRateLimit-Usage"))
                if lim and use and use[1] >= lim[1]:
                    raise HetLuotNgay("Strava báo hết lượt trong ngày (429).")
                self._cho_cua_so_moi("Strava báo 429")
                continue
            if r.status_code >= 500:
                self.log(f"  Strava lỗi {r.status_code}, thử lại lần {lan}...")
                self.sleep(10 * lan)
                continue
            self._xet_header(r)
            return r
        raise LoiStrava(f"Gọi {url} thất bại sau 5 lần thử.")

    # ------------------------------------------------------------ token
    def lam_moi_token(self, token: dict) -> bool:
        """Làm mới access_token nếu sắp hết hạn. Trả về True nếu token đã đổi."""
        if int(token.get("expires_at") or 0) > self.now() + 120 and token.get("access_token"):
            return False
        r = self._goi("POST", TOKEN_URL, data={
            "client_id": self.client_id, "client_secret": self.client_secret,
            "refresh_token": token["refresh_token"], "grant_type": "refresh_token",
        })
        if r.status_code != 200:
            raise LoiStrava(f"Làm mới token VĐV {token.get('athlete_id')} lỗi "
                            f"{r.status_code}: VĐV có thể đã thu hồi quyền, cần kết nối lại.")
        d = r.json()
        token.update(access_token=d["access_token"], refresh_token=d["refresh_token"],
                     expires_at=d["expires_at"])
        return True

    # ------------------------------------------------------------ dữ liệu
    def danh_sach_hoat_dong(self, access_token: str, after: int, before: int) -> Iterator[dict]:
        h = {"Authorization": f"Bearer {access_token}"}
        for page in range(1, MAX_PAGES + 1):
            r = self._goi("GET", f"{API}/athlete/activities", headers=h, params={
                "after": after, "before": before, "page": page, "per_page": PER_PAGE})
            if r.status_code != 200:
                raise LoiStrava(f"Lấy danh sách hoạt động lỗi {r.status_code}: {r.text[:200]}")
            data = r.json()
            if not isinstance(data, list):
                raise LoiStrava(f"Strava trả về không phải danh sách: {str(data)[:200]}")
            yield from data
            if len(data) < PER_PAGE:
                return

    def du_lieu_chi_tiet(self, access_token: str, activity_id: str) -> dict | None:
        """Streams time/distance/moving. None nếu hoạt động không có (nhập tay...)."""
        r = self._goi("GET", f"{API}/activities/{activity_id}/streams",
                      headers={"Authorization": f"Bearer {access_token}"},
                      params={"keys": "time,distance,moving", "key_by_type": "true"})
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise LoiStrava(f"Lấy streams {activity_id} lỗi {r.status_code}: {r.text[:200]}")
        data = r.json()
        if isinstance(data, list):       # phòng khi Strava trả dạng danh sách
            data = {x.get("type"): x for x in data if isinstance(x, dict)}
        out = {k: (data.get(k) or {}).get("data") for k in ("time", "distance", "moving")}
        if not out["time"] or not out["distance"]:
            return None
        return out
