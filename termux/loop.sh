#!/data/data/com.termux/files/usr/bin/bash
# Vòng lặp: lấy config mới từ GitHub → kiểm tra Target → nghỉ 15–25 phút.
cd ~/pokewatch || exit 1
while true; do
  git pull -q 2>/dev/null || true
  echo "--- $(date '+%F %T')"
  python pokewatch.py --only target --state state_target.json
  # log không phình quá 1 MB
  [ "$(wc -c < target.log 2>/dev/null || echo 0)" -gt 1000000 ] && tail -n 2000 target.log > target.log.tmp && mv target.log.tmp target.log
  sleep $(( 900 + RANDOM % 600 ))
done
