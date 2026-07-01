# 实验室数据平台：BRMS / ZBLIMS / DCSLIMS 设计方案

## 1. 模块划分

| 模块 | 全称 | 职责 | 模板文件 |
|------|------|------|----------|
| **BRMS** | Biological Resource & Sample Registry | 样本主数据（唯一样本名称） | `华大送样表格-模板.xlsx`（非核酸）<br>`华大送样表格-模板（核酸）.xlsx`（核酸） |
| **ZBLIMS** | 核酸提取质检 LIMS | 提取实验记录（一对多） | `SPRT*-提取质检-*.xlsx` |
| **DCSLIMS** | 测序交付 LIMS | 测序运行记录（一对多，含加测） | `测序数据-*.xlsx` |

**关联键**：ZBLIMS、DCSLIMS 均通过 **`客户样本名称` / `样品名称`** 与 BRMS 的 **`sample_name`** 关联。

## 2. BRMS 样本主数据

### 2.1 唯一性

- `brms_samples.sample_name`：**全局唯一**（UNIQUE 约束）
- 导入时自动识别核酸 / 非核酸模板，**列名对齐到同一套 BRMS 字段**

### 2.2 自动识别规则

| 检测条件 | `sample_kind` |
|----------|---------------|
| 工作表含 `核酸送样表格` 或文件名含「核酸」 | `nucleic` |
| 工作表含 `送样表格` | `raw` |

### 2.3 统一列映射（华大送样表）

`客户样本名称` → `sample_name`（唯一键）  
其余：采集时间、体积、容器、载液、测序类型、物种、地区、生境、浓度、RIN 等 → 同名 BRMS 字段。

## 3. ZBLIMS 提取质检

- 表：`zblims_extractions`
- **一对多**：同一样本可有多条提取记录（多轮提取/质检）
- 关联：`customer_sample_name` → 查找 `brms_samples.sample_name`
- **行级唯一键**：`derivative_code`（衍生物编号，如 `RT2602704460-1`）
- 未匹配 BRMS 时：`link_status=pending`，不阻断其他行导入（可选 `ignore_errors`）

## 4. DCSLIMS 测序交付

- 表：`dcslims_sequencing_runs`
- **一对多**：同一样品名称可有多条测序记录（加测、重复下单）
- 关联：`sample_name`（样品名称）→ `brms_samples.sample_name`
- **行级唯一键**：`run_uid`，避免加测冲突：
  - 优先：`生产样品编号`（如 `D2603372056`）→ `DCS:D2603372056`
  - 否则：`DCS:{任务单号}|{数据文件名称}|{文库号}|{Barcode号}`
- 冗余字段：`run_index`（该样本下第几次测序）、`is_retest`（加测状态非「不需加测」）

## 5. 样本枢纽（按名称切换）

`GET /api/hub/samples/by-name/{sample_name}` 返回：

- BRMS 样本详情
- ZBLIMS 提取列表（0..n）
- DCSLIMS 测序列表（0..n）

前端：顶部 **样本名称搜索** → 一键在 BRMS / ZBLIMS / DCSLIMS 视图间切换同一标本。

## 6. 导入 API

| 模块 | 读取预览 | 确认导入 |
|------|----------|----------|
| BRMS | `POST /api/brms/excel/read` | `POST /api/brms/import` |
| ZBLIMS | `POST /api/zblims/excel/read` | `POST /api/zblims/import` |
| DCSLIMS | `POST /api/dcslims/excel/read` | `POST /api/dcslims/import` |

`import_logs.module` ∈ {`BRMS`, `ZBLIMS`, `DCSLIMS`}
