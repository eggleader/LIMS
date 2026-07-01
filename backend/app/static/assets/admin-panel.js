/** 系统管理后台（root / admin）— 由 app.js 在 setup 中合并 */

function createAdminState(api, user, projects) {
  const adminTab = Vue.ref('dashboard');
  const adminDash = Vue.ref({});
  const adminUsers = Vue.ref([]);
  const adminAudit = Vue.ref([]);
  const userDialog = Vue.reactive({
    open: false,
    mode: 'create',
    tab: 'basic',
    form: {},
    grants: [],
    saving: false,
  });
  const projectDialog = Vue.reactive({ open: false, mode: 'create', form: {}, saving: false });

  const isRoot = Vue.computed(() => !!user.value?.is_root);
  const canManageSystem = Vue.computed(() => !!user.value?.can_manage_system);
  const canManageUsers = Vue.computed(() => !!user.value?.can_manage_users);

  async function loadAdminDashboard() {
    adminDash.value = await api('/api/admin/dashboard');
  }

  async function loadAdminUsers() {
    adminUsers.value = (await api('/api/admin/users')).items || [];
  }

  async function loadAdminAudit() {
    adminAudit.value = (await api('/api/admin/audit-logs?limit=80')).items || [];
  }

  async function loadAdminProjects() {
    const data = await api('/api/admin/projects');
    projects.value = data.items || [];
  }

  function _buildGrantRows(existingItems) {
    const existing = {};
    (existingItems || []).forEach((g) => { existing[g.project_id] = g; });
    return (projects.value || []).map((p) => {
      const g = existing[p.id];
      return {
        project_id: p.id,
        project_name: p.name,
        can_view: g ? !!g.can_view : false,
        can_import: g ? !!g.can_import : false,
        can_edit: g ? !!g.can_edit : false,
        can_delete: g ? !!g.can_delete : false,
      };
    });
  }

  function openUserCreate() {
    userDialog.mode = 'create';
    userDialog.tab = 'basic';
    userDialog.form = {
      username: '',
      password: '',
      full_name: '',
      email: '',
      role: 'user',
      is_active: true,
    };
    userDialog.grants = _buildGrantRows([]);
    userDialog.open = true;
  }

  async function openUserEdit(row) {
    userDialog.mode = 'edit';
    userDialog.tab = 'basic';
    userDialog.form = {
      id: row.id,
      username: row.username,
      full_name: row.full_name,
      email: row.email,
      role: row.role,
      is_active: row.is_active,
      password: '',
    };
    if (row.role !== 'admin' && row.role !== 'root') {
      try {
        const data = await api(`/api/admin/users/${row.id}/grants`);
        userDialog.grants = _buildGrantRows(data.items);
      } catch (_) {
        userDialog.grants = _buildGrantRows([]);
      }
    } else {
      userDialog.grants = [];
    }
    userDialog.open = true;
  }

  async function _saveUserGrants(userId, role) {
    if (role === 'admin' || role === 'root') return;
    const grants = userDialog.grants
      .filter((g) => g.can_view || g.can_import || g.can_edit || g.can_delete)
      .map((g) => ({
        project_id: g.project_id,
        can_view: !!g.can_view,
        can_import: !!g.can_import,
        can_edit: !!g.can_edit,
        can_delete: !!g.can_delete,
      }));
    await api(`/api/admin/users/${userId}/grants`, { method: 'PUT', body: { grants } });
  }

  async function saveUserDialog() {
    userDialog.saving = true;
    try {
      const f = userDialog.form;
      if (userDialog.mode === 'create') {
        if (!f.username?.trim()) throw new Error('请填写用户名');
        if (!f.password || f.password.length < 6) throw new Error('密码至少 6 位');
        const created = await api('/api/admin/users', {
          method: 'POST',
          body: {
            username: f.username.trim(),
            password: f.password,
            full_name: f.full_name || f.username,
            email: f.email,
            role: f.role,
            is_active: f.is_active,
          },
        });
        await _saveUserGrants(created.id, f.role);
        ElementPlus.ElMessage.success('用户已创建');
      } else {
        const body = {
          username: f.username?.trim(),
          full_name: f.full_name,
          email: f.email,
          role: f.role,
          is_active: f.is_active,
        };
        if (f.password) body.password = f.password;
        await api(`/api/admin/users/${f.id}`, { method: 'PATCH', body });
        await _saveUserGrants(f.id, f.role);
        ElementPlus.ElMessage.success('用户已更新');
      }
      userDialog.open = false;
      await loadAdminUsers();
    } catch (e) {
      ElementPlus.ElMessage.error(e.message);
    } finally {
      userDialog.saving = false;
    }
  }

  async function removeUser(row) {
    if (!window.confirm(`确定删除用户 ${row.username}？`)) return;
    try {
      await api(`/api/admin/users/${row.id}`, { method: 'DELETE' });
      ElementPlus.ElMessage.success('已删除');
      await loadAdminUsers();
    } catch (e) {
      ElementPlus.ElMessage.error(e.message);
    }
  }

  function openProjectCreate() {
    projectDialog.mode = 'create';
    projectDialog.form = { name: '', description: '', color: '#1a5fb4' };
    projectDialog.open = true;
  }

  function openProjectEdit(row) {
    projectDialog.mode = 'edit';
    projectDialog.form = {
      id: row.id,
      name: row.name,
      description: row.description || '',
      color: row.color || '#1a5fb4',
    };
    projectDialog.open = true;
  }

  async function saveProjectDialog() {
    projectDialog.saving = true;
    try {
      const f = projectDialog.form;
      if (!f.name?.trim()) throw new Error('请填写项目名称');
      if (projectDialog.mode === 'create') {
        await api('/api/admin/projects', {
          method: 'POST',
          body: { name: f.name.trim(), description: f.description, color: f.color },
        });
        ElementPlus.ElMessage.success('项目已创建');
      } else {
        await api(`/api/admin/projects/${f.id}`, {
          method: 'PATCH',
          body: { name: f.name.trim(), description: f.description, color: f.color },
        });
        ElementPlus.ElMessage.success('项目已更新');
      }
      projectDialog.open = false;
      await loadAdminProjects();
      await loadAdminUsers();
    } catch (e) {
      ElementPlus.ElMessage.error(e.message);
    } finally {
      projectDialog.saving = false;
    }
  }

  async function removeProject(row) {
    if (!window.confirm(`确定删除项目「${row.name}」？关联数据可能受影响。`)) return;
    try {
      await api(`/api/admin/projects/${row.id}`, { method: 'DELETE' });
      ElementPlus.ElMessage.success('项目已删除');
      await loadAdminProjects();
    } catch (e) {
      ElementPlus.ElMessage.error(e.message);
    }
  }

  async function enterAdmin() {
    if (!canManageSystem.value && !canManageUsers.value) return;
    adminTab.value = canManageUsers.value ? 'users' : 'projects';
    await loadAdminProjects();
    if (canManageUsers.value) {
      await loadAdminUsers();
      await loadAdminAudit();
    }
    if (canManageSystem.value) {
      await loadAdminDashboard();
      await loadSpeciesClass();
    }
  }

  const speciesClassItems = Vue.ref([]);
  const speciesClassLoading = Vue.ref(false);
  const speciesClassForm = Vue.reactive({ host_species: '', taxonomic_class: '', notes: '' });

  async function loadSpeciesClass() {
    speciesClassLoading.value = true;
    try {
      const data = await api('/api/species-class');
      speciesClassItems.value = data.items || [];
    } catch (e) {
      ElementPlus.ElMessage.error(e.message);
    } finally {
      speciesClassLoading.value = false;
    }
  }

  async function saveSpeciesClass() {
    if (!speciesClassForm.host_species?.trim() || !speciesClassForm.taxonomic_class?.trim()) {
      ElementPlus.ElMessage.warning('请填写物种名称和纲');
      return;
    }
    try {
      await api('/api/species-class', {
        method: 'POST',
        body: {
          host_species: speciesClassForm.host_species.trim(),
          taxonomic_class: speciesClassForm.taxonomic_class.trim(),
          notes: speciesClassForm.notes || null,
        },
      });
      ElementPlus.ElMessage.success('已保存');
      speciesClassForm.host_species = '';
      speciesClassForm.taxonomic_class = '';
      speciesClassForm.notes = '';
      await loadSpeciesClass();
    } catch (e) {
      ElementPlus.ElMessage.error(e.message);
    }
  }

  async function autoSeedSpeciesClass(overwrite = false) {
    try {
      const r = await api('/api/species-class/auto-seed?overwrite=' + (overwrite ? 'true' : 'false'), { method: 'POST' });
      ElementPlus.ElMessage.success(`已补全：新增 ${r.created}，更新 ${r.updated}，跳过 ${r.skipped}`);
      await loadSpeciesClass();
    } catch (e) {
      ElementPlus.ElMessage.error(e.message);
    }
  }

  async function deleteSpeciesClass(row) {
    if (!window.confirm(`删除物种「${row.host_species}」的纲映射？`)) return;
    try {
      await api(`/api/species-class/${row.id}`, { method: 'DELETE' });
      ElementPlus.ElMessage.success('已删除');
      await loadSpeciesClass();
    } catch (e) {
      ElementPlus.ElMessage.error(e.message);
    }
  }

  return {
    adminTab,
    adminDash,
    adminUsers,
    adminAudit,
    userDialog,
    projectDialog,
    isRoot,
    canManageSystem,
    canManageUsers,
    loadAdminDashboard,
    loadAdminUsers,
    loadAdminAudit,
    loadAdminProjects,
    openUserCreate,
    openUserEdit,
    saveUserDialog,
    removeUser,
    openProjectCreate,
    openProjectEdit,
    saveProjectDialog,
    removeProject,
    enterAdmin,
    speciesClassItems,
    speciesClassLoading,
    speciesClassForm,
    loadSpeciesClass,
    saveSpeciesClass,
    autoSeedSpeciesClass,
    deleteSpeciesClass,
  };
}
