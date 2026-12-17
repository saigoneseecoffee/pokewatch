#!/data/data/com.termux/files/usr/bin/bash
# Cài PokéWatch (Target) trên tablet Android bằng Termux. Chạy lại lúc nào cũng được.
set -e
echo "== Cài Python & git…"
pkg update -y >/dev/null
pkg install -y python git >/dev/null
pip install -q requests pyyaml

echo "== Tải code…"
if [ -d ~/pokewatch/.git ]; then git -C ~/pokewatch pull -q; else git clone -q https://github.com/saigoneseecoffee/pokewatch ~/pokewatch; fi
cd ~/pokewatch

if [ ! -s .env ]; then
  echo
  read -r -p "Dán link Discord webhook rồi bấm Enter: " W < /dev/tty
  echo "DISCORD_WEBHOOK=$W" > .env
fi

echo "== Cho tự chạy khi bật máy (cần app Termux:Boot)…"
mkdir -p ~/.termux/boot
cp termux/boot.sh ~/.termux/boot/pokewatch.sh
chmod +x ~/.termux/boot/pokewatch.sh termux/*.sh

echo "== Chạy thử — xem Discord…"
python pokewatch.py --only target --state state_target.json --test || true

bash ~/.termux/boot/pokewatch.sh
echo
echo "✅ Xong. PokéWatch đang chạy nền, 15–25 phút kiểm tra Target 1 lần."
echo "   Xem log: tail -f ~/pokewatch/target.log"
