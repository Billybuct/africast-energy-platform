/* Personal provider settings: credentials live only in this password input until submitted. */
(() => {
  if (typeof document === 'undefined') return;
  const $ = s => document.querySelector(s);
  const dialog = $('#modelSettingsDialog'), form = $('#modelSettingsForm');
  if (!dialog || !form) return;
  const lang = () => window.AfriI18n?.current?.() === 'en';
  let settings = {}, busy = false;
  const words = {
    title: ['模型设置', 'Model settings'], key: ['个人 DeepSeek 密钥', 'Personal DeepSeek API key'],
    model: ['可用模型', 'Available model'], save: ['查询模型并启用', 'Load models and enable'],
    test: ['测试连接与工具支持', 'Test connection and tools'], clear: ['清除配置', 'Clear configuration'], close: ['关闭', 'Close'],
    help: ['密钥仅在本次会话的服务器内存保留，最长 8 小时；重启或退出后需重新配置。未配置时使用本地检索，不使用共享密钥。', 'Your key stays in server memory for this session, up to 8 hours. Reconfigure after restart or logout. Without a key, answers use local retrieval.'],
    cost: ['查询模型不生成回答。连接测试会发起一次小型工具调用，可能消耗少量额度。', 'Loading models does not generate an answer. The explicit connection test makes one small tool call and may use a little credit.']
  };
  function render() {
    document.querySelectorAll('[data-model-text]').forEach(n => { n.textContent = words[n.dataset.modelText]?.[lang() ? 1 : 0] || ''; });
    const select = form.elements.model;
    select.replaceChildren();
    for (const id of settings.models || []) { const option = document.createElement('option'); option.value = id; option.textContent = id; select.append(option); }
    select.value = settings.model || '';
    select.disabled = busy || !settings.configured;
    $('#modelSettingsStatus').textContent = settings.configured
      ? `${lang() ? 'Configured' : '已配置'} · ${settings.model} · ${settings.tested ? (lang() ? 'Tool test passed' : '工具测试通过') : (lang() ? 'Not tested' : '尚未测试')}`
      : (lang() ? 'Not configured · local retrieval' : '未配置 · 本地检索');
    $('#testPersonalModel').disabled = busy || !settings.configured;
    $('#clearPersonalModel').disabled = busy || !settings.configured;
    form.querySelector('button[type=submit]').disabled = busy;
  }
  async function request(method = 'GET', payload, suffix = '') {
    const response = await fetch('/api/model-settings' + suffix, {method, credentials: 'same-origin', cache: 'no-store',
      headers: payload ? {'Content-Type': 'application/json'} : {}, body: payload ? JSON.stringify(payload) : undefined});
    const data = await response.json();
    if (!response.ok) throw Error(typeof data.detail === 'string' ? data.detail : (lang() ? 'Request failed' : '请求失败'));
    return data;
  }
  async function action(method, payload, suffix = '') {
    if (busy) return;
    busy = true; render(); $('#modelSettingsError').textContent = '';
    try { settings = await request(method, payload, suffix); }
    catch (error) { $('#modelSettingsError').textContent = error.message; }
    finally { busy = false; render(); }
  }
  $('#openModelSettings').addEventListener('click', async () => {
    form.elements.api_key.value = ''; $('#modelSettingsError').textContent = '';
    dialog.showModal(); await action();
  });
  $('#closeModelSettings').addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => { form.elements.api_key.value = ''; });
  form.addEventListener('submit', event => {
    event.preventDefault();
    const key = form.elements.api_key.value;
    form.elements.api_key.value = '';
    if (!key.trim() && !settings.configured) { $('#modelSettingsError').textContent = lang() ? 'Enter your API key' : '请输入个人密钥'; return; }
    action('POST', {api_key: key || undefined, model: form.elements.model.value || undefined});
  });
  form.elements.model.addEventListener('change', () => action('POST', {model: form.elements.model.value}));
  $('#testPersonalModel').addEventListener('click', () => action('POST', undefined, '/test'));
  $('#clearPersonalModel').addEventListener('click', () => { form.elements.api_key.value = ''; action('DELETE'); });
  window.addEventListener('africast:languagechange', render);
  window.addEventListener('pagehide', () => { form.elements.api_key.value = ''; });
  render();
})();
