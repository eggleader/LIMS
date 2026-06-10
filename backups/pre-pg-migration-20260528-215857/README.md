# 实验室数据平台 · BRMS / ZBLIMS / DCSLIMS

## 访问

**http://172.24.195.66:8000/** · 登录 `guojindan` / `guojindan`

## 三模块

| 模块 | 数据 | 模板 | 关联键 |
|------|------|------|--------|
| **BRMS** | 样本主数据 | `华大送样表格-模板.xlsx` / `华大送样表格-模板（核酸）.xlsx` | `sample_name` **全局唯一** |
| **ZBLIMS** | 提取质检（一对多） | `SPRT*-提取质检-*.xlsx` | `客户样本名称` → BRMS |
| **DCSLIMS** | 测序交付（一对多/加测） | `测序数据-*.xlsx` | `样品名称` → BRMS |

设计说明见 [docs/BRMS-ZBLIMS-DCSLIMS-design.md](docs/BRMS-ZBLIMS-DCSLIMS-design.md) · 技术架构见 [docs/技术架构.md](docs/技术架构.md)

## 样本枢纽

顶部输入 **样本名称** → 查看 BRMS + 全部 ZBLIMS 提取 + 全部 DCSLIMS 测序，并可在侧栏切换模块。

## DCSLIMS 加测去重

每条测序行唯一键 `run_uid`：优先 `生产样品编号`，否则 `任务单号|数据文件|文库号|Barcode`。

## 启动

```bash
cd /data/LIMS/backend && pip install -r requirements.txt
PYTHONPATH=. uvicorn app.main:app --host 0.0.0.0 --port 8000
```
