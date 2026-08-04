const { createApp, ref, reactive, computed, onMounted, watch, nextTick } = Vue;

const MODULES = {
  hub: { title: '全球病原数据库样本管理系统', color: '#5e5ce6' },
  labexp: { title: '实验管理', color: '#9333ea', desc: '病原样本实验流程记录；客户样本名须已在 BRMS，项目名须与归属项目一致' },
  brms: { title: 'BRMS 样本登记', color: '#1a5fb4', desc: '华大送样表（核酸/非核酸），样本名称唯一；支持手动录入与批量导入后编辑确认' },
  zblims: { title: 'ZBLIMS 提取质检', color: '#e6a23c', desc: 'SPRT 提取表，按客户样本名称关联 BRMS' },
  dcslims: { title: 'DCSLIMS 测序交付', color: '#67c23a', desc: '测序数据表，含加测状态/加测样品编号；同一样品可多条测序记录' },
  conversion: { title: '文件转换', color: '#0f766e', desc: '华大送样表 → BRMS 入库表；按容器类型/规格与样本类型匹配模板后转换下载' },
};

/** 各模块模板下载（由 example/ 与官方华大表生成，见 scripts/generate_import_templates.py） */
const IMPORT_TEMPLATES = {
  brms: {
    downloads: [
      {
        label: 'BRMS模版',
        file: '华大送样表格（模版）.xlsx',
        hint: '华大送样表（含寄件人地址、体积（ul））；含一行示例，上传时自动跳过',
      },
      {
        label: '混样登记模板',
        file: '混样登记-模板.xlsx',
        hint: '每行一个原始样本；同一混样池 ID 占多行',
      },
    ],
    uploadTips: [
      '请下载「BRMS模版」填写；第 4 行为表头，第 5 行为示例（可不删），第 6 行起为真实数据。',
      '「填写说明」工作表可保留，上传时不会导入。',
      '「送样时间」逐行填写；导入前选择归属项目。',
      '库内已有同名且字段一致 → 默认跳过；有差异 → 预览中选择跳过或覆盖。',
    ],
    fields: [
      { name: '客户样本名称', required: true, note: '全局唯一；ZBLIMS/DCSLIMS 通过此名称关联' },
      { name: '送样时间', required: true, note: '每行必填；支持 2026/1/1、2026-01-01、2026年1月1日 等' },
      { name: '序号 / 单次序号', required: false, note: '华大表自带列，按模版填写' },
      { name: '样本类型', required: true, note: 'DNA / RNA / 核酸 → 核酸；其余 → 非核酸' },
      { name: '物种来源 / 采样地区 / 生境 / 备注 等', required: false, note: '与模版列一致，建议尽量填写' },
      { name: '浓度 / RIN 等', required: false, note: '模版末几列为核酸 QC，可选' },
    ],
  },
  zblims: {
    downloads: [
      {
        label: 'ZBLIMS模版',
        file: 'SPRT-提取质检-模板.xlsx',
        hint: 'SPRT 提取质检表；含一行示例',
      },
    ],
    uploadTips: [
      '第 1 行为表头，第 2 行为示例（可不删）；「填写说明」表可保留。',
      '客户样本名称须已在 BRMS；库内按「客户样本名称 + 衍生物编号」判重。',
    ],
    fields: [
      { name: '客户样本名称', required: true, note: '须与 BRMS 一致' },
      { name: '衍生物编号', required: true, note: '与样本名称成对唯一（支持混样）' },
      { name: '样本编号', required: false, note: '如 T2602704460' },
      { name: '浓度(ng/μL) / 体积(μL) / 总量(μg) / RIN/RQN / 28S/18S 等', required: false, note: '模版含完整 QC 列' },
    ],
  },
  dcslims: {
    downloads: [
      {
        label: 'DCSLIMS模板',
        file: 'DCSLIMS-测序数据-模板.xlsx',
        hint: '测序数据表；含一行示例',
      },
    ],
    uploadTips: [
      '第 1 行为表头，第 2 行为示例（可不删）；工作表「测序数据」；「填写说明」可保留。',
      '列名与华大导出一致，请勿自行删减列。',
      '样品名称 = BRMS 客户样本名称；状态「终止」不计入生产样品统计。',
      '统计时间取表格「交付时间」；缺失或无法解析时回退为本批上传时间。',
    ],
    fields: [
      { name: '样品名称', required: true, note: '关联 BRMS' },
      { name: '生产样品编号', required: false, note: '统计去重键；同编号可多行测序' },
      { name: '交付时间', required: false, note: '首页/列表统计时间；缺失则用上传时间' },
      { name: '状态', required: false, note: '已交付 / 终止 / 进行中 / 待交付' },
      { name: '数据文件名称', required: false, note: '下机 FASTQ 前缀等' },
      { name: '文库号 / Barcode / 加测状态 / 任务单号 / Q30 等', required: false, note: '模版保留华大导出全部列' },
    ],
  },
  labexp: {
    downloads: [
      {
        label: '实验管理模板',
        file: '病原实验管理-模板.xlsx',
        hint: '病原样本实验表格；仅导入 BRMS 已有样本',
      },
    ],
    uploadTips: [
      '工作表「病原样本实验表格」；第 1 行为表头。',
      'E 列「客户样本名」须与 BRMS 样本名称完全一致。',
      'F 列「项目」须与系统归属项目名称一致。',
      '不在 BRMS 中的行会自动跳过，不入库。',
    ],
    fields: [
      { name: '客户样本名（E列）', required: true, note: '须已在 BRMS 登记' },
      { name: '项目（F列）', required: true, note: '须与系统归属项目名一致' },
      { name: '编号 / 样本名 / 课题 / 混样单样 等', required: false, note: '按模板填写，完整列存入系统' },
    ],
  },
};

function templateDownloadHref(file) {
  return '/templates/' + encodeURIComponent(file);
}

const RECORD_COLS = {
  brms: [
    { prop: 'sample_name', label: '样本名称', minWidth: 140, fixed: true },
    { prop: 'sample_kind', label: '类型', width: 72, fmt: (v) => (v === 'nucleic' ? '核酸' : '非核酸') },
    { prop: 'host_species', label: '物种', width: 100 },
    { prop: 'tissue_type', label: '组织', width: 90 },
    { prop: 'collection_date', label: '采集时间', width: 100 },
    { prop: 'volume', label: '体积', width: 70 },
    { prop: 'region', label: '地区', width: 90 },
    { prop: 'concentration', label: '浓度', width: 80 },
    { prop: 'rin', label: 'RIN', width: 70 },
    { prop: 'status', label: '状态', width: 90 },
    { prop: 'project_name', label: '归属项目', width: 110 },
    { prop: 'submitted_at', label: '送样时间', width: 110, fmt: (v) => (v ? v.replace('T', ' ').slice(0, 10) : '—') },
    { prop: 'entered_at', label: '录入时间', width: 160, fmt: (v) => (v ? v.replace('T', ' ').slice(0, 19) : '—') },
    { prop: 'source_file', label: '来源', minWidth: 120, showOverflowTooltip: true },
  ],
  zblims: [
    { prop: 'customer_sample_name', label: '客户样本名称', minWidth: 130, fixed: true },
    { prop: 'derivative_code', label: '衍生物编号', width: 130 },
    { prop: 'sample_code', label: '样本编号', width: 110 },
    { prop: 'batch_no', label: '批次', width: 90 },
    { prop: 'concentration', label: '浓度', width: 80 },
    { prop: 'volume', label: '体积', width: 70 },
    { prop: 'total_ug', label: '总量', width: 70 },
    { prop: 'rin', label: 'RIN', width: 70 },
    { prop: 'ratio_28s_18s', label: '28S/18S', width: 80 },
    { prop: 'result_note', label: '结果说明', minWidth: 100 },
    { prop: 'link_status', label: '关联', width: 80 },
    { prop: 'project_name', label: '归属项目', width: 110 },
    { prop: 'submitted_at', label: '送样时间', width: 110, fmt: (v) => (v ? v.replace('T', ' ').slice(0, 10) : '—') },
    { prop: 'entered_at', label: '录入时间', width: 160, fmt: (v) => (v ? v.replace('T', ' ').slice(0, 19) : '—') },
  ],
  dcslims: [
    { prop: 'production_sample_id', label: '生产样品编号', width: 130, fixed: true },
    { prop: 'sample_name', label: '样品名称', minWidth: 120, fixed: true },
    { prop: 'run_index', label: '#', width: 45 },
    { prop: 'data_file_name', label: '数据文件', minWidth: 140, showOverflowTooltip: true },
    { prop: 'delivery_status', label: '状态', width: 80 },
    { prop: 'retest_status', label: '加测状态', width: 100 },
    { prop: 'retest_sample_id', label: '加测样品编号', width: 120 },
    { prop: 'is_retest', label: '加测', width: 60, fmt: (v) => (v ? '是' : '否') },
    { prop: 'library_code', label: '文库号', width: 100 },
    { prop: 'barcode', label: 'Barcode', width: 90 },
    { prop: 'q30_percent', label: 'Q30%', width: 80 },
    { prop: 'raw_data_gb', label: '数据量', width: 80 },
    { prop: 'project_code', label: '项目编号', width: 100 },
    { prop: 'project_name', label: '归属项目', width: 110 },
    { prop: 'submitted_at', label: '交付时间', width: 110, fmt: (v) => (v ? v.replace('T', ' ').slice(0, 10) : '—') },
    { prop: 'entered_at', label: '录入时间', width: 160, fmt: (v) => (v ? v.replace('T', ' ').slice(0, 19) : '—') },
    { prop: 'link_status', label: '关联', width: 80 },
    { prop: 'run_uid', label: '唯一键', minWidth: 120, showOverflowTooltip: true },
  ],
  labexp: [
    { prop: 'customer_sample_name', label: '客户样本名', minWidth: 130, fixed: true },
    { prop: 'lab_code', label: '编号', width: 110 },
    { prop: 'lab_sample_name', label: '样本名', width: 110 },
    { prop: 'experiment_type', label: '实验内容', width: 90 },
    { prop: 'project_name', label: '项目', width: 130 },
    { prop: 'topic', label: '课题', minWidth: 120, showOverflowTooltip: true },
    { prop: 'pool_type', label: '混样/单样', width: 90 },
    { prop: 'sample_source', label: '样本来源', width: 90 },
    { prop: 'sample_type', label: '样品类型', width: 90 },
    { prop: 'library_date', label: '建库日期', width: 100 },
    { prop: 'sequencing_mode', label: '测序', width: 90 },
    { prop: 'task_order', label: '单号', width: 110 },
    { prop: 'target_data_gb', label: '目标数据量', width: 100 },
    { prop: 'submitted_at', label: '送样时间', width: 110, fmt: (v) => (v ? v.replace('T', ' ').slice(0, 10) : '—') },
    { prop: 'entered_at', label: '录入时间', width: 160, fmt: (v) => (v ? v.replace('T', ' ').slice(0, 19) : '—') },
    { prop: 'notes', label: '备注', minWidth: 120, showOverflowTooltip: true },
  ],
};

const ADMIN_EDIT_FIELDS = {
  brms: [
    { key: 'sample_name', label: '样本名称' },
    { key: 'sample_kind', label: '类型', type: 'select', options: [{ v: 'raw', l: '非核酸' }, { v: 'nucleic', l: '核酸' }] },
    { key: 'host_species', label: '物种' },
    { key: 'tissue_type', label: '组织' },
    { key: 'collection_date', label: '采集时间' },
    { key: 'volume', label: '体积' },
    { key: 'region', label: '地区' },
    { key: 'habitat', label: '生境' },
    { key: 'concentration', label: '浓度', type: 'number' },
    { key: 'rin', label: 'RIN', type: 'number' },
    { key: 'status', label: '状态' },
    { key: 'notes', label: '备注', type: 'textarea' },
    { key: 'project_id', label: '归属项目', type: 'project' },
    { key: 'is_mixed_pool', label: '混样池 ID', type: 'bool' },
    { key: 'exclude_from_stats', label: '不计入 BRMS 统计', type: 'bool' },
  ],
  zblims: [
    { key: 'customer_sample_name', label: '客户样本名称' },
    { key: 'derivative_code', label: '衍生物编号' },
    { key: 'sample_code', label: '样本编号' },
    { key: 'batch_no', label: '批次' },
    { key: 'concentration', label: '浓度', type: 'number' },
    { key: 'volume', label: '体积', type: 'number' },
    { key: 'total_ug', label: '总量', type: 'number' },
    { key: 'rin', label: 'RIN', type: 'number' },
    { key: 'ratio_28s_18s', label: '28S/18S', type: 'number' },
    { key: 'result_note', label: '结果说明' },
    { key: 'link_status', label: '关联', type: 'select', options: [{ v: 'linked', l: 'linked' }, { v: 'pending', l: 'pending' }] },
    { key: 'project_id', label: '归属项目', type: 'project' },
  ],
  dcslims: [
    { key: 'production_sample_id', label: '生产样品编号' },
    { key: 'sample_name', label: '样品名称' },
    { key: 'data_file_name', label: '数据文件' },
    {
      key: 'delivery_status',
      label: '交付状态',
      type: 'select',
      options: [
        { v: '已交付', l: '已交付' },
        { v: '终止', l: '终止' },
        { v: '进行中', l: '进行中' },
        { v: '待交付', l: '待交付' },
      ],
    },
    { key: 'retest_status', label: '加测状态' },
    { key: 'retest_sample_id', label: '加测样品编号' },
    { key: 'is_retest', label: '是否加测', type: 'bool' },
    { key: 'library_code', label: '文库号' },
    { key: 'q30_percent', label: 'Q30%', type: 'number' },
    { key: 'raw_data_gb', label: '数据量(GB)', type: 'number' },
    { key: 'link_status', label: '关联', type: 'select', options: [{ v: 'linked', l: 'linked' }, { v: 'pending', l: 'pending' }] },
    { key: 'project_id', label: '归属项目', type: 'project' },
  ],
  labexp: [
    { key: 'customer_sample_name', label: '客户样本名' },
    { key: 'experiment_type', label: '实验内容' },
    { key: 'lab_code', label: '编号' },
    { key: 'storage_location', label: '位置' },
    { key: 'lab_sample_name', label: '样本名' },
    { key: 'topic', label: '课题' },
    { key: 'pool_type', label: '混样/单样' },
    { key: 'sample_source', label: '样本来源' },
    { key: 'sample_type', label: '样品类型' },
    { key: 'library_date', label: '建库日期' },
    { key: 'sequencing_mode', label: '测序' },
    { key: 'task_order', label: '单号' },
    { key: 'target_data_gb', label: '目标数据量' },
    { key: 'notes', label: '备注', type: 'textarea' },
    { key: 'project_id', label: '归属项目', type: 'project' },
  ],
};

/** 表格内联可编辑列（管理员） */
const INLINE_EDIT_PROPS = {
  brms: ['sample_name', 'host_species', 'tissue_type', 'collection_date', 'volume', 'region', 'status', 'notes', 'concentration', 'rin'],
  zblims: ['customer_sample_name', 'derivative_code', 'sample_code', 'batch_no', 'concentration', 'volume', 'rin', 'result_note', 'link_status'],
  dcslims: ['sample_name', 'production_sample_id', 'data_file_name', 'delivery_status', 'retest_status', 'retest_sample_id', 'library_code', 'q30_percent', 'raw_data_gb', 'link_status'],
};

/** 批量编辑时不可改的名称字段（仅展示） */
const BATCH_NAME_KEY = {
  brms: 'sample_name',
  zblims: 'customer_sample_name',
  dcslims: 'sample_name',
};

function token() { return localStorage.getItem('lims_token') || ''; }

async function api(path, opts = {}) {
  const headers = { ...(opts.headers || {}) };
  if (token()) headers.Authorization = 'Bearer ' + token();
  if (opts.body instanceof FormData) delete headers['Content-Type'];
  else if (opts.body && typeof opts.body === 'object') {
    headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(opts.body);
  }
  const res = await fetch(path, { ...opts, headers });
  if (res.status === 401) { localStorage.clear(); location.reload(); throw new Error('请重新登录'); }
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const j = await res.json();
      const d = j.detail;
      if (typeof d === 'string') msg = d;
      else if (Array.isArray(d)) msg = d.map((x) => x.msg || x.message || JSON.stringify(x)).join('；');
      else if (d) msg = JSON.stringify(d);
      else msg = JSON.stringify(j);
    } catch (_) {}
    throw new Error(typeof msg === 'string' ? msg : '请求失败');
  }
  return res.json();
}

async function apiBlob(path, opts = {}) {
  const headers = { ...(opts.headers || {}) };
  if (token()) headers.Authorization = 'Bearer ' + token();
  if (opts.body instanceof FormData) delete headers['Content-Type'];
  else if (opts.body && typeof opts.body === 'object') {
    headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(opts.body);
  }
  const res = await fetch(path, { ...opts, headers });
  if (res.status === 401) { localStorage.clear(); location.reload(); throw new Error('请重新登录'); }
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const j = await res.json();
      if (typeof j.detail === 'string') msg = j.detail;
    } catch (_) {}
    throw new Error(msg);
  }
  return res.blob();
}

function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename || 'download.xlsx';
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

const App = {
  setup() {
    const authed = ref(!!token());
    const user = ref(JSON.parse(localStorage.getItem('lims_user') || 'null'));
    const authMode = ref('login');
    const loginForm = reactive({ username: '', password: '' });
    const registerForm = reactive({
      username: '', password: '', password_confirm: '', full_name: '', email: '',
    });
    const loginLoading = ref(false);
    const changePwdDialog = reactive({
      open: false,
      loading: false,
      form: { current_password: '', new_password: '', new_password_confirm: '' },
    });
    const page = ref('hub');
    const hubStats = ref({});
    const hubStatsMeta = ref({ years: [], recommended_year: null });
    const hubDashboardLoading = ref(false);
    let hubRefreshInFlight = null;
    let hubDashboardPending = false;
    let hubFilterDebounceTimer = null;
    const HUB_YEAR_ALL = 'all';
    const projects = ref([]);
    const hubFilter = reactive({
      project_id: null,
      period: 'year',
      year: HUB_YEAR_ALL,
      month: new Date().getMonth() + 1,
    });
    const modFilter = reactive({
      project_id: null,
      year: HUB_YEAR_ALL,
    });
    const analytics = ref(null);
    const importProject = reactive({ project_id: null, project_name: '', new_name: '' });
    const barChartRef = ref(null);
    const proportionChartRef = ref(null);
    const classChartRef = ref(null);
    const provinceChartRef = ref(null);
    const kindChartRef = ref(null);
    const seqChartRef = ref(null);
    let barChart = null;
    let proportionChart = null;
    let proportionModuleLegend = { BRMS: true, ZBLIMS: true, DCSLIMS: true };
    let classChart = null;
    let provinceChart = null;
    let kindChart = null;
    let seqChart = null;
    const hubSampleName = ref('');
    const hubData = ref(null);
    const hubLoading = ref(false);
    const nameSuggestions = ref([]);

    const uploadOpen = ref(false);
    const mod = reactive({
      loading: false,
      file: null,
      fileList: [],
      ignoreErrors: false,
      preview: null,
      previewId: null,
      commitResult: null,
      submittedAt: null,
      manualOpen: false,
      manualRow: {},
    });

    /** 文件转换工具：华大送样表 → BRMS 入库表 */
    const conv = reactive({
      mode: 'auto', // auto | manual
      file: null,
      fileList: [],
      analyzing: false,
      converting: false,
      analyze: null,
      selectedTemplate: null,
      containerType: null,
      containerSpec: null,
      sampleType: null,
      options: { container_types: [], container_specs: [], sample_types: [] },
      filteredTemplates: [],
      filterLoading: false,
      result: null,
      splitResult: null,
    });

    function resetConversion() {
      conv.file = null;
      conv.fileList = [];
      conv.analyzing = false;
      conv.converting = false;
      conv.analyze = null;
      conv.selectedTemplate = null;
      conv.filteredTemplates = [];
      conv.result = null;
      conv.splitResult = null;
    }

    function downloadBase64Xlsx(b64, filename) {
      const bin = atob(b64 || '');
      const arr = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
      downloadBlob(new Blob([arr], {
        type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      }), filename || 'BRMS入库.xlsx');
    }

    function downloadBase64Zip(b64, filename) {
      const bin = atob(b64 || '');
      const arr = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
      downloadBlob(new Blob([arr], { type: 'application/zip' }), filename || 'BRMS入库拆分.zip');
    }

    function transportEntriesFrom(obj) {
      const t = obj || {};
      const order = ['样本寄出地址', '寄件人姓名', '寄件人电话', '寄件人地址', '样本寄达区域', '快递公司', '快递单号'];
      return order.map((k) => ({ key: k, value: (t[k] == null || t[k] === '') ? '（空）' : t[k], empty: t[k] == null || t[k] === '' }));
    }

    async function loadConversionOptions() {
      try {
        conv.options = await api('/api/conversion/container-options');
      } catch (e) {
        ElementPlus.ElMessage.error(e.message || '加载容器选项失败');
      }
    }

    async function refreshManualTemplates() {
      conv.filterLoading = true;
      conv.selectedTemplate = null;
      try {
        const q = new URLSearchParams();
        if (conv.containerType) q.set('container_type', conv.containerType);
        if (conv.containerSpec) q.set('container_spec', conv.containerSpec);
        if (conv.sampleType) q.set('sample_type', conv.sampleType);
        const qs = q.toString();
        conv.filteredTemplates = await api('/api/conversion/templates' + (qs ? '?' + qs : ''));
      } catch (e) {
        ElementPlus.ElMessage.error(e.message || '筛选模板失败');
        conv.filteredTemplates = [];
      } finally {
        conv.filterLoading = false;
      }
    }

    function onConvFileChange(uploadFile) {
      const raw = (uploadFile && (uploadFile.raw || uploadFile)) || null;
      conv.file = raw instanceof File ? raw : (uploadFile?.raw || null);
      conv.analyze = null;
      conv.selectedTemplate = null;
      conv.result = null;
      conv.splitResult = null;
      // 两种模式上传后都自动识别，避免「手动模式」上传后看起来像无法识别
      if (conv.file) analyzeConversionFile();
    }

    function onConvFileRemove() {
      conv.file = null;
      conv.fileList = [];
      conv.analyze = null;
      conv.selectedTemplate = null;
      conv.result = null;
      conv.splitResult = null;
    }

    async function analyzeConversionFile() {
      if (!conv.file) {
        ElementPlus.ElMessage.warning('请先上传送样表格');
        return;
      }
      conv.analyzing = true;
      conv.selectedTemplate = null;
      conv.result = null;
      conv.splitResult = null;
      try {
        const fd = new FormData();
        fd.append('file', conv.file);
        conv.analyze = await api('/api/conversion/analyze', { method: 'POST', body: fd });
        const groups = conv.analyze.groups || [];
        const matched = conv.analyze.all_matched_templates || [];
        // 手动模式：用识别结果回填容器筛选，便于对照
        if (conv.mode === 'manual' && groups.length) {
          const g0 = groups[0];
          if (g0.container_type) conv.containerType = g0.container_type;
          if (g0.container_spec) conv.containerSpec = g0.container_spec;
          if (g0.sample_type) conv.sampleType = (g0.sample_type === 'DNA' || g0.sample_type === 'RNA') ? g0.sample_type : '组织';
          await refreshManualTemplates();
        }
        if (conv.analyze.no_template_match) {
          conv.selectedTemplate = null;
          ElementPlus.ElMessage.error(conv.analyze.contact_hint || '没有满足要求的入库模板，请联系管理员郭金旦');
        } else if (groups.length > 1 && conv.analyze.can_auto_split) {
          // 多分组：默认不单选，引导一键拆分
          conv.selectedTemplate = null;
          ElementPlus.ElMessage.success(
            `识别到 ${conv.analyze.total_rows} 行、${groups.length} 个分组，可自动拆分为 ${conv.analyze.split_group_count} 个入库表`
          );
        } else if (groups.length === 1 && (groups[0].matched_templates || []).length === 1) {
          conv.selectedTemplate = groups[0].matched_templates[0].file_name;
          ElementPlus.ElMessage.success(`识别到 ${conv.analyze.total_rows} 行，已匹配模板：${templateLabel(groups[0].matched_templates[0])}`);
        } else if (matched.length === 1) {
          conv.selectedTemplate = matched[0].file_name;
          ElementPlus.ElMessage.success(`识别到 ${conv.analyze.total_rows} 行，已匹配模板：${templateLabel(matched[0])}`);
        } else if (matched.length > 1) {
          ElementPlus.ElMessage.warning(`识别到 ${conv.analyze.total_rows} 行，有 ${matched.length} 个候选模板，请点击选择其中一个再转换`);
        } else if ((conv.analyze.warnings || []).length) {
          ElementPlus.ElMessage.warning(conv.analyze.warnings[0]);
        } else {
          ElementPlus.ElMessage.success(`识别到 ${conv.analyze.total_rows} 行`);
        }
      } catch (e) {
        conv.analyze = null;
        ElementPlus.ElMessage.error(e.message || '解析失败');
      } finally {
        conv.analyzing = false;
      }
    }

    function templateLabel(t) {
      if (!t) return '';
      const sp = t.species_name ? ` · ${t.species_name}` : '';
      return `${t.template_id} · ${t.sample_type}/${t.sample_subtype} · ${t.container_type}/${t.container_spec}${sp}`;
    }

    function selectConvTemplate(fileName) {
      conv.selectedTemplate = fileName;
    }

    async function runConversion() {
      if (!conv.file) {
        ElementPlus.ElMessage.warning('请先上传送样表格');
        return;
      }
      if (!conv.selectedTemplate) {
        if (conv.mode === 'auto' && conv.analyze?.no_template_match) {
          ElementPlus.ElMessage.error(conv.analyze.contact_hint || '没有满足要求的入库模板，请联系管理员郭金旦');
        } else if (conv.mode === 'manual' && !(conv.filteredTemplates || []).length) {
          ElementPlus.ElMessage.error('没有满足要求的入库模板，请勿强行转换，请联系管理员「郭金旦」');
        } else if (conv.analyze?.can_auto_split && (conv.analyze.groups || []).length > 1) {
          ElementPlus.ElMessage.warning('检测到多个分组，请使用「拆分转换并下载」');
        } else {
          ElementPlus.ElMessage.warning('请先确认入库模板');
        }
        return;
      }
      conv.converting = true;
      conv.result = null;
      conv.splitResult = null;
      try {
        const fd = new FormData();
        fd.append('file', conv.file);
        fd.append('template_file', conv.selectedTemplate);
        fd.append('only_matching_rows', 'true');
        const res = await api('/api/conversion/convert', { method: 'POST', body: fd });
        conv.result = res;
        downloadBase64Xlsx(res.content_base64, res.output_file || 'BRMS入库.xlsx');
        ElementPlus.ElMessage.success(`转换完成：${res.converted_rows || 0} 行，已开始下载`);
        ElementPlus.ElMessage.warning(res.guide?.upload_check_reminder || '上传此表前请务必人工检查一遍');
        if (res.guide?.need_manual_check) {
          ElementPlus.ElMessage.warning(res.guide.manual_check_hint || '部分运输信息需手动检查');
        }
      } catch (e) {
        conv.result = null;
        ElementPlus.ElMessage.error(e.message || '转换失败');
      } finally {
        conv.converting = false;
      }
    }

    async function runSplitConversion() {
      if (!conv.file) {
        ElementPlus.ElMessage.warning('请先上传送样表格');
        return;
      }
      if (conv.analyze?.no_template_match) {
        ElementPlus.ElMessage.error(conv.analyze.contact_hint || '没有满足要求的入库模板，请联系管理员郭金旦');
        return;
      }
      conv.converting = true;
      conv.result = null;
      conv.splitResult = null;
      try {
        const fd = new FormData();
        fd.append('file', conv.file);
        const res = await api('/api/conversion/convert-split', { method: 'POST', body: fd });
        conv.splitResult = res;
        if (res.zip_base64) downloadBase64Zip(res.zip_base64, res.zip_file || 'BRMS入库拆分.zip');
        ElementPlus.ElMessage.success(`拆分完成：生成 ${res.part_count} 个入库表，已下载压缩包`);
        ElementPlus.ElMessage.warning(res.upload_check_reminder || '上传此表前请务必人工检查一遍');
        if (res.need_manual_check) {
          ElementPlus.ElMessage.warning(res.manual_check_hint || '部分运输信息需手动检查');
        }
        if ((res.skipped_groups || []).length) {
          ElementPlus.ElMessage.warning(`有 ${res.skipped_groups.length} 个分组未能自动转换，请查看下方说明`);
        }
      } catch (e) {
        conv.splitResult = null;
        ElementPlus.ElMessage.error(e.message || '拆分转换失败');
      } finally {
        conv.converting = false;
      }
    }

    function onConvModeChange() {
      conv.analyze = null;
      conv.selectedTemplate = null;
      conv.result = null;
      conv.splitResult = null;
      if (conv.mode === 'manual') refreshManualTemplates();
    }

    const convTransportEntries = computed(() => transportEntriesFrom(conv.result?.guide?.transport));
    const convSplitTransportEntries = computed(() => transportEntriesFrom(conv.splitResult?.transport));
    const convCanSplit = computed(() => !!(
      conv.analyze
      && conv.analyze.can_auto_split
      && (conv.analyze.groups || []).length > 1
      && (conv.analyze.split_group_count || 0) >= 1
    ));

    const moduleRecords = ref({ brms: [], zblims: [], dcslims: [], labexp: [] });
    const recordsTotal = ref({ brms: 0, zblims: 0, dcslims: 0, labexp: 0 });
    const recordsLoading = ref(false);
    const recordsQuery = reactive({
      page: 1,
      pageSize: 50,
      sortBy: null,
      sortOrder: 'desc',
      filters: {},
    });
    const moduleExcelKeys = ref({ brms: [], zblims: [], dcslims: [], labexp: [] });
    const facetCache = reactive({});
    const editDialog = reactive({ open: false, module: '', recordId: '', form: {}, saving: false });
    const recordDetail = reactive({ open: false, module: '', row: null });
    const batchDialog = reactive({ open: false, module: '', rows: [], saving: false });
    const selectedRecords = ref([]);
    const recordsTableRef = ref(null);
    const adminInlineEdit = ref(false);
    const exportDialog = reactive({
      open: false,
      rowScope: 'all',
      selectedColProps: [],
      source: 'module',
      hubModule: null,
      exportColumns: [],
    });
    const hubSubSelection = reactive({ zblims: [], dcslims: [] });
    const hubZblimsTableRef = ref(null);
    const hubDcslimsTableRef = ref(null);

    function buildTableColumns(module, items, excelKeys) {
      const cols = RecordTable.buildModuleColumns(module, items, excelKeys);
      return showInternalRecordId.value ? RecordTable.prependInternalIdColumn(cols) : cols;
    }

    const moduleTableColumns = computed(() => {
      const m = page.value;
      if (!['brms', 'zblims', 'dcslims', 'labexp'].includes(m)) return [];
      return buildTableColumns(
        m,
        moduleRecords.value[m] || [],
        moduleExcelKeys.value[m] || [],
      );
    });

    function clearFacetCache() {
      for (const k of Object.keys(facetCache)) delete facetCache[k];
    }

    function colFiltersFor(prop) {
      const m = page.value;
      const key = `${m}:${prop}`;
      if (!(key in facetCache)) {
        const local = RecordTable.buildColumnFilters(moduleRecords.value[m] || [], prop);
        facetCache[key] = local.length
          ? local
          : [{ text: '加载中…', value: '__loading__' }];
        loadRecordFacet(m, prop);
      }
      const arr = facetCache[key];
      return arr.length ? arr : [{ text: '（空）', value: '（空）' }];
    }

    async function preloadModuleFacets(modName) {
      if (!['brms', 'zblims', 'dcslims', 'labexp'].includes(modName)) return;
      const cols = buildTableColumns(
        modName,
        moduleRecords.value[modName] || [],
        moduleExcelKeys.value[modName] || [],
      );
      await Promise.all(
        cols
          .filter((c) => !c.noFilter && c.prop !== 'id')
          .map((c) => loadRecordFacet(modName, c.prop)),
      );
    }

    function recordsListParams(modName) {
      const p = new URLSearchParams();
      p.set('page', String(recordsQuery.page));
      p.set('page_size', String(recordsQuery.pageSize));
      if (recordsQuery.sortBy) {
        p.set('sort_by', recordsQuery.sortBy);
        p.set('sort_order', recordsQuery.sortOrder || 'desc');
      }
      const sn = hubSampleName.value?.trim();
      if (sn) {
        if (modName === 'brms') p.set('q', sn);
        else p.set('sample_name', sn);
      }
      const fkeys = Object.keys(recordsQuery.filters);
      if (fkeys.length) p.set('filters', JSON.stringify(recordsQuery.filters));
      if (modFilter.project_id) p.set('project_id', modFilter.project_id);
      if (modFilter.year && modFilter.year !== HUB_YEAR_ALL) p.set('year', String(modFilter.year));
      return p;
    }

    function facetParamsFor(modName, field) {
      const p = new URLSearchParams({ field, limit: '40' });
      const sn = hubSampleName.value?.trim();
      if (sn) {
        if (modName === 'brms') p.set('q', sn);
        else p.set('sample_name', sn);
      }
      const other = { ...recordsQuery.filters };
      delete other[field];
      if (Object.keys(other).length) p.set('filters', JSON.stringify(other));
      return p;
    }

    const facetLoading = new Set();
    async function loadRecordFacet(modName, field) {
      const key = `${modName}:${field}`;
      if (facetLoading.has(key)) return;
      facetLoading.add(key);
      try {
        const data = await api(`/api/${modName}/records/facets?${facetParamsFor(modName, field)}`);
        const remote = RecordTable.facetValuesToFilters(data.values || []);
        facetCache[key] = remote.length
          ? remote
          : RecordTable.buildColumnFilters(moduleRecords.value[modName] || [], field);
      } catch (_) {
        const local = RecordTable.buildColumnFilters(moduleRecords.value[modName] || [], field);
        if (local.length) facetCache[key] = local;
      } finally {
        facetLoading.delete(key);
      }
    }

    async function loadModuleExcelColumns(modName) {
      if (!['brms', 'zblims', 'dcslims', 'labexp'].includes(modName)) return;
      try {
        const data = await api(`/api/${modName}/records/excel-columns`);
        moduleExcelKeys.value = {
          ...moduleExcelKeys.value,
          [modName]: data.columns || [],
        };
      } catch (_) {}
    }

    function resetRecordsQuery() {
      recordsQuery.page = 1;
      recordsQuery.pageSize = 50;
      recordsQuery.sortBy = null;
      recordsQuery.sortOrder = 'desc';
      recordsQuery.filters = {};
      clearFacetCache();
    }

    function remoteFilterMethod() {
      return true;
    }

    const hubZblimsColumns = computed(() =>
      buildTableColumns('zblims', hubData.value?.zblims?.items || [])
    );
    const hubDcslimsColumns = computed(() =>
      buildTableColumns('dcslims', hubData.value?.dcslims?.items || [])
    );
    function hubColFilters(columns, rows) {
      const out = {};
      for (const c of columns) {
        out[c.prop] = RecordTable.buildColumnFilters(rows, c.prop);
      }
      return out;
    }
    const hubZblimsColFilters = computed(() =>
      hubColFilters(hubZblimsColumns.value, hubData.value?.zblims?.items || [])
    );
    const hubDcslimsColFilters = computed(() =>
      hubColFilters(hubDcslimsColumns.value, hubData.value?.dcslims?.items || [])
    );

    const isGlobalDataAdmin = computed(() => !!user.value?.is_global_data_admin);
    const isAdmin = isGlobalDataAdmin;
    const showInternalRecordId = computed(() => {
      if (isGlobalDataAdmin.value) return true;
      const role = user.value?.role;
      return role === 'admin' || role === 'root';
    });
    const grantByProject = computed(() => {
      const m = {};
      for (const g of user.value?.grants || []) m[g.project_id] = g;
      return m;
    });
    function projectPerm(projectId, action) {
      if (isGlobalDataAdmin.value) return true;
      const g = grantByProject.value[projectId];
      if (!g) return false;
      if (action === 'view') return !!g.can_view;
      if (action === 'import') return !!g.can_import;
      if (action === 'edit') return !!g.can_edit;
      if (action === 'delete') return !!g.can_delete;
      return false;
    }
    function canEditRecord(row) {
      return row && projectPerm(row.project_id, 'edit');
    }
    function canDeleteRecord(row) {
      return row && projectPerm(row.project_id, 'delete');
    }
    function canShowRecordActions(row) {
      return canEditRecord(row) || canDeleteRecord(row);
    }
    const hasAnyEdit = computed(() =>
      isGlobalDataAdmin.value
      || (user.value?.grants || []).some((g) => g.can_edit || g.can_delete)
    );
    const admin = typeof createAdminState === 'function'
      ? createAdminState(api, user, projects)
      : {};
    const adminEditFields = computed(() => ADMIN_EDIT_FIELDS[editDialog.module] || []);
    const batchEditFields = computed(() => {
      const m = batchDialog.module || page.value;
      const skip = BATCH_NAME_KEY[m];
      return (ADMIN_EDIT_FIELDS[m] || []).filter((f) => f.key !== skip);
    });
    const batchNameKey = computed(() => BATCH_NAME_KEY[batchDialog.module || page.value] || 'sample_name');
    const inlineEditProps = computed(() => INLINE_EDIT_PROPS[page.value] || []);
    const selectedCount = computed(() => selectedRecords.value.length);

    const apiPrefix = computed(() => ({
      brms: '/api/brms',
      zblims: '/api/zblims',
      dcslims: '/api/dcslims',
      labexp: '/api/labexp',
    }[page.value] || ''));

    const LABEXP_PREVIEW_FIXED = ['客户样本名', '项目'];

    const previewColumns = computed(() => {
      if (!mod.preview?.columns?.length) return [];
      const cols = mod.preview.columns.filter(Boolean);
      if (page.value === 'labexp') {
        const out = [];
        for (const name of LABEXP_PREVIEW_FIXED) {
          if (!cols.includes(name)) continue;
          out.push({
            prop: name,
            label: name,
            minWidth: Math.max(100, String(name).length * 11),
            fixed: 'left',
          });
        }
        for (const name of cols) {
          if (LABEXP_PREVIEW_FIXED.includes(name) || name === '系统校验') continue;
          out.push({
            prop: name,
            label: name,
            minWidth: Math.max(90, String(name).length * 11),
          });
        }
        return out;
      }
      return cols.map((name) => ({
        prop: name, label: name, minWidth: Math.max(90, String(name).length * 11),
      }));
    });

    function classifyBrmsKind(tissueType) {
      const s = String(tissueType ?? '').trim();
      if (!s) return 'raw';
      const lower = s.toLowerCase();
      if (lower === 'dna' || lower === 'rna' || s === '核酸') return 'nucleic';
      return 'raw';
    }

    function brmsRowKind(row) {
      if (mod.preview?.meta?.per_row_sample_kind) {
        return classifyBrmsKind(row['样本类型']);
      }
      return row._sample_kind || (mod.preview?.meta?.sample_kind === 'nucleic' ? 'nucleic' : 'raw');
    }

    function importRowWillImport(row) {
      if (!row || row._selected === false) return false;
      const st = row._dup_status || 'new';
      const act = row._dup_action;
      if (st === 'new') return true;
      if (st === 'identical') return act === 'overwrite';
      if (st === 'conflict') return act === 'overwrite';
      return false;
    }
    const brmsRowWillImport = importRowWillImport;

    const previewTruncated = computed(() => !!mod.preview?.truncated);
    const importPreviewTab = ref('new');
    /** 截断预览时：界面行初始「将导入」计数，用于相对服务端全量 import_plan 做增量修正 */
    const previewBaseline = ref(null);

    function countWillImportStats(rows) {
      let will = 0;
      let willN = 0;
      let willR = 0;
      let unresolved = 0;
      for (const row of rows || []) {
        if (row._dup_status === 'conflict' && !row._dup_action) unresolved += 1;
        if (!importRowWillImport(row)) continue;
        will += 1;
        if (page.value === 'brms') {
          if (brmsRowKind(row) === 'nucleic') willN += 1;
          else willR += 1;
        }
      }
      return { will, willN, willR, unresolved, displayCount: (rows || []).length };
    }

    const liveImportPlan = computed(() => {
      if (!mod.preview?.rows?.length && !mod.preview?.duplicate_summary && !mod.preview?.import_plan) {
        return null;
      }
      const rows = mod.preview?.rows || [];
      const live = countWillImportStats(rows);
      const dup = mod.preview?.duplicate_summary || {};
      const base = mod.preview?.import_plan || {};
      // 截断时：全量 will = 服务端计划 - 界面初始量 + 界面当前量（未展示行沿用服务端勾选）
      let will = live.will;
      let willN = live.willN;
      let willR = live.willR;
      let unresolved = live.unresolved;
      const baseline = previewBaseline.value;
      if (
        mod.preview?.truncated
        && baseline
        && typeof base.will_import === 'number'
      ) {
        will = Math.max(0, (base.will_import - baseline.will) + live.will);
        if (typeof base.will_import_nucleic === 'number') {
          willN = Math.max(0, (base.will_import_nucleic - baseline.willN) + live.willN);
        }
        if (typeof base.will_import_raw === 'number') {
          willR = Math.max(0, (base.will_import_raw - baseline.willR) + live.willR);
        }
        if (typeof base.unresolved_conflict === 'number') {
          unresolved = Math.max(
            0,
            (base.unresolved_conflict - baseline.unresolved) + live.unresolved,
          );
        }
      } else if (!mod.preview?.truncated && typeof base.will_import === 'number' && !rows.length) {
        will = base.will_import;
        willN = base.will_import_nucleic ?? 0;
        willR = base.will_import_raw ?? 0;
        unresolved = base.unresolved_conflict ?? 0;
      }
      return {
        ...base,
        new: dup.new ?? base.new ?? 0,
        identical: dup.identical ?? base.identical ?? 0,
        conflict: dup.conflict ?? base.conflict ?? 0,
        total: mod.preview?.total_rows ?? dup.total ?? base.total ?? 0,
        actionable: mod.preview?.actionable_row_count ?? base.actionable ?? rows.length,
        skipped_identical_preview: mod.preview?.skipped_identical_preview ?? dup.identical ?? 0,
        will_import: will,
        will_import_nucleic: willN,
        will_import_raw: willR,
        unresolved_conflict: unresolved,
      };
    });

    const selectedPreviewCount = computed(() => liveImportPlan.value?.will_import ?? 0);

    const importDupSummary = computed(() => {
      if (!['brms', 'zblims', 'dcslims', 'labexp'].includes(page.value) || !mod.preview) return null;
      const plan = liveImportPlan.value;
      if (!plan) return null;
      return {
        new: plan.new ?? 0,
        identical: plan.skipped_identical_preview ?? plan.identical ?? 0,
        conflict: plan.conflict ?? 0,
        total: plan.total ?? 0,
        unresolved: plan.unresolved_conflict ?? 0,
      };
    });
    const brmsDupSummary = importDupSummary;

    const brmsPerRowSubmitted = computed(() => !!mod.preview?.meta?.per_row_submitted_at);

    const isMixedPoolImport = computed(
      () => page.value === 'brms'
        && (mod.preview?.module === 'MIXED' || mod.preview?.meta?.import_type === 'mixed_pool')
    );

    const brmsKindSummary = computed(() => {
      if (page.value !== 'brms' || !mod.preview) return null;
      const plan = liveImportPlan.value;
      const metaKs = mod.preview.meta?.kind_summary;
      return {
        total_rows: mod.preview.total_rows,
        skipped_identical: mod.preview.skipped_identical_preview ?? plan?.identical ?? 0,
        actionable_rows: mod.preview.actionable_row_count ?? (mod.preview.rows?.length || 0),
        new_rows: plan?.new ?? 0,
        conflict_rows: plan?.conflict ?? 0,
        nucleic_rows: metaKs?.nucleic_rows ?? 0,
        raw_rows: metaKs?.raw_rows ?? 0,
        will_import: plan?.will_import ?? 0,
        will_import_nucleic: plan?.will_import_nucleic ?? 0,
        will_import_raw: plan?.will_import_raw ?? 0,
      };
    });

    const importPreviewTabCounts = computed(() => {
      const rows = mod.preview?.rows || [];
      return {
        new: rows.filter((r) => (r._dup_status || 'new') === 'new').length,
        conflict: rows.filter((r) => r._dup_status === 'conflict').length,
      };
    });

    const importPreviewDisplayRows = computed(() => {
      const rows = mod.preview?.rows || [];
      if (page.value === 'labexp' || isMixedPoolImport.value) return rows;
      if (importPreviewTab.value === 'new') {
        return rows.filter((r) => (r._dup_status || 'new') === 'new');
      }
      if (importPreviewTab.value === 'conflict') {
        return rows.filter((r) => r._dup_status === 'conflict');
      }
      return rows;
    });

    const dupCompareDialog = reactive({ open: false, row: null });

    async function _applyLoginResponse(data) {
      localStorage.setItem('lims_token', data.access_token);
      localStorage.setItem('lims_user', JSON.stringify(data.user));
      user.value = data.user;
      authed.value = true;
      authMode.value = 'login';
      await refreshUser();
      await loadProjects();
      void refreshHubDashboard();
    }

    async function doLogin() {
      if (!loginForm.username?.trim() || !loginForm.password) {
        ElementPlus.ElMessage.warning('请输入用户名和密码');
        return;
      }
      loginLoading.value = true;
      try {
        const data = await api('/api/auth/login', {
          method: 'POST',
          body: { username: loginForm.username.trim(), password: loginForm.password },
        });
        await _applyLoginResponse(data);
        ElementPlus.ElMessage.success('登录成功');
      } catch (e) { ElementPlus.ElMessage.error(e.message); }
      finally { loginLoading.value = false; }
    }

    async function doRegister() {
      const f = registerForm;
      if (!f.username?.trim()) {
        ElementPlus.ElMessage.warning('请填写用户名');
        return;
      }
      if (!f.password || f.password.length < 6) {
        ElementPlus.ElMessage.warning('密码至少 6 位');
        return;
      }
      if (f.password !== f.password_confirm) {
        ElementPlus.ElMessage.warning('两次输入的密码不一致');
        return;
      }
      loginLoading.value = true;
      try {
        const data = await api('/api/auth/register', {
          method: 'POST',
          body: {
            username: f.username.trim(),
            password: f.password,
            password_confirm: f.password_confirm,
            full_name: f.full_name?.trim() || undefined,
            email: f.email?.trim() || undefined,
          },
        });
        await _applyLoginResponse(data);
        ElementPlus.ElMessage.success('注册成功，已自动登录');
      } catch (e) { ElementPlus.ElMessage.error(e.message); }
      finally { loginLoading.value = false; }
    }

    function openChangePassword() {
      changePwdDialog.form = {
        current_password: '', new_password: '', new_password_confirm: '',
      };
      changePwdDialog.open = true;
    }

    async function submitChangePassword() {
      const f = changePwdDialog.form;
      if (!f.current_password) {
        ElementPlus.ElMessage.warning('请输入当前密码');
        return;
      }
      if (!f.new_password || f.new_password.length < 6) {
        ElementPlus.ElMessage.warning('新密码至少 6 位');
        return;
      }
      if (f.new_password !== f.new_password_confirm) {
        ElementPlus.ElMessage.warning('两次输入的新密码不一致');
        return;
      }
      changePwdDialog.loading = true;
      try {
        await api('/api/auth/change-password', {
          method: 'POST',
          body: {
            current_password: f.current_password,
            new_password: f.new_password,
            new_password_confirm: f.new_password_confirm,
          },
        });
        ElementPlus.ElMessage.success('密码已修改，请牢记新密码');
        changePwdDialog.open = false;
      } catch (e) { ElementPlus.ElMessage.error(e.message); }
      finally { changePwdDialog.loading = false; }
    }

    function logout() { localStorage.clear(); authed.value = false; }

    async function loadProjects() {
      const data = await api('/api/projects');
      projects.value = data.items || [];
      if (!importProject.project_id && projects.value.length) {
        importProject.project_id = projects.value[0].id;
      }
    }

    async function createProject(name) {
      const p = await api('/api/projects', { method: 'POST', body: { name: name.trim() } });
      await loadProjects();
      importProject.project_id = p.id;
      return p;
    }

    function analyticsQuery() {
      const q = new URLSearchParams({ period: hubFilter.period });
      q.set('year', hubFilter.year === HUB_YEAR_ALL ? 'all' : String(hubFilter.year));
      if (hubFilter.project_id) q.set('project_id', hubFilter.project_id);
      if (hubFilter.period === 'month' && hubFilter.year !== HUB_YEAR_ALL) {
        q.set('month', String(hubFilter.month));
      }
      return q.toString();
    }

    /** 顶部统计卡片与图表共用同一套筛选参数。 */
    function hubFilterQuery(includeTime = true) {
      const q = new URLSearchParams();
      if (hubFilter.project_id) q.set('project_id', hubFilter.project_id);
      if (includeTime) {
        q.set('period', hubFilter.period);
        q.set('year', hubFilter.year === HUB_YEAR_ALL ? 'all' : String(hubFilter.year));
        if (hubFilter.period === 'month' && hubFilter.year !== HUB_YEAR_ALL) {
          q.set('month', String(hubFilter.month));
        }
      }
      const s = q.toString();
      return s ? '?' + s : '';
    }

    async function loadHubStatsMeta() {
      try {
        hubStatsMeta.value = await api('/api/hub/stats-meta' + hubFilterQuery(false));
      } catch (_) {}
    }

    async function loadHubStats() {
      hubStats.value = await api('/api/hub/stats' + hubFilterQuery(true));
    }

    function disposeCharts() {
      [barChart, proportionChart, classChart, provinceChart, kindChart, seqChart].forEach((c) => c?.dispose());
      barChart = proportionChart = classChart = provinceChart = kindChart = seqChart = null;
      proportionModuleLegend = { BRMS: true, ZBLIMS: true, DCSLIMS: true };
    }

    function buildProjectPieData(byProject, selected) {
      const keyMap = { BRMS: 'brms', ZBLIMS: 'zblims', DCSLIMS: 'dcslims' };
      return (byProject || [])
        .map((p) => {
          let value = 0;
          Object.entries(selected).forEach(([mod, on]) => {
            if (on) value += p[keyMap[mod]] || 0;
          });
          return { name: p.project_name, value, itemStyle: { color: p.color } };
        })
        .filter((d) => d.value > 0);
    }

    function projectPiePlaceholder() {
      return [{ name: '暂无', value: 1, itemStyle: { color: '#ddd' }, label: { formatter: '暂无' } }];
    }

    function bindProportionModuleLegend(chart) {
      if (!chart) return;
      chart.off('legendselectchanged');
      chart.on('legendselectchanged', (ev) => {
        proportionModuleLegend = { ...ev.selected };
        const next = buildProjectPieData(analytics.value?.by_project, proportionModuleLegend);
        chart.setOption({
          legend: { selected: { ...proportionModuleLegend } },
          series: [{ id: 'projectPie', data: next.length ? next : projectPiePlaceholder() }],
        });
      });
    }

    function chartDomReady() {
      return [barChartRef, proportionChartRef, classChartRef, provinceChartRef, kindChartRef, seqChartRef]
        .some((r) => r.value);
    }

    async function scheduleRenderCharts(attempt = 0) {
      if (page.value !== 'hub') return;
      await nextTick();
      await new Promise((r) => requestAnimationFrame(r));
      const delay = attempt === 0 ? 80 : 120;
      setTimeout(() => {
        if (page.value !== 'hub' || !analytics.value) return;
        if (!chartDomReady() && attempt < 8) {
          scheduleRenderCharts(attempt + 1);
          return;
        }
        renderCharts(attempt > 0);
      }, delay);
    }

    async function refreshHubDashboard() {
      if (page.value !== 'hub' || !authed.value) return;
      if (hubRefreshInFlight) {
        hubDashboardPending = true;
        return hubRefreshInFlight;
      }
      hubDashboardLoading.value = true;
      hubRefreshInFlight = (async () => {
        try {
          const [, , analyticsData] = await Promise.all([
            loadHubStatsMeta(),
            loadHubStats(),
            api('/api/hub/analytics?' + analyticsQuery()),
          ]);
          analytics.value = analyticsData;
          await scheduleRenderCharts();
        } catch (e) {
          ElementPlus.ElMessage.error(e.message || '首页统计加载失败');
        } finally {
          hubDashboardLoading.value = false;
          hubRefreshInFlight = null;
          if (hubDashboardPending) {
            hubDashboardPending = false;
            void refreshHubDashboard();
          }
        }
      })();
      return hubRefreshInFlight;
    }

    const analyticsYearHint = computed(() => analytics.value?.year_hint || '');
    const hubFilterAllYears = computed(() => hubFilter.year === HUB_YEAR_ALL);
    const hubAnalyticsRangeLabel = computed(() => analytics.value?.range_label || '全部年份');

    const dcsDataVolume = computed(() => hubStats.value?.dcs_data_volume || null);
    const dcsDeliveryMissingHint = computed(() => {
      const c = hubStats.value?.dcs_delivery_time;
      if (!c || !c.missing_delivery) return '';
      return (
        `DCSLIMS 有 ${c.missing_delivery.toLocaleString('zh-CN')} / ${c.total_rows.toLocaleString('zh-CN')} 条` +
        `缺少有效「交付时间」（空值或无法解析，如仅写年份），统计已回退为上传时间；有交付时间 ${c.with_delivery.toLocaleString('zh-CN')} 条。`
      );
    });

    function fmtHubNum(n) {
      if (n == null || n === '') return '—';
      const x = Number(n);
      if (Number.isNaN(x)) return String(n);
      return x.toLocaleString('zh-CN', { maximumFractionDigits: 2 });
    }

    async function loadAnalytics() {
      await refreshHubDashboard();
    }

    function renderCharts(forceReinit = false) {
      if (!window.echarts || !analytics.value) return;
      const a = analytics.value;
      const colors = { brms: '#1a5fb4', zblims: '#e6a23c', dcslims: '#67c23a' };

      const chartTitle = { left: 'center', textStyle: { fontSize: 14, fontWeight: 600 } };

      function initChart(inst, ref, reinit) {
        if (!ref.value) return null;
        if (inst && reinit) {
          inst.dispose();
          inst = null;
        }
        if (!inst) inst = echarts.init(ref.value);
        return inst;
      }

      /**
       * 标签略向左右空白延伸：落在饼外缘与卡片边之间（约 35% 空隙处），
       * 不贴边、不挤饼，避免文字被裁切。
       */
      function makePieSideGutterLabelLayout(chart, topPad = 36, bottomPad = 28) {
        return (params) => {
          if (!chart || !params?.labelRect || !params?.labelLinePoints) {
            return { hideOverlap: true, moveOverlap: 'shiftY' };
          }
          const chartW = chart.getWidth();
          const chartH = chart.getHeight();
          const midX = chartW / 2;
          const midY = chartH / 2;
          const h = params.labelRect.height || 14;
          const w = Math.min(params.labelRect.width || 40, chartW * 0.34);
          const points = params.labelLinePoints.map((p) => (Array.isArray(p) ? p.slice() : p));
          const sx = points[0][0];
          const sy = points[0][1];
          const dx = sx - midX;
          const dy = sy - midY;
          const dist = Math.hypot(dx, dy) || 1;
          const ux = dx / dist;
          const uy = dy / dist;
          const isSide = Math.abs(dx) >= Math.abs(dy) * 0.7;
          const preferLeft = dx < 0;
          const topBound = topPad;
          const bottomBound = chartH - bottomPad;

          const len1 = isSide ? 14 : 6;
          const elbowX = sx + ux * len1;
          let elbowY = sy + uy * len1;
          elbowY = Math.max(topBound + 2, Math.min(elbowY, bottomBound - 2));

          const pieOuterR = (Math.min(chartW, chartH) / 2) * 0.62;
          const edgePad = 16;
          const gapFromPie = 10;
          let x;
          if (preferLeft) {
            const zoneRight = midX - pieOuterR - gapFromPie;
            const zoneLeft = edgePad;
            const slack = zoneRight - zoneLeft - w;
            x = slack > 0 ? zoneLeft + slack * 0.35 : zoneRight - w;
            x = Math.max(edgePad, Math.min(x, zoneRight - w));
          } else {
            const zoneLeft = midX + pieOuterR + gapFromPie;
            const zoneRight = chartW - edgePad;
            const slack = zoneRight - zoneLeft - w;
            x = slack > 0 ? zoneLeft + slack * 0.35 : zoneLeft;
            x = Math.max(zoneLeft, Math.min(x, zoneRight - w));
          }

          let y = elbowY - h / 2;
          if (y < topBound) y = topBound;
          if (y + h > bottomBound) y = Math.max(topBound, bottomBound - h);

          const endX = preferLeft ? x + w : x;
          const endY = y + h / 2;
          points[1] = [elbowX, endY];
          points[2] = [endX, endY];

          return {
            x,
            y,
            align: preferLeft ? 'right' : 'left',
            verticalAlign: 'middle',
            labelLinePoints: points,
            hideOverlap: true,
            moveOverlap: 'shiftY',
          };
        };
      }

      function pieSeriesBase(chart, { topPad = 34, bottomPad = 24, center = ['50%', '54%'], radius = ['36%', '62%'] } = {}) {
        return {
          type: 'pie',
          radius,
          center,
          avoidLabelOverlap: true,
          minShowLabelAngle: 2,
          label: {
            formatter: '{b}\n{d}%',
            fontSize: 11,
            lineHeight: 14,
          },
          labelLine: { length: 12, length2: 8, smooth: false },
          labelLayout: makePieSideGutterLabelLayout(chart, topPad, bottomPad),
        };
      }

      const pieLegendBottom = { bottom: 4, itemGap: 12 };

      if (barChartRef.value) {
        barChart = initChart(barChart, barChartRef, forceReinit);
        barChart?.setOption({
          title: { ...chartTitle, text: `三模块数量趋势（${a.range_label || '全部年份'}）` },
          tooltip: { trigger: 'axis' },
          legend: { data: ['BRMS', 'ZBLIMS', 'DCSLIMS'], ...pieLegendBottom },
          grid: { left: 48, right: 20, top: 44, bottom: 52 },
          xAxis: { type: 'category', data: (a.timeline || []).map((t) => t.label) },
          yAxis: { type: 'value', minInterval: 1 },
          series: [
            { name: 'BRMS', type: 'bar', stack: 'total', data: (a.timeline || []).map((t) => t.brms), itemStyle: { color: colors.brms } },
            { name: 'ZBLIMS', type: 'bar', stack: 'total', data: (a.timeline || []).map((t) => t.zblims), itemStyle: { color: colors.zblims } },
            { name: 'DCSLIMS', type: 'bar', stack: 'total', data: (a.timeline || []).map((t) => t.dcslims), itemStyle: { color: colors.dcslims } },
          ],
        });
        barChart?.resize();
      }
      if (proportionChartRef.value) {
        if (forceReinit) {
          proportionModuleLegend = { BRMS: true, ZBLIMS: true, DCSLIMS: true };
        }
        proportionChart = initChart(proportionChart, proportionChartRef, forceReinit);
        const pieData = buildProjectPieData(a.by_project, proportionModuleLegend);
        proportionChart?.setOption({
          title: { ...chartTitle, text: '按项目数据占比' },
          tooltip: { trigger: 'item', formatter: '{b}: {c} ({d}%)' },
          legend: {
            data: ['BRMS', 'ZBLIMS', 'DCSLIMS'],
            ...pieLegendBottom,
            selected: { ...proportionModuleLegend },
          },
          grid: { left: 0, right: 0, top: 0, bottom: 40, height: 0 },
          xAxis: { show: false, type: 'category', data: [''] },
          yAxis: { show: false, type: 'value' },
          series: [
            {
              name: 'BRMS',
              type: 'bar',
              stack: 'module',
              data: [0],
              itemStyle: { color: colors.brms },
              barWidth: 0,
              silent: true,
              tooltip: { show: false },
              emphasis: { disabled: true },
            },
            {
              name: 'ZBLIMS',
              type: 'bar',
              stack: 'module',
              data: [0],
              itemStyle: { color: colors.zblims },
              barWidth: 0,
              silent: true,
              tooltip: { show: false },
              emphasis: { disabled: true },
            },
            {
              name: 'DCSLIMS',
              type: 'bar',
              stack: 'module',
              data: [0],
              itemStyle: { color: colors.dcslims },
              barWidth: 0,
              silent: true,
              tooltip: { show: false },
              emphasis: { disabled: true },
            },
            {
              id: 'projectPie',
              z: 10,
              ...pieSeriesBase(proportionChart, {
                topPad: 34,
                bottomPad: 42,
                center: ['50%', '50%'],
                radius: ['34%', '58%'],
              }),
              data: pieData.length ? pieData : projectPiePlaceholder(),
            },
          ],
        });
        bindProportionModuleLegend(proportionChart);
        proportionChart?.resize();
      }
      const classData = (a.by_class || []).map((h) => ({ name: h.name, value: h.count }));
      if (classChartRef.value) {
        classChart = initChart(classChart, classChartRef, forceReinit);
        classChart?.setOption({
          title: { ...chartTitle, text: '按物种纲统计（BRMS）' },
          tooltip: { trigger: 'axis' },
          grid: { left: 52, right: 16, top: 44, bottom: 68 },
          xAxis: {
            type: 'category',
            data: classData.map((d) => d.name),
            axisLabel: { rotate: 25, interval: 0, fontSize: 11 },
          },
          yAxis: { type: 'value', minInterval: 1 },
          series: [{ type: 'bar', data: classData.map((d) => d.value), itemStyle: { color: '#9333ea' } }],
        });
        classChart?.resize();
      }
      const provData = (a.by_province || []).map((p) => ({ name: p.name, value: p.count }));
      if (provinceChartRef.value) {
        provinceChart = initChart(provinceChart, provinceChartRef, forceReinit);
        provinceChart?.setOption({
          title: { ...chartTitle, text: '采样省份分布（BRMS）' },
          tooltip: { trigger: 'item', formatter: '{b}: {c} ({d}%)' },
          series: [{
            ...pieSeriesBase(provinceChart),
            data: provData.length ? provData : [{ name: 'unknown', value: 1, itemStyle: { color: '#ddd' } }],
            label: { formatter: '{b}\n{c}', fontSize: 11, lineHeight: 14 },
          }],
        });
        provinceChart?.resize();
      }
      const kindColors = { 核酸: '#e6a23c', 非核酸: '#1a5fb4', unknown: '#909399' };
      const kindData = (a.by_sample_kind || []).map((k) => ({
        name: k.name,
        value: k.count,
        itemStyle: { color: kindColors[k.name] || '#909399' },
      }));
      if (kindChartRef.value) {
        kindChart = initChart(kindChart, kindChartRef, forceReinit);
        kindChart?.setOption({
          title: { ...chartTitle, text: '核酸 / 非核酸样本（BRMS）' },
          tooltip: { trigger: 'item', formatter: '{b}: {c} ({d}%)' },
          series: [{
            ...pieSeriesBase(kindChart),
            data: kindData.length ? kindData : [{ name: '暂无', value: 1, itemStyle: { color: '#ddd' } }],
            label: { formatter: '{b}\n{c}', fontSize: 11, lineHeight: 14 },
          }],
        });
        kindChart?.resize();
      }
      const seq = a.sequencing_progress || {};
      const ingested = dcsDataVolume.value?.samples_with_read_num
        ?? dcsDataVolume.value?.with_data_count
        ?? 0;
      const seqColors = { completed: '#67c23a', in_progress: '#e6a23c', not_started: '#c0c4cc' };
      const seqData = (seq.items || []).map((x) => {
        let name = x.name;
        if (x.key === 'completed' && ingested > 0) {
          name = `已完成测序（入库${ingested}）`;
        }
        return {
          name,
          value: x.count,
          itemStyle: { color: seqColors[x.key] || '#909399' },
        };
      });
      if (seqChartRef.value) {
        seqChart = initChart(seqChart, seqChartRef, forceReinit);
        const total = seq.total_samples || 0;
        const done = seq.completed || 0;
        seqChart?.setOption({
          title: {
            ...chartTitle,
            text: `测序进度（${done}/${total} 样本已交付）`,
            subtext: total
              ? `完成率 ${((done / total) * 100).toFixed(1)}%`
              : '暂无 BRMS 样本',
            subtextStyle: { fontSize: 12, color: '#666' },
            itemGap: 4,
          },
          tooltip: { trigger: 'item', formatter: '{b}: {c} 样本 ({d}%)' },
          series: [{
            ...pieSeriesBase(seqChart, {
              topPad: 44,
              bottomPad: 22,
              center: ['50%', '56%'],
            }),
            data: seqData.length ? seqData : [{ name: '暂无', value: 1, itemStyle: { color: '#ddd' } }],
            label: { formatter: '{b}\n{c}', fontSize: 11, lineHeight: 14 },
          }],
        });
        seqChart?.resize();
      }
    }

    watch(
      () => [hubFilter.project_id, hubFilter.period, hubFilter.year, hubFilter.month],
      () => {
        if (page.value !== 'hub' || !authed.value) return;
        clearTimeout(hubFilterDebounceTimer);
        hubFilterDebounceTimer = setTimeout(() => { void refreshHubDashboard(); }, 300);
      },
    );
    watch(
      () => hubFilter.year,
      (y) => {
        if (y === HUB_YEAR_ALL && hubFilter.period === 'month') hubFilter.period = 'year';
      },
    );

    watch(page, (p) => {
      if (p === 'hub' && authed.value) refreshHubDashboard();
      else if (p !== 'hub') disposeCharts();
    });

    const hubSearchItems = ref([]);
    const importHistory = ref([]);
    const importHistoryLoading = ref(false);
    const MODULE_API_NAME = { brms: 'BRMS', zblims: 'ZBLIMS', dcslims: 'DCSLIMS', labexp: 'LABEXP' };

    async function searchNames(q) {
      if (!q) { hubSearchItems.value = []; nameSuggestions.value = []; return; }
      const data = await api('/api/hub/search?q=' + encodeURIComponent(q));
      hubSearchItems.value = data.items || [];
      nameSuggestions.value = hubSearchItems.value.map((x) => x.value);
    }

    function openHubLookup(value) {
      hubSampleName.value = value || '';
      if (!hubSampleName.value.trim()) return;
      page.value = 'hub';
      loadHubSample();
    }

    async function loadHubSample() {
      if (!hubSampleName.value?.trim()) return;
      hubLoading.value = true;
      hubData.value = null;
      hubSubSelection.zblims = [];
      hubSubSelection.dcslims = [];
      try {
        hubData.value = await api(
          '/api/hub/samples/lookup?q=' + encodeURIComponent(hubSampleName.value.trim()),
        );
        page.value = 'hub';
      } catch (e) { ElementPlus.ElMessage.error(e.message); }
      finally { hubLoading.value = false; }
    }

    async function loadModuleRecords(moduleKey) {
      const modName = moduleKey || page.value;
      if (!['brms', 'zblims', 'dcslims', 'labexp'].includes(modName)) return;
      recordsLoading.value = true;
      try {
        const url = `/api/${modName}/records?${recordsListParams(modName)}&_=${Date.now()}`;
        const data = await api(url);
        moduleRecords.value = {
          ...moduleRecords.value,
          [modName]: (data.items || []).slice(),
        };
        recordsTotal.value = {
          ...recordsTotal.value,
          [modName]: data.total ?? 0,
        };
        if (data.page) recordsQuery.page = data.page;
        preloadModuleFacets(modName);
      } catch (e) { ElementPlus.ElMessage.error(e.message); }
      finally { recordsLoading.value = false; }
    }

    function onRecordsPageChange(p) {
      recordsQuery.page = p;
      loadModuleRecords();
    }

    function onRecordsPageSizeChange(sz) {
      recordsQuery.pageSize = sz;
      recordsQuery.page = 1;
      loadModuleRecords();
    }

    function onRecordsSortChange({ prop, order }) {
      recordsQuery.sortBy = order ? prop : null;
      recordsQuery.sortOrder = order === 'ascending' ? 'asc' : 'desc';
      recordsQuery.page = 1;
      loadModuleRecords();
    }

    function onRecordsFilterChange(filters) {
      const next = {};
      for (const [prop, vals] of Object.entries(filters || {})) {
        if (vals && vals.length) next[prop] = vals;
      }
      recordsQuery.filters = next;
      recordsQuery.page = 1;
      clearFacetCache();
      loadModuleRecords();
    }

    function removeRecordsLocally() {
      loadModuleRecords();
    }

    const importRevokeHint = computed(() => {
      if (isGlobalDataAdmin.value) {
        return '超级用户（管理员）可查看全部用户上传批次，对任意历史批次撤回（删除本批成功写入的全部记录），无 3 天时间限制。';
      }
      return '本人上传可在 3 天内撤回；超过期限请联系系统管理员。撤回将删除该批次成功写入的全部记录。';
    });

    async function loadImportHistory() {
      const m = page.value;
      if (!MODULE_API_NAME[m]) return;
      importHistoryLoading.value = true;
      try {
        const lim = isGlobalDataAdmin.value ? 100 : 20;
        const data = await api(`/api/import-logs?module=${MODULE_API_NAME[m]}&limit=${lim}`);
        importHistory.value = data.items || [];
      } catch (_) {
        importHistory.value = [];
      } finally {
        importHistoryLoading.value = false;
      }
    }

    async function revokeImportLog(row) {
      try {
        const who = row.uploaded_by_name && row.uploaded_by_name !== '—'
          ? `（上传人：${row.uploaded_by_name}）`
          : '';
        await ElementPlus.ElMessageBox.confirm(
          `确认撤回该导入批次${who}？将删除本批成功写入的 ${row.success_rows} 条记录，且不可恢复。`,
          '撤回导入',
          { type: 'warning', confirmButtonText: '确认撤回', cancelButtonText: '取消' },
        );
        await api(`/api/import-logs/${row.id}/revoke`, { method: 'POST' });
        ElementPlus.ElMessage.success('已撤回该批次');
        await loadImportHistory();
        await loadModuleRecords(page.value);
        await loadHubStats();
        if (hubSampleName.value) await loadHubSample();
      } catch (e) {
        if (e !== 'cancel' && e !== 'close') ElementPlus.ElMessage.error(e.message || String(e));
      }
    }

    function resetModFilter() {
      modFilter.project_id = null;
      modFilter.year = HUB_YEAR_ALL;
    }

    function onModFilterChange() {
      recordsQuery.page = 1;
      if (['brms', 'zblims', 'dcslims', 'labexp'].includes(page.value)) loadModuleRecords(page.value);
    }

    function goModule(m) {
      page.value = m;
      uploadOpen.value = false;
      resetImportState();
      clearRecordSelection();
      adminInlineEdit.value = false;
      resetModFilter();
      if (m === 'hub') refreshHubDashboard();
      if (m === 'admin' && admin.enterAdmin) admin.enterAdmin();
      if (m === 'conversion') {
        resetConversion();
        loadConversionOptions();
        if (conv.mode === 'manual') refreshManualTemplates();
      }
      if (['brms', 'zblims', 'dcslims', 'labexp'].includes(m)) {
        resetRecordsQuery();
        loadModuleExcelColumns(m);
        loadModuleRecords(m);
        loadImportHistory();
      }
    }

    function isoToDateInput(iso) {
      if (!iso) return null;
      const d = String(iso).slice(0, 10);
      return /^\d{4}-\d{2}-\d{2}$/.test(d) ? d : null;
    }
    function submittedAtForApi(dateStr) {
      if (!dateStr) return null;
      return dateStr.length === 10 ? dateStr + 'T00:00:00' : dateStr;
    }
    function defaultSubmittedDate() {
      return new Date().toISOString().slice(0, 10);
    }
    function syncSubmittedAtFromPreview() {
      if (mod.preview?.meta?.per_row_submitted_at) {
        mod.submittedAt = null;
        return;
      }
      const st = mod.preview?.meta?.submitted_at;
      mod.submittedAt = st ? isoToDateInput(st) : defaultSubmittedDate();
    }

    function resetImportState() {
      mod.file = null;
      mod.fileList = [];
      mod.preview = null;
      mod.previewId = null;
      mod.commitResult = null;
      mod.submittedAt = null;
      mod.manualOpen = false;
      mod.manualRow = {};
      previewBaseline.value = null;
    }

    function openUpload() {
      uploadOpen.value = true;
      resetImportState();
      mod.submittedAt = defaultSubmittedDate();
      loadImportHistory();
    }

    function jumpToModule(m) {
      page.value = m;
      if (['brms', 'zblims', 'dcslims', 'labexp'].includes(m)) {
        resetRecordsQuery();
        loadModuleExcelColumns(m);
        loadModuleRecords(m);
      }
    }

    function onModFileChange(f) {
      if (!f?.raw) return;
      mod.file = f.raw;
      mod.fileList = [f];
      previewModImport();
    }
    function onModFileRemove() {
      mod.file = null;
      mod.fileList = [];
      mod.preview = null;
      mod.commitResult = null;
    }

    async function previewModImport() {
      if (!mod.file || !apiPrefix.value) return;
      mod.loading = true;
      mod.preview = null;
      mod.previewId = null;
      mod.commitResult = null;
      previewBaseline.value = null;
      try {
        const fd = new FormData();
        fd.append('file', mod.file, mod.file.name);
        mod.preview = await api(apiPrefix.value + '/import/preview', { method: 'POST', body: fd });
        mod.previewId = mod.preview.preview_id || null;
        previewBaseline.value = countWillImportStats(mod.preview.rows || []);
        syncSubmittedAtFromPreview();
        const dup = mod.preview.duplicate_summary || {};
        const skipped = mod.preview.skipped_identical_preview ?? dup.identical ?? 0;
        const actionable = mod.preview.actionable_row_count ?? (mod.preview.rows?.length || 0);
        const willImport = mod.preview.import_plan?.will_import
          ?? countWillImportStats(mod.preview.rows || []).will;
        let tip = `预览：文件共 ${mod.preview.total_rows} 行`;
        if (mod.preview.skipped_not_in_brms) tip += `，${mod.preview.skipped_not_in_brms} 行不在 BRMS 已跳过`;
        if (mod.preview.skipped_identical_preview ?? dup.identical) {
          const skippedN = mod.preview.skipped_identical_preview ?? dup.identical ?? 0;
          if (skippedN) tip += `，${skippedN} 行与库内完全相同已自动跳过`;
        }
        if (page.value !== 'labexp' && !isMixedPoolImport.value) {
          tip += `，待处理 ${actionable} 行（新增 ${dup.new ?? 0} · 有差异 ${dup.conflict ?? 0}）`;
          tip += `，本次将录入 ${willImport} 行`;
        } else if (isMixedPoolImport.value) {
          tip += `，可登记 ${mod.preview.valid_rows ?? actionable} 行混样关系`;
        } else {
          tip += `，可导入 ${mod.preview.valid_rows ?? actionable} 行`;
        }
        if (mod.preview.truncated && actionable > (mod.preview.display_row_count || 0)) {
          tip += `；下表展示 ${mod.preview.display_row_count || 0}/${actionable} 行（差异优先），提交按全部待处理行计`;
        }
        importPreviewTab.value = (dup.conflict ?? 0) > 0 && (dup.new ?? 0) === 0 ? 'conflict' : 'new';
        ElementPlus.ElMessage.success(tip);
      } catch (e) {
        ElementPlus.ElMessage.error(e.message);
        onModFileRemove();
      } finally { mod.loading = false; }
    }

    function addManualRow() {
      const cols = mod.preview?.columns?.length
        ? mod.preview.columns
        : defaultManualColumns(page.value);
      const row = { _row_id: 'm' + Date.now(), _selected: true, _errors: [] };
      cols.forEach((c) => { if (c) row[c] = mod.manualRow[c] ?? ''; });
      if (!mod.preview) {
        mod.preview = {
          module: page.value.toUpperCase(),
          file_name: '手动录入',
          columns: cols.filter(Boolean),
          meta: page.value === 'brms' ? { sample_kind: 'raw' } : {},
          rows: [],
          total_rows: 0,
          valid_rows: 0,
        };
      }
      mod.preview.rows.push(row);
      mod.preview.total_rows = mod.preview.rows.length;
      mod.manualRow = {};
      mod.manualOpen = false;
    }

    function defaultManualColumns(m) {
      if (m === 'brms') return ['客户样本名称', '物种来源', '样本类型', '采集时间', '备注'];
      if (m === 'zblims') return ['客户样本名称', '衍生物编号', '样本编号', '浓度(ng/μL)', 'RIN/RQN', '结果说明'];
      return ['样品名称', '生产样品编号', '数据文件名称', '状态', '加测状态', '加测样品编号 ', '文库号', 'Barcode号'];
    }

    function removePreviewRow(idx) {
      mod.preview.rows.splice(idx, 1);
      mod.preview.total_rows = mod.preview.rows.length;
    }

    async function resolveImportProject() {
      if (importProject.project_id) return { project_id: importProject.project_id };
      const name = (importProject.new_name || importProject.project_name || '').trim();
      if (!name) throw new Error('请选择或新建归属项目');
      const existing = projects.value.find((p) => p.name === name);
      if (existing) return { project_id: existing.id };
      const p = await createProject(name);
      return { project_id: p.id };
    }

    function onBrmsDupActionChange(row) {
      if (row._dup_status === 'conflict') {
        row._selected = row._dup_action === 'overwrite';
      }
    }

    function previewRowsSelectable() {
      return importPreviewDisplayRows.value.filter((r) => !(r._errors || []).length);
    }

    const previewAllSelected = computed(() => {
      const rows = previewRowsSelectable();
      if (!rows.length) return false;
      return rows.every((r) => r._selected !== false);
    });

    const previewSelectIndeterminate = computed(() => {
      const rows = previewRowsSelectable();
      if (!rows.length) return false;
      const n = rows.filter((r) => r._selected !== false).length;
      return n > 0 && n < rows.length;
    });

    function onPreviewRowSelectChange(row, checked) {
      if (row._dup_status === 'conflict') {
        row._dup_action = checked ? 'overwrite' : 'skip';
      } else if (row._dup_status === 'identical' && checked) {
        row._dup_action = 'overwrite';
      }
    }

    function togglePreviewSelectAll(checked) {
      for (const row of previewRowsSelectable()) {
        if (row._dup_status === 'conflict') {
          row._dup_action = checked ? 'overwrite' : 'skip';
          row._selected = checked;
        } else if ((row._dup_status || 'new') === 'new') {
          row._selected = checked;
          row._dup_action = 'import';
        }
      }
    }

    function applyNewPreviewBatch(checked) {
      for (const row of mod.preview?.rows || []) {
        if ((row._dup_status || 'new') !== 'new' || (row._errors || []).length) continue;
        row._selected = checked;
        row._dup_action = 'import';
      }
    }

    function applyBrmsDupBatch(action) {
      for (const row of mod.preview?.rows || []) {
        if (row._dup_status !== 'conflict') continue;
        row._dup_action = action;
        row._selected = action === 'overwrite';
      }
    }

    function toggleBrmsIdenticalOverwrite(row) {
      if (row._dup_action === 'overwrite') {
        row._dup_action = 'skip';
        row._selected = false;
      } else {
        row._dup_action = 'overwrite';
        row._selected = true;
      }
    }

    function openDupCompare(row) {
      dupCompareDialog.row = row;
      dupCompareDialog.open = true;
    }

    async function reconcileBrmsPreview() {
      if (page.value !== 'brms' || !mod.preview?.rows?.length) return;
      mod.loading = true;
      try {
        const data = await api('/api/brms/import/preview-manual', {
          method: 'POST',
          body: {
            rows: mod.preview.rows,
            file_name: mod.preview.file_name,
            meta: mod.preview.meta || {},
            column_mapping: mod.preview.column_mapping || {},
          },
        });
        mod.preview = data;
        ElementPlus.ElMessage.success('已重新校对样本名称');
      } catch (e) { ElementPlus.ElMessage.error(e.message); }
      finally { mod.loading = false; }
    }

    async function confirmBrmsImportSummary() {
      const ks = brmsKindSummary.value;
      const n = selectedPreviewCount.value;
      if (!ks || !n) return false;
      const msg = [
        `本次将录入 ${n} 份样本。`,
        `其中核酸样本 ${ks.will_import_nucleic} 份，非核酸样本 ${ks.will_import_raw} 份。`,
        brmsPerRowSubmitted.value
          ? '送样时间以表格中每行「送样时间」列为准。'
          : '',
        '确认后写入数据库？',
      ]
        .filter(Boolean)
        .join('\n');
      try {
        await ElementPlus.ElMessageBox.confirm(msg, '确认录入', {
          confirmButtonText: '确认录入',
          cancelButtonText: '取消',
          type: 'info',
        });
        return true;
      } catch (_) {
        return false;
      }
    }

    async function commitModImport() {
      if ((!mod.preview?.rows?.length && !mod.previewId) || !apiPrefix.value) return;
      if (page.value === 'brms' && !isMixedPoolImport.value) {
        if (!brmsPerRowSubmitted.value && !mod.submittedAt) {
          ElementPlus.ElMessage.warning('请填写本批次送样时间');
          return;
        }
        const dateErrors = (mod.preview.rows || []).filter(
          (r) => brmsRowWillImport(r) && (r._errors || []).some((e) => String(e).includes('送样时间'))
        );
        if (dateErrors.length) {
          ElementPlus.ElMessage.warning(`有 ${dateErrors.length} 条将导入行的送样时间无效，请修正后再提交`);
          return;
        }
        const ok = await confirmBrmsImportSummary();
        if (!ok) return;
      }
      if (page.value === 'brms' && isMixedPoolImport.value) {
        const errRows = (mod.preview.rows || []).filter((r) => (r._errors || []).length);
        if (errRows.length) {
          ElementPlus.ElMessage.warning(`还有 ${errRows.length} 行校验未通过，请修正后再提交`);
          return;
        }
        try {
          await ElementPlus.ElMessageBox.confirm(
            '确认登记混样池及组成样本关系？',
            '确认混样登记',
            { confirmButtonText: '确认', cancelButtonText: '取消', type: 'info' }
          );
        } catch (_) {
          return;
        }
      }
      if (['brms', 'zblims', 'dcslims'].includes(page.value)) {
        const unresolved = (mod.preview.rows || []).filter(
          (r) => r._dup_status === 'conflict' && !r._dup_action
        );
        if (unresolved.length) {
          ElementPlus.ElMessage.warning(`还有 ${unresolved.length} 条差异记录未选择「跳过」或「覆盖」`);
          return;
        }
      }
      const needBatchSubmitted = page.value !== 'labexp'
        && page.value !== 'dcslims'
        && !isMixedPoolImport.value
        && !(page.value === 'brms' && brmsPerRowSubmitted.value);
      if (needBatchSubmitted && !mod.submittedAt) {
        ElementPlus.ElMessage.warning('请填写本批次送样时间');
        return;
      }
      mod.loading = true;
      try {
        const proj = (page.value === 'labexp' || isMixedPoolImport.value) ? {} : await resolveImportProject();
        mod.commitResult = await api(apiPrefix.value + '/import/commit', {
          method: 'POST',
          body: {
            rows: mod.preview?.rows || [],
            preview_id: mod.previewId || undefined,
            ignore_errors: mod.ignoreErrors,
            file_name: mod.preview.file_name,
            meta: {
              ...(mod.preview.meta || {}),
              columns: mod.preview.columns || mod.preview.meta?.columns,
              submitted_at: submittedAtForApi(mod.submittedAt),
            },
            submitted_at: submittedAtForApi(mod.submittedAt),
            ...proj,
            project_name: importProject.new_name || undefined,
          },
        });
        let msg = `导入完成：成功 ${mod.commitResult.success_rows}，失败 ${mod.commitResult.failed_rows}`;
        if (mod.commitResult.skipped_identical) {
          msg += `，跳过相同 ${mod.commitResult.skipped_identical}`;
        }
        if (mod.commitResult.skipped_conflict) {
          msg += `，差异跳过 ${mod.commitResult.skipped_conflict}`;
        }
        ElementPlus.ElMessage.success(msg);
        await loadHubStats();
        await loadModuleRecords(page.value);
        await loadImportHistory();
        if (hubSampleName.value) await loadHubSample();
        uploadOpen.value = false;
        resetImportState();
      } catch (e) { ElementPlus.ElMessage.error(e.message); }
      finally { mod.loading = false; }
    }

    async function submitManualBrms() {
      if (!mod.manualRow.sample_name && !mod.manualRow['客户样本名称']) {
        ElementPlus.ElMessage.warning('请填写样本名称');
        return;
      }
      mod.loading = true;
      try {
        const proj = await resolveImportProject();
        const st = mod.manualRow.submitted_at || mod.submittedAt || defaultSubmittedDate();
        await api('/api/brms/records', {
          method: 'POST',
          body: { ...mod.manualRow, ...proj, submitted_at: submittedAtForApi(st) },
        });
        ElementPlus.ElMessage.success('已保存');
        mod.manualOpen = false;
        mod.manualRow = {};
        await loadModuleRecords('brms');
        await loadHubStats();
      } catch (e) { ElementPlus.ElMessage.error(e.message); }
      finally { mod.loading = false; }
    }

    function fmt(v) { return v == null || v === '' ? '—' : String(v); }
    function cellFmt(col, row) {
      if (col.prop === 'project_name' && row.project_color) {
        return row.project_name || '—';
      }
      if (col.prop === 'lifecycle_label') {
        const v = row.lifecycle_label || '在库';
        return v;
      }
      return RecordTable.cellDisplay(row, col);
    }

    function tableFilterMethod(value, row, column) {
      return RecordTable.filterMethod(value, row, column.property);
    }

    function isTableNameCol(prop, moduleKey) {
      const m = moduleKey || page.value;
      return RecordTable.isNameColumn(m, prop);
    }

    function isHubLinkCol(prop, moduleKey) {
      const m = moduleKey || page.value;
      if (RecordTable.isNameColumn(m, prop)) return true;
      if (m === 'zblims' && (prop === 'derivative_code' || prop === 'sample_code')) return true;
      if (m === 'dcslims' && prop === 'production_sample_id') return true;
      return false;
    }

    function hubLinkValue(row, col) {
      return RecordTable.cellValue(row, col.prop);
    }

    function hubCellFmt(col, row) {
      if (col.prop === 'project_name' && row.project_color) {
        return row.project_name || '—';
      }
      return RecordTable.cellDisplay(row, col);
    }

    function onHubSubSelectionChange(moduleKey, rows) {
      hubSubSelection[moduleKey] = rows || [];
    }

    function openExportDialog() {
      exportDialog.source = 'module';
      exportDialog.hubModule = null;
      exportDialog.exportColumns = moduleTableColumns.value;
      exportDialog.selectedColProps = moduleTableColumns.value.map((c) => c.prop);
      exportDialog.rowScope = selectedRecords.value.length ? 'selected' : 'all';
      exportDialog.open = true;
    }

    function openHubExportDialog(moduleKey) {
      const cols = moduleKey === 'zblims' ? hubZblimsColumns.value : hubDcslimsColumns.value;
      const sel = hubSubSelection[moduleKey] || [];
      exportDialog.source = 'hub';
      exportDialog.hubModule = moduleKey;
      exportDialog.exportColumns = cols;
      exportDialog.selectedColProps = cols.map((c) => c.prop);
      exportDialog.rowScope = sel.length ? 'selected' : 'all';
      exportDialog.open = true;
    }

    async function confirmTableExport() {
      let m;
      let cols;
      if (exportDialog.source === 'hub') {
        m = exportDialog.hubModule;
        if (!m || !['zblims', 'dcslims'].includes(m)) return;
        cols = exportDialog.exportColumns.filter((c) => exportDialog.selectedColProps.includes(c.prop));
        const all = hubData.value?.[m]?.items || [];
        const rows = exportDialog.rowScope === 'selected' ? [...(hubSubSelection[m] || [])] : [...all];
        if (!cols.length) {
          ElementPlus.ElMessage.warning('请至少选择一列');
          return;
        }
        if (!rows.length) {
          ElementPlus.ElMessage.warning('没有可导出的行');
          return;
        }
        try {
          const blob = await apiBlob(`/api/${m}/records/export`, {
            method: 'POST',
            body: {
              module: m.toUpperCase(),
              columns: cols.map((c) => ({ prop: c.prop, label: c.label })),
              rows,
            },
          });
          const url = URL.createObjectURL(blob);
          const a = document.createElement('a');
          a.href = url;
          a.download = `${m}_hub_export.xlsx`;
          a.click();
          URL.revokeObjectURL(url);
          exportDialog.open = false;
          ElementPlus.ElMessage.success(`已导出 ${rows.length} 行`);
        } catch (e) { ElementPlus.ElMessage.error(e.message); }
        return;
      }
      m = page.value;
      if (!['brms', 'zblims', 'dcslims', 'labexp'].includes(m)) return;
      cols = moduleTableColumns.value.filter((c) => exportDialog.selectedColProps.includes(c.prop));
      if (!cols.length) {
        ElementPlus.ElMessage.warning('请至少选择一列');
        return;
      }
      const sn = hubSampleName.value?.trim();
      try {
        let blob;
        let countHint = '';
        if (exportDialog.rowScope === 'selected') {
          const rows = [...selectedRecords.value];
          if (!rows.length) {
            ElementPlus.ElMessage.warning('请先勾选要导出的行');
            return;
          }
          blob = await apiBlob(`/api/${m}/records/export`, {
            method: 'POST',
            body: {
              module: m.toUpperCase(),
              columns: cols.map((c) => ({ prop: c.prop, label: c.label })),
              rows,
            },
          });
          countHint = String(rows.length);
        } else {
          const body = {
            module: m.toUpperCase(),
            columns: cols.map((c) => ({ prop: c.prop, label: c.label })),
            sort_by: recordsQuery.sortBy,
            sort_order: recordsQuery.sortOrder,
            filters: recordsQuery.filters,
            max_rows: 50000,
          };
          if (sn) {
            if (m === 'brms') body.q = sn;
            else body.sample_name = sn;
          }
          blob = await apiBlob(`/api/${m}/records/export-query`, { method: 'POST', body });
          countHint = `最多 ${recordsTotal.value[m] || 0}`;
        }
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `${m}_export.xlsx`;
        a.click();
        URL.revokeObjectURL(url);
        exportDialog.open = false;
        ElementPlus.ElMessage.success(`已导出（${countHint} 条）`);
      } catch (e) { ElementPlus.ElMessage.error(e.message); }
    }
    function formatEntered(iso) {
      if (!iso) return '—';
      return iso.replace('T', ' ').slice(0, 19);
    }
    const yearOptions = computed(() => {
      const y = new Date().getFullYear();
      const fromApi = hubStatsMeta.value.years || [];
      const set = new Set([y, y - 1, y - 2, ...fromApi]);
      const years = [...set].sort((a, b) => b - a);
      return [{ value: HUB_YEAR_ALL, label: '不限年份' }, ...years.map((yr) => ({ value: yr, label: `${yr}年` }))];
    });
    function previewCell(row, prop) {
      const v = row[prop];
      return v == null || v === '' ? '' : String(v);
    }

    const pageTitle = computed(() => (page.value === 'admin' ? '系统管理' : MODULES[page.value]?.title || '实验室数据平台'));

    const importTemplateConfig = computed(() => IMPORT_TEMPLATES[page.value] || null);

    function buildEditBody(form, module) {
      const body = {};
      for (const f of ADMIN_EDIT_FIELDS[module] || []) {
        let v = form[f.key];
        if (v === undefined) continue;
        if (f.type === 'number') {
          body[f.key] = v === '' || v === null || Number.isNaN(Number(v)) ? null : Number(v);
        } else if (f.type === 'bool') {
          body[f.key] = !!v;
        } else if (v === '') {
          body[f.key] = null;
        } else {
          body[f.key] = v;
        }
      }
      return body;
    }

    function ensureAdmin(action = '删除', rowOrRows = null) {
      const rows = rowOrRows
        ? (Array.isArray(rowOrRows) ? rowOrRows : [rowOrRows])
        : selectedRecords.value;
      if (action.includes('删')) {
        if (rows.length && rows.every((r) => canDeleteRecord(r))) return true;
        if (!rows.length && hasAnyEdit.value) return true;
      } else if (rows.length && rows.every((r) => canEditRecord(r))) return true;
      else if (!rows.length && hasAnyEdit.value) return true;
      if (isGlobalDataAdmin.value) return true;
      ElementPlus.ElMessage.error(`无「${action}」权限，请联系 root 授权归属项目。`);
      return false;
    }

    function adminConfirm(message) {
      return window.confirm(message);
    }

    async function apiDeleteRecords(module, ids) {
      return api(`/api/${module}/records/batch-delete`, {
        method: 'POST',
        body: { ids },
      });
    }

    async function refreshAfterAdminChange(moduleKey) {
      const m = moduleKey || page.value;
      clearRecordSelection();
      if (['brms', 'zblims', 'dcslims', 'labexp'].includes(m)) {
        await loadModuleRecords(m);
      }
      await loadHubStats();
      await loadAnalytics();
      if (hubSampleName.value) await loadHubSample();
    }

    function onRecordSelectionChange(rows) {
      selectedRecords.value = rows || [];
    }

    function clearRecordSelection() {
      selectedRecords.value = [];
      recordsTableRef.value?.clearSelection?.();
    }

    function openRecordDetail(row, moduleKey) {
      recordDetail.module = moduleKey || page.value;
      recordDetail.row = row;
      recordDetail.open = true;
    }

    function recordDetailFields(row) {
      if (!row) return [];
      const seen = new Set();
      const out = [];
      const push = (label, value) => {
        const text = value == null || value === '' ? '' : String(value).trim();
        if (!text) return;
        const key = `${label}\0${text}`;
        if (seen.has(key)) return;
        seen.add(key);
        out.push({ label, value: text });
      };
      for (const [k, v] of Object.entries(row.excel_fields || {})) push(k, v);
      push('归属项目', row.project_name);
      push((recordDetail.module || page.value) === 'dcslims' ? '交付时间' : '送样时间', row.submitted_at ? String(row.submitted_at).slice(0, 10) : '');
      push('录入时间', row.entered_at);
      push('来源', row.entry_mode);
      push('上传人员', row.uploaded_by_name);
      push('最近修改', row.updated_at);
      return out;
    }

    function openEditRecord(row, moduleKey) {
      const m = moduleKey || page.value;
      editDialog.module = m;
      editDialog.recordId = row.id;
      editDialog.form = {};
      for (const f of ADMIN_EDIT_FIELDS[m] || []) {
        let v = row[f.key];
        if (f.type === 'number' && v == null) v = '';
        if (f.type === 'bool') v = !!v;
        editDialog.form[f.key] = v ?? '';
      }
      editDialog.open = true;
    }

    async function saveEditRecord() {
      if (!editDialog.recordId || !editDialog.module) return;
      editDialog.saving = true;
      try {
        const body = buildEditBody(editDialog.form, editDialog.module);
        await api(`/api/${editDialog.module}/records/${editDialog.recordId}`, {
          method: 'PATCH',
          body,
        });
        ElementPlus.ElMessage.success('已保存修改');
        editDialog.open = false;
        await refreshAfterAdminChange(editDialog.module);
      } catch (e) { ElementPlus.ElMessage.error(e.message); }
      finally { editDialog.saving = false; }
    }

    async function deleteRecord(row, moduleKey) {
      if (!ensureAdmin('删除', row)) return;
      const m = moduleKey || page.value;
      if (!row?.id) {
        ElementPlus.ElMessage.error('记录 ID 无效');
        return;
      }
      if (!adminConfirm('确定删除该条记录？此操作不可恢复。')) return;
      recordsLoading.value = true;
      try {
        const res = await apiDeleteRecords(m, [row.id]);
        if (res.failed > 0 || res.success < 1) {
          const err = res.errors?.[0]?.message || '删除失败（后台未删除）';
          throw new Error(err);
        }
        removeRecordsLocally();
        ElementPlus.ElMessage.success('已删除，列表已更新');
        await refreshAfterAdminChange(m);
      } catch (e) { ElementPlus.ElMessage.error(e.message); }
      finally { recordsLoading.value = false; }
    }

    async function batchDeleteRecords(moduleKey) {
      if (!ensureAdmin('批量删除', selectedRecords.value)) return;
      const m = moduleKey || page.value;
      const ids = selectedRecords.value.map((r) => r.id).filter(Boolean);
      if (!ids.length) {
        ElementPlus.ElMessage.warning('请先勾选要删除的记录');
        return;
      }
      if (!adminConfirm(`确定删除选中的 ${ids.length} 条记录？不可恢复。`)) return;
      recordsLoading.value = true;
      try {
        const res = await apiDeleteRecords(m, ids);
        if (res.success < 1 && res.failed > 0) {
          throw new Error(res.errors?.[0]?.message || '批量删除失败');
        }
        const failedIds = new Set((res.errors || []).map((e) => e.id));
        removeRecordsLocally();
        ElementPlus.ElMessage.success(`已删除 ${res.success} 条${res.failed ? `，失败 ${res.failed} 条` : ''}，列表已更新`);
        if (res.errors?.length) {
          ElementPlus.ElMessage.warning(res.errors.slice(0, 3).map((e) => e.message).join('；'));
        }
        batchDialog.open = false;
        await refreshAfterAdminChange(m);
      } catch (e) { ElementPlus.ElMessage.error(e.message); }
      finally { recordsLoading.value = false; }
    }

    function openBatchEditDialog(moduleKey) {
      const m = moduleKey || page.value;
      if (!selectedRecords.value.length) {
        ElementPlus.ElMessage.warning('请先勾选要修改的记录');
        return;
      }
      batchDialog.module = m;
      batchDialog.rows = selectedRecords.value.map((r) => JSON.parse(JSON.stringify(r)));
      batchDialog.open = true;
    }

    async function applyBatchEdit() {
      if (!batchDialog.rows.length) return;
      batchDialog.saving = true;
      let ok = 0;
      let fail = 0;
      const errs = [];
      try {
        for (const row of batchDialog.rows) {
          try {
            const body = buildEditBody(row, batchDialog.module);
            await api(`/api/${batchDialog.module}/records/${row.id}`, { method: 'PATCH', body });
            ok += 1;
          } catch (e) {
            fail += 1;
            errs.push(`${row[batchNameKey.value] || row.id}: ${e.message}`);
          }
        }
        ElementPlus.ElMessage.success(`已保存 ${ok} 条${fail ? `，失败 ${fail} 条` : ''}`);
        if (errs.length) ElementPlus.ElMessage.warning(errs.slice(0, 3).join('；'));
        batchDialog.open = false;
        await refreshAfterAdminChange(batchDialog.module);
      } finally {
        batchDialog.saving = false;
      }
    }

    async function saveInlineRows() {
      const m = page.value;
      const rows = selectedRecords.value.length
        ? selectedRecords.value
        : moduleRecords.value[m];
      if (!rows.length) return;
      mod.loading = true;
      let ok = 0;
      let fail = 0;
      try {
        for (const row of rows) {
          try {
            const body = {};
            for (const key of inlineEditProps.value) {
              if (row[key] !== undefined) body[key] = row[key] === '' ? null : row[key];
            }
            await api(`/api/${m}/records/${row.id}`, { method: 'PATCH', body });
            ok += 1;
          } catch (_) { fail += 1; }
        }
        ElementPlus.ElMessage.success(`已保存 ${ok} 条${fail ? `，失败 ${fail} 条` : ''}`);
        await refreshAfterAdminChange(m);
      } finally { mod.loading = false; }
    }

    function isInlineCol(prop) {
      return hasAnyEdit.value && adminInlineEdit.value && inlineEditProps.value.includes(prop);
    }

    async function refreshUser() {
      if (!token()) return;
      try {
        user.value = await api('/api/auth/me');
        localStorage.setItem('lims_user', JSON.stringify(user.value));
      } catch (_) {}
    }

    onMounted(() => {
      if (authed.value) {
        void refreshUser();
        void loadProjects();
        void refreshHubDashboard();
      }
      window.addEventListener('resize', () => {
        barChart?.resize();
        proportionChart?.resize();
        classChart?.resize();
        provinceChart?.resize();
        kindChart?.resize();
        seqChart?.resize();
      });
    });

    return {
      authed, user, authMode, loginForm, registerForm, loginLoading, doLogin, doRegister, logout,
      changePwdDialog, openChangePassword, submitChangePassword,
      page, goModule, jumpToModule, MODULES, pageTitle, RECORD_COLS,
      importTemplateConfig, templateDownloadHref, IMPORT_TEMPLATES,
      hubStats, hubStatsMeta, hubDashboardLoading, hubFilter, modFilter,
      HUB_YEAR_ALL, hubFilterAllYears, hubAnalyticsRangeLabel, onModFilterChange, resetModFilter,
      dcsDataVolume, dcsDeliveryMissingHint, fmtHubNum,
      analytics, analyticsYearHint, projects, importProject, loadProjects, createProject,
      hubSampleName, hubData, hubLoading, loadHubSample, openHubLookup, loadAnalytics,
      searchNames, nameSuggestions, hubSearchItems,
      conv, resetConversion, loadConversionOptions, refreshManualTemplates,
      onConvFileChange, onConvFileRemove, analyzeConversionFile, templateLabel,
      selectConvTemplate, runConversion, runSplitConversion, onConvModeChange,
      convTransportEntries, convSplitTransportEntries, convCanSplit,
      downloadBase64Xlsx, downloadBase64Zip,
      uploadOpen, openUpload, mod, previewColumns, selectedPreviewCount, brmsDupSummary,
      brmsPerRowSubmitted, brmsKindSummary, isMixedPoolImport, previewTruncated, importDupSummary, importRowWillImport,
      importPreviewTab, importPreviewTabCounts, importPreviewDisplayRows, liveImportPlan,
      applyNewPreviewBatch,
      brmsRowWillImport, onBrmsDupActionChange, applyBrmsDupBatch, toggleBrmsIdenticalOverwrite,
      openDupCompare, dupCompareDialog, reconcileBrmsPreview,
      previewAllSelected, previewSelectIndeterminate, togglePreviewSelectAll, onPreviewRowSelectChange,
      onModFileChange, onModFileRemove, previewModImport, commitModImport,
      addManualRow, removePreviewRow, submitManualBrms, defaultManualColumns,
      moduleRecords, recordsTotal, recordsLoading, recordsQuery, loadModuleRecords,
      onRecordsPageChange, onRecordsPageSizeChange, onRecordsSortChange, onRecordsFilterChange,
      remoteFilterMethod, colFiltersFor,
      fmt, cellFmt, previewCell, resetImportState, formatEntered, yearOptions,
      moduleTableColumns, isTableNameCol, isHubLinkCol, hubLinkValue, RecordTable,
      exportDialog, openExportDialog, openHubExportDialog, confirmTableExport,
      importHistory, importHistoryLoading, importRevokeHint, loadImportHistory, revokeImportLog,
      hubZblimsColumns, hubDcslimsColumns, hubZblimsColFilters, hubDcslimsColFilters,
      hubCellFmt, onHubSubSelectionChange, hubSubSelection, hubZblimsTableRef, hubDcslimsTableRef,
      barChartRef, proportionChartRef, classChartRef, provinceChartRef, kindChartRef, seqChartRef,
      disposeCharts, refreshHubDashboard,
      isAdmin, editDialog, adminEditFields, batchDialog, batchEditFields, batchNameKey,
      selectedRecords, selectedCount, recordsTableRef, adminInlineEdit, inlineEditProps,
      openRecordDetail, recordDetail, recordDetailFields,
      openEditRecord, saveEditRecord, deleteRecord, batchDeleteRecords, openBatchEditDialog,
      applyBatchEdit, saveInlineRows, onRecordSelectionChange, clearRecordSelection, isInlineCol,
      adminConfirm, ensureAdmin, apiDeleteRecords, refreshAfterAdminChange,
      ADMIN_EDIT_FIELDS,
      isGlobalDataAdmin, showInternalRecordId, hasAnyEdit, canEditRecord, canDeleteRecord, canShowRecordActions,
      projectPerm, grantByProject, ...admin,
    };
  },
  template: `
  <div v-if="!authed" class="login-wrap">
    <el-card class="login-card" shadow="always">
      <h2>实验室数据平台</h2>
      <p style="text-align:center;color:#666;margin:0 0 16px">BRMS · ZBLIMS · DCSLIMS</p>
      <el-tabs v-model="authMode" stretch>
        <el-tab-pane label="登录" name="login">
          <el-form @submit.prevent="doLogin">
            <el-form-item label="用户名"><el-input v-model="loginForm.username" autocomplete="username" /></el-form-item>
            <el-form-item label="密码"><el-input v-model="loginForm.password" type="password" show-password autocomplete="current-password" @keyup.enter="doLogin" /></el-form-item>
            <el-button type="primary" style="width:100%" :loading="loginLoading" @click="doLogin">登录</el-button>
          </el-form>
        </el-tab-pane>
        <el-tab-pane label="注册" name="register">
          <el-form @submit.prevent="doRegister">
            <el-form-item label="用户名" required><el-input v-model="registerForm.username" placeholder="字母/数字/中文，2–64 位" /></el-form-item>
            <el-form-item label="姓名"><el-input v-model="registerForm.full_name" placeholder="可选" /></el-form-item>
            <el-form-item label="邮箱"><el-input v-model="registerForm.email" placeholder="可选" /></el-form-item>
            <el-form-item label="密码" required><el-input v-model="registerForm.password" type="password" show-password placeholder="至少 6 位" /></el-form-item>
            <el-form-item label="确认密码" required><el-input v-model="registerForm.password_confirm" type="password" show-password @keyup.enter="doRegister" /></el-form-item>
            <el-button type="primary" style="width:100%" :loading="loginLoading" @click="doRegister">注册并登录</el-button>
          </el-form>
        </el-tab-pane>
      </el-tabs>
      <div class="login-hint">演示账号示例：guojindan / guojindan（亦可使用「注册」创建个人账号）</div>
    </el-card>
  </div>

  <div v-else class="app-shell">
    <aside class="app-aside">
      <div class="brand">Lab Platform</div>
      <div class="nav-item" :class="{active: page==='hub'}" @click="goModule('hub')">首页</div>
      <div class="nav-item labexp-nav" :class="{active: page==='labexp'}" @click="goModule('labexp')">实验管理</div>
      <div class="nav-item" :class="{active: page==='brms'}" @click="goModule('brms')">BRMS</div>
      <div class="nav-item" :class="{active: page==='zblims'}" @click="goModule('zblims')">ZBLIMS</div>
      <div class="nav-item" :class="{active: page==='dcslims'}" @click="goModule('dcslims')">DCSLIMS</div>
      <div class="nav-item conv-nav" :class="{active: page==='conversion'}" @click="goModule('conversion')">文件转换</div>
      <div v-if="canManageSystem || canManageUsers" class="nav-divider">系统</div>
      <div v-if="canManageSystem || canManageUsers" class="nav-item admin-nav" :class="{active: page==='admin'}" @click="goModule('admin')">系统管理</div>
    </aside>
    <div class="app-main">
      <header class="app-header">
        <span>{{ pageTitle }}</span>
        <el-space>
          <el-autocomplete
            v-model="hubSampleName"
            :fetch-suggestions="(q,cb)=>{ searchNames(q).then(()=>cb(hubSearchItems.map(x=>({value:x.value, label:x.label})))); }"
            placeholder="样本名 / 衍生物编号 / 样本编号…"
            style="width:240px"
            clearable
            @select="(item)=>openHubLookup(item?.value || item)"
            @keyup.enter="loadHubSample"
            @clear="()=>{ if(['brms','zblims','dcslims'].includes(page)) { resetRecordsQuery(); loadModuleRecords(page); } }"
          />
          <el-button type="primary" @click="loadHubSample">搜索</el-button>
          <el-tag v-if="isRoot" type="danger" effect="dark" size="small">Root</el-tag>
          <el-tag v-else-if="isGlobalDataAdmin" type="warning" effect="dark" size="small">平台管理员</el-tag>
          <el-tag v-else-if="hasAnyEdit" type="success" size="small">已授权项目·可改</el-tag>
          <el-tag v-else type="info" size="small">只读/导入</el-tag>
          <el-tag>{{ user?.full_name }} ({{ user?.username }})</el-tag>
          <el-button size="small" @click="openChangePassword">修改密码</el-button>
          <el-button size="small" @click="logout">退出</el-button>
        </el-space>
      </header>
      <div class="app-content">

        <template v-if="page==='hub'">
          <div v-loading="hubDashboardLoading" element-loading-text="正在加载统计数据…" class="hub-dashboard-wrap">
          <div class="hub-filter-bar">
            <span style="font-weight:600;color:#475569">统计筛选</span>
            <el-select v-model="hubFilter.project_id" placeholder="不限项目" clearable style="width:200px" @change="loadAnalytics">
              <el-option label="不限项目" :value="null" />
              <el-option v-for="p in projects" :key="p.id" :label="p.name" :value="p.id">
                <span :style="{color:p.color}">●</span> {{ p.name }}
              </el-option>
            </el-select>
            <el-radio-group v-model="hubFilter.period" @change="loadAnalytics">
              <el-radio-button value="year">按年</el-radio-button>
              <el-radio-button value="month" :disabled="hubFilterAllYears">按月</el-radio-button>
            </el-radio-group>
            <el-select v-model="hubFilter.year" style="width:120px" @change="loadAnalytics">
              <el-option v-for="opt in yearOptions" :key="String(opt.value)" :label="opt.label" :value="opt.value" />
            </el-select>
            <el-select v-if="hubFilter.period==='month' && !hubFilterAllYears" v-model="hubFilter.month" style="width:90px" @change="loadAnalytics">
              <el-option v-for="m in 12" :key="m" :label="m+'月'" :value="m" />
            </el-select>
            <el-button type="primary" size="small" @click="loadAnalytics">刷新统计</el-button>
            <span style="color:#64748b;font-size:12px;margin-left:8px">卡片与图表随筛选更新；BRMS/ZBLIMS 按送样时间，DCSLIMS 按交付时间（缺则上传时间）。当前：{{ hubAnalyticsRangeLabel }}</span>
          </div>
          <el-alert v-if="analyticsYearHint" :title="analyticsYearHint" type="warning" show-icon :closable="false" style="margin-bottom:12px" />
          <el-alert v-if="dcsDeliveryMissingHint" :title="dcsDeliveryMissingHint" type="info" show-icon :closable="false" style="margin-bottom:12px" />
          <el-row :gutter="12" class="stat-cards-row" style="margin-bottom:16px">
            <el-col :span="4"><el-card class="stat-card brms"><div class="num">{{ hubStats.brms_samples||0 }}</div><div class="lbl">BRMS 样本<div class="lbl-sub">{{ hubStats.range_label || hubAnalyticsRangeLabel }}</div></div></el-card></el-col>
            <el-col :span="4"><el-card class="stat-card zblims"><div class="num">{{ hubStats.zblims_extractions||0 }}</div><div class="lbl">ZBLIMS 核酸份数<div class="lbl-sub">{{ hubStats.range_label || hubAnalyticsRangeLabel }}</div></div></el-card></el-col>
            <el-col :span="4"><el-card class="stat-card dcslims"><div class="num">{{ hubStats.dcslims_runs||0 }}</div><div class="lbl">DCSLIMS 生产样品<div class="lbl-sub">{{ hubStats.range_label || hubAnalyticsRangeLabel }}</div></div></el-card></el-col>
            <el-col :span="4"><el-card class="stat-card pending"><div class="num">{{ (hubStats.pending_zblims_links||0)+(hubStats.pending_dcslims_links||0) }}</div><div class="lbl">待关联<div class="lbl-sub">{{ hubStats.range_label || hubAnalyticsRangeLabel }}</div></div></el-card></el-col>
            <el-col :span="4">
              <el-card class="stat-card dcs-base">
                <div class="num">{{ fmtHubNum(dcsDataVolume?.sam_base_num?.total) }}</div>
                <div class="lbl">
                  <span>bases总和（Tb）</span>
                  <span class="lbl-sub">均 {{ fmtHubNum(dcsDataVolume?.sam_base_num?.average_gb) }} Gb</span>
                </div>
              </el-card>
            </el-col>
            <el-col :span="4">
              <el-card class="stat-card dcs-read">
                <div class="num">{{ fmtHubNum(dcsDataVolume?.sam_read_num?.total) }}</div>
                <div class="lbl">
                  <span>read总和（Gb）</span>
                  <span class="lbl-sub">均 {{ fmtHubNum(dcsDataVolume?.sam_read_num?.average_mb) }} Mb</span>
                </div>
              </el-card>
            </el-col>
          </el-row>
          <el-row :gutter="12" class="hub-charts-grid">
            <el-col :span="8"><el-card class="hub-chart-card" shadow="hover"><div ref="barChartRef" class="chart-box"></div></el-card></el-col>
            <el-col :span="8"><el-card class="hub-chart-card" shadow="hover"><div ref="proportionChartRef" class="chart-box"></div></el-card></el-col>
            <el-col :span="8"><el-card class="hub-chart-card" shadow="hover"><div ref="kindChartRef" class="chart-box"></div></el-card></el-col>
          </el-row>
          <el-row :gutter="12" class="hub-charts-grid">
            <el-col :span="8"><el-card class="hub-chart-card" shadow="hover"><div ref="classChartRef" class="chart-box"></div></el-card></el-col>
            <el-col :span="8"><el-card class="hub-chart-card" shadow="hover"><div ref="provinceChartRef" class="chart-box"></div></el-card></el-col>
            <el-col :span="8"><el-card class="hub-chart-card" shadow="hover"><div ref="seqChartRef" class="chart-box"></div></el-card></el-col>
          </el-row>
          </div>
          <el-card v-if="hubData" v-loading="hubLoading">
            <div class="hub-sample-header">
              <span class="sample-title">{{ hubData.sample_name }}</span>
              <el-tag v-if="hubData.query && hubData.query !== hubData.sample_name" size="small" type="info">检索 {{ hubData.query }}</el-tag>
              <el-tag v-for="p in hubData.projects" :key="p.id" class="project-tag" :color="p.color" effect="dark">{{ p.name }}</el-tag>
              <el-space style="margin-left:auto">
                <el-tag type="info">核酸 {{ hubData.summary.zblims_count }} 份</el-tag>
                <el-tag type="success">生产样品 {{ hubData.summary.dcslims_count }}</el-tag>
                <el-tag v-if="hubData.summary.retest_count" type="warning">加测 {{ hubData.summary.retest_count }}</el-tag>
                <el-button size="small" @click="jumpToModule('brms')">BRMS</el-button>
                <el-button size="small" @click="jumpToModule('zblims')">ZBLIMS</el-button>
                <el-button size="small" @click="jumpToModule('dcslims')">DCSLIMS</el-button>
              </el-space>
            </div>
            <div v-if="hubData.relations && ((hubData.relations.mixed_derivative_codes||[]).length || (hubData.relations.multi_extraction_names||[]).length || (hubData.relations.customer_sample_names||[]).length > 1)" style="padding:0 12px 12px;color:#475569;font-size:13px">
              <span v-if="(hubData.relations.mixed_derivative_codes||[]).length">
                <el-tag type="warning" size="small" style="margin-right:6px">混样提取</el-tag>
                衍生物 {{ hubData.relations.mixed_derivative_codes.join('、') }} 下有多条客户样本记录
              </span>
              <span v-if="(hubData.relations.multi_extraction_names||[]).length" style="margin-left:8px">
                <el-tag type="primary" size="small" style="margin-right:6px">多次提取</el-tag>
                {{ hubData.relations.multi_extraction_names.join('、') }} 对应多个衍生物编号
              </span>
              <div v-if="(hubData.relations.customer_sample_names||[]).length > 1" style="margin-top:6px">
                关联客户样本：{{ hubData.relations.customer_sample_names.join(' · ') }}
              </div>
              <div v-if="(hubData.relations.derivative_codes||[]).length" style="margin-top:4px">
                关联衍生物：{{ hubData.relations.derivative_codes.join(' · ') }}
              </div>
            </div>
            <div v-if="hubData.brms" class="module-panel brms">
              <h4>BRMS 样本主数据</h4>
              <el-descriptions :column="4" border size="small" style="margin:0 12px 12px">
                <el-descriptions-item label="类型">
                  <el-tag :type="hubData.brms.sample_kind==='nucleic'?'warning':'primary'" size="small">{{ hubData.brms.sample_kind==='nucleic'?'核酸':'非核酸' }}</el-tag>
                </el-descriptions-item>
                <el-descriptions-item label="物种">{{ fmt(hubData.brms.host_species) }}</el-descriptions-item>
                <el-descriptions-item label="组织">{{ fmt(hubData.brms.tissue_type) }}</el-descriptions-item>
                <el-descriptions-item label="采集时间">{{ fmt(hubData.brms.collection_date) }}</el-descriptions-item>
                <el-descriptions-item label="地区">{{ fmt(hubData.brms.region) }}</el-descriptions-item>
                <el-descriptions-item label="生境">{{ fmt(hubData.brms.habitat) }}</el-descriptions-item>
                <el-descriptions-item label="浓度">{{ fmt(hubData.brms.concentration) }}</el-descriptions-item>
                <el-descriptions-item label="RIN">{{ fmt(hubData.brms.rin) }}</el-descriptions-item>
                <el-descriptions-item label="样本状态"><el-tag size="small" :type="hubData.brms.lifecycle_status==='sequencing'?'success':hubData.brms.lifecycle_status==='extraction'?'warning':'info'">{{ hubData.brms.lifecycle_label || '在库' }}</el-tag></el-descriptions-item>
                <el-descriptions-item label="来源">{{ fmt(hubData.brms.entry_mode) }}</el-descriptions-item>
                <el-descriptions-item label="上传人员">{{ fmt(hubData.brms.uploaded_by_name) }}</el-descriptions-item>
                <el-descriptions-item label="归属项目">
                  <el-tag v-if="hubData.brms.project" :color="hubData.brms.project.color" effect="dark" size="small">{{ hubData.brms.project.name }}</el-tag>
                  <span v-else>—</span>
                </el-descriptions-item>
                <el-descriptions-item label="送样时间">{{ formatEntered(hubData.brms.submitted_at) }}</el-descriptions-item>
                <el-descriptions-item label="录入时间">{{ formatEntered(hubData.brms.entered_at) }}</el-descriptions-item>
                <el-descriptions-item label="最近修改">{{ formatEntered(hubData.brms.updated_at) }}</el-descriptions-item>
                <el-descriptions-item label="备注" :span="2">{{ fmt(hubData.brms.notes) }}</el-descriptions-item>
              </el-descriptions>
            </div>
            <div class="module-panel zblims">
              <div style="display:flex;align-items:center;margin:0 12px 8px;gap:8px">
                <h4 style="margin:0">ZBLIMS 提取质检（{{ hubData.summary.zblims_count }} 份核酸 / {{ hubData.zblims.count }} 条记录）</h4>
                <el-button size="small" @click="openHubExportDialog('zblims')">导出 Excel</el-button>
              </div>
              <el-table ref="hubZblimsTableRef" :data="hubData.zblims.items" size="small" border
                :key="'hub-zbl-'+hubZblimsColumns.length"
                max-height="360" style="margin:0 12px 12px"
                @selection-change="(rows)=>onHubSubSelectionChange('zblims', rows)">
                <el-table-column type="selection" width="42" fixed />
                <el-table-column v-for="c in hubZblimsColumns" :key="c.prop"
                  :prop="c.prop" :label="c.label" :width="c.width" :min-width="c.minWidth"
                  :fixed="c.fixed" :sortable="c.prop !== 'id'"
                  :show-overflow-tooltip="c.showOverflowTooltip !== false"
                  :filters="c.prop !== 'id' && (hubZblimsColFilters[c.prop]||[]).length ? hubZblimsColFilters[c.prop] : undefined"
                  :filter-method="c.prop !== 'id' && (hubZblimsColFilters[c.prop]||[]).length ? tableFilterMethod : undefined"
                  filter-placement="bottom-end">
                  <template #default="{row}">
                    <span v-if="c.prop==='id'" style="font-family:monospace;font-size:11px;color:#64748b">{{ row.id }}</span>
                    <el-link v-else-if="isHubLinkCol(c.prop,'zblims')" type="primary" @click="openHubLookup(hubLinkValue(row,c))">{{ hubCellFmt(c, row) }}</el-link>
                    <el-tag v-else-if="c.prop==='project_name' && row.project_name" size="small"
                      :color="row.project_color" effect="plain">{{ row.project_name }}</el-tag>
                    <span v-else>{{ hubCellFmt(c, row) }}</span>
                  </template>
                </el-table-column>
                <el-table-column v-if="hasAnyEdit" label="操作" width="100" fixed="right">
                  <template #default="{row}">
                    <el-button v-if="canEditRecord(row)" link type="primary" size="small" @click="openEditRecord(row,'zblims')">编辑</el-button>
                    <el-button v-if="canDeleteRecord(row)" link type="danger" size="small" @click="deleteRecord(row,'zblims')">删除</el-button>
                  </template>
                </el-table-column>
              </el-table>
            </div>
            <div class="module-panel dcslims">
              <div style="display:flex;align-items:center;margin:0 12px 8px;gap:8px">
                <h4 style="margin:0">DCSLIMS 测序交付（{{ hubData.summary.dcslims_count }} 个生产样品 / {{ hubData.dcslims.count }} 条记录）</h4>
                <el-button size="small" @click="openHubExportDialog('dcslims')">导出 Excel</el-button>
              </div>
              <el-table ref="hubDcslimsTableRef" :data="hubData.dcslims.items" size="small" border
                :key="'hub-dcs-'+hubDcslimsColumns.length"
                max-height="360" style="margin:0 12px 12px"
                @selection-change="(rows)=>onHubSubSelectionChange('dcslims', rows)">
                <el-table-column type="selection" width="42" fixed />
                <el-table-column v-for="c in hubDcslimsColumns" :key="c.prop"
                  :prop="c.prop" :label="c.label" :width="c.width" :min-width="c.minWidth"
                  :fixed="c.fixed" :sortable="c.prop !== 'id'"
                  :show-overflow-tooltip="c.showOverflowTooltip !== false"
                  :filters="c.prop !== 'id' && (hubDcslimsColFilters[c.prop]||[]).length ? hubDcslimsColFilters[c.prop] : undefined"
                  :filter-method="c.prop !== 'id' && (hubDcslimsColFilters[c.prop]||[]).length ? tableFilterMethod : undefined"
                  filter-placement="bottom-end">
                  <template #default="{row}">
                    <span v-if="c.prop==='id'" style="font-family:monospace;font-size:11px;color:#64748b">{{ row.id }}</span>
                    <el-tag v-else-if="c.prop==='delivery_status'" size="small"
                      :type="row.delivery_status==='已交付'?'success':row.delivery_status==='终止'?'danger':'info'">{{ row.delivery_status||'—' }}</el-tag>
                    <el-tag v-else-if="c.prop==='is_retest'" size="small" :type="row.is_retest?'warning':'info'">{{ row.is_retest?'是':'否' }}</el-tag>
                    <el-tag v-else-if="c.prop==='project_name' && row.project_name" size="small"
                      :color="row.project_color" effect="plain">{{ row.project_name }}</el-tag>
                    <span v-else>{{ hubCellFmt(c, row) }}</span>
                  </template>
                </el-table-column>
                <el-table-column v-if="hasAnyEdit" label="操作" width="100" fixed="right">
                  <template #default="{row}">
                    <el-button v-if="canEditRecord(row)" link type="primary" size="small" @click="openEditRecord(row,'dcslims')">编辑</el-button>
                    <el-button v-if="canDeleteRecord(row)" link type="danger" size="small" @click="deleteRecord(row,'dcslims')">删除</el-button>
                  </template>
                </el-table-column>
              </el-table>
            </div>
            <div class="module-panel" style="margin-top:12px">
              <h4>修改日志</h4>
              <el-table :data="hubData.change_logs || []" size="small" border max-height="240" style="margin:0 12px 12px">
                <el-table-column prop="created_at" label="时间" width="165" />
                <el-table-column prop="module" label="模块" width="88" />
                <el-table-column prop="action" label="操作" width="72" />
                <el-table-column prop="summary" label="说明" min-width="160" show-overflow-tooltip />
                <el-table-column prop="user_name" label="操作人" width="100" />
              </el-table>
              <el-empty v-if="!(hubData.change_logs||[]).length" description="暂无修改记录" :image-size="48" />
            </div>
            <div v-if="hubData?.brms && canEditRecord(hubData.brms)" class="module-panel brms" style="margin-top:8px">
              <el-button size="small" type="primary" @click="openEditRecord(hubData.brms,'brms')">编辑 BRMS 主数据</el-button>
            </div>
          </el-card>
          <el-empty v-else description="输入样本名称后点击「搜索」查看全流程详情" />
        </template>

        <template v-if="page==='admin'">
          <el-tabs v-model="adminTab" type="border-card">
            <el-tab-pane v-if="canManageSystem" label="概览" name="dashboard">
              <el-row :gutter="12">
                <el-col :span="6"><el-card><div class="num">{{ adminDash.users||0 }}</div><div class="lbl">用户数</div></el-card></el-col>
                <el-col :span="6"><el-card><div class="num">{{ adminDash.projects||0 }}</div><div class="lbl">项目数</div></el-card></el-col>
                <el-col :span="4"><el-card><div class="num">{{ adminDash.records?.brms||0 }}</div><div class="lbl">BRMS</div></el-card></el-col>
                <el-col :span="4"><el-card><div class="num">{{ adminDash.records?.zblims||0 }}</div><div class="lbl">ZBLIMS</div></el-card></el-col>
                <el-col :span="4"><el-card><div class="num">{{ adminDash.records?.dcslims||0 }}</div><div class="lbl">DCSLIMS</div></el-card></el-col>
              </el-row>
            </el-tab-pane>
            <el-tab-pane v-if="canManageUsers" label="用户管理" name="users">
              <el-space style="margin-bottom:12px">
                <el-button type="primary" @click="openUserCreate">新增用户</el-button>
                <el-button @click="loadAdminUsers">刷新</el-button>
              </el-space>
              <el-table :data="adminUsers" border size="small">
                <el-table-column prop="username" label="用户名" width="120" />
                <el-table-column prop="full_name" label="姓名" width="120" />
                <el-table-column prop="role" label="角色" width="100">
                  <template #default="{row}">
                    <el-tag size="small" :type="row.role==='admin'?'warning':row.role==='viewer'?'info':'success'">{{ row.role }}</el-tag>
                  </template>
                </el-table-column>
                <el-table-column prop="grant_count" label="授权项目" width="90" />
                <el-table-column prop="is_active" label="状态" width="80">
                  <template #default="{row}"><el-tag :type="row.is_active?'success':'danger'" size="small">{{ row.is_active?'启用':'停用' }}</el-tag></template>
                </el-table-column>
                <el-table-column label="操作" min-width="160">
                  <template #default="{row}">
                    <el-button link type="primary" size="small" @click="openUserEdit(row)">编辑/授权</el-button>
                    <el-button v-if="row.username!=='root'" link type="danger" size="small" @click="removeUser(row)">删除</el-button>
                  </template>
                </el-table-column>
              </el-table>
            </el-tab-pane>
            <el-tab-pane v-if="canManageSystem" label="项目管理" name="projects">
              <el-space style="margin-bottom:12px">
                <el-button type="primary" @click="openProjectCreate">新建项目</el-button>
                <el-button @click="loadAdminProjects">刷新</el-button>
              </el-space>
              <el-table :data="projects" border size="small">
                <el-table-column prop="name" label="名称" min-width="140" />
                <el-table-column prop="description" label="说明" min-width="160" />
                <el-table-column label="颜色" width="100">
                  <template #default="{row}"><span :style="{color:row.color}">●</span> {{ row.color }}</template>
                </el-table-column>
                <el-table-column label="操作" width="140" fixed="right">
                  <template #default="{row}">
                    <el-button link type="primary" size="small" @click="openProjectEdit(row)">编辑</el-button>
                    <el-button v-if="isRoot" link type="danger" size="small" @click="removeProject(row)">删除</el-button>
                  </template>
                </el-table-column>
              </el-table>
            </el-tab-pane>
            <el-tab-pane v-if="canManageSystem" label="物种纲对照" name="species">
              <el-space style="margin-bottom:12px" wrap>
                <el-button size="small" @click="loadSpeciesClass">刷新</el-button>
                <el-button size="small" type="primary" @click="autoSeedSpeciesClass(false)">从库内物种自动推测</el-button>
                <el-button size="small" type="warning" @click="autoSeedSpeciesClass(true)">重新推测并覆盖</el-button>
              </el-space>
              <el-form inline style="margin-bottom:12px">
                <el-form-item label="物种名称"><el-input v-model="speciesClassForm.host_species" placeholder="如：Myotis chinensis" style="width:180px" /></el-form-item>
                <el-form-item label="纲"><el-input v-model="speciesClassForm.taxonomic_class" placeholder="如：哺乳纲" style="width:120px" /></el-form-item>
                <el-form-item label="备注"><el-input v-model="speciesClassForm.notes" style="width:160px" /></el-form-item>
                <el-form-item><el-button type="primary" @click="saveSpeciesClass">保存</el-button></el-form-item>
              </el-form>
              <el-table :data="speciesClassItems" v-loading="speciesClassLoading" border size="small" max-height="480">
                <el-table-column prop="host_species" label="物种" min-width="160" />
                <el-table-column prop="taxonomic_class" label="纲" width="120" />
                <el-table-column prop="notes" label="备注" min-width="140" show-overflow-tooltip />
                <el-table-column label="操作" width="80">
                  <template #default="{row}">
                    <el-button link type="danger" size="small" @click="deleteSpeciesClass(row)">删除</el-button>
                  </template>
                </el-table-column>
              </el-table>
            </el-tab-pane>
            <el-tab-pane v-if="canManageUsers" label="操作审计" name="audit">
              <el-button size="small" style="margin-bottom:8px" @click="loadAdminAudit">刷新</el-button>
              <el-table :data="adminAudit" border size="small" max-height="480">
                <el-table-column prop="created_at" label="时间" width="170" />
                <el-table-column prop="action" label="操作" width="140" />
                <el-table-column prop="target_type" label="对象" width="80" />
                <el-table-column prop="target_id" label="ID" width="120" show-overflow-tooltip />
                <el-table-column prop="detail" label="详情" min-width="200">
                  <template #default="{row}">{{ row.detail ? JSON.stringify(row.detail) : '—' }}</template>
                </el-table-column>
              </el-table>
            </el-tab-pane>
          </el-tabs>
          <el-dialog v-model="userDialog.open" :title="userDialog.mode==='create'?'新增用户':'编辑用户'" width="720px" top="6vh">
            <el-tabs v-model="userDialog.tab">
              <el-tab-pane label="账号信息" name="basic">
                <el-form label-width="96px" style="max-width:520px;margin-top:8px">
                  <el-form-item label="用户名" required>
                    <el-input v-model="userDialog.form.username" :disabled="userDialog.mode==='edit' && userDialog.form.username==='root'" placeholder="登录名" />
                  </el-form-item>
                  <el-form-item :label="userDialog.mode==='create'?'密码':'新密码'" :required="userDialog.mode==='create'">
                    <el-input v-model="userDialog.form.password" type="password" :placeholder="userDialog.mode==='edit'?'留空则不修改密码':''" show-password />
                  </el-form-item>
                  <el-form-item label="姓名"><el-input v-model="userDialog.form.full_name" /></el-form-item>
                  <el-form-item label="邮箱"><el-input v-model="userDialog.form.email" /></el-form-item>
                  <el-form-item label="角色">
                    <el-select v-model="userDialog.form.role" style="width:100%">
                      <el-option label="普通用户 user" value="user" />
                      <el-option label="只读 viewer" value="viewer" />
                      <el-option label="平台管理员 admin" value="admin" />
                    </el-select>
                  </el-form-item>
                  <el-form-item label="启用"><el-switch v-model="userDialog.form.is_active" /></el-form-item>
                </el-form>
              </el-tab-pane>
              <el-tab-pane v-if="userDialog.form.role!=='admin' && userDialog.form.role!=='root'" label="授权项目" name="grants">
                <p style="color:#666;font-size:13px;margin:8px 0">勾选各归属项目的查看/导入/编辑/删除权限</p>
                <el-table :data="userDialog.grants" border size="small" max-height="360">
                  <el-table-column prop="project_name" label="归属项目" min-width="140" />
                  <el-table-column label="查看" width="64"><template #default="{row}"><el-checkbox v-model="row.can_view" /></template></el-table-column>
                  <el-table-column label="导入" width="64"><template #default="{row}"><el-checkbox v-model="row.can_import" /></template></el-table-column>
                  <el-table-column label="编辑" width="64"><template #default="{row}"><el-checkbox v-model="row.can_edit" /></template></el-table-column>
                  <el-table-column label="删除" width="64"><template #default="{row}"><el-checkbox v-model="row.can_delete" /></template></el-table-column>
                </el-table>
              </el-tab-pane>
            </el-tabs>
            <template #footer>
              <el-button @click="userDialog.open=false">取消</el-button>
              <el-button type="primary" :loading="userDialog.saving" @click="saveUserDialog">保存</el-button>
            </template>
          </el-dialog>
          <el-dialog v-model="projectDialog.open" :title="projectDialog.mode==='create'?'新建归属项目':'编辑归属项目'" width="480px">
            <el-form label-width="80px">
              <el-form-item label="名称" required><el-input v-model="projectDialog.form.name" /></el-form-item>
              <el-form-item label="说明"><el-input v-model="projectDialog.form.description" type="textarea" :rows="3" /></el-form-item>
              <el-form-item label="颜色"><el-color-picker v-model="projectDialog.form.color" /></el-form-item>
            </el-form>
            <template #footer>
              <el-button @click="projectDialog.open=false">取消</el-button>
              <el-button type="primary" :loading="projectDialog.saving" @click="saveProjectDialog">{{ projectDialog.mode==='create'?'创建':'保存' }}</el-button>
            </template>
          </el-dialog>
        </template>

        <!-- 文件转换工具 -->
        <template v-if="page==='conversion'">
          <div class="module-panel conversion">
            <h4>华大送样表 → BRMS 入库表</h4>
            <div class="conv-body">
              <p class="conv-desc">
                按「样本容器类型 + 样本容器规格」优先匹配入库模板；DNA/RNA 再按样本类型收窄。
                孔板按 X-1、X-2… 编排，每板 96 孔（A1–H12）。红色字段为模板必填项。
              </p>

              <el-radio-group v-model="conv.mode" style="margin-bottom:16px" @change="onConvModeChange">
                <el-radio-button value="auto">上传自动识别</el-radio-button>
                <el-radio-button value="manual">预选容器后选模板</el-radio-button>
              </el-radio-group>

              <div v-if="conv.mode==='manual'" class="conv-filter-bar">
                <el-select v-model="conv.containerType" clearable filterable placeholder="样本容器类型" style="width:160px" @change="refreshManualTemplates">
                  <el-option v-for="t in conv.options.container_types" :key="t" :label="t" :value="t" />
                </el-select>
                <el-select v-model="conv.containerSpec" clearable filterable placeholder="样本容器规格" style="width:140px" @change="refreshManualTemplates">
                  <el-option v-for="s in conv.options.container_specs" :key="s" :label="s" :value="s" />
                </el-select>
                <el-select v-model="conv.sampleType" clearable filterable placeholder="样本类型（可选）" style="width:160px" @change="refreshManualTemplates">
                  <el-option v-for="t in conv.options.sample_types" :key="t" :label="t" :value="t" />
                </el-select>
                <el-button :loading="conv.filterLoading" @click="refreshManualTemplates">刷新模板</el-button>
              </div>

              <el-upload
                drag
                :auto-upload="false"
                :limit="1"
                accept=".xlsx,.xls"
                v-model:file-list="conv.fileList"
                :on-change="onConvFileChange"
                :on-remove="onConvFileRemove"
                style="margin-bottom:16px"
              >
                <div class="el-upload__text">将华大送样表格拖到此处，或 <em>点击上传</em></div>
                <template #tip>
                  <div class="el-upload__tip">支持「核酸送样表格 / 送样表格」；示例行自动跳过</div>
                </template>
              </el-upload>

              <div v-if="conv.mode==='auto'" style="margin-bottom:12px">
                <el-button type="primary" :loading="conv.analyzing" :disabled="!conv.file" @click="analyzeConversionFile">识别模板</el-button>
              </div>

              <div v-if="conv.mode==='auto' && conv.analyze" class="conv-analyze">
                <el-alert
                  type="info"
                  :closable="false"
                  show-icon
                  style="margin-bottom:12px"
                  :title="('文件 ' + conv.analyze.file_name + ' · 有效 ' + conv.analyze.total_rows + ' 行') + (conv.analyze.skipped_example_rows ? ('（跳过示例 ' + conv.analyze.skipped_example_rows + ' 行）') : '')"
                />
                <el-alert
                  v-if="conv.analyze.no_template_match"
                  type="error"
                  :closable="false"
                  show-icon
                  style="margin-bottom:12px"
                  :title="conv.analyze.contact_hint || '没有满足要求的入库模板，请联系管理员郭金旦'"
                  description="请勿强行转换或自行套用其他模板。"
                />
                <el-alert
                  v-for="(w, i) in (conv.analyze.warnings || []).filter(x => !conv.analyze.no_template_match || x !== conv.analyze.contact_hint)"
                  :key="'w'+i"
                  type="warning"
                  :closable="false"
                  :title="w"
                  style="margin-bottom:8px"
                />
                <h5 style="margin:12px 0 8px">样本分组与候选模板</h5>
                <el-alert
                  v-if="(conv.analyze.all_matched_templates||[]).length > 1 && !conv.selectedTemplate"
                  type="warning"
                  :closable="false"
                  show-icon
                  style="margin-bottom:10px"
                  title="请点击下方候选模板进行确认（可多选一）"
                />
                <el-table :data="conv.analyze.groups || []" size="small" border style="margin-bottom:12px">
                  <el-table-column prop="container_type" label="容器类型" width="100" />
                  <el-table-column prop="container_spec" label="容器规格" width="90" />
                  <el-table-column prop="sample_type" label="样本类型" width="90" />
                  <el-table-column prop="seq_type" label="测序类型" width="100" />
                  <el-table-column prop="row_count" label="行数" width="64" />
                  <el-table-column label="候选模板（点击选择）" min-width="280">
                    <template #default="{row}">
                      <div class="conv-tpl-list" style="gap:8px">
                        <div
                          v-for="t in row.matched_templates"
                          :key="t.file_name"
                          class="conv-tpl-row"
                          :class="{ active: conv.selectedTemplate===t.file_name }"
                          style="padding:8px 10px"
                          @click="selectConvTemplate(t.file_name)"
                        >
                          <div class="conv-tpl-row-title">{{ templateLabel(t) }}</div>
                          <div class="conv-tpl-row-meta">{{ t.file_name }}</div>
                        </div>
                      </div>
                      <span v-if="!(row.matched_templates||[]).length" style="color:#f56c6c">无匹配 — 请联系管理员郭金旦</span>
                    </template>
                  </el-table-column>
                </el-table>
                <el-table v-if="(conv.analyze.preview_rows||[]).length" :data="conv.analyze.preview_rows" size="small" border max-height="240">
                  <el-table-column prop="客户样本名称" label="客户样本名称" min-width="140" />
                  <el-table-column prop="样本容器类型" label="容器类型" width="100" />
                  <el-table-column prop="样本容器规格" label="规格" width="90" />
                  <el-table-column prop="样本类型" label="样本类型" width="90" />
                  <el-table-column prop="体积" label="体积" width="90" />
                  <el-table-column prop="物种来源" label="物种来源" width="110" />
                </el-table>
              </div>

              <div v-if="conv.mode==='manual'" class="conv-manual-list" v-loading="conv.filterLoading">
                <h5 style="margin:8px 0 12px">符合条件的模板（{{ conv.filteredTemplates.length }}）</h5>
                <el-alert
                  v-if="(conv.containerType || conv.containerSpec || conv.sampleType) && !conv.filteredTemplates.length"
                  type="error"
                  :closable="false"
                  show-icon
                  style="margin-bottom:12px"
                  title="没有满足要求的入库模板，请勿强行转换，请联系管理员「郭金旦」"
                />
                <el-empty v-else-if="!conv.filteredTemplates.length" description="请选择容器类型/规格以筛选模板" :image-size="64" />
                <div v-else class="conv-tpl-list">
                  <div
                    v-for="t in conv.filteredTemplates"
                    :key="t.file_name"
                    class="conv-tpl-row"
                    :class="{ active: conv.selectedTemplate === t.file_name }"
                    @click="selectConvTemplate(t.file_name)"
                  >
                    <el-radio
                      :model-value="conv.selectedTemplate"
                      :value="t.file_name"
                      @click.stop
                      @change="selectConvTemplate(t.file_name)"
                    >&nbsp;</el-radio>
                    <div class="conv-tpl-row-body">
                      <div class="conv-tpl-row-title">{{ templateLabel(t) }}</div>
                      <div class="conv-tpl-row-meta">{{ t.file_name }}</div>
                      <div class="conv-tpl-req">必填：{{ (t.required_fields||[]).join('、') || '—' }}</div>
                    </div>
                  </div>
                </div>
              </div>

              <div class="wizard-actions" style="justify-content:flex-start;margin-top:20px;flex-wrap:wrap;gap:8px">
                <el-button
                  v-if="convCanSplit"
                  type="primary"
                  :loading="conv.converting"
                  :disabled="!conv.file || (conv.analyze && conv.analyze.no_template_match)"
                  @click="runSplitConversion"
                >拆分转换并下载（{{ conv.analyze?.split_group_count || 0 }} 个表）</el-button>
                <el-button
                  :type="convCanSplit && (conv.analyze?.groups||[]).length > 1 ? 'default' : 'primary'"
                  :loading="conv.converting"
                  :disabled="!conv.file || !conv.selectedTemplate || (conv.analyze && conv.analyze.no_template_match)"
                  @click="runConversion"
                >{{ convCanSplit && (conv.analyze?.groups||[]).length > 1 ? '仅转换已选模板' : '确认转换并下载' }}</el-button>
                <el-tag v-if="conv.selectedTemplate" type="success">已选：{{ conv.selectedTemplate }}</el-tag>
                <el-button @click="resetConversion()">重置</el-button>
              </div>

              <div v-if="conv.splitResult" class="conv-result-panel">
                <h5>拆分转换结果（{{ conv.splitResult.part_count }} 个入库表）</h5>
                <el-alert
                  type="error"
                  :closable="false"
                  show-icon
                  style="margin-bottom:12px"
                  :title="conv.splitResult.upload_check_reminder || '上传此表到 BRMS 前请务必人工检查一遍；发现任何系统 bug 请联系管理员「郭金旦」。'"
                />
                <div class="conv-result-meta" style="margin-bottom:12px">
                  共处理 {{ conv.splitResult.total_rows }} 行样本
                  <el-button link type="primary" style="margin-left:8px" @click="downloadBase64Zip(conv.splitResult.zip_base64, conv.splitResult.zip_file)">重新下载压缩包</el-button>
                </div>
                <el-alert
                  v-for="(w, i) in (conv.splitResult.warnings || []).filter(x => x !== conv.splitResult.upload_check_reminder)"
                  :key="'sw'+i"
                  type="warning"
                  :closable="false"
                  :title="w"
                  style="margin-bottom:8px"
                />
                <div
                  v-for="(part, idx) in (conv.splitResult.parts || [])"
                  :key="part.output_file"
                  class="conv-split-part"
                >
                  <div class="conv-split-part-head">
                    <strong>分组 {{ idx + 1 }}</strong>
                    · {{ part.group?.sample_type }} / {{ part.group?.container_type }}{{ part.group?.container_spec }}
                    <span v-if="part.group?.seq_type"> / {{ part.group.seq_type }}</span>
                    · {{ part.converted_rows }} 行
                  </div>
                  <el-alert
                    type="success"
                    :closable="false"
                    show-icon
                    :title="part.guide?.brms_upload_tip || ('在BRMS系统中 样本相关信息 选择第' + part.template_id + '个模板上传样本信息')"
                    style="margin:8px 0"
                  />
                  <el-alert
                    type="warning"
                    :closable="false"
                    show-icon
                    style="margin-bottom:8px"
                    :title="part.guide?.upload_check_reminder || '上传此表前请务必人工检查一遍；发现任何系统 bug 请联系管理员「郭金旦」。'"
                  />
                  <div class="conv-result-meta">
                    模板编号 {{ part.template_id }} · {{ part.template_file }}
                    <el-button link type="primary" style="margin-left:8px" @click="downloadBase64Xlsx(part.content_base64, part.output_file)">下载此表</el-button>
                  </div>
                  <div v-if="(part.sample_names||[]).length" class="conv-sample-names">
                    样本示例：{{ (part.sample_names || []).join('、') }}{{ part.converted_rows > (part.sample_names||[]).length ? '…' : '' }}
                  </div>
                </div>
                <div v-if="(conv.splitResult.skipped_groups||[]).length" style="margin-top:14px">
                  <h5>未能自动转换的分组</h5>
                  <el-alert
                    v-for="(g, i) in conv.splitResult.skipped_groups"
                    :key="'skip'+i"
                    type="error"
                    :closable="false"
                    style="margin-bottom:8px"
                    :title="(g.container_type || '') + '/' + (g.container_spec || '') + ' · ' + (g.sample_type || '') + '（' + (g.row_count || 0) + ' 行）'"
                    :description="g.reason || '请联系管理员郭金旦'"
                  />
                </div>
                <h5 style="margin-top:16px">运输信息（各组共用）</h5>
                <el-alert
                  v-if="conv.splitResult.need_manual_check"
                  type="warning"
                  :closable="false"
                  show-icon
                  :title="conv.splitResult.manual_check_hint || '部分运输信息未能提取，请手动检查'"
                  style="margin-bottom:10px"
                />
                <el-descriptions :column="1" border size="small" class="conv-transport-desc">
                  <el-descriptions-item v-for="item in convSplitTransportEntries" :key="item.key" :label="item.key">
                    <span :class="{ 'conv-empty': item.empty }">{{ item.value }}</span>
                  </el-descriptions-item>
                </el-descriptions>
              </div>

              <div v-if="conv.result" class="conv-result-panel">
                <h5>转换结果指引</h5>
                <el-alert
                  type="success"
                  :closable="false"
                  show-icon
                  :title="conv.result.guide?.brms_upload_tip || ('在BRMS系统中 样本相关信息 选择第' + conv.result.template_id + '个模板上传样本信息')"
                  style="margin-bottom:12px"
                />
                <el-alert
                  type="error"
                  :closable="false"
                  show-icon
                  style="margin-bottom:12px"
                  :title="conv.result.guide?.upload_check_reminder || '上传此表到 BRMS 前请务必人工检查一遍；发现任何系统 bug 请联系管理员「郭金旦」。'"
                />
                <div class="conv-result-meta">
                  已转换 {{ conv.result.converted_rows }} 行 · 模板编号 {{ conv.result.template_id }}
                  <el-button link type="primary" style="margin-left:8px" @click="downloadBase64Xlsx(conv.result.content_base64, conv.result.output_file)">重新下载入库表</el-button>
                </div>
                <h5 style="margin-top:16px">运输信息</h5>
                <el-alert
                  v-if="conv.result.guide?.need_manual_check"
                  type="warning"
                  :closable="false"
                  show-icon
                  :title="conv.result.guide.manual_check_hint || '部分运输信息未能提取，请手动检查'"
                  style="margin-bottom:10px"
                />
                <el-descriptions :column="1" border size="small" class="conv-transport-desc">
                  <el-descriptions-item v-for="item in convTransportEntries" :key="item.key" :label="item.key">
                    <span :class="{ 'conv-empty': item.empty }">{{ item.value }}</span>
                  </el-descriptions-item>
                </el-descriptions>
              </div>
            </div>
          </div>
        </template>

        <!-- 模块：数据总览表 -->
        <template v-if="['brms','zblims','dcslims','labexp'].includes(page) && !uploadOpen">
          <div class="module-filter-bar">
            <span style="font-weight:600;color:#475569">列表筛选</span>
            <el-select v-model="modFilter.project_id" placeholder="不限项目" clearable style="width:200px" @change="onModFilterChange">
              <el-option label="不限项目" :value="null" />
              <el-option v-for="p in projects" :key="p.id" :label="p.name" :value="p.id">
                <span :style="{color:p.color}">●</span> {{ p.name }}
              </el-option>
            </el-select>
            <el-select v-model="modFilter.year" style="width:120px" @change="onModFilterChange">
              <el-option v-for="opt in yearOptions" :key="'mod-'+String(opt.value)" :label="opt.label" :value="opt.value" />
            </el-select>
            <el-button type="primary" size="small" @click="onModFilterChange">应用筛选</el-button>
          </div>
          <el-card style="margin-bottom:12px">
            <p style="margin:0 0 12px;color:#666">{{ MODULES[page].desc }}</p>
            <el-space wrap>
              <el-button type="primary" @click="openUpload">批量导入（可编辑预览）</el-button>
              <template v-if="importTemplateConfig">
                <el-button
                  v-for="d in importTemplateConfig.downloads"
                  :key="d.file"
                  tag="a"
                  :href="templateDownloadHref(d.file)"
                  download
                  :title="d.hint || ''"
                >{{ d.label }}</el-button>
              </template>
              <el-button v-if="page==='brms'" @click="mod.manualOpen=true">手动录入单条</el-button>
              <el-button @click="loadModuleRecords(page)">刷新列表</el-button>
              <el-button @click="openExportDialog">导出 Excel</el-button>
              <template v-if="hasAnyEdit">
                <el-divider direction="vertical" />
                <el-switch v-model="adminInlineEdit" active-text="表格内联编辑" />
                <el-button v-if="adminInlineEdit" type="success" size="small" @click="saveInlineRows">保存表格修改</el-button>
                <el-button type="warning" size="small" :disabled="!selectedCount" @click="openBatchEditDialog()">批量修改({{ selectedCount }})</el-button>
                <el-button type="danger" size="small" :disabled="!selectedCount" @click="batchDeleteRecords()">批量删除({{ selectedCount }})</el-button>
              </template>
            </el-space>
            <el-collapse v-if="importTemplateConfig" style="margin-top:12px" accordion>
              <el-collapse-item title="空白模板说明 · 关键字段与上传要求" name="guide">
                <ul style="margin:0 0 10px 18px;color:#475569;font-size:13px;line-height:1.7">
                  <li v-for="(t,i) in importTemplateConfig.uploadTips" :key="'tip'+i">{{ t }}</li>
                </ul>
                <el-table :data="importTemplateConfig.fields" border size="small" style="max-width:920px">
                  <el-table-column prop="name" label="字段" min-width="200" />
                  <el-table-column label="必填" width="72">
                    <template #default="{row}">
                      <el-tag v-if="row.required===true" type="danger" size="small">是</el-tag>
                      <el-tag v-else-if="row.required==='条件'" type="warning" size="small">条件</el-tag>
                      <el-tag v-else type="info" size="small">否</el-tag>
                    </template>
                  </el-table-column>
                  <el-table-column prop="note" label="填写 / 上传说明" min-width="320" show-overflow-tooltip />
                </el-table>
                <p style="margin:10px 0 0;font-size:12px;color:#64748b">
                  模版含一行示例数据，上传时自动跳过；「填写说明」表可保留，不会导入。
                </p>
              </el-collapse-item>
            </el-collapse>
          </el-card>
          <el-card>
            <template #header>
              <span>{{ MODULES[page].title }} — 已导入数据（<strong :key="'cnt-'+recordsTotal[page]">{{ recordsTotal[page] }}</strong> 条）</span>
            </template>
            <el-table ref="recordsTableRef" :data="moduleRecords[page]" v-loading="recordsLoading"
              :key="'tbl-'+page+'-'+recordsQuery.page+'-'+moduleTableColumns.length"
              border stripe size="small" max-height="520"
              @selection-change="onRecordSelectionChange"
              @sort-change="onRecordsSortChange"
              @filter-change="onRecordsFilterChange">
              <el-table-column v-if="hasAnyEdit" type="selection" width="42" fixed />
              <el-table-column v-for="c in moduleTableColumns" :key="c.prop"
                :column-key="c.prop" :prop="c.prop" :label="c.label" :width="c.width" :min-width="c.minWidth"
                :fixed="c.fixed" :sortable="c.prop === 'id' ? false : 'custom'"
                :show-overflow-tooltip="c.showOverflowTooltip !== false && !isInlineCol(c.prop)"
                :filters="c.noFilter ? undefined : colFiltersFor(c.prop)"
                :filter-method="c.noFilter ? undefined : remoteFilterMethod"
                filter-placement="bottom-end">
                <template #default="{row}">
                  <el-input v-if="isInlineCol(c.prop)" v-model="row[c.prop]" size="small" clearable />
                  <el-link v-else-if="c.prop==='id'" type="info" style="font-family:monospace;font-size:11px"
                    @click="openHubLookup(row.id)">{{ row.id }}</el-link>
                  <el-link v-else-if="isHubLinkCol(c.prop, page)" type="primary"
                    @click="openHubLookup(hubLinkValue(row,c))">{{ cellFmt(c, row) }}</el-link>
                  <el-tag v-else-if="c.prop==='lifecycle_label'" size="small"
                    :type="row.lifecycle_status==='sequencing'?'success':row.lifecycle_status==='extraction'?'warning':'info'">{{ cellFmt(c, row) }}</el-tag>
                  <el-tag v-else-if="c.prop==='project_name' && row.project_name" size="small"
                    :color="row.project_color" effect="plain">{{ row.project_name }}</el-tag>
                  <span v-else>{{ cellFmt(c, row) }}</span>
                </template>
              </el-table-column>
              <el-table-column label="操作" :width="hasAnyEdit ? 150 : 72" fixed="right">
                <template #default="{row}">
                  <el-button link type="primary" size="small" @click.stop="openRecordDetail(row)">查看</el-button>
                  <el-button v-if="canEditRecord(row)" link type="primary" size="small" @click.stop="openEditRecord(row)">编辑</el-button>
                  <el-button v-if="canDeleteRecord(row)" link type="danger" size="small" @click.stop="deleteRecord(row)">删除</el-button>
                </template>
              </el-table-column>
            </el-table>
            <div style="margin-top:12px;display:flex;justify-content:flex-end">
              <el-pagination
                v-model:current-page="recordsQuery.page"
                v-model:page-size="recordsQuery.pageSize"
                :page-sizes="[20, 50, 100, 200]"
                layout="total, sizes, prev, pager, next, jumper"
                :total="recordsTotal[page]"
                @current-change="onRecordsPageChange"
                @size-change="onRecordsPageSizeChange"
              />
            </div>
          </el-card>

          <el-card header="最近导入批次" style="margin-top:12px" v-loading="importHistoryLoading">
            <p style="margin:0 0 8px;color:#64748b;font-size:12px">{{ importRevokeHint }}</p>
            <el-table :data="importHistory" border size="small" max-height="220" empty-text="暂无导入记录">
              <el-table-column prop="created_at" label="上传时间" width="155" />
              <el-table-column prop="file_name" label="文件" min-width="140" show-overflow-tooltip />
              <el-table-column prop="project_name" label="归属项目" width="120" show-overflow-tooltip />
              <el-table-column label="结果" width="100">
                <template #default="{row}">成功 {{ row.success_rows }} / {{ row.total_rows }}</template>
              </el-table-column>
              <el-table-column prop="uploaded_by_name" label="上传人" width="90" />
              <el-table-column label="状态" width="88">
                <template #default="{row}">
                  <el-tag v-if="row.revoked_at" type="info" size="small">已撤回</el-tag>
                  <el-tag v-else type="success" size="small">有效</el-tag>
                </template>
              </el-table-column>
              <el-table-column label="操作" width="100" fixed="right">
                <template #default="{row}">
                  <el-button v-if="row.can_revoke" link type="danger" size="small" @click="revokeImportLog(row)">撤回</el-button>
                  <span v-else-if="row.revoke_hint" style="font-size:11px;color:#94a3b8">{{ row.revoke_hint }}</span>
                </template>
              </el-table-column>
            </el-table>
            <el-button size="small" style="margin-top:8px" @click="loadImportHistory">刷新批次列表</el-button>
          </el-card>

          <el-dialog v-model="exportDialog.open" title="导出 Excel" width="520px">
            <el-form label-width="100px">
              <el-form-item label="导出行">
                <el-radio-group v-model="exportDialog.rowScope">
                  <el-radio-button value="selected" :disabled="exportDialog.source==='module' ? !selectedCount : !(hubSubSelection[exportDialog.hubModule]||[]).length">
                    已选行 ({{ exportDialog.source==='module' ? selectedCount : (hubSubSelection[exportDialog.hubModule]||[]).length }})
                  </el-radio-button>
                  <el-radio-button value="all">{{ exportDialog.source==='hub' ? '当前样本全部' : '当前筛选全部（全库）' }}</el-radio-button>
                </el-radio-group>
              </el-form-item>
              <el-form-item label="导出列">
                <el-checkbox-group v-model="exportDialog.selectedColProps">
                  <el-checkbox v-for="c in exportDialog.exportColumns" :key="c.prop" :label="c.prop" style="width:46%;margin:4px 0">{{ c.label }}</el-checkbox>
                </el-checkbox-group>
                <div style="margin-top:8px">
                  <el-button size="small" link type="primary" @click="exportDialog.selectedColProps=exportDialog.exportColumns.map(x=>x.prop)">全选</el-button>
                  <el-button size="small" link @click="exportDialog.selectedColProps=[]">清空</el-button>
                </div>
              </el-form-item>
            </el-form>
            <template #footer>
              <el-button @click="exportDialog.open=false">取消</el-button>
              <el-button type="primary" @click="confirmTableExport">下载</el-button>
            </template>
          </el-dialog>
        </template>

        <!-- 导入：上传 + 可编辑预览 + 确认 -->
        <template v-if="['brms','zblims','dcslims','labexp'].includes(page) && uploadOpen">
          <el-card v-loading="mod.loading" style="margin-bottom:12px">
            <template #header>{{ MODULES[page].title }} — 导入</template>
            <div v-if="importTemplateConfig" class="import-template-bar">
              <span style="font-weight:600;color:#475569;margin-right:8px">空白模板</span>
              <el-button
                v-for="d in importTemplateConfig.downloads"
                :key="'up-'+d.file"
                tag="a"
                :href="templateDownloadHref(d.file)"
                download
                size="small"
                :title="d.hint || ''"
              >{{ d.label }}</el-button>
              <span style="color:#888;font-size:12px;margin-left:8px">官方华大表结构（非简化版）；填写后上传</span>
            </div>
            <el-alert v-if="importTemplateConfig" :closable="false" type="info" style="margin-bottom:12px">
              <template #title>上传要求</template>
              <ul style="margin:4px 0 0 18px;padding:0;font-size:13px;line-height:1.65">
                <li v-for="(t,i) in importTemplateConfig.uploadTips" :key="'upt'+i">{{ t }}</li>
              </ul>
            </el-alert>
            <el-table v-if="importTemplateConfig" :data="importTemplateConfig.fields" border size="small"
              style="margin-bottom:12px;max-width:960px" max-height="220">
              <el-table-column prop="name" label="关键字段" min-width="180" />
              <el-table-column label="必填" width="72">
                <template #default="{row}">
                  <el-tag v-if="row.required===true" type="danger" size="small">是</el-tag>
                  <el-tag v-else-if="row.required==='条件'" type="warning" size="small">条件</el-tag>
                  <el-tag v-else type="info" size="small">否</el-tag>
                </template>
              </el-table-column>
              <el-table-column prop="note" label="填写说明" min-width="280" show-overflow-tooltip />
            </el-table>
            <el-upload drag :auto-upload="false" :limit="1" accept=".xlsx,.xls"
              :on-change="onModFileChange" :on-remove="onModFileRemove" :file-list="mod.fileList">
              <div style="padding:16px">选择 Excel 后自动进入预览（可编辑单元格）</div>
            </el-upload>
            <el-divider v-if="page!=='labexp'">或</el-divider>
            <el-button v-if="page!=='labexp'" @click="mod.manualOpen=true; mod.preview=null">手动添加行到预览表</el-button>
            <el-checkbox v-if="page!=='labexp'" v-model="mod.ignoreErrors" style="margin-left:16px">忽略无法关联 BRMS 的行</el-checkbox>
            <el-button style="margin-left:12px" @click="uploadOpen=false; resetImportState()">返回列表</el-button>
            <div v-if="page!=='labexp' && !isMixedPoolImport" class="import-project-bar">
              <span style="font-weight:600;margin-right:8px">归属项目 <span style="color:#f56c6c">*</span></span>
              <el-select v-model="importProject.project_id" filterable placeholder="选择已有项目" style="width:220px;margin-right:8px" clearable>
                <el-option v-for="p in projects" :key="p.id" :label="p.name" :value="p.id">
                  <span :style="{color:p.color}">●</span> {{ p.name }}
                </el-option>
              </el-select>
              <span style="color:#888;margin:0 8px">或新建</span>
              <el-input v-model="importProject.new_name" placeholder="如：厦大候鸟项目" style="width:200px" clearable />
            </div>
            <div v-else-if="page==='labexp'" class="import-project-bar" style="margin-top:12px">
              <span style="color:#888;font-size:12px">实验管理按表格 E 列客户样本名、F 列项目匹配库内数据；无需选择归属项目。</span>
            </div>
            <div v-else-if="isMixedPoolImport" class="import-project-bar" style="margin-top:12px">
              <span style="color:#888;font-size:12px">混样登记按表格「归属项目」列匹配系统项目；无需选择本批次归属项目或送样时间。</span>
            </div>
            <div v-if="page!=='labexp' && page!=='dcslims' && !isMixedPoolImport && !(page==='brms' && brmsPerRowSubmitted)" class="import-project-bar" style="margin-top:12px">
              <span style="font-weight:600;margin-right:8px">送样时间 <span style="color:#f56c6c">*</span></span>
              <el-date-picker v-model="mod.submittedAt" type="date" value-format="YYYY-MM-DD"
                placeholder="本批次送样日期" style="width:180px" />
              <span style="color:#888;font-size:12px;margin-left:10px">BRMS 华大表可自动识别「送样日期」；枢纽首页按送样时间统计</span>
            </div>
            <div v-else-if="page==='dcslims'" class="import-project-bar" style="margin-top:12px">
              <span style="color:#888;font-size:12px">DCSLIMS 统计时间取表格「交付时间」列；缺失或无法解析时回退为上传时间，无需再选批次送样日期。</span>
            </div>
            <div v-else-if="page==='brms'" class="import-project-bar" style="margin-top:12px">
              <span style="color:#888;font-size:12px">本表每行含「送样时间」列，按行录入；支持 2026/1/1、2026-01-01、2026年1月1日 等格式，无法识别则不允许导入</span>
            </div>
          </el-card>

          <el-card v-if="mod.preview" header="导入预览（确认前可修改）" style="margin-bottom:12px">
            <el-alert :closable="false" type="info" style="margin-bottom:12px"
              :title="'文件: ' + (mod.preview.file_name||'—') + ' · 共 ' + mod.preview.total_rows + ' 行 · 待处理 ' + (mod.preview.actionable_row_count||mod.preview.rows.length) + ' 行 · 本次将录入 ' + selectedPreviewCount + ' 行' + (previewTruncated ? (' · 表中显示 ' + (mod.preview.display_row_count||mod.preview.rows.length) + ' 行') : '')"
            />
            <el-alert v-if="page==='labexp' && mod.preview.skipped_not_in_brms" :closable="false" type="warning" style="margin-bottom:12px"
              :title="'有 ' + mod.preview.skipped_not_in_brms + ' 行客户样本名不在 BRMS 或项目不匹配，已在下表标红，默认不导入'"
            />
            <el-alert v-if="page==='dcslims' && mod.preview.missing_delivery_time" :closable="false" type="warning" style="margin-bottom:12px"
              :title="'本批有 ' + mod.preview.missing_delivery_time + ' 行缺少有效「交付时间」，入库后将按上传时间参与统计'"
            />
            <el-alert v-if="mod.preview.skipped_identical_preview" :closable="false" type="info" style="margin-bottom:12px"
              :title="'已自动跳过 ' + mod.preview.skipped_identical_preview + ' 行与库内完全相同的记录（不在下表展示）'"
            />
            <el-alert v-if="page==='brms' && brmsKindSummary" :closable="false" type="success" style="margin-bottom:12px">
              <template #title>
                文件共 {{ brmsKindSummary.total_rows }} 行（全文件核酸 {{ brmsKindSummary.nucleic_rows }} · 非核酸 {{ brmsKindSummary.raw_rows }}）
                · 待处理新增 {{ brmsKindSummary.new_rows }} · 有差异 {{ brmsKindSummary.conflict_rows }}
                · 将录入 {{ brmsKindSummary.will_import }} 份（核酸 {{ brmsKindSummary.will_import_nucleic }} · 非核酸 {{ brmsKindSummary.will_import_raw }}）
              </template>
              <span v-if="brmsPerRowSubmitted" style="font-size:12px">样本类型为 DNA / RNA / 核酸 的记为核酸，其余为非核酸</span>
            </el-alert>
            <el-alert v-if="previewTruncated && mod.preview.actionable_row_count > mod.preview.display_row_count" :closable="false" type="warning" style="margin-bottom:12px"
              :title="'待处理共 ' + mod.preview.actionable_row_count + ' 行，下表展示前 ' + (mod.preview.display_row_count||mod.preview.preview_ui_limit||500) + ' 行（差异优先）。确认导入将按全部待处理行执行（本次将录入 ' + selectedPreviewCount + ' 行）；界面勾选仅影响已展示行。'"
            />
            <el-alert v-if="importDupSummary && (importDupSummary.new || importDupSummary.conflict)"
              :closable="false" :type="importDupSummary.unresolved ? 'warning' : 'success'" style="margin-bottom:12px">
              <template #title>
                记录校对：新增 {{ importDupSummary.new }} · 已跳过相同 {{ importDupSummary.identical }}
                · 信息有差异 {{ importDupSummary.conflict }}
                <span v-if="importDupSummary.unresolved"> — 尚有 {{ importDupSummary.unresolved }} 条待选择「跳过」或「覆盖」</span>
              </template>
              <div style="margin-top:8px;display:flex;flex-wrap:wrap;gap:8px;align-items:center">
                <el-radio-group v-model="importPreviewTab" size="small">
                  <el-radio-button value="new">新增 ({{ importPreviewTabCounts.new }})</el-radio-button>
                  <el-radio-button value="conflict">与库内有差异 ({{ importPreviewTabCounts.conflict }})</el-radio-button>
                </el-radio-group>
                <el-button size="small" @click="applyNewPreviewBatch(true)">新增行全部录入</el-button>
                <el-button size="small" @click="applyNewPreviewBatch(false)">新增行全部取消</el-button>
                <el-button size="small" @click="applyBrmsDupBatch('skip')">差异行全部跳过</el-button>
                <el-button size="small" type="warning" @click="applyBrmsDupBatch('overwrite')">差异行全部覆盖</el-button>
                <el-button size="small" @click="togglePreviewSelectAll(true)">当前页全选</el-button>
                <el-button size="small" @click="togglePreviewSelectAll(false)">当前页取消</el-button>
                <el-button v-if="page==='brms'" size="small" @click="reconcileBrmsPreview">重新校对</el-button>
              </div>
            </el-alert>
            <el-table :data="importPreviewDisplayRows" border size="small" max-height="420">
              <el-table-column width="52" fixed>
                <template #header>
                  <el-checkbox
                    :model-value="previewAllSelected"
                    :indeterminate="previewSelectIndeterminate"
                    @change="togglePreviewSelectAll"
                  />
                </template>
                <template #default="{row}">
                  <el-checkbox
                    v-model="row._selected"
                    :disabled="!!(row._errors||[]).length || (row._dup_status==='identical' && row._dup_action!=='overwrite')"
                    @change="(v) => onPreviewRowSelectChange(row, v)"
                  />
                </template>
              </el-table-column>
              <el-table-column v-if="['brms','zblims','dcslims'].includes(page)" label="校对" width="76" fixed>
                <template #default="{row}">
                  <el-tag v-if="row._dup_status==='new'" type="success" size="small">新增</el-tag>
                  <el-tag v-else-if="row._dup_status==='identical'" type="info" size="small">相同</el-tag>
                  <el-tag v-else-if="row._dup_status==='conflict'" type="warning" size="small">差异</el-tag>
                  <el-tag v-else size="small">—</el-tag>
                </template>
              </el-table-column>
              <el-table-column v-if="['brms','zblims','dcslims'].includes(page)" label="处理" width="200" fixed>
                <template #default="{row}">
                  <template v-if="row._dup_status==='conflict'">
                    <el-radio-group v-model="row._dup_action" size="small" @change="onBrmsDupActionChange(row)">
                      <el-radio-button value="skip">跳过</el-radio-button>
                      <el-radio-button value="overwrite">覆盖</el-radio-button>
                    </el-radio-group>
                    <el-button link type="primary" size="small" @click="openDupCompare(row)">对比</el-button>
                  </template>
                  <template v-else-if="row._dup_status==='identical'">
                    <span style="font-size:12px;color:#888">默认不上传</span>
                    <el-button link type="warning" size="small" @click="toggleBrmsIdenticalOverwrite(row)">
                      {{ row._dup_action==='overwrite' ? '取消覆盖' : '仍覆盖' }}
                    </el-button>
                  </template>
                  <span v-else style="font-size:12px;color:#888">—</span>
                </template>
              </el-table-column>
              <el-table-column width="70" fixed label="校验">
                <template #default="{row}">
                  <el-tag v-if="row._errors?.length" type="danger" size="small">{{ row._errors.length }}</el-tag>
                  <el-tag v-else-if="row._dup_status==='conflict' && !row._dup_action" type="warning" size="small">待选</el-tag>
                  <el-tag v-else type="success" size="small">OK</el-tag>
                </template>
              </el-table-column>
              <el-table-column v-for="c in previewColumns" :key="c.prop" :label="c.label" :min-width="c.minWidth" :fixed="c.fixed || undefined">
                <template #default="{row}">
                  <el-input v-model="row[c.prop]" size="small" clearable />
                </template>
              </el-table-column>
              <el-table-column width="60" fixed="right" label="操作">
                <template #default="{$index}">
                  <el-button link type="danger" size="small" @click="removePreviewRow($index)">删</el-button>
                </template>
              </el-table-column>
            </el-table>
            <div v-for="row in mod.preview.rows.filter(r=>r._errors?.length)" :key="row._row_id" style="margin-top:8px;font-size:12px;color:#c45656">
              {{ row._errors.join('；') }}
            </div>
            <div style="margin-top:16px">
              <el-button type="success" :loading="mod.loading" :disabled="!selectedPreviewCount" @click="commitModImport">
                确认导入数据库（{{ selectedPreviewCount }} 行）
              </el-button>
            </div>
          </el-card>

          <el-card header="最近导入批次" style="margin-top:12px" v-loading="importHistoryLoading">
            <p style="margin:0 0 8px;color:#64748b;font-size:12px">本人上传可在 3 天内撤回；系统 root 可随时撤回。撤回将删除该批次成功写入的全部记录。</p>
            <el-table :data="importHistory" border size="small" max-height="220" empty-text="暂无导入记录">
              <el-table-column prop="created_at" label="上传时间" width="155" />
              <el-table-column prop="file_name" label="文件" min-width="140" show-overflow-tooltip />
              <el-table-column prop="project_name" label="归属项目" width="120" show-overflow-tooltip />
              <el-table-column label="结果" width="100">
                <template #default="{row}">成功 {{ row.success_rows }} / {{ row.total_rows }}</template>
              </el-table-column>
              <el-table-column prop="uploaded_by_name" label="上传人" width="90" />
              <el-table-column label="状态" width="88">
                <template #default="{row}">
                  <el-tag v-if="row.revoked_at" type="info" size="small">已撤回</el-tag>
                  <el-tag v-else type="success" size="small">有效</el-tag>
                </template>
              </el-table-column>
              <el-table-column label="操作" width="100" fixed="right">
                <template #default="{row}">
                  <el-button v-if="row.can_revoke" link type="danger" size="small" @click="revokeImportLog(row)">撤回</el-button>
                  <span v-else-if="row.revoke_hint" style="font-size:11px;color:#94a3b8">{{ row.revoke_hint }}</span>
                </template>
              </el-table-column>
            </el-table>
            <el-button size="small" style="margin-top:8px" @click="loadImportHistory">刷新批次列表</el-button>
          </el-card>

          <el-dialog v-model="dupCompareDialog.open" :title="'样本对比：' + (dupCompareDialog.row?.['客户样本名称'] || dupCompareDialog.row?.sample_name || '')" width="640px" @closed="dupCompareDialog.row=null">
            <p v-if="dupCompareDialog.row?._dup_status==='identical'" style="color:#409eff;margin:0 0 12px">与库内记录完全一致，默认不重复导入。</p>
            <el-table v-if="dupCompareDialog.row" :data="dupCompareDialog.row._dup_diffs || []" border size="small" max-height="360">
              <el-table-column prop="label" label="字段" width="120" />
              <el-table-column label="库内已有">
                <template #default="{row}">{{ row.existing ?? '—' }}</template>
              </el-table-column>
              <el-table-column label="本次导入">
                <template #default="{row}">{{ row.incoming ?? '—' }}</template>
              </el-table-column>
            </el-table>
            <el-empty v-if="dupCompareDialog.row && !(dupCompareDialog.row._dup_diffs||[]).length" description="无字段差异" />
            <template #footer v-if="dupCompareDialog.row?._dup_status==='conflict'">
              <el-button @click="dupCompareDialog.row._dup_action='skip'; onBrmsDupActionChange(dupCompareDialog.row); dupCompareDialog.open=false">跳过不上传</el-button>
              <el-button type="warning" @click="dupCompareDialog.row._dup_action='overwrite'; onBrmsDupActionChange(dupCompareDialog.row); dupCompareDialog.open=false">覆盖库内记录</el-button>
            </template>
          </el-dialog>
        </template>

        <!-- 管理员批量修改：每条记录可改全部字段（样本名只读） -->
        <el-dialog v-model="batchDialog.open" :title="'批量编辑（'+batchDialog.rows.length+' 条）'" width="92%" top="4vh" @closed="batchDialog.rows=[]">
          <p style="color:#666;font-size:13px;margin:0 0 10px">每条样本可单独修改各列；<strong>样本名称不可批量修改</strong>（请用单条「编辑」改名称）。</p>
          <el-table :data="batchDialog.rows" border size="small" max-height="58vh">
            <el-table-column :prop="batchNameKey" label="样本名称（只读）" width="130" fixed show-overflow-tooltip />
            <el-table-column v-for="f in batchEditFields" :key="f.key" :label="f.label" :min-width="f.type==='textarea'?140:110">
              <template #default="{row}">
                <el-select v-if="f.type==='project'" v-model="row[f.key]" filterable clearable size="small" style="width:100%">
                  <el-option v-for="p in projects" :key="p.id" :label="p.name" :value="p.id" />
                </el-select>
                <el-select v-else-if="f.type==='select'" v-model="row[f.key]" size="small" clearable style="width:100%">
                  <el-option v-for="o in f.options" :key="o.v" :label="o.l" :value="o.v" />
                </el-select>
                <el-switch v-else-if="f.type==='bool'" v-model="row[f.key]" />
                <el-input v-else-if="f.type==='textarea'" v-model="row[f.key]" type="textarea" :rows="2" size="small" />
                <el-input v-else-if="f.type==='number'" v-model="row[f.key]" size="small" clearable />
                <el-input v-else v-model="row[f.key]" size="small" clearable />
              </template>
            </el-table-column>
          </el-table>
          <template #footer>
            <el-button @click="batchDialog.open=false">取消</el-button>
            <el-button type="primary" :loading="batchDialog.saving" @click="applyBatchEdit">保存全部修改</el-button>
          </template>
        </el-dialog>

        <!-- 管理员编辑记录 -->
        <el-dialog v-model="recordDetail.open" :title="(MODULES[recordDetail.module]?.title || '记录') + ' — 详细信息'" width="720px" @closed="recordDetail.row=null">
          <template v-if="recordDetail.row">
            <p style="margin:0 0 12px;color:#475569">
              <strong>{{ recordDetail.row.customer_sample_name || recordDetail.row.sample_name || '—' }}</strong>
              <el-tag v-if="recordDetail.row.project_name" size="small" style="margin-left:8px"
                :color="recordDetail.row.project_color" effect="plain">{{ recordDetail.row.project_name }}</el-tag>
            </p>
            <el-descriptions :column="2" border size="small">
              <el-descriptions-item v-for="f in recordDetailFields(recordDetail.row)" :key="f.label + f.value"
                :label="f.label" :span="f.value.length > 40 ? 2 : 1">{{ f.value }}</el-descriptions-item>
            </el-descriptions>
            <div style="margin-top:12px">
              <el-button type="primary" link @click="openHubLookup(recordDetail.row.customer_sample_name || recordDetail.row.sample_name)">在样本枢纽查看全流程</el-button>
            </div>
          </template>
        </el-dialog>

        <el-dialog v-model="editDialog.open" title="编辑记录（管理员）" width="560px" @closed="editDialog.form={}">
          <el-form label-width="120px" v-if="editDialog.open">
            <el-form-item v-for="f in adminEditFields" :key="f.key" :label="f.label">
              <el-select v-if="f.type==='project'" v-model="editDialog.form[f.key]" filterable clearable style="width:100%">
                <el-option v-for="p in projects" :key="p.id" :label="p.name" :value="p.id" />
              </el-select>
              <el-select v-else-if="f.type==='select'" v-model="editDialog.form[f.key]" style="width:100%">
                <el-option v-for="o in f.options" :key="o.v" :label="o.l" :value="o.v" />
              </el-select>
              <el-switch v-else-if="f.type==='bool'" v-model="editDialog.form[f.key]" />
              <el-input v-else-if="f.type==='textarea'" v-model="editDialog.form[f.key]" type="textarea" :rows="2" />
              <el-input v-else-if="f.type==='number'" v-model.number="editDialog.form[f.key]" />
              <el-input v-else v-model="editDialog.form[f.key]" />
            </el-form-item>
          </el-form>
          <template #footer>
            <el-button @click="editDialog.open=false">取消</el-button>
            <el-button type="primary" :loading="editDialog.saving" @click="saveEditRecord">保存</el-button>
          </template>
        </el-dialog>

        <!-- BRMS 手动录入对话框 -->
        <el-dialog v-model="mod.manualOpen" title="手动录入" width="520px" @closed="mod.manualRow={}">
          <template v-if="page==='brms' && !uploadOpen">
            <el-form label-width="100px">
              <el-form-item label="归属项目" required>
                <el-select v-model="importProject.project_id" filterable clearable style="width:100%">
                  <el-option v-for="p in projects" :key="p.id" :label="p.name" :value="p.id" />
                </el-select>
              </el-form-item>
              <el-form-item label="或新建项目"><el-input v-model="importProject.new_name" placeholder="厦大候鸟项目" /></el-form-item>
              <el-form-item label="送样时间" required>
                <el-date-picker v-model="mod.submittedAt" type="date" value-format="YYYY-MM-DD" style="width:100%" />
              </el-form-item>
              <el-form-item label="样本名称"><el-input v-model="mod.manualRow.sample_name" /></el-form-item>
              <el-form-item label="类型">
                <el-select v-model="mod.manualRow.sample_kind" style="width:100%">
                  <el-option label="非核酸" value="raw" /><el-option label="核酸" value="nucleic" />
                </el-select>
              </el-form-item>
              <el-form-item label="物种"><el-input v-model="mod.manualRow.host_species" /></el-form-item>
              <el-form-item label="组织"><el-input v-model="mod.manualRow.tissue_type" /></el-form-item>
              <el-form-item label="备注"><el-input v-model="mod.manualRow.notes" type="textarea" /></el-form-item>
            </el-form>
          </template>
          <template v-else>
            <p style="color:#666;font-size:13px">填写后添加到预览表，与其它行一并确认导入</p>
            <el-form label-width="120px">
              <el-form-item v-for="col in defaultManualColumns(page)" :key="col" :label="col">
                <el-input v-model="mod.manualRow[col]" />
              </el-form-item>
            </el-form>
          </template>
          <template #footer>
            <el-button @click="mod.manualOpen=false">取消</el-button>
            <el-button v-if="page==='brms' && !uploadOpen" type="primary" :loading="mod.loading" @click="submitManualBrms">保存</el-button>
            <el-button v-else type="primary" @click="addManualRow(); uploadOpen=true">加入预览表</el-button>
          </template>
        </el-dialog>

      </div>
    </div>

    <el-dialog v-model="changePwdDialog.open" title="修改密码" width="420px" @closed="changePwdDialog.form={current_password:'',new_password:'',new_password_confirm:''}">
      <el-form label-width="96px">
        <el-form-item label="当前密码" required>
          <el-input v-model="changePwdDialog.form.current_password" type="password" show-password autocomplete="current-password" />
        </el-form-item>
        <el-form-item label="新密码" required>
          <el-input v-model="changePwdDialog.form.new_password" type="password" show-password placeholder="至少 6 位" autocomplete="new-password" />
        </el-form-item>
        <el-form-item label="确认新密码" required>
          <el-input v-model="changePwdDialog.form.new_password_confirm" type="password" show-password @keyup.enter="submitChangePassword" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="changePwdDialog.open=false">取消</el-button>
        <el-button type="primary" :loading="changePwdDialog.loading" @click="submitChangePassword">保存</el-button>
      </template>
    </el-dialog>
  </div>
  `,
};

createApp(App).use(ElementPlus).mount('#app');
