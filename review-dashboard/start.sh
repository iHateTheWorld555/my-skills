#!/usr/bin/env bash
# 启动 review 看板。用法：./start.sh [端口]
# 停服务：kill -15 $(cat board.pid)   —— 不要用 pkill -f，会连带杀掉自己
set -euo pipefail

cd "$(dirname "$0")"
PORT="${1:-8000}"
LOG=board.log
PIDFILE=board.pid

if ss -tln | grep -q ":${PORT} "; then
  echo "端口 ${PORT} 已被占用："
  ss -tlnp | grep ":${PORT} " || true
  exit 1
fi

if [[ -f "$PIDFILE" ]] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
  echo "看板已在运行，pid $(cat "$PIDFILE")。先 kill -15 $(cat "$PIDFILE") 再启动。"
  exit 1
fi

setsid nohup .venv/bin/python -m review_dashboard.app --port "$PORT" \
  >> "$LOG" 2>&1 < /dev/null &
echo $! > "$PIDFILE"
sleep 2

if ! kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
  echo "启动失败，日志尾部："
  tail -20 "$LOG"
  rm -f "$PIDFILE"
  exit 1
fi

echo "已启动，pid $(cat "$PIDFILE")，端口 ${PORT}"
echo "日志：$LOG"
echo "停止：kill -15 $(cat "$PIDFILE")"
