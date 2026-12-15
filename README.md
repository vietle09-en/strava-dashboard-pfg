# Strava Dashboard PFG

Công cụ nội bộ tính thành tích giải thể thao **PFG vận động từ tấm lòng**: VĐV kết nối
Strava một lần, hệ thống tự lấy hoạt động Chạy bộ / Đạp xe trong thời gian giải, kiểm
tra theo điều lệ, xếp hạng và ghi vào Google Sheet (Looker Studio đọc từ Sheet).

Dùng lại cho mọi giải: giải mới chỉ cần chốt **thời gian, điều lệ, danh sách VĐV**.
Không phải sửa code.

## Điều lệ tính thành tích

| Cột | Dùng để | Gồm |
|---|---|---|
| `valid_km` (Thành tích hợp lệ) | **Xếp hạng** | km đúng pace/tốc độ, upload đúng hạn, đúng môn đăng ký |
| `total_km` (Tổng thành tích) | **Tiền ủng hộ** = `total_km` × hệ số `[ung_ho]` | km đúng pace, kể cả upload muộn |

- **Chia từng 1 km** theo dữ liệu chi tiết Strava, đoạn lẻ cuối tính theo tỉ lệ. Km sai
  pace (Run 4–13 phút/km) hoặc tốc độ (Ride 10–27 km/h) **không tính** vào cả 2 cột.
  Pace làm tròn đến giây như Strava hiển thị.
- Cả hoạt động sai pace → cờ **LOẠI** (tab `Invalid_Activities`).
  Dưới km tối thiểu (Run 1 km, Ride 3 km) → LOẠI.
- Hoạt động không có dữ liệu chi tiết (máy chạy bộ, nhập tay): xét pace trung bình.
- **Nghi sai GPS** (Run nhanh hơn 2:30/km, Ride trên 60 km/h): tạm không tính, hiện ở tab
  `Manual_Review`. BTC quyết định ở tab `Duyet_Tay` (xem dưới).
- **Upload muộn**: hạn 00:00 ngày sau ngày bắt đầu (giờ VN). Muộn → tính `total_km`,
  không tính `valid_km`. Không có giờ upload (webhook lỡ) → coi là đúng hạn.
- **Trùng thiết bị** (cùng VĐV, môn, ngày, cách nhau ≤ 10 phút): `total_km` lấy bản km cao
  nhất; `valid_km` lấy bản km cao nhất trong các bản đúng hạn. Không bao giờ cộng đôi.
- Ghép VĐV **theo Strava ID**.

Mọi con số trên nằm trong file cấu hình giải, sửa được không cần sửa code.

## Cài đặt lần đầu (máy Windows của công ty)

1. Cài Python 3.12, tải repo về, chạy `scripts\cai_dat.bat`.
2. Mở `.env` và điền đủ (hướng dẫn ngay trong file). Đặt file JSON service account
   Google vào thư mục dữ liệu; chia sẻ quyền **Editor** của Google Sheet cho email
   service account.
3. **Strava API Settings** (https://www.strava.com/settings/api):
   - *Website*: địa chỉ `PUBLIC_BASE_URL` (trang giới thiệu + chính sách riêng tư).
   - *Authorization Callback Domain*: tên miền của `PUBLIC_BASE_URL` (không có `https://`).
4. Chạy `scripts\chay_trang_ket_noi.bat` và Cloudflare Tunnel trỏ vào
   `http://127.0.0.1:5000`. Hai thứ này phải **bật 24/7 suốt mùa giải** để có giờ upload.
5. Đăng ký webhook với Strava (làm 1 lần, khi trang kết nối đang chạy):

   ```
   curl -X POST https://www.strava.com/api/v3/push_subscriptions ^
     -F client_id=<STRAVA_CLIENT_ID> -F client_secret=<STRAVA_CLIENT_SECRET> ^
     -F callback_url=<PUBLIC_BASE_URL>/strava/webhook -F verify_token=<STRAVA_WEBHOOK_VERIFY_TOKEN>
   ```

6. Task Scheduler: chạy `scripts\chay_giai.bat` vài lần mỗi ngày (ví dụ 06:00, 12:00,
   22:00). Log ghi ở `logs\run_YYYYMMDD.log`.

> **Ứng dụng Strava mới** chạy ở chế độ Single Player: chỉ chủ ứng dụng kết nối được cho
> đến khi Strava duyệt hồ sơ Developer Program và nâng hạn mức VĐV.

## Tổ chức một giải

```
python -m strava_pfg tao-giai --ma 2027-tam-long --ten "PFG vận động từ tấm lòng 2027" ^
  --bat-dau "2027-03-01 05:00:00" --ket-thuc "2027-04-30 21:30:00" ^
  --vdv members_2027.xlsx --sheet <Google Sheet ID>
```

- Mốc giờ: giờ Việt Nam, tính đến giây, **gồm cả 2 mốc**. Chỉ ghi ngày thì hiểu là
  00:00:00 → 23:59:59.
- Giải sau tự kế thừa điều lệ, danh sách VĐV và Sheet của giải trước; chỉ nhập phần đổi.
- Đổi điều lệ: sửa `giai\<ma>.toml` (km tối thiểu, pace, tốc độ, ngưỡng nghi GPS,
  hệ số ủng hộ). `python -m strava_pfg xem-giai` để soát lại.
- Danh sách VĐV (`.xlsx`, tab `members_clean` hoặc tab đầu): cột `athlete_id`,
  `full_name`, `gender` (Nam/Nữ), `sport` (Chạy bộ/Đạp xe), `strava_name`.
- Giải mới **ghi đè** dữ liệu trên Sheet; giải cũ vẫn còn trong DB.

## Các lệnh

| Lệnh | Việc |
|---|---|
| `python -m strava_pfg tao-giai ...` | Tạo giải mới, đặt làm giải hiện tại |
| `python -m strava_pfg xem-giai` | In tóm tắt giải hiện tại |
| `python -m strava_pfg nang-cap-db` | Tạo/nâng cấp `activities.db` (tự sao lưu vào `backups\`) |
| `python -m strava_pfg kiem-tra-vdv` | VĐV chưa kết nối, thiếu quyền, trùng danh sách |
| `python -m strava_pfg collect` | Lấy hoạt động từ Strava vào DB |
| `python -m strava_pfg upload [--excel file.xlsx]` | Tính BXH, ghi Google Sheet (hoặc xuất Excel xem thử) |
| `python -m strava_pfg run` | `collect` + `upload`, ghi log (Task Scheduler) |
| `python -m strava_pfg auth-server` | Trang web kết nối + webhook |

## Duyệt tay (tab `Duyet_Tay` trên Sheet)

BTC xem tab `Manual_Review`, rồi ghi vào `Duyet_Tay` mỗi hoạt động một dòng:

| activity_id | quyet_dinh | km_chap_nhan | nguoi_duyet | ghi_chu |
|---|---|---|---|---|
| 1234567890 | CHAP_NHAN | 1.0 | Tên BTC | Đã xem bản đồ |

`quyet_dinh` là `CHAP_NHAN` hoặc `LOAI`. Km chấp nhận không vượt số km đang nghi.
Hệ thống chỉ đọc tab này, không bao giờ ghi đè; kết quả có hiệu lực ở lần chạy sau.

## Trang web kết nối

`/` giới thiệu + ô đồng ý hiển thị trên BXH + nút *Connect with Strava*; `/privacy`
chính sách quyền riêng tư (Việt + Anh); `/admin` (mật khẩu `ADMIN_PASSWORD`) xem VĐV đã
kết nối và sự kiện webhook. VĐV bỏ tick quyền xem hoạt động "Chỉ mình tôi" sẽ được báo
kết nối lại. VĐV ngắt kết nối trên Strava → token tự bị xoá.

## Bảo mật

Repo công khai: **không** đưa `.env`, file service account, `*.db`, danh sách VĐV
(`*.xlsx`) lên GitHub (đã chặn trong `.gitignore`). Token VĐV nằm trong `activities.db`.

## Kiểm thử

```
pip install -r requirements-dev.txt
python -m pytest
```

Toàn bộ test chạy với dữ liệu giả, không gọi mạng.
