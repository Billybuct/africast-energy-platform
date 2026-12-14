(() => {
  const TYPE_ORDER = ['facility', 'equipment', 'load', 'constraint', 'indicator', 'review_rule', 'data_source', 'model_version', 'observation_interval', 'documentation_gap',
    'plan', 'configuration', 'plan_indicator', 'review_item', 'site_evidence', 'acceptance', 'selection', 'review', 'person', 'report', 'forecast_method'];
  const TYPE_LABEL = { facility: ['设施', 'Facility'], equipment: ['设备', 'Equipment'], load: ['负荷', 'Load'], constraint: ['约束', 'Constraint'], indicator: ['指标', 'Indicator'],
    review_rule: ['复核规则', 'Review rule'], data_source: ['数据来源', 'Data source'], model_version: ['模型版本', 'Model version'], observation_interval: ['观测窗口', 'Observation window'],
    documentation_gap: ['缺少资料', 'Documentation gap'], plan: ['计划', 'Plan'], configuration: ['设施配置', 'Configuration'], plan_indicator: ['计划指标', 'Plan indicator'],
    review_item: ['复核项', 'Review item'], site_evidence: ['现场证据', 'Site evidence'], acceptance: ['限制接受', 'Acceptance'], selection: ['采纳', 'Adoption'], review: ['复核', 'Review'],
    person: ['人员', 'Person'], report: ['报告', 'Report'], forecast_method: ['预测方法', 'Forecast method'] };
  const KIND_LABEL = { general_rule: ['一般规则', 'General rule'], parameter: ['参数', 'Parameter'], status: ['状态', 'Status'], observation: ['观测/记录', 'Observation'], plan_result: ['计划结果', 'Plan result'] };
  const UNIT = { dc_capacity_kwp: 'kWp', ac_limit_kw: 'kW', nominal_energy_kwh: 'kWh', charge_limit_kw: 'kW', discharge_limit_kw: 'kW', unit_rated_kw: 'kW', critical_kw: 'kW', power_kw: 'kW',
    daily_energy_kwh: 'kWh', fuel_cost_usd_per_l: 'USD/L', wear_cost_usd_per_kwh_discharged: 'USD/kWh', startup_fuel_l_per_event: 'L', minimum_up_minutes: 'min', minimum_down_minutes: 'min' };
  const MAX_NODES = 24, MAX_TEXT = 4000, MAX_ATTRIBUTE = 400;

  // Nodes on one circle around the centre, or on two rings when there are many so that labels do not collide. Used for the picture
  // only: the list beside it holds the same nodes.
  function circleLayout(count, width, height) {
    const centerX = width / 2, centerY = height / 2, radius = Math.max(40, Math.min(width, height) / 2 - 58);
    const ring = (n, r, offset) => Array.from({ length: n }, (_, index) => {
      const angle = -Math.PI / 2 + offset + (index * 2 * Math.PI) / Math.max(n, 1);
      return { x: Math.round((centerX + r * Math.cos(angle)) * 10) / 10, y: Math.round((centerY + r * Math.sin(angle)) * 10) / 10 };
    });
    if (count <= 12) return ring(count, radius, 0);
    const inner = Math.min(10, Math.floor(count / 3));
    return [...ring(inner, radius * 0.55, Math.PI / inner), ...ring(count - inner, radius, 0)];
  }
  // The centre, then the other entities by type order; the rest is reported as hidden so nothing is silently dropped.
  function pickNodes(graph, limit = MAX_NODES) {
    const rank = type => { const index = TYPE_ORDER.indexOf(type); return index < 0 ? TYPE_ORDER.length : index; };
    const others = (graph.entities || []).filter(entity => entity.id !== graph.center).sort((a, b) => rank(a.type) - rank(b.type) || a.id.localeCompare(b.id));
    const shown = others.slice(0, Math.max(0, limit - 1)), center = (graph.entities || []).find(entity => entity.id === graph.center);
    const nodes = center ? [center, ...shown] : shown, ids = new Set(nodes.map(entity => entity.id));
    return { nodes, hidden: others.length - shown.length, edges: (graph.relations || []).filter(r => ids.has(r.subject) && ids.has(r.object)) };
  }
  function shorten(text, length) { const value = String(text ?? ''); return value.length > length ? value.slice(0, length - 1) + '…' : value; }
  function scopeLabel(entity, language) {
    return entity.scope === 'plan' ? (language === 'en' ? 'This plan only' : '仅本计划') : (language === 'en' ? 'General' : '通用');
  }
  function describeStaleness(row, language) {
    if (row?.citations_current === false) return language === 'en' ? 'These citations refer to an earlier version of the plan, configuration or knowledge graph; ask again for current ones.' : '这些引用对应较早版本的计划、配置或知识图谱；请重新提问以获得当前引用。';
    return '';
  }
  function traceEntries(row) {
    return (row?.tools || []).map(entry => ({ tool: entry.tool, args: entry.args || {}, entities: entry.entities || [], unresolved: entry.unresolved || [],
      citations: entry.result?.citations || [], result: entry.result, caller: entry.caller || null, legacy: !('args' in entry) }));
  }
  function limitedJSON(value) {
    const text = JSON.stringify(value, null, 1) || '';
    return text.length > MAX_TEXT ? { text: text.slice(0, MAX_TEXT), truncated: true } : { text, truncated: false };
  }
  if (typeof module !== 'undefined') module.exports = { circleLayout, pickNodes, scopeLabel, describeStaleness, traceEntries, limitedJSON, shorten, TYPE_ORDER, TYPE_LABEL, KIND_LABEL, MAX_NODES };
  if (typeof document === 'undefined') return;

  const $ = selector => document.querySelector(selector);
  let language = localStorage.getItem('africast.language') === 'en' ? 'en' : 'zh', plan = null, revision = 0, selected = null, centerId = null, graph = null, last = null;
  const t = (zh, en) => (language === 'en' ? en : zh);
  const node = (tag, text, className) => { const n = document.createElement(tag); if (text !== undefined) n.textContent = text; if (className) n.className = className; return n; };
  const svgNode = (tag, attributes = {}) => { const n = document.createElementNS('http://www.w3.org/2000/svg', tag); for (const [key, value] of Object.entries(attributes)) n.setAttribute(key, value); return n; };
  const label = (table, key) => (table[key] || [key, key])[language === 'en' ? 1 : 0];
  const name = entity => entity?.name?.[language] || entity?.id || '';
  async function getJSON(path) {
    let response = await fetch(path, { credentials: 'same-origin', cache: 'no-store' });
    if (response.status === 401) { await fetch('/api/energy/status', { credentials: 'same-origin', cache: 'no-store' }); response = await fetch(path, { credentials: 'same-origin', cache: 'no-store' }); }
    let data; try { data = await response.json(); } catch { throw Error(t('服务返回异常', 'Unexpected response')); }
    if (!response.ok) throw Error(typeof data.detail === 'string' ? data.detail : t('请求失败', 'Request failed'));
    return data;
  }
  const query = values => Object.entries(values).filter(([, value]) => value !== undefined && value !== null && value !== '').map(([key, value]) => `${key}=${encodeURIComponent(value)}`).join('&');

  // ---- facility configuration of the current plan
  function renderConfiguration() {
    const card = $('#configCard'); if (!card) return;
    const box = $('#configContent'); box.replaceChildren();
    const config = plan?.configuration;
    card.hidden = !plan; if (!plan) return;
    if (!config?.recorded) { box.append(node('p', t('该方案创建时未记录设施配置（旧记录）；检查按当前案例规格进行。', 'No facility configuration was recorded when this plan was created (older record); checks use the current case specification.'), 'empty')); return; }
    const facts = node('dl', undefined, 'facts');
    const add = (key, value, title) => { facts.append(node('dt', key)); const dd = node('dd', value); if (title) dd.title = title; facts.append(dd); };
    add(t('配置编号', 'Configuration'), `${config.config_id} · ${config.version}`);
    add(t('文件指纹', 'File fingerprint'), `${String(config.sha256).slice(0, 16)}…`, config.sha256);
    add(t('记录时间', 'Recorded'), config.recorded_at);
    add(t('与当前文件', 'Current file'), config.matches_current === true ? t('一致', 'Identical') : config.matches_current === false ? t('已更改（此方案仍按记录的配置核对）', 'Changed since (this plan is still checked against the recorded configuration)') : t('无法读取', 'Cannot be read'));
    add(t('案例性质', 'Case type'), config.case_type === 'research_reference_not_customer_deployment' ? t('研究参考案例，不是客户部署；参数为设计假设', 'Research reference case, not a customer deployment; parameters are design assumptions') : String(config.case_type));
    add(t('设备控制', 'Equipment control'), config.live_control_enabled === false ? t('未启用，仅提供决策支持', 'Not enabled; decision support only') : '—');
    box.append(facts);
    const groups = [['pv', t('光伏', 'PV')], ['battery', t('电池', 'Battery')], ['diesel', t('柴油机', 'Diesel')], ['fixed_load', t('固定负荷', 'Fixed load')], ['flexible_load', t('水处理任务', 'Water task')]];
    for (const [key, title] of groups) {
      const section = config.parameters?.[key]; if (!section || typeof section !== 'object') continue;
      const details = node('details'); details.append(node('summary', title));
      const table = node('table'), body = node('tbody');
      const rows = (object, prefix = '') => Object.entries(object).forEach(([k, v]) => {
        if (v && typeof v === 'object' && !Array.isArray(v)) return rows(v, `${prefix}${k}.`);
        const row = node('tr'); row.append(node('td', prefix + k), node('td', Array.isArray(v) ? JSON.stringify(v) : String(v)), node('td', UNIT[k] || '')); body.append(row);
      });
      rows(section); table.append(body); const wrap = node('div', undefined, 'table-scroll'); wrap.append(table); details.append(wrap); box.append(details);
    }
  }

  // ---- knowledge graph
  function graphParams() { return { plan_id: $('#kgPlan')?.checked && plan ? plan.id : undefined, center: centerId || undefined, depth: $('#kgDepth')?.value || 1 }; }
  async function loadGraph(center) {
    const my = ++revision, status = $('#kgStatus'); if (!status) return;
    if (center !== undefined) centerId = center;
    status.textContent = t('正在读取知识图谱…', 'Reading the knowledge graph…');
    try {
      const data = await getJSON('/api/energy/knowledge/graph?' + query(graphParams()));
      if (my !== revision) return;
      graph = data; centerId = data.center; renderGraph();
      status.textContent = `${t('知识图谱版本', 'Graph version')} ${data.graph_version.slice(0, 12)} · ${data.entities.length} ${t('个实体', 'entities')} · ${data.relations.length} ${t('条关系', 'relations')}`;
      if (!selected || !data.entities.some(entity => entity.id === selected)) await selectEntity(data.center, my);
    } catch (error) { if (my === revision) status.textContent = error.message; }
  }
  function renderGraph() {
    const svg = $('#kgGraph'); if (!svg || !graph) return;
    svg.replaceChildren(); const width = 720, height = 520, picked = pickNodes(graph), positions = circleLayout(picked.nodes.length - 1, width, height);
    const place = new Map(); picked.nodes.forEach((entity, index) => place.set(entity.id, index === 0 ? { x: width / 2, y: height / 2 } : positions[index - 1]));
    for (const relation of picked.edges) {
      const a = place.get(relation.subject), b = place.get(relation.object); if (!a || !b) continue;
      const line = svgNode('line', { x1: a.x, y1: a.y, x2: b.x, y2: b.y, class: 'kg-edge kind-' + relation.kind });
      const title = svgNode('title'); title.textContent = `${relation.predicate} (${label(KIND_LABEL, relation.kind)})`; line.append(title); svg.append(line);
    }
    const list = $('#kgNodes'); list.replaceChildren();
    for (const entity of picked.nodes) {
      const spot = place.get(entity.id), isCenter = entity.id === graph.center, isSelected = entity.id === selected;
      const group = svgNode('g', { tabindex: 0, role: 'button', class: `kg-node type-${entity.type}${isCenter ? ' center' : ''}${isSelected ? ' selected' : ''}`, 'aria-label': `${name(entity)} — ${label(TYPE_LABEL, entity.type)}`, 'aria-pressed': String(isSelected) });
      group.append(svgNode('circle', { cx: spot.x, cy: spot.y, r: isCenter ? 26 : 19 }));
      const text = svgNode('text', { x: spot.x, y: spot.y + (isCenter ? 40 : 33), 'text-anchor': 'middle' }); text.textContent = shorten(name(entity), 14); group.append(text);
      const pick = () => selectEntity(entity.id);
      group.addEventListener('click', pick); group.addEventListener('keydown', event => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); pick(); } });
      svg.append(group);
      const item = node('li'), button = node('button', `${name(entity)} · ${label(TYPE_LABEL, entity.type)} · ${scopeLabel(entity, language)}`); button.type = 'button'; button.setAttribute('aria-pressed', String(isSelected));
      button.addEventListener('click', pick); item.append(button); list.append(item);
    }
    $('#kgHidden').textContent = picked.hidden > 0 ? t(`另有 ${picked.hidden} 个实体未显示；请缩小深度或改用搜索。`, `${picked.hidden} more entities are not shown; reduce the depth or use search.`) : '';
    const sources = $('#kgSources'); sources.replaceChildren();
    for (const source of graph.sources || []) sources.append(sourceItem(source));
  }
  function sourceItem(source) {
    const item = node('li');
    item.append(node('strong', source.title || source.id), node('small', ` ${source.kind} · ${t('作者', 'author')}: ${source.author || t('未记录', 'not recorded')} · ${t('日期', 'date')}: ${source.date || t('未记录', 'not recorded')} · ${t('版本', 'version')}: ${shorten(source.sha256 || source.version || '—', 16)}${source.available === false ? ' · ' + t('文件不可用', 'file unavailable') : ''}`));
    if (source.scope) item.append(node('div', `${t('适用范围：', 'Scope: ')}${source.scope}`, 'caption'));
    return item;
  }
  async function selectEntity(id, token) {
    selected = id; const my = token || ++revision, box = $('#kgDetails'); if (!box) return;
    try {
      const found = await getJSON('/api/energy/knowledge/entity?' + query({ id, plan_id: $('#kgPlan')?.checked && plan ? plan.id : undefined }));
      if (token === undefined && my !== revision) return;
      last = found; renderDetails(found); if (graph) renderGraph();
    } catch (error) { box.replaceChildren(node('p', error.message, 'empty')); }
  }
  function attributeView(key, value) {
    if (key === 'parameters' && Array.isArray(value)) {
      const table = node('table'), body = node('tbody');
      for (const p of value) { const row = node('tr'); row.append(node('td', p.key), node('td', String(p.value)), node('td', p.unit || ''), node('td', p.path)); body.append(row); }
      table.append(body); const wrap = node('div', undefined, 'table-scroll'); wrap.append(table); return wrap;
    }
    return node('code', shorten(typeof value === 'object' ? JSON.stringify(value) : String(value), MAX_ATTRIBUTE));
  }
  // Validity as written in the record: a missing end means that none is stated, not that the fact never ends.
  function validity(record) {
    if (!record.valid_from && !record.valid_to) return '';
    return ' · ' + (record.valid_from ? t('自', 'from') + ' ' + record.valid_from : '') + (record.valid_to ? ' ' + t('至', 'to') + ' ' + record.valid_to : ' · ' + t('未注明终止', 'no end stated'));
  }
  function renderDetails(found) {
    const box = $('#kgDetails'), entity = found.entity; box.replaceChildren();
    const head = node('div', undefined, 'kg-head'); head.append(node('h3', name(entity)), node('span', `${label(TYPE_LABEL, entity.type)} · ${scopeLabel(entity, language)}`, 'badge'));
    const center = node('button', t('以此为中心', 'Centre on this entity')); center.type = 'button'; center.addEventListener('click', () => loadGraph(entity.id)); head.append(center); box.append(head);
    box.append(node('p', entity.id + validity(entity), 'caption'));
    const facts = node('dl', undefined, 'facts');
    for (const [key, value] of Object.entries(entity.attributes || {})) { if (value === null || value === undefined) continue; facts.append(node('dt', key)); const dd = node('dd'); dd.append(attributeView(key, value)); facts.append(dd); }
    box.append(facts);
    const source = (found.sources || []).find(s => s.id === entity.source);
    if (source) { const wrap = node('div', undefined, 'kg-source'); wrap.append(node('strong', t('来源', 'Source')), sourceItem(source)); box.append(wrap); }
    const relations = node('ul', undefined, 'kg-relations');
    for (const relation of found.relations || []) {
      const outgoing = relation.subject === entity.id, otherId = outgoing ? relation.object : relation.subject, other = found.neighbors?.[otherId];
      const item = node('li'), button = node('button', name(other) || otherId); button.type = 'button'; button.addEventListener('click', () => selectEntity(otherId));
      item.append(node('span', outgoing ? `${relation.predicate} →` : `← ${relation.predicate}`), document.createTextNode(' '), button,
        node('small', ` ${label(KIND_LABEL, relation.kind)} · ${t('来源', 'source')} ${relation.source}${validity(relation)}`));
      relations.append(item);
    }
    if (!relations.children.length) relations.append(node('li', t('没有关系记录。', 'No relations recorded.')));
    box.append(node('h4', t('关系', 'Relations')), relations);
  }
  async function search(text) {
    const status = $('#kgStatus'), results = $('#kgResults'); results.replaceChildren(); if (!text.trim()) return;
    status.textContent = t('正在搜索…', 'Searching…');
    try {
      const found = await getJSON('/api/energy/knowledge/search?' + query({ q: text.trim(), plan_id: $('#kgPlan')?.checked && plan ? plan.id : undefined }));
      status.textContent = `${t('知识图谱版本', 'Graph version')} ${found.graph_version.slice(0, 12)}`;
      const list = node('ul', undefined, 'kg-results');
      for (const entity of found.matches) { const item = node('li'), button = node('button', `${name(entity)} · ${label(TYPE_LABEL, entity.type)}`); button.type = 'button'; button.addEventListener('click', () => { loadGraph(entity.id); selectEntity(entity.id); }); item.append(button); list.append(item); }
      results.append(list);
      if (found.missing) results.append(node('p', found.documentation_gaps.length ? t('缺少依据：', 'Missing evidence: ') + found.documentation_gaps.map(gap => gap.attributes.status).join(' ') : t('没有完全匹配的记录。这表示缺少依据，而不是答案。', 'No record matches every word. This means missing evidence, not an answer.'), 'missing'));
      if (found.partial.length) { const part = node('details'); part.append(node('summary', t('部分匹配', 'Partial matches'))); const more = node('ul'); found.partial.slice(0, 8).forEach(entity => more.append(node('li', `${name(entity)} · ${label(TYPE_LABEL, entity.type)}`))); part.append(more); results.append(part); }
    } catch (error) { status.textContent = error.message; }
  }

  // ---- assistant trace
  function renderTrace(row, forcedLanguage) {
    if (forcedLanguage) language = forcedLanguage === 'en' ? 'en' : 'zh';
    const wrap = node('div', undefined, 'trace');
    if (row.mode_description?.[language]) wrap.append(node('p', row.mode_description[language], 'trace-mode'));
    const stale = describeStaleness(row, language); if (stale) wrap.append(node('p', stale, 'trace-stale'));
    const entries = traceEntries(row);
    const details = node('details'); details.append(node('summary', `${t('查看工具调用与依据', 'View tool calls and evidence')} (${entries.length})`));
    for (const entry of entries) {
      const one = node('details', undefined, 'trace-entry'); one.append(node('summary', `${entry.tool}${Object.keys(entry.args).length ? ' ' + JSON.stringify(entry.args) : ''}${entry.caller ? ' · ' + (entry.caller === 'model' ? t('由语言模型调用', 'called by the model') : t('由模板准备', 'prepared by the template')) : ''}`));
      if (entry.legacy) one.append(node('p', entry.tool === 'energy_forecast' ? t('已读取本方案的预测与来源', 'Read this plan’s forecast and sources') : t('已读取数值排程、约束与输入快照', 'Read numerical plan, constraints and input snapshot')));
      if (entry.entities.length) one.append(node('p', `${t('查询的实体：', 'Entities looked up: ')}${entry.entities.join(', ')}`));
      if (entry.unresolved.length) { const open = node('ul', undefined, 'trace-unresolved'); entry.unresolved.forEach(item => open.append(node('li', `${item.entity ? item.entity + ': ' : ''}${item.status}`))); one.append(node('p', t('未解决：', 'Unresolved:')), open); }
      if (entry.citations.length) {
        const cites = node('ul', undefined, 'trace-citations');
        entry.citations.forEach(c => cites.append(node('li', `${c.name?.[language] || c.entity} · ${c.source_title || c.source} · ${t('版本', 'version')} ${shorten(c.source_sha256 || c.source_version || '—', 12)}${c.source_author ? ' · ' + c.source_author : ''}${c.source_date ? ' · ' + c.source_date : ''}`)));
        one.append(node('p', t('引用来源：', 'Citations:')), cites);
      }
      if (entry.result) { const view = limitedJSON(entry.result), raw = node('details'); raw.append(node('summary', t('原始工具输出', 'Raw tool output')), node('pre', view.text)); if (view.truncated) raw.append(node('p', t('输出已截断显示。', 'Output shown truncated.'), 'caption')); one.append(raw); }
      details.append(one);
    }
    wrap.append(details); return wrap;
  }
  window.EnergyTrace = { render: renderTrace };

  // ---- wiring
  $('#kgSearchForm')?.addEventListener('submit', event => { event.preventDefault(); search($('#kgQuery').value); });
  $('#kgDepth')?.addEventListener('change', () => loadGraph());
  $('#kgPlan')?.addEventListener('change', () => { centerId = null; selected = null; loadGraph(); });
  $('#kgReset')?.addEventListener('click', () => { centerId = null; selected = null; loadGraph(null); });
  window.addEventListener('energy:plan', event => {
    const changed = !plan || plan.id !== event.detail.plan.id; plan = event.detail.plan; language = event.detail.language; renderConfiguration();
    if (changed) { centerId = null; selected = null; $('#kgResults')?.replaceChildren(); loadGraph(); }
  });
  window.addEventListener('energy:language', event => { language = event.detail.language; renderConfiguration(); if (graph) { renderGraph(); if (last) renderDetails(last); } });
  window.addEventListener('energy:reviewchanged', () => { if (graph) loadGraph(); });
  // The first request opens the session, so the graph never starts with an authorisation error.
  fetch('/api/energy/status', { credentials: 'same-origin', cache: 'no-store' }).catch(() => {}).finally(() => loadGraph());
})();
