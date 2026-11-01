#!/bin/zsh
# 双击运行：启动本地服务并自动打开浏览器
cd "$(dirname "$0")" || exit 1

if lsof -nP -iTCP:8787 -sTCP:LISTEN >/dev/null 2>&1; then
  echo "服务已在运行，直接打开页面"
  open "http://127.0.0.1:8787"
  exit 0
fi

exec /usr/bin/python3 scripts/wbclean.py serve
