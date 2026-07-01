# Excel 模板与系统字段映射

## 1. 原始样本送样 — `华大送样表格-模板.xlsx`

- **工作表**：`送样表格`
- **表头行**：第 4 行（前 3 行为送样单位等元信息）
- **数据行**：第 5 行起，跳过空行与“注：”行

| Excel 列名 | 系统字段 `samples.*` | 必填 | 说明 |
|------------|----------------------|------|------|
| 客户样本名称 | `sample_name` | 是 | 项目内展示名，关联键之一 |
| 单次序号 | `batch_seq` | 否 | |
| 采集时间 | `collected_at` | 否 | |
| 体积 | `volume` | 否 | |
| 样本容器类型 | `container_type` | 否 | |
| 样本容器规格 | `container_spec` | 否 | |
| 载液 | `preservative` | 否 | |
| 测序类型 | `seq_type_planned` | 否 | |
| 样本存储条件 | `storage_condition` | 否 | |
| 样本类型 | `sample_type` | 否 | |
| 物种来源 | `species` | 否 | |
| 采样地区 | `region` | 否 | |
| 生境 | `habitat` | 否 | |
| 备注 | `notes` | 否 | |

导入类型：`sample`（直接新建样本，`status=registered`）。

---

## 2. 核酸送样 — `华大送样表格-模板（核酸）.xlsx`

- **工作表**：`核酸送样表格`
- **表头行**：第 4 行

在样本表字段基础上增加：

| Excel 列名 | 系统字段 | 说明 |
|------------|----------|------|
| 浓度(ng/ul) | `extractions.concentration_ng_ul` | 送样前已有浓度时写入 |
| A280/A260 | `extractions.a280_a260` | |
| A260/A230 | `extractions.a260_a230` | |
| 完整性(RIN) | `extractions.rin` | |

关联：若 `客户样本名称` 已存在则更新并标记 `status=nucleic_submitted`，否则新建样本。

---

## 3. 提取质检 — `SPRT*-提取质检-*.xlsx`

- **工作表**：通常为 `样本编号`（首行即表头）
- **表头行**：第 1 行

| Excel 列名 | 系统字段 `extractions.*` | 关联 |
|------------|--------------------------|------|
| 样本编号 | → `samples.sample_code` | **主关联键**（如 T2602704460） |
| 客户样本名称 | → `samples.sample_name` | 备用：名称 + 项目 |
| 衍生物编号 | `derivative_code` | 提取物业务编号（如 RT2602704460-1） |
| 浓度(ng/μL) | `concentration_ng_ul` | |
| 体积(μL) | `volume_ul` | |
| 总量(μg) | `total_ug` | |
| RIN/RQN | `rin` | |
| 28S/18S | `ratio_28s_18s` | |
| 核酸洗脱液 | `elution_buffer` | |
| 结果说明 | `result_note` | |
| 提取异常类型 | `extraction_error` | |
| 检测异常类型 | `qc_error` | |

导入后样本 `status=extracted`。

---

## 4. 测序交付 — `测序数据-*.xlsx`

- **工作表**：`测序数据`
- **表头行**：第 1 行

核心关联与存储：

| Excel 列名 | 系统字段 | 关联 |
|------------|----------|------|
| 样品名称 | `sequencing_runs.sample_name` | **关联 samples.sample_name** |
| 生产样品编号 | `production_sample_id` | 外部 ID（如 D2603372056） |
| 文库号 | `library_code` | 关联 libraries（后续扩展） |
| 子文库号 | `sublibrary_code` | |
| Barcode号 | `barcode` | |
| 数据文件名称 | `data_file_name` | FASTQ 前缀等 |
| 任务单号 | `task_order_no` | |
| 项目编号 | → `projects.code` | |
| 项目名称 | → `projects.name` | |
| 状态 | `delivery_status` | 已交付/终止等 |
| 测序平台 / Lane / 芯片号 等 | 对应 QC 字段 | 见 `sequencing_runs` 模型 |

仅导入 `状态=已交付` 且 `数据文件名称` 非空的行（可配置）。

---

## 自动关联优先级

1. **提取导入**：`样本编号` → `samples.sample_code`；否则 `客户样本名称` + `project_id`
2. **测序导入**：`样品名称` + `project_id`；若有文库则 `文库号` 或 `样品名称`+`Barcode号`
3. **失败行**：校验阶段标记 `link_error`，不写入（或 `ignore_errors=true` 时跳过）
