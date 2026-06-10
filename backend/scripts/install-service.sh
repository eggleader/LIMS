#!/usr/bin/env bash
# 安装为当前用户的 systemd 常驻服务（开机/掉线自动重启）
set -euo pipefail

UNIT_NAME="lims-platform.service"
SRC="/data/LIMS/backend/scripts/${UNIT_NAME}"
DEST="${HOME}/.config/systemd/user/${UNIT_NAME}"

chmod +x /data/LIMS/backend/scripts/run-server.sh
mkdir -p "${HOME}/.config/systemd/user" /data/LIMS/backend/logs

cp "${SRC}" "${DEST}"
systemctl --user daemon-reload
systemctl --user enable "${UNIT_NAME}"
systemctl --user restart "${UNIT_NAME}"

# 允许用户未登录时服务仍运行（需 sudo 一次）
if command -v loginctl >/dev/null 2>&1; then
  if loginctl show-user "$(whoami)" -p Linger 2>/dev/null | grep -q 'no'; then
    echo "正在启用 linger（注销后服务仍运行）..."
    sudo loginctl enable-linger "$(whoami)" || true
  fi
fi

sleep 2
systemctl --user status "${UNIT_NAME}" --no-pager || true
curl -sf "http://127.0.0.1:8000/health" && echo "" && echo "OK: http://127.0.0.1:8000/"
