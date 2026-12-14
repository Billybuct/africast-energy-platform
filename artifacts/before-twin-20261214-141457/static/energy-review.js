(() => {
  const STATE = { passed: ['通过', 'Passed'], failed: ['失败', 'Failed'], unverified: ['未核实', 'Unverified'], limitation: ['有限制', 'Limitation'],
    confirmed: ['已确认', 'Confirmed'], unconfirmed: ['未确认', 'Unconfirmed'], issue: ['有问题', 'Issue'] };
  const READY = { ready: ['就绪', 'Ready'], incomplete: ['未完成', 'Incomplete'], blocked: ['受阻', 'Blocked'] };
  const LAYERS = [['input', ['输入复核', 'Input review']], ['numerical', ['数值方案复核', 'Numerical-plan review']], ['site', ['现场确认', 'Site confirmation']]];
  const MODE = { automatic: ['自动检查', 'Automatic check'], operator: ['运行人员确认', 'Operator confirmation'] };
  const OWNER = { system: ['系统', 'System'], site_operator: ['现场运行人员', 'Site operator'] };
  const NUMERIC = { fuel: 'L', critical_load: 'kW', temporary_load: 'kW' };
  const DERIVED = ['review_items', 'review_summary', 'review_readiness', 'review_evidence', 'review_acceptances', 'review_source', 'configuration', 'outstanding', 'events', 'review_state'];
  const LIMITS = { person: 100, reference: 500, note: 1000 };

  // A local date-time typed in the form becomes an ISO time with the UTC offset the browser reports, so the saved time is unambiguous.
  function toOffsetISO(local, offsetMinutes) {
    const match = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})(?::(\d{2}))?$/.exec(String(local || ''));
    if (!match || !Number.isFinite(offsetMinutes)) return null;
    const sign = offsetMinutes >= 0 ? '+' : '-', absolute = Math.abs(offsetMinutes);
    const pad = value => String(Math.trunc(value)).padStart(2, '0');
    return `${match[1]}T${match[2]}:${match[3] || '00'}${sign}${pad(absolute / 60)}:${pad(absolute % 60)}`;
  }
  // Mirrors the rules of the server so a record that cannot be saved is explained before it is sent; the server still decides.
  function evidencePayload(planId, item, fields, offsetMinutes, language = 'zh') {
    const t = (zh, en) => (language === 'en' ? en : zh);
    const text = value => String(value ?? '').trim();
    const status = fields.status === 'issue' ? 'issue' : 'confirmed';
    const supplied = text(fields.supplied_by), reference = text(fields.reference), note = text(fields.note);
    if (!supplied) throw Error(t('请填写提供者（人员或文件）', 'Enter who or what supplied the observation'));
    if (supplied.length > LIMITS.person) throw Error(t('提供者最多100个字符', 'Supplier is limited to 100 characters'));
    const observed = toOffsetISO(fields.observed_at, offsetMinutes);
    if (!observed) throw Error(t('请填写观测时间', 'Enter the observation time'));
    if (reference.length > LIMITS.reference || note.length > LIMITS.note) throw Error(t('依据或说明过长', 'Reference or note is too long'));
    const unit = NUMERIC[item];
    const payload = { plan_id: planId, item, status, observed_at: observed, supplied_by: supplied };
    if (unit) {
      const raw = text(fields.value);
      if (raw === '' && status === 'confirmed') throw Error(t('请填写实测数值', 'Enter the measured value'));
      if (raw !== '') {
        const value = Number(raw);
        if (!Number.isFinite(value) || value < 0 || value > 1e9) throw Error(t('数值须为不小于0的有限数', 'The value must be a finite number from 0'));
        payload.value = value; payload.unit = unit;
      }
    }
    if (reference) payload.reference = reference;
    if (note) payload.note = note;
    if (status === 'confirmed' && !reference && !note) throw Error(t('确认需要依据或说明', 'A confirmation needs a reference or a note'));
    if (status === 'issue' && !note) throw Error(t('报告问题需要说明', 'An issue needs a note'));
    return payload;
  }
  function acceptancePayload(planId, item, fields, language = 'zh') {
    const name = String(fields.accepted_by ?? '').trim(), rationale = String(fields.rationale ?? '').trim();
    if (!name || name.length > LIMITS.person) throw Error(language === 'en' ? 'Enter your name (up to 100 characters)' : '请填写姓名（最多100个字符）');
    if (!rationale || rationale.length > LIMITS.note) throw Error(language === 'en' ? 'Enter a rationale of 1–1000 characters' : '接受理由须为1至1000个字符');
    return { plan_id: planId, item, accepted_by: name, rationale };
  }
  function groupItems(items) {
    return LAYERS.map(([layer, label]) => ({ layer, label, items: (items || []).filter(item => item.layer === layer) })).filter(group => group.items.length);
  }
  const FILE_TYPES = ['pdf', 'png', 'jpg', 'jpeg', 'txt', 'csv'], MAX_FILE_BYTES = 5 * 1024 * 1024;
  // The server decides; these checks only explain a refusal before a large file is read and sent.
  function checkFile(file, language = 'zh') {
    const t = (zh, en) => (language === 'en' ? en : zh);
    const name = String(file?.name ?? ''), extension = name.includes('.') ? name.split('.').pop().toLowerCase() : '';
    if (!name) throw Error(t('请选择文件', 'Choose a file'));
    if (!FILE_TYPES.includes(extension)) throw Error(t('文件类型须为 ' + FILE_TYPES.join('、'), 'Allowed file types: ' + FILE_TYPES.join(', ')));
    if (!(file.size > 0)) throw Error(t('文件为空', 'The file is empty'));
    if (file.size > MAX_FILE_BYTES) throw Error(t('文件不能超过5 MB', 'The file must not be larger than 5 MB'));
    return { name, size: file.size };
  }
  function bytesToBase64(bytes) {
    let binary = '';
    for (let index = 0; index < bytes.length; index += 0x8000) binary += String.fromCharCode.apply(null, bytes.subarray(index, index + 0x8000));
    return btoa(binary);
  }
  // The content type is left to the server, which derives it from the file name and checks the content.
  function attachmentBody(planId, evidenceId, name, bytes) {
    return { plan_id: planId, evidence_id: evidenceId, name, data_base64: bytesToBase64(bytes) };
  }
  function attachmentHref(attachmentId) { return Number.isInteger(attachmentId) && attachmentId > 0 ? '/api/energy/attachments/' + attachmentId : null; }
  function applyDerived(target, fresh) {
    for (const key of DERIVED) if (key in fresh) target[key] = fresh[key];
    return target;
  }
  // The request key is kept while the same payload is retried, so a lost response never stores a record twice.
  function attemptKey(attempts, signature, makeKey) {
    if (!attempts.has(signature)) attempts.set(signature, makeKey());
    return attempts.get(signature);
  }
  if (typeof module !== 'undefined') module.exports = { toOffsetISO, evidencePayload, acceptancePayload, groupItems, applyDerived, attemptKey, checkFile, bytesToBase64, attachmentBody, attachmentHref, STATE, NUMERIC, DERIVED, FILE_TYPES, MAX_FILE_BYTES };
  if (typeof document === 'undefined') return;

  const $ = selector => document.querySelector(selector);
  let language = localStorage.getItem('africast.language') === 'en' ? 'en' : 'zh', plan = null, busy = false, message = '', open = null;
  const attempts = new Map();
  const t = (zh, en) => (language === 'en' ? en : zh);
  const label = (table, key) => (table[key] || [key, key])[language === 'en' ? 1 : 0];
  const node = (tag, text, className) => { const n = document.createElement(tag); if (text !== undefined) n.textContent = text; if (className) n.className = className; return n; };

  async function send(path, method, payload, key) {
    const response = await fetch(path, { method, credentials: 'same-origin', cache: 'no-store',
      headers: payload ? { 'Content-Type': 'application/json', 'Idempotency-Key': key } : {}, body: payload ? JSON.stringify(payload) : undefined });
    let data;
    try { data = await response.json(); } catch { throw Error(t('服务返回异常，请稍后重试', 'Unexpected response; retry shortly')); }
    if (!response.ok) throw Error(typeof data.detail === 'string' ? data.detail : t('请求失败，请核对内容', 'Request failed; check the entries'));
    return data;
  }
  async function upload(pid, evidenceId, file) {
    const signature = 'file:' + pid + ':' + evidenceId + ':' + file.name + ':' + file.size + ':' + file.lastModified, key = attemptKey(attempts, signature, () => crypto.randomUUID());
    const bytes = new Uint8Array(await file.arrayBuffer());
    await send('/api/energy/attachments', 'POST', attachmentBody(pid, evidenceId, file.name, bytes), key);
    attempts.delete(signature);
  }
  async function refresh(pid) {
    const fresh = await send('/api/energy/plans/' + encodeURIComponent(pid), 'GET');
    if (plan && plan.id === pid) applyDerived(plan, fresh);
    window.dispatchEvent(new CustomEvent('energy:reviewchanged', { detail: { plan } }));
  }
  async function submit(path, payload, file) {
    if (busy || !plan || plan.id !== payload.plan_id) return;
    const signature = path + JSON.stringify(payload), key = attemptKey(attempts, signature, () => crypto.randomUUID()), pid = plan.id;
    busy = true; message = t('正在保存…', 'Saving…'); render();
    try {
      const saved = await send(path, 'POST', payload, key);
      attempts.delete(signature);
      open = null; message = t('已保存，复核状态已更新。', 'Saved; the review state is updated.');
      if (file) {
        try { await upload(pid, saved.evidence_id, file); }
        catch (error) { message = t('现场证据已保存，但文件未上传：', 'The evidence is saved, but the file was not uploaded: ') + error.message + ' ' + t('可在证据表中重新添加。', 'Add it again from the evidence table.'); }
      }
      await refresh(pid);
    } catch (error) { message = error.message; }
    finally { busy = false; render(); }
  }
  async function attachToRecord(record, file) {
    if (busy || !plan) return;
    const pid = plan.id;
    try { checkFile(file, language); } catch (error) { message = error.message; render(); return; }
    busy = true; message = t('正在上传文件…', 'Uploading the file…'); render();
    try { await upload(pid, record.evidence_id, file); await refresh(pid); message = t('文件已添加。', 'The file is attached.'); }
    catch (error) { message = error.message; }
    finally { busy = false; render(); }
  }
  function field(labelText, input) { const wrap = node('label'); wrap.append(node('span', labelText), input); return wrap; }
  function input(type, attributes = {}) { const n = node('input'); n.type = type; Object.assign(n, attributes); return n; }
  function evidenceForm(item) {
    const form = node('form', undefined, 'inline-form'), fields = {};
    const status = node('select'); [['confirmed', t('已确认', 'Confirmed')], ['issue', t('报告问题', 'Report an issue')]].forEach(([value, text]) => { const option = node('option', text); option.value = value; status.append(option); });
    fields.status = status; form.append(field(t('结论', 'Result'), status));
    const unit = NUMERIC[item.id];
    if (unit) { fields.value = input('number', { min: 0, step: 'any' }); form.append(field(`${t('实测数值', 'Measured value')} (${unit})`, fields.value)); }
    fields.observed_at = input('datetime-local'); form.append(field(t('观测时间（本地）', 'Observed at (local time)'), fields.observed_at));
    fields.supplied_by = input('text', { maxLength: LIMITS.person }); form.append(field(t('提供者（人员或文件）', 'Supplied by (person or document)'), fields.supplied_by));
    fields.reference = input('text', { maxLength: LIMITS.reference }); form.append(field(t('依据 / 文件编号', 'Reference / record number'), fields.reference));
    fields.note = node('textarea'); fields.note.rows = 2; fields.note.maxLength = LIMITS.note; form.append(field(t('说明', 'Note'), fields.note));
    const file = input('file', { accept: FILE_TYPES.map(type => '.' + type).join(',') }); form.append(field(t('附件（可选，最大5 MB）', 'Attachment (optional, up to 5 MB)'), file));
    const button = node('button', t('保存现场证据', 'Save site evidence'), 'primary'); button.type = 'submit'; button.disabled = busy; form.append(button);
    form.addEventListener('submit', event => {
      event.preventDefault();
      const values = Object.fromEntries(Object.entries(fields).map(([key, control]) => [key, control.value])), chosen = file.files[0] || null;
      try { if (chosen) checkFile(chosen, language); submit('/api/energy/site-evidence', evidencePayload(plan.id, item.id, values, -new Date(values.observed_at || Date.now()).getTimezoneOffset(), language), chosen); }
      catch (error) { message = error.message; render(); }
    });
    return form;
  }
  function acceptanceForm(item) {
    const form = node('form', undefined, 'inline-form'), name = input('text', { maxLength: LIMITS.person }), rationale = node('textarea');
    rationale.rows = 2; rationale.maxLength = LIMITS.note;
    form.append(field(t('接受人', 'Accepted by'), name), field(t('接受理由', 'Rationale'), rationale));
    const button = node('button', t('接受该限制', 'Accept this limitation'), 'primary'); button.type = 'submit'; button.disabled = busy; form.append(button);
    form.addEventListener('submit', event => {
      event.preventDefault();
      try { submit('/api/energy/acceptances', acceptancePayload(plan.id, item.id, { accepted_by: name.value, rationale: rationale.value }, language)); }
      catch (error) { message = error.message; render(); }
    });
    return form;
  }
  function renderItem(item) {
    const card = node('li', undefined, 'review-item state-' + item.state);
    const head = node('div', undefined, 'review-item-head');
    head.append(node('span', label(STATE, item.state), 'state-badge'), node('strong', item.title?.[language] || item.id));
    card.append(head, node('p', item.text?.[language] || ''));
    card.append(node('small', `${label(MODE, item.mode)} · ${label(OWNER, item.responsible)} · ${t('完成标准：', 'Completion criterion: ')}${item.criterion?.[language] || ''}`, 'review-meta'));
    if (item.accepted && item.acceptance) card.append(node('p', `${t('已接受：', 'Accepted: ')}${item.acceptance.accepted_by} · ${item.acceptance.rationale}`, 'accepted'));
    else if (item.acceptance_stale) card.append(node('p', t('先前的接受已失效，因为该项内容已变化。', 'An earlier acceptance no longer applies because the item changed.'), 'accepted stale'));
    const actions = node('div', undefined, 'review-actions');
    const toggle = (kind, text) => { const button = node('button', text); button.type = 'button'; button.disabled = busy; button.setAttribute('aria-expanded', String(open === item.id + kind));
      button.addEventListener('click', () => { open = open === item.id + kind ? null : item.id + kind; message = ''; render(); }); return button; };
    if (item.layer === 'site') actions.append(toggle(':evidence', item.state === 'unconfirmed' ? t('记录现场证据', 'Record site evidence') : t('记录新的证据', 'Record newer evidence')));
    if (item.acceptable && !item.accepted) actions.append(toggle(':accept', t('接受限制…', 'Accept limitation…')));
    card.append(actions);
    if (open === item.id + ':evidence') card.append(evidenceForm(item));
    if (open === item.id + ':accept') card.append(acceptanceForm(item));
    return card;
  }
  // The files of one evidence record as download links, and a control to add another file to it.
  function filesCell(record) {
    const cell = node('td'), list = node('ul', undefined, 'file-list');
    for (const file of record.attachments || []) {
      const href = attachmentHref(file.attachment_id), entry = node('li');
      if (href) { const link = node('a', file.name); link.href = href; link.download = file.name; entry.append(link); } else entry.append(node('span', file.name));
      entry.append(node('small', ` ${Math.ceil(file.size / 1024)} KB · SHA256 ${String(file.sha256).slice(0, 12)}…`)); list.append(entry);
    }
    cell.append(list);
    const chooser = input('file', { accept: FILE_TYPES.map(type => '.' + type).join(',') }); chooser.setAttribute('aria-label', t('选择要添加的文件', 'Choose a file to add'));
    const add = node('button', t('添加文件', 'Add file')); add.type = 'button'; add.disabled = busy;
    add.addEventListener('click', () => { if (chooser.files[0]) attachToRecord(record, chooser.files[0]); else { message = t('请选择文件', 'Choose a file'); render(); } });
    cell.append(chooser, add); return cell;
  }
  function renderEvidenceHistory() {
    const records = plan.review_evidence || [];
    const details = node('details'); details.append(node('summary', `${t('现场证据记录', 'Site evidence records')} (${records.length})`));
    if (!records.length) { details.append(node('p', t('尚未记录现场证据。', 'No site evidence recorded.'), 'empty')); return details; }
    const titles = Object.fromEntries((plan.review_items || []).map(item => [item.id, item.title?.[language] || item.id]));
    const table = node('table'), head = node('tr');
    [t('事项', 'Item'), t('结论', 'Result'), t('观测值', 'Observation'), t('观测时间', 'Observed at'), t('提供者', 'Supplied by'), t('依据', 'Reference'), t('说明', 'Note'), t('文件', 'Files')].forEach(text => head.append(node('th', text)));
    const thead = node('thead'); thead.append(head); table.append(thead);
    const body = node('tbody');
    for (const record of records) {
      const row = node('tr');
      [titles[record.item] || record.item, label(STATE, record.status), record.value == null ? '—' : `${record.value} ${record.unit || ''}`.trim(), record.observed_at, record.supplied_by, record.reference || '—', record.note || '—']
        .forEach(text => row.append(node('td', String(text))));
      row.append(filesCell(record));
      body.append(row);
    }
    table.append(body);
    const wrap = node('div', undefined, 'table-scroll'); wrap.append(table); details.append(wrap); return details;
  }
  function render() {
    const card = $('#readinessCard'); if (!card) return;
    card.hidden = !plan || !(plan.review_items || []).length; if (card.hidden) return;
    const readiness = plan.review_readiness || {}, summary = plan.review_summary || {};
    $('#readinessText').textContent = readiness.text?.[language] || label(READY, readiness.state);
    $('#readinessText').dataset.state = readiness.state || '';
    $('#readinessSummary').textContent = Object.entries(summary).filter(([, count]) => count).map(([state, count]) => `${label(STATE, state)} ${count}`).join(' · ');
    const source = plan.review_source;
    $('#readinessSource').textContent = source ? `${t('参数来源：', 'Parameter source: ')}${source.file} ${source.version} (SHA256 ${String(source.sha256).slice(0, 12)}…)` : t('案例规格无法读取，依赖它的检查标为未核实。', 'The case specification could not be read; checks that depend on it are unverified.');
    const layers = $('#reviewLayers'); layers.replaceChildren();
    for (const group of groupItems(plan.review_items)) {
      const section = node('section', undefined, 'review-layer'); section.append(node('h3', label(Object.fromEntries(LAYERS), group.layer)));
      const list = node('ul', undefined, 'review-items'); group.items.forEach(item => list.append(renderItem(item))); section.append(list); layers.append(section);
    }
    layers.append(renderEvidenceHistory());
    $('#readinessMessage').textContent = message;
  }
  window.addEventListener('energy:plan', event => { if (!plan || plan.id !== event.detail.plan.id) { open = null; message = ''; } plan = event.detail.plan; language = event.detail.language; render(); });
  window.addEventListener('energy:language', event => { language = event.detail.language; render(); });
})();
