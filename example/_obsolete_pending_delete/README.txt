待确认删除的 example 文件（2026-08-04 移入）
========================================
判定依据：代码/文档中无运行时引用，或仅为一次性校对备份/说明。

已移入：
1. all_metadata_20260728.xlsx
   - 全库无引用；非导入模板，与 BRMS/ZBLIMS/DCSLIMS/LABEXP 下载路径无关。

2. 测序数据-20260512-W260413011.xlsx
   - 旧版 DCS 样例；系统下载与列探测优先使用
     backend/app/static/templates/DCSLIMS-测序数据-模板.xlsx，
     回退样例为同目录 DCSLIMS-测序数据-20260428-W260330025-厦大.xlsx。

3. 病原实验管理-备份-20260701-182736.xlsx
   - 2026-07-01 校对前原件备份；内容与
     static/templates/病原实验管理-模板.xlsx 字节级相同。

4. 病原实验管理-导入说明.txt
   - 一次性导入校对说明，仅描述上述备份与清洗步骤；运行时不读取。

仍保留在 example/（有回退路径或现行样例）：
- 华大送样表格-模板.xlsx / 华大送样表格-模板（核酸）.xlsx
- SPRT260427005-提取质检-蚊48.xlsx
- DCSLIMS-测序数据-20260428-W260330025-厦大.xlsx
- 病原实验管理.xlsx（清洗后可导入样例）

确认无误后可删除本目录：
  rm -rf /data/LIMS/example/_obsolete_pending_delete
