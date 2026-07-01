# LIMS 更新前备份

- 备份时间：2026-07-01
- 触发原因：用户准备新一轮功能修改
- 恢复代码：将 `backend/app`、`docs`、`scripts` 等目录 rsync 回 `/data/LIMS/` 对应位置
- 恢复数据库：`pg_restore -h 127.0.0.1 -U lims -d lims --clean --if-exists lims_postgres.dump`
- 恢复后重启：`/data/LIMS/scripts/restart-lims.sh`
