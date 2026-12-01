#!/usr/bin/env bash
# 只给一个数据文件就能起看板。用法：./quickstart.sh <data.json|data.jsonl> [端口]
# JSON 数组和 JSONL（每行一条）都支持；不需要写 YAML。
set -euo pipefail

cd "$(dirname "$0")"
DATA="${1:?用法: ./quickstart.sh <data.json|data.jsonl> [端口]}"
PORT="${2:-8000}"
PIDFILE="board.pid"

if [[ ! -f "$DATA" ]]; then
  echo "数据文件不存在：$DATA"
  exit 1
fi

if [[ ! -x .venv/bin/python ]]; then
  echo "缺少运行环境，先在项目目录执行：uv sync"
  exit 1
fi

if ss -tln | grep -q ":${PORT} "; then
  echo "端口 ${PORT} 已被占用："
  ss -tlnp | grep ":${PORT} " || true
  exit 1
fi

if [[ -f "$PIDFILE" ]] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
  echo "看板已在运行，pid $(cat "$PIDFILE")。先 kill -15 $(cat "$PIDFILE") 再启动。"
  exit 1
fi

setsid nohup .venv/bin/python -m review_dashboard.app --port "$PORT" --data "$DATA" \
  >> board.log 2>&1 < /dev/null &
echo $! > "$PIDFILE"
sleep 2

if ! kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
  echo "启动失败，日志尾部："
  tail -20 board.log
  rm -f "$PIDFILE"
  exit 1
fi

echo "已启动，pid $(cat "$PIDFILE")，端口 ${PORT}"
echo "数据：$DATA"
echo "打开：http://<主机IP>:${PORT}"
echo "停止：kill -15 $(cat "$PIDFILE")"
