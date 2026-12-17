# PokéWatch

Bot báo hàng Pokémon TCG (ETB, Booster, UPC, Bundle) quanh **South Shore + Quincy** về Discord.
Chỉ **báo** để mình tự đi xếp hàng mua — không mua tự động.

Chạy bằng GitHub Actions mỗi ~15 phút, miễn phí.

## Nguồn

| Nguồn | Cách kiểm tra | Độ tin cậy |
|---|---|---|
| **Best Buy** | API chính thức (cần key miễn phí) | Cao |
| **Target** | Chạy trên tablet Android ở tiệm (GitHub bị Target chặn) — xem `termux/README.md` | Trung bình |
| **Walmart / Costco / CVS / Pokémon Center** | Dán link sản phẩm cụ thể vào `config.yaml` → `pages` | Thấp — các trang này hay chặn bot |
| **Tin drop / drawing** | RSS: TCG Drop Radar, PokeBeach, Reddit r/boston, r/PokemonTCG | Cao |

CVS và Costco không có cách xem tồn kho tại cửa hàng tự động — dựa vào tin drop và hỏi lịch vendor.

## Cài đặt (5 phút, làm trên iPhone được)

1. **Discord webhook** — Tạo server Discord riêng (hoặc 1 kênh) → bấm giữ kênh → *Edit Channel* → *Integrations* → *Webhooks* → *New Webhook* → *Copy Webhook URL*.
2. **Lưu vào GitHub** — Repo này → *Settings* → *Secrets and variables* → *Actions* → *New repository secret*:
   - Tên `DISCORD_WEBHOOK`, giá trị là link vừa copy.
3. **(Tuỳ chọn) Best Buy** — Đăng ký key miễn phí ở https://developer.bestbuy.com → thêm secret `BESTBUY_API_KEY`.
4. **Chạy thử** — Tab *Actions* → *PokeWatch* → *Run workflow* (để tick "test") → Discord sẽ nhận báo cáo nguồn nào chạy được, nguồn nào bị chặn.
5. Xong. Bot tự chạy mỗi 15 phút.

## Điều chỉnh

Sửa `config.yaml` ngay trên GitHub:
- `area.towns` — thêm/bớt thị trấn.
- `products.include` / `exclude` — loại sản phẩm muốn săn.
- `sources.pages.items` — dán link sản phẩm Walmart/Costco/CVS muốn canh.
- `discord.ping_everyone_for_instore` — `true` để điện thoại reo khi có hàng tại cửa hàng.

Nếu một nguồn lỗi liên tục ~2 tiếng, bot gửi 1 cảnh báo lên Discord (và báo lại khi chạy được).

## Mẹo

- Trong Discord, đặt thông báo kênh PokéWatch là **All Messages** để không lỡ tin.
- Các server restock miễn phí có kênh *Announcement* → bấm **Follow** để kéo tin của họ vào chính server của mình, gom chung một chỗ.
- Hỏi nhân viên Target/Walmart ngày vendor thẻ bài ghé — vẫn là cách chính xác nhất.
