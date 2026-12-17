#!/data/data/com.termux/files/usr/bin/bash
# Termux:Boot chạy file này khi tablet khởi động.
termux-wake-lock
if pgrep -f "pokewatch/termux/loop.sh" >/dev/null; then exit 0; fi
nohup bash ~/pokewatch/termux/loop.sh >> ~/pokewatch/target.log 2>&1 &
