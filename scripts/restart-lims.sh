#!/usr/bin/env bash
# 一键重启 LIMS 网站（systemd user 服务，端口 8000）
set -euo pipefail

SERVICE="lims-platform.service"
URL="http://127.0.0.1:8000/health"

echo "正在重启 ${SERVICE} ..."
systemctl --user restart "${SERVICE}"

for i in 1 2 3 4 5; do
  sleep 1
  if systemctl --user is-active --quiet "${SERVICE}"; then
    code=$(curl -s -o /dev/null -w "%{http_code}" "${URL}" || echo "000")
    if [[ "${code}" == "200" ]]; then
      echo "✓ 服务已启动，健康检查通过 (HTTP ${code})"
      echo "  访问: http://172.24.195.66:8000/"
      exit 0
    fi
  fi
done

echo "✗ 重启后健康检查未通过，请查看日志:"
echo "  tail -50 /data/LIMS/backend/logs/uvicorn.log"
systemctl --user status "${SERVICE}" --no-pager || true
exit 1
