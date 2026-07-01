/** 三模块列表：动态列、筛选、导出 */
window.RecordTable = (function () {
  const dtFmt = (v) => (v ? String(v).replace('T', ' ').slice(0, 19) : '—');
  const dateFmt = (v) => (v ? String(v).replace('T', ' ').slice(0, 10) : '—');

  const HIDDEN_BRMS_EXCEL = new Set(['单次序号', '序号']);
  const SKIP_ZBLIMS_EXCEL = new Set(['衍生物编号', '样本编号']);
  const SKIP_DCS_EXCEL = new Set(['样品名称', '生产样品编号', '生产样本编号', '状态']);

  function cellValue(row, prop) {
    if (!row || !prop) return '';
    if (prop.startsWith('excel:')) {
      const key = prop.slice(6);
      const excel = row.excel_fields || {};
      const v = excel[key];
      return v == null ? '' : v;
    }
    const v = row[prop];
    if (v == null) return '';
    if (typeof v === 'boolean') return v ? '是' : '否';
    return v;
  }

  function cellDisplay(row, col) {
    if (col.fmt) return col.fmt(cellValue(row, col.prop), row);
    const v = cellValue(row, col.prop);
    return v === '' ? '—' : String(v);
  }

  function isNameColumn(module, prop) {
    if (prop === 'sample_name' || prop === 'customer_sample_name') return true;
    if (module === 'brms' && prop === 'excel:客户样本名称') return true;
    if (module === 'zblims' && prop === 'excel:客户样本名称') return true;
    if (module === 'labexp' && prop === 'excel:客户样本名') return true;
    if (module === 'dcslims' && (prop === 'excel:样品名称' || prop === 'excel:样品名称 ')) return true;
    return false;
  }

  /** 按行内 excel_fields 键出现顺序收集（不排序） */
  function collectExcelKeys(items, hidden) {
    const hide = hidden || new Set();
    const order = [];
    const seen = new Set();
    for (const row of items || []) {
      const ex = row.excel_fields || {};
      for (const k of Object.keys(ex)) {
        const ks = String(k).trim();
        if (!ks || hide.has(ks) || seen.has(ks)) continue;
        seen.add(ks);
        order.push(ks);
      }
    }
    return order;
  }

  function resolveExcelKeys(items, excelKeys, hidden) {
    if (excelKeys?.length) {
      return excelKeys.filter((k) => k && !hidden.has(String(k).trim()));
    }
    return collectExcelKeys(items, hidden);
  }

  function excelCols(keys) {
    return keys.map((k) => ({
      prop: `excel:${k}`,
      label: k,
      minWidth: Math.max(90, k.length * 12),
      showOverflowTooltip: true,
    }));
  }

  const TAIL_META = [
    { prop: 'project_name', label: '归属项目', width: 110 },
    { prop: 'submitted_at', label: '送样时间', width: 110, fmt: dateFmt },
    { prop: 'entered_at', label: '录入时间', width: 155, fmt: dtFmt },
    { prop: 'entry_mode', label: '来源', width: 100 },
    { prop: 'uploaded_by_name', label: '上传人员', width: 100 },
    { prop: 'updated_at', label: '最近修改', width: 155, fmt: dtFmt },
  ];

  const ZBLIMS_SYS_AFTER_EXCEL = [
    { prop: 'batch_no', label: '批次', width: 90 },
    { prop: 'concentration', label: '浓度', width: 80 },
    { prop: 'volume', label: '体积', width: 70 },
    { prop: 'total_ug', label: '总量', width: 70 },
    { prop: 'rin', label: 'RIN', width: 70 },
    { prop: 'ratio_28s_18s', label: '28S/18S', width: 80 },
    { prop: 'result_note', label: '结果说明', minWidth: 100 },
    { prop: 'link_status', label: '关联', width: 80 },
  ];

  const DCS_DELIVERY_STATUS_COL = {
    prop: 'delivery_status',
    label: '交付状态',
    width: 88,
    fixed: true,
  };

  const DCS_SYS_AFTER_EXCEL = [
    { prop: 'run_index', label: '#', width: 45 },
    { prop: 'data_file_name', label: '数据文件', minWidth: 140, showOverflowTooltip: true },
    { prop: 'retest_status', label: '加测状态', width: 100 },
    { prop: 'retest_sample_id', label: '加测样品编号', width: 120 },
    { prop: 'is_retest', label: '加测', width: 60, fmt: (v) => (v ? '是' : '否') },
    { prop: 'library_code', label: '文库号', width: 100 },
    { prop: 'barcode', label: 'Barcode', width: 90 },
    { prop: 'q30_percent', label: 'Q30%', width: 80 },
    { prop: 'raw_data_gb', label: '数据量', width: 80 },
    { prop: 'link_status', label: '关联', width: 80 },
    { prop: 'run_uid', label: '唯一键', minWidth: 120, showOverflowTooltip: true },
  ];

  function sysColsAfterExcel(keys, sysDefs, skipKeys) {
    const inExcel = new Set(keys);
    const skip = skipKeys || new Set();
    return sysDefs.filter((c) => !inExcel.has(c.prop) && !skip.has(c.prop));
  }

  function buildBrmsColumns(items, excelKeys) {
    const keys = resolveExcelKeys(items, excelKeys, HIDDEN_BRMS_EXCEL);
    const lead = [];
    if (keys.includes('客户样本名称')) {
      lead.push({
        prop: 'excel:客户样本名称',
        label: '客户样本名称',
        minWidth: 130,
        fixed: true,
      });
    } else {
      lead.push({ prop: 'sample_name', label: '客户样本名称', minWidth: 130, fixed: true });
    }
    lead.push({ prop: 'lifecycle_label', label: '样本状态', width: 88, fixed: true });
    const restKeys = keys.filter((k) => k !== '客户样本名称');
    return [...lead, ...excelCols(restKeys), ...TAIL_META];
  }

  function buildZblimsColumns(items, excelKeys) {
    const keys = resolveExcelKeys(items, excelKeys, SKIP_ZBLIMS_EXCEL);
    const lead = [
      { prop: 'derivative_code', label: '衍生物编号', width: 130, fixed: true },
      { prop: 'sample_code', label: '样本编号', width: 110, fixed: true },
    ];
    const excel = excelCols(keys);
    const sysAfter = sysColsAfterExcel(keys, ZBLIMS_SYS_AFTER_EXCEL, new Set(['customer_sample_name']));
    return [...lead, ...excel, ...sysAfter, ...TAIL_META];
  }

  const SKIP_LABEXP_EXCEL = new Set(['客户样本名']);

  const LABEXP_SYS_AFTER_EXCEL = [
    { prop: 'experiment_type', label: '实验内容', width: 90 },
    { prop: 'lab_code', label: '编号', width: 110 },
    { prop: 'lab_sample_name', label: '样本名', width: 110 },
    { prop: 'storage_location', label: '位置', width: 90 },
    { prop: 'topic', label: '课题', minWidth: 120, showOverflowTooltip: true },
    { prop: 'pool_type', label: '混样/单样', width: 90 },
    { prop: 'sample_source', label: '样本来源', width: 90 },
    { prop: 'sample_type', label: '样品类型', width: 90 },
    { prop: 'library_date', label: '建库日期', width: 100 },
    { prop: 'sequencing_mode', label: '测序', width: 90 },
    { prop: 'task_order', label: '单号', width: 110 },
    { prop: 'target_data_gb', label: '目标数据量', width: 100 },
    { prop: 'notes', label: '备注', minWidth: 120, showOverflowTooltip: true },
  ];

  function buildLabexpColumns(items, excelKeys) {
    const keys = resolveExcelKeys(items, excelKeys, SKIP_LABEXP_EXCEL);
    const lead = [
      { prop: 'customer_sample_name', label: '客户样本名', minWidth: 130, fixed: true },
    ];
    const excel = excelCols(keys);
    const sysAfter = sysColsAfterExcel(
      keys,
      LABEXP_SYS_AFTER_EXCEL,
      new Set(['customer_sample_name', 'project_name']),
    );
    return [...lead, ...excel, ...sysAfter, ...TAIL_META];
  }

  function buildDcslimsColumns(items, excelKeys) {
    const keys = resolveExcelKeys(items, excelKeys, SKIP_DCS_EXCEL);
    const lead = [
      { prop: 'production_sample_id', label: '生产样品编号', width: 130, fixed: true },
      { prop: 'sample_name', label: '样品名称', minWidth: 120, fixed: true },
      DCS_DELIVERY_STATUS_COL,
    ];
    const excel = excelCols(keys);
    const sysAfter = sysColsAfterExcel(
      keys,
      DCS_SYS_AFTER_EXCEL,
      new Set(['delivery_status']),
    );
    return [...lead, ...excel, ...sysAfter, ...TAIL_META];
  }

  const INTERNAL_RECORD_ID_COL = {
    prop: 'id',
    label: '内部记录 ID',
    width: 290,
    showOverflowTooltip: true,
    noFilter: true,
  };

  function prependInternalIdColumn(columns) {
    if (!columns.length || columns[0]?.prop === 'id') return columns;
    return [INTERNAL_RECORD_ID_COL, ...columns];
  }

  function buildModuleColumns(module, items, excelKeys) {
    if (module === 'brms') return buildBrmsColumns(items, excelKeys);
    if (module === 'zblims') return buildZblimsColumns(items, excelKeys);
    if (module === 'dcslims') return buildDcslimsColumns(items, excelKeys);
    if (module === 'labexp') return buildLabexpColumns(items, excelKeys);
    return [];
  }

  function facetValuesToFilters(values) {
    return (values || []).map((v) => {
      const text = v === '' || v == null ? '（空）' : String(v);
      return { text, value: text };
    });
  }

  function buildColumnFilters(rows, prop, limit = 40) {
    const counts = new Map();
    for (const row of rows) {
      const raw = cellValue(row, prop);
      const text = raw === '' ? '（空）' : String(raw);
      counts.set(text, (counts.get(text) || 0) + 1);
    }
    return [...counts.entries()]
      .sort((a, b) => b[1] - a[1])
      .slice(0, limit)
      .map(([text]) => ({ text, value: text }));
  }

  function filterMethod(value, row, prop) {
    if (value === '__loading__') return true;
    const raw = cellValue(row, prop);
    const text = raw === '' ? '（空）' : String(raw);
    return text === value;
  }

  return {
    dtFmt,
    dateFmt,
    cellValue,
    cellDisplay,
    isNameColumn,
    buildModuleColumns,
    prependInternalIdColumn,
    INTERNAL_RECORD_ID_COL,
    facetValuesToFilters,
    buildColumnFilters,
    filterMethod,
    HIDDEN_BRMS_EXCEL,
  };
})();
