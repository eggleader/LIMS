#!/usr/bin/env bash
# Configure auditd to log unlink/rmdir under /data/LIMS/backend/app
# Requires root: sudo bash /data/LIMS/scripts/setup-auditd-lims.sh
set -euo pipefail

RULES_SRC="/data/LIMS/scripts/audit-lims-app.rules"
RULES_DST="/etc/audit/rules.d/lims-app-delete.rules"

if [[ "${EUID}" -ne 0 ]]; then
  echo "请使用 root 运行: sudo bash $0" >&2
  exit 1
fi

if ! command -v auditctl >/dev/null 2>&1; then
  apt-get update -qq
  apt-get install -y auditd audispd-plugins
fi

cp "${RULES_SRC}" "${RULES_DST}"
chmod 640 "${RULES_DST}"

# Reload rules (merge with existing policy)
augenrules --load 2>/dev/null || true
auditctl -R "${RULES_DST}" 2>/dev/null || auditctl -w /data/LIMS/backend/app -p wa -k lims_app_delete

systemctl enable auditd
systemctl restart auditd

echo "auditd 已配置。查看删除事件:"
echo "  sudo ausearch -k lims_app_delete -ts today"
echo "  sudo tail -f /var/log/audit/audit.log | grep lims_app_delete"
