# Chạy phần Target trên tablet Android

Target chặn máy chủ GitHub nhưng không chặn mạng nhà/tiệm, nên phần Target chạy trên tablet.

## Cài (1 lần, ~10 phút)

1. Trên tablet, mở trình duyệt → vào **f-droid.org** → tải và cài **F-Droid** (cho phép "cài từ nguồn không xác định" khi nó hỏi).
2. Trong F-Droid, tìm và cài **Termux** và **Termux:Boot**.
3. Mở **Termux:Boot** một lần (để Android cho nó chạy khi khởi động), rồi đóng.
4. Mở **Termux**, dán dòng này rồi bấm Enter:

   ```
   curl -sL https://raw.githubusercontent.com/saigoneseecoffee/pokewatch/main/termux/setup.sh | bash
   ```
5. Khi nó hỏi, dán link Discord webhook. Discord sẽ nhận tin "chạy thử (target, chạy trên tablet)".

## Để tablet chạy ổn

- Cắm sạc, bật Wi-Fi, để ở tiệm.
- **Settings → Apps → Termux → Battery → Unrestricted** (hoặc "Don't optimize"). Làm y vậy cho **Termux:Boot**.
- Không vuốt tắt Termux trong danh sách app gần đây. Thông báo "Termux — wake lock held" phải luôn hiện.

## Lệnh hay dùng (gõ trong Termux)

- Xem log: `tail -f ~/pokewatch/target.log`
- Chạy thử lại: `cd ~/pokewatch && python pokewatch.py --only target --state state_target.json --test`
- Khởi động lại: `pkill -f termux/loop.sh; bash ~/.termux/boot/pokewatch.sh`

Sửa `config.yaml` trên GitHub là tablet tự lấy bản mới ở lượt kiểm tra kế tiếp.
