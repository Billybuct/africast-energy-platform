/* View orchestration. Calculation, session ownership and conversations remain in energy.js. */
(() => {
  'use strict';
  const $ = selector => document.querySelector(selector);
  const charts = window.EnergyCharts;
  const methods = ['smart_persistence', 'nwp_raw', 'nwp_corrected', 'hgb', 'lightgbm'];
  const names = {
    smart_persistence: ['晴空指数持续性', 'Smart persistence'],
    nwp_raw: ['原始GFS', 'Raw GFS'], nwp_corrected: ['GFS本地订正', 'Locally corrected GFS'],
    fengyun_blend: ['风云短时融合（实验）', 'Fengyun short-term blend (experimental)'],
    hgb: ['HGB', 'HGB'], lightgbm: ['LightGBM', 'LightGBM'], rule: ['固定规则', 'Fixed rule']
  };
  const titles = {
    overview: ['海岛能源运行总览', 'Island energy overview'],
    schedule: ['预测与协同排程', 'Forecast & coordinated dispatch'],
    compare: ['方案比较与运行效果', 'Plan comparison & operating outcomes'],
    data: ['数据、模型与质量追踪', 'Data, models & quality'],
    review: ['运行复核与班次交接', 'Operator review & handover']
  };
  const descriptions = {
    overview: ['在同一份计划中，协调阳光、电量与服务连续性。', 'Coordinate sunlight, energy reserves and service continuity in one plan.'],
    schedule: ['沿统一时间轴，核对功率、电池余量与可移时任务。', 'Review power, battery reserves and flexible tasks on one timeline.'],
    compare: ['在一致条件下，同时查看费用、备用与运行代价。', 'Compare costs, reserves and operating trade-offs under consistent conditions.'],
    data: ['从运行结果回查资料、时标、版本与求解状态。', 'Trace operating results to sources, time metadata, versions and solver quality.'],
    review: ['将现场条件、人员意见与本次计算快照对应保存。', 'Bind site checks and operator notes to this calculation snapshot.']
  };
  let language = localStorage.getItem('africast.language') === 'en' ? 'en' : 'zh';
  let current = null, previous = null, evidence = null, page = 'overview', hour = 12;
  let comparison = [], comparisonInput = null, comparing = false, comparisonRevision = 0, replayRows = [], replayRevision = 0;
  let controlState = { busy: false, dirty: false, hasPlan: false };
  const rationaleDrafts = new Map();
  let pairA = '', pairB = '', comparisonHour = 0;
  const t = (zh, en) => language === 'en' ? en : zh;
  const word = pair => pair[language === 'en' ? 1 : 0];
  const methodName = method => word(names[method] || [method, method]);
  // A value that rounds to zero is shown as 0, never as "-0" (for example a tiny negative difference).
  const fmt = (value, digits = 1) => typeof value === 'number' && Number.isFinite(value)
    ? (Math.abs(value) < 0.5 * 10 ** -digits ? 0 : value).toLocaleString(language === 'en' ? 'en-US' : 'zh-CN', { maximumFractionDigits: digits }) : '—';
  const localTime = time => time ? time.slice(0, 16).replace('T', ' ') : '—';
  function node(tag, text, className) {
    const element = document.createElement(tag);
    if (text !== undefined) element.textContent = text;
    if (className) element.className = className;
    return element;
  }
  async function getJSON(url, payload) {
    const response = await fetch(url, { credentials: 'same-origin', cache: 'no-store',
      method: payload ? 'POST' : 'GET',
      headers: payload ? { 'Content-Type': 'application/json', 'Idempotency-Key': crypto.randomUUID() } : {},
      body: payload ? JSON.stringify(payload) : undefined });
    const body = await response.json();
    if (!response.ok) throw Error(typeof body.detail === 'string' ? body.detail : t('请求失败，请重试', 'Request failed; retry'));
    return body;
  }
  function showPage(next, refresh = false) {
    if (!refresh) {
      document.body.classList.remove('summary-mode');
      $('#summaryView').hidden = true;
      window.scrollTo(0, 0);
    }
    document.body.dataset.view = next;
    page = next;
    document.querySelectorAll('.workspace-page').forEach(element => { element.hidden = element.id !== 'page-' + page; });
    document.querySelectorAll('[data-page]').forEach(element => {
      element.classList.toggle('active', element.dataset.page === page);
      element.setAttribute('aria-current', element.dataset.page === page ? 'page' : 'false');
    });
    $('#pageTitle').textContent = word(titles[page]);
    $('#pageDescription').textContent = word(descriptions[page]);
    $('#currentPage').textContent = document.querySelector(`[data-page="${page}"] b`).textContent;
  }
  document.querySelectorAll('[data-page]').forEach(button => button.addEventListener('click', () => showPage(button.dataset.page)));
  document.querySelectorAll('[data-jump]').forEach(button => button.addEventListener('click', () => showPage(button.dataset.jump)));
  $('#stats').addEventListener('click', event => { if (event.target.closest('.stat')) showPage('schedule'); });
  $('#stats').addEventListener('keydown', event => {
    if (event.target.closest('.stat') && ['Enter', ' '].includes(event.key)) {
      event.preventDefault();
      showPage('schedule');
    }
  });
  $('#openConditions').addEventListener('click', () => $('#conditionsDialog').showModal());
  $('#closeConditions').addEventListener('click', () => $('#conditionsDialog').close());
  function assistant(open) {
    $('.chat').hidden = !open;
    $('#toggleAssistant').setAttribute('aria-expanded', String(open));
    if (open) $('#question').focus();
  }
  $('#toggleAssistant').addEventListener('click', () => assistant($('.chat').hidden));
  $('#closeChat').addEventListener('click', () => assistant(false));
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && !document.querySelector('dialog[open]')) assistant(false);
  });
  function detail(container, label, value, code = false) {
    const item = node('div', undefined, 'quality-detail');
    item.append(node('span', label), node(code ? 'code' : 'strong', value));
    container.append(item);
  }
  function qualityItem(value, label, description) {
    const item = node('div', undefined, 'quality-item');
    item.append(node('strong', value), node('span', label), node('p', description));
    return item;
  }
  function renderPlan() {
    if (!current) return;
    const packet = current.packet, plan = packet.plan, input = packet.input;
    $('#contextDate').textContent = localTime(packet.origin) + ' · UTC+04';
    $('#contextMethod').textContent = methodName(input.method);
    $('#contextVersion').textContent = 'PLAN ' + current.id.slice(0, 8);
    $('#quality').classList.toggle('warning', packet.quality !== 'converged');
    document.querySelectorAll('.stat').forEach(item => {
      item.tabIndex = 0;
      item.setAttribute('role', 'button');
      item.setAttribute('aria-label', item.textContent + ' · ' + t('查看排程', 'View dispatch'));
    });
    const quality = $('#qualitySummary');
    quality.replaceChildren(
      qualityItem(plan ? fmt(plan.mip_gap * 100, 2) + '%' : '—', t('求解相对间隙', 'Relative solver gap'),
        packet.quality === 'converged' ? t('已达到2%求解目标', '2% solver target met') : t('需结合质量限制复核', 'Review solver limitations')),
      qualityItem(fmt(packet.forecast?.missing_fallback_hours, 0), t('预测缺测回退小时', 'Forecast fallback hours'), t('核对来源与资料可用时间', 'Check sources and availability times')),
      qualityItem(({reviewed:t('复核完成','Review completed'),needs_data:t('需要补充资料','Additional data required'),pending:t('待复核','Review pending')})[window.EnergyApp.reviewSummary(current.reviews)], t('运行人员复核', 'Operator review'), t('核对设备、燃油及临时任务', 'Check equipment, fuel and temporary tasks'))
    );
    if (previous?.id !== current.id && previous?.packet?.plan && plan) {
      const change = charts.delta(packet, previous.packet);
      const signed = (value, digits) => (value > 0 ? '+' : '') + fmt(value, digits);
      $('#delta').hidden = false;
      $('#delta').textContent = t('相较上一份方案 ', 'Compared with previous plan ') + previous.id.slice(0, 8) + '  ·  '
        + t('费用 ', 'Cost ') + signed(change.cost_usd, 2) + ' USD  ·  SOC ' + signed(change.min_soc * 100, 1)
        + t(' 个百分点  ·  备用 ', ' percentage points  ·  Reserve ') + signed(change.reserve_hours, 2) + ' h';
    } else $('#delta').hidden = true;
    $('#reviewContext').textContent = `${localTime(packet.origin)} · ${methodName(input.method)} · PLAN ${current.id.slice(0, 8)} · ${current.input_hash.slice(0, 16)}`;
    $('#reportLink').href = `/api/energy/plans/${encodeURIComponent(current.id)}/report?lang=${language}`;
    const selection = current.selection;
    $('#adoptedSelection').hidden = !selection;
    $('#adoptedSelection').textContent = selection ? t('已采纳方案 ', 'Adopted plan ') + current.id.slice(0,8) + ' · ' + (selection.created_at || '') + '\n' + t('采纳理由：', 'Selection rationale: ') + selection.rationale : '';
    renderSelection();
    renderSources();
    renderModels();
    renderComparison();
    renderInsights();
  }
  function renderSelection() {
    const rows = current?.packet.plan?.hourly || [];
    if (rows.length) hour = Math.min(hour, rows.length - 1);
    const row = rows[hour];
    window.EnergyTwin.sync(current, hour, language);
    const options = { selectedIndex: hour, language, onSelect: selectHour };
    charts.draw($('#overviewChart'), rows, { ...options, kind: 'power' });
    charts.draw($('#chart'), rows, { ...options, kind: 'power' });
    charts.draw($('#socChart'), rows, { ...options, kind: 'soc', initialSoc: current?.packet.input?.initial_soc });
    charts.draw($('#taskChart'), rows, { ...options, kind: 'tasks' });
    charts.drawFlow($('#flow'), row, language);
    $('#flowHour').value = hour;
    $('#flowHour').disabled = !row;
    $('#flowTime').textContent = row ? localTime(row.time) : t('等待生成方案', 'Awaiting plan');
    $('#selectedHour').textContent = row ? `${localTime(row.time)} · PV ${fmt(row.pv_kw)} kW · ${t('总负荷', 'Load')} ${fmt(row.fixed_load_kw + row.water_kw)} kW · ${t('柴油', 'Diesel')} ${fmt(row.diesel_kw)} kW · SOC ${fmt(row.soc * 100)}% · ${t('水处理', 'Water')} ${fmt(row.water_kw)} kW` : t('当前没有可行排程，请核对输入与质量状态。', 'No feasible dispatch. Check inputs and quality status.');
  }
  function selectHour(index) {
    if (hour === index) return;
    hour = index;
    renderSelection();
  }
  $('#flowHour').addEventListener('input', event => selectHour(Number(event.target.value)));
  $('#askHour').addEventListener('click', () => {
    const row = current?.packet.plan?.hourly?.[hour];
    if (!row) return;
    assistant(true);
    $('#question').value = t(`为什么在${localTime(row.time)}这样安排充放电、柴油和水处理？`, `Why schedule charging, diesel and water treatment at ${localTime(row.time)}?`);
    $('#question').focus();
  });
  // ---- Critical events and outstanding actions (derived by the backend from the saved snapshot) ----
  function intervalLabel(index) {
    const row = current?.packet.plan?.hourly?.[index];
    return row ? localTime(row.time) : '—';
  }
  function showInterval(index) {
    hour = index;
    renderSelection();
    showPage('schedule');
  }
  function renderActionList(container) {
    container.replaceChildren();
    const actions = Array.isArray(current?.outstanding) ? current.outstanding : null;
    if (!actions) { container.append(node('li', t('当前后端未提供待办事项。', 'This backend does not provide outstanding actions.'), 'empty')); return; }
    if (!actions.length) { container.append(node('li', t('没有待办事项。', 'No outstanding actions.'), 'event-item event-done')); return; }
    actions.forEach(action => {
      const item = node('li', undefined, 'event-item event-action');
      const button = node('button', action.text?.[language === 'en' ? 'en' : 'zh'] || action.code);
      button.type = 'button';
      button.addEventListener('click', () => {
        if (action.code === 'resolve_infeasible') $('#conditionsDialog').showModal();
        else showPage(charts.actionPage(action));
      });
      item.append(button);
      container.append(item);
    });
  }
  function renderInsights() {
    const events = Array.isArray(current?.events) ? current.events : null;
    $('#overviewSummary').textContent = events ? charts.overviewSummary(current, language) : t('当前后端未提供关键事件。', 'This backend does not provide critical events.');
    const list = $('#eventList');
    list.replaceChildren();
    if (events && !events.length) list.append(node('li', t('没有需要标注的事件。', 'No events to highlight.'), 'empty'));
    (events || []).forEach(event => {
      const item = node('li', undefined, 'event-item event-' + event.type);
      const text = event.text?.[language === 'en' ? 'en' : 'zh'] || event.type;
      const index = charts.eventIndex(event);
      if (index === null) item.append(node('span', text));
      else {
        const button = node('button', text);
        button.type = 'button';
        button.setAttribute('aria-label', text + ' · ' + t('在图表中查看该时段', 'Show this interval on the charts'));
        button.addEventListener('click', () => showInterval(index));
        item.append(button, node('small', 'PLAN ' + current.id.slice(0, 8) + ' · ' + intervalLabel(index)));
      }
      list.append(item);
    });
    renderActionList($('#outstandingList'));
    renderActionList($('#reviewOutstanding'));
  }
  function renderSources() {
    const source = current?.packet.source || {};
    const fy = source.fengyun;
    const reasons = {
      night_origin: ['起报时为夜间', 'Nighttime origin'],
      insufficient_eligible_samples: ['起报前新鲜有效样本不足', 'Insufficient fresh eligible samples'],
      missing_registry_or_source: ['数据登记表或原文件缺失', 'Registry or original file missing'],
      invalid_registry_or_source: ['登记表或原文件校验失败', 'Registry or source validation failed']
    };
    const fyStatus = source.fengyun_used === true ? t('已用于本方案 · 实验方法', 'Used by this plan · experimental')
      : fy ? t('已回退GFS', 'Fell back to GFS') : t('本方案未使用', 'Unused by this plan');
    const fyDescription = fy?.used
      ? t('采用良好像元样本数 ', 'Good-pixel samples used ') + fy.used_samples.length + '\n'
        + t('假设可用时间为产品生成后30分钟；前6小时有限加权，效果待验证。', 'Assumed available 30 minutes after creation. Bounded blending in the first six hours; skill unvalidated.')
        + '\n' + fy.used_samples.map(sample => sample.filename).join('\n')
      : fy ? word(reasons[fy.fallback_reason] || [fy.fallback_reason, fy.fallback_reason])
        : t('选择风云短时融合实验方法后，按起报时刻核验输入并记录使用或回退原因。', 'The experimental Fengyun method checks input availability at the origin and records use or fallback.');
    const cards = [
      ['IOS-net', t('地面辐射与气象观测', 'Ground radiation & weather observations'), t('历史观测', 'Historical observations'), t('普拉兰Amitie；马埃岛资料用于补充覆盖核验。', 'Amitie, Praslin. Mahe observations supplement coverage checks.')],
      ['GFS', source.weather || 'GFS', t('当前预测链路', 'Current forecast pipeline'), t('起报 ', 'Initialization ') + (source.run_init_time || '—') + '\n' + t('假设可用 ', 'Assumed available ') + (source.run_available_assumed || '—')],
      ['IODC', source.satellite || 'EUMETSAT IODC', t('卫星辐射输入', 'Satellite radiation input'), t('按观测区间末端后2小时假设可用，缺测随方案记录。', 'Assumed available two hours after the interval end. Missing values are recorded.')],
      ['FY-4B SSR', t('风云地表太阳辐射', 'Fengyun surface solar radiation'), fyStatus, fyDescription]
    ];
    $('#sourceCards').replaceChildren();
    cards.forEach(([name, subtitle, status, description]) => {
      const card = node('article', undefined, 'source-card');
      card.append(node('strong', name), node('div', status, 'badge'), node('p', subtitle), node('p', description));
      $('#sourceCards').append(card);
    });
  }
  function renderModels() {
    const descriptions = {
      smart_persistence: ['晴空指数持续性基线，保留短时参考。', 'Clear-sky-index persistence baseline for short-term reference.'],
      nwp_raw: ['未进行本站订正的数值天气预报。', 'Numerical weather forecast before local correction.'],
      nwp_corrected: ['根据局地历史资料订正GFS系统偏差。', 'Local historical correction of systematic GFS bias.'],
      hgb: ['直方图梯度提升树，使用冻结训练版本。', 'Histogram gradient boosting with frozen training version.'],
      lightgbm: ['梯度提升树模型，按相同时效评价。', 'Gradient boosting evaluated at matching forecast leads.']
    };
    $('#modelCards').replaceChildren();
    methods.forEach(method => {
      const item = node('div', undefined, 'model-row');
      item.append(node('strong', methodName(method)), node('p', word(descriptions[method])));
      $('#modelCards').append(item);
    });
    const experimental = node('div', undefined, 'model-row');
    experimental.append(node('strong', methodName('fengyun_blend')), node('p', t('良好像元晴空指数与GFS短时加权，固定参数，效果尚待多日期验证。', 'Short-term clear-sky-index blend with GFS, using fixed parameters. Multi-day validation pending.')));
    $('#modelCards').append(experimental);
    const dispatch = node('div', undefined, 'model-row');
    dispatch.append(node('strong', t('MILP约束排程', 'MILP constrained dispatch')), node('p', t('协调功率平衡、SOC、水任务、柴油与期末电量。', 'Coordinates power balance, SOC, water tasks, diesel and terminal energy.')));
    $('#modelCards').append(dispatch);
    const container = $('#modelQuality');
    container.replaceChildren();
    const packet = current?.packet, plan = packet?.plan;
    detail(container, t('输入指纹', 'Input fingerprint'), current?.input_hash || '—', true);
    detail(container, t('模型SHA256', 'Model SHA256'), packet?.source?.model_sha256 || '—', true);
    detail(container, t('求解间隙 / 最大约束残差', 'Solver gap / max constraint residual'), `${fmt(plan?.mip_gap * 100, 2)}% / ${fmt(plan?.max_constraint_residual, 12)}`);
    detail(container, t('期末SOC / 水处理电量', 'Terminal SOC / water energy'), `${fmt(plan?.end_soc * 100)}% / ${fmt(plan?.water_kwh)} kWh`);
    detail(container, t('资料时间契约', 'Availability contract'), t('GFS起报+6h；IODC区间末端+2h；风云产品生成+30分钟，均为研究假设。', 'Research assumptions: GFS initialization +6h; IODC interval end +2h; Fengyun creation +30 minutes.'));
    if (packet?.source?.fengyun) {
      detail(container, t('风云方法版本', 'Fengyun recipe version'), packet.source.fengyun.recipe_version);
      detail(container, t('风云数据指纹', 'Fengyun registry fingerprint'), packet.source.fengyun.registry_sha256 || '—', true);
    }
  }
  function table(headers, rows) {
    const element = node('table');
    const head = node('thead'), heading = node('tr'), body = node('tbody');
    headers.forEach(label => heading.append(node('th', label)));
    head.append(heading);
    rows.forEach(values => {
      const row = node('tr');
      values.forEach(value => {
        const cell = node('td');
        cell.append(value instanceof Node ? value : document.createTextNode(String(value)));
        row.append(cell);
      });
      body.append(row);
    });
    element.append(head, body);
    return element;
  }
  function renderComparison() {
    const container = $('#compareResults');
    if (!comparison.length) {
      container.replaceChildren(node('p', t('生成当前方案后，可在一致条件下计算并比较五种方法。', 'After generating a plan, calculate five methods under identical conditions.'), 'empty'));
      renderPairSelectors();
      return;
    }
    $('#comparisonContext').textContent = comparisonInput ? `${comparisonInput.case_id} · ${t('负荷倍率', 'Load multiplier')} ${comparisonInput.load_factor} · ${t('初始SOC', 'Initial SOC')} ${comparisonInput.initial_soc * 100}%` : '';
    const input = current?.packet.input;
    const stale = controlState.dirty || (input && comparisonInput && ['case_id', 'load_factor', 'initial_soc'].some(key => input[key] !== comparisonInput[key]));
    if (stale) $('#comparisonContext').textContent += t(' · 已保留上一组条件的比较结果', ' · Results retained for previous conditions');
    // Preserve focus/caret and rationale drafts across language/control/result updates.
    const focused = document.activeElement;
    const focusId = focused?.dataset?.rationalePlan, caret = focused?.selectionStart;
    const rows = comparison.map(result => {
      const packet = result.record?.packet, plan = packet?.plan;
      const quality = packet?.quality === 'converged' ? t('达到求解目标', 'Gap target met') : t('求解受限', 'Solver limited');
      const action = node('div', undefined, 'adopt-action');
      if (packet?.feasible && plan) {
        const record = result.record, adopted = current?.id === record.id && !!current.selection;
        const label = node('label', t('采纳理由（1–1000字符）', 'Selection rationale (1–1000 characters)'));
        const reason = node('textarea');reason.rows=2;reason.maxLength=1000;reason.required=true;reason.dataset.rationalePlan=record.id;
        reason.value=rationaleDrafts.get(record.id) ?? (adopted ? current.selection.rationale : '');
        reason.setAttribute('aria-label',methodName(result.method)+' · '+t('采纳理由','Selection rationale'));
        const button=node('button',adopted?t('已采纳','Adopted'):t('采纳此方案','Adopt this plan'),'primary');button.type='button';button.dataset.adoptPlan=record.id;
        const update=()=>{button.disabled=adopted||controlState.busy||controlState.dirty||!reason.value.trim()||reason.value.trim().length>1000;};
        reason.disabled=controlState.busy||adopted;reason.addEventListener('input',()=>{rationaleDrafts.set(record.id,reason.value);update();});update();
        button.addEventListener('click',async()=>{
          if(button.disabled)return;
          $('#adoptionFeedback').textContent=t('正在采纳…','Adopting…');
          try{const applied=await window.EnergyApp.adopt(record,reason.value);$('#adoptionFeedback').textContent=applied?t('方案已采纳。','Plan adopted.'):t('条件已改变，未切换当前方案；已保存的选择可稍后重新读取。','Conditions changed; current plan was not switched. A saved selection can be reloaded later.');}
          catch(error){$('#adoptionFeedback').textContent=error.message;}
        });
        label.append(reason);action.append(label,button);
      } else action.append(node('span',t('不可采纳','Cannot adopt')));
      return [methodName(result.method), result.error || (packet?.feasible && plan ? t('可行', 'Feasible') + ' · ' + quality : t('未生成可行方案', 'No feasible plan')),
        fmt(plan?.cost_usd_48h, 2), fmt(plan ? charts.summarize(plan.hourly).diesel_kwh : null), fmt(plan?.min_soc * 100), fmt(plan?.critical_reserve_hours_at_min_soc, 2), fmt(plan?.water_kwh), fmt(plan?.mip_gap * 100, 2), action];
    });
    const bars = node('div', undefined, 'comparison-bars');
    const costs = comparison.map(result => result.record?.packet.plan?.cost_usd_48h).filter(Number.isFinite);
    const maxCost = Math.max(1, ...costs);
    comparison.forEach(result => {
      const cost = result.record?.packet.plan?.cost_usd_48h;
      const row = node('div', undefined, 'comparison-bar-row');
      const track = node('div', undefined, 'comparison-bar-track');
      const bar = node('div', undefined, 'comparison-bar-fill');
      bar.style.width = Number.isFinite(cost) ? (cost / maxCost * 100) + '%' : '0%';
      track.append(bar);
      row.append(node('span', methodName(result.method)), track, node('strong', fmt(cost, 2) + ' USD'));
      bars.append(row);
    });
    container.replaceChildren(bars, table([t('预测方法', 'Method'), t('状态', 'Status'), 'USD / 48h', t('柴油电量 kWh', 'Diesel kWh'), 'SOC %', t('备用 h', 'Reserve h'), t('水处理 kWh', 'Water kWh'), t('间隙 %', 'Gap %'), t('采纳方案','Adopt plan')], rows));
    if(focusId){const replacement=[...container.querySelectorAll('[data-rationale-plan]')].find(item=>item.dataset.rationalePlan===focusId);if(replacement&&!replacement.disabled){replacement.focus({preventScroll:true});if(caret!=null)replacement.setSelectionRange(caret,caret);}}
    renderPairSelectors();
  }
  function renderPairSelectors(){
    const candidates=comparison.filter(item=>item.record?.packet.feasible&&item.record.packet.plan);
    if(!candidates.some(item=>item.record.id===pairA))pairA=candidates[0]?.record.id||'';
    if(!candidates.some(item=>item.record.id===pairB))pairB=candidates[1]?.record.id||'';
    for(const [id,value] of [['#comparePlanA',pairA],['#comparePlanB',pairB]]){
      const select=$(id);select.replaceChildren(node('option',t('选择方案','Select a plan')));select.firstChild.value='';
      candidates.forEach(item=>{const option=node('option',methodName(item.method)+' · '+item.record.id.slice(0,8));option.value=item.record.id;select.append(option);});
      select.value=value;select.disabled=candidates.length<2;
    }
    renderOverlay();
  }
  let verdictToken=0;
  const CONDITION_NAMES={window:['日期窗口','window'],load_factor:['负荷倍率','load multiplier'],initial_soc:['初始SOC','initial SOC'],terminal_soc:['期末SOC','terminal SOC'],configuration:['设施配置','facility configuration'],cost_assumptions:['成本假设','cost assumptions'],assumptions:['全部假设','assumptions'],timeline:['48小时时间线','48-hour timeline']};
  // The server compares the saved records of both plans; its verdict has the last word on whether they may be overlaid.
  async function serverVerdict(a,b,issue){
    const my=++verdictToken,box=$('#serverVerdict');box.textContent='';
    if(issue||!a||!b||a.id===b.id)return;
    try{
      const result=await getJSON('/api/energy/comparison?plan_a='+encodeURIComponent(a.id)+'&plan_b='+encodeURIComponent(b.id));
      if(my!==verdictToken||pairA!==a.id||pairB!==b.id)return;
      if(result.same_condition){box.textContent=t('服务端核对一致：日期窗口、负荷、初始与期末SOC、设施配置、成本假设和48小时时间线均相同。','Server check agrees: window, load, initial and terminal charge, facility configuration, cost assumptions and the 48-hour timeline are identical.');return;}
      $('#overlayContent').hidden=true;
      $('#overlayStatus').textContent=t('服务端核对：条件不一致，无法叠加 — ','Server check: conditions differ, so the plans cannot be overlaid — ')+result.differing.map(name=>(CONDITION_NAMES[name]||[name,name])[language==='en'?1:0]).join(language==='en'?', ':'、');
    }catch(error){if(my===verdictToken)box.textContent=t('服务端核对暂不可用：','Server check unavailable: ')+error.message;}
  }
  function renderOverlay(){
    const a=comparison.find(item=>item.record?.id===pairA)?.record,b=comparison.find(item=>item.record?.id===pairB)?.record;
    const issue=charts.comparisonIssue(a,b);
    const messages={plans:t('请选择两份不同的可行方案。','Select two different feasible plans.'),conditions:t('日期、时区、负荷、初始SOC或范围不一致，无法叠加。','Date, timezone, load, initial SOC or scope differs; overlay blocked.'),assumptions:t('设施或费用假设缺失或不一致，无法叠加。','Facility or cost assumptions are missing or different; overlay blocked.'),timeline:t('需要两份完整且对齐的48小时轨迹；不能与24小时历史执行混用。','Two complete, aligned 48h hourly trajectories are required; 24h replay cannot be mixed in.')};
    $('#overlayContent').hidden=!!issue;
    $('#overlayStatus').textContent=issue?messages[issue]:t('已核对同条件 · 当地时间 · 48小时预测计划','Matching conditions verified · Local time · 48h forecast plans');
    serverVerdict(a,b,issue);
    if(issue){['#comparePower','#compareSoc','#compareTasks','#overlayMetrics','#overlayDetails','#overlaySources'].forEach(id=>$(id).replaceChildren());return;}
    const quality=record=>(record.packet.quality==='converged'?t('达到求解目标','gap target met'):t('求解受限','solver limited'))+' · '+t('间隙 ','gap ')+fmt(record.packet.plan.mip_gap*100,2)+'%';
    $('#overlayLegend').textContent=`A — ${methodName(a.packet.input.method)} · ${a.id.slice(0,8)} (${quality(a)}) · ${t('实线 / 实心','solid / filled')}\nB - - ${methodName(b.packet.input.method)} · ${b.id.slice(0,8)} (${quality(b)}) · ${t('虚线 / 空心','dashed / outlined')}`;
    const metrics=charts.comparisonMetrics(a,b);
    $('#overlayMetrics').replaceChildren(table([t('指标','Metric'),'A','B',t('差值 B−A','Difference B−A')],[['cost_usd',t('48h费用 USD','48h cost USD')],['diesel_kwh',t('柴油电量 kWh','Diesel energy kWh')],['reserve_hours',t('关键负荷备用 h','Critical-load reserve h')],['water_kwh',t('水处理电量 kWh','Water energy kWh')]].map(([key,label])=>[label,fmt(metrics.a[key],2),fmt(metrics.b[key],2),fmt(metrics.difference[key],2)])));
    const options={language,selectedIndex:comparisonHour,onSelect:index=>{comparisonHour=index;renderOverlay();}};
    charts.drawComparison($('#comparePower'),a,b,{...options,kind:'power'});charts.drawComparison($('#compareSoc'),a,b,{...options,kind:'soc'});charts.drawComparison($('#compareTasks'),a,b,{...options,kind:'tasks'});
    $('#comparisonHour').value=comparisonHour;
    $('#overlayHour').textContent=localTime(a.packet.plan.hourly[comparisonHour].time)+' · '+t('功率为本小时值；SOC为该小时末值。','Power applies to this hour; SOC is the hour-end value.');
    $('#overlayDetails').replaceChildren(table([t('方案','Plan'),'PV kW',t('负荷 kW','Load kW'),t('柴油 kW','Diesel kW'),t('充电 kW','Charge kW'),t('放电 kW','Discharge kW'),t('水处理 kW','Water kW'),'SOC %'],[a,b].map((record,i)=>{const row=record.packet.plan.hourly[comparisonHour];return [i?'B':'A',fmt(row.pv_kw,2),fmt(row.fixed_load_kw+row.water_kw,2),fmt(row.diesel_kw,2),fmt(row.charge_kw,2),fmt(row.discharge_kw,2),fmt(row.water_kw,2),fmt(row.soc*100,2)];})));
    $('#overlaySources').replaceChildren(...[a,b].map((record,i)=>{const link=node('a',t('打开方案','Open plan ')+(i?'B':'A')+t('逐小时JSON ↗',' hourly JSON ↗'));link.href='/api/energy/plans/'+encodeURIComponent(record.id);link.target='_blank';link.rel='noopener';return link;}));
  }
  $('#comparePlanA').addEventListener('change',event=>{pairA=event.target.value;renderOverlay();});
  $('#comparePlanB').addEventListener('change',event=>{pairB=event.target.value;renderOverlay();});
  $('#comparisonHour').addEventListener('input',event=>{comparisonHour=Number(event.target.value);renderOverlay();});
  document.querySelectorAll('.comparison-chart').forEach(container=>container.addEventListener('scroll',()=>{
    document.querySelectorAll('.comparison-chart').forEach(other=>{if(other!==container&&Math.abs(other.scrollLeft-container.scrollLeft)>1)other.scrollLeft=container.scrollLeft;});
  },{passive:true}));
  function updateControls() {
    $('#runComparison').disabled = comparing || controlState.busy || controlState.dirty || !controlState.hasPlan;
    $('#askHour').disabled = controlState.busy || controlState.dirty || !controlState.hasPlan;
    $('#reportLink').setAttribute('aria-disabled', String(controlState.busy || controlState.dirty || !current));
    if (comparison.length) renderComparison();
  }
  $('#reportLink').addEventListener('click', event => { if (controlState.busy || controlState.dirty || !current) event.preventDefault(); });
  $('#runComparison').addEventListener('click', async () => {
    if (comparing || !current || controlState.dirty) return;
    comparing = true;
    comparison = [];rationaleDrafts.clear();pairA='';pairB='';comparisonHour=0;
    $('#adoptionFeedback').textContent='';
    comparisonInput = { ...current.packet.input };
    const revision = ++comparisonRevision;
    updateControls();
    try {
      for (const method of methods) {
        if (revision !== comparisonRevision) break;
        $('#comparisonContext').textContent = t('正在计算 ', 'Calculating ') + methodName(method) + ` (${comparison.length + 1}/5)`;
        try {
          const record = await getJSON('/api/energy/plans', { ...comparisonInput, method });
          if (revision !== comparisonRevision) break;
          comparison.push({ method, record });
        } catch (error) {
          if (revision !== comparisonRevision) break;
          comparison.push({ method, error: error.message });
        }
        renderComparison();
      }
    } finally {
      comparing = false;
      updateControls();
    }
  });
  document.querySelectorAll('[data-compare-tab]').forEach(button => button.addEventListener('click', () => {
    document.querySelectorAll('[data-compare-tab]').forEach(item => item.classList.toggle('active', item === button));
    $('#compare-plans').hidden = button.dataset.compareTab !== 'plans';
    $('#compare-history').hidden = button.dataset.compareTab !== 'history';
  }));
  function renderHistory() {
    if (!evidence?.available) {
      $('#historyResults').replaceChildren(node('p', t('历史研究资料暂不可用，请检查研究目录。', 'Historical research artifacts unavailable. Check the research directory.'), 'empty'));
      return;
    }
    const ordered = ['rule', 'smart_persistence', 'nwp_corrected', 'hgb', 'lightgbm'];
    const summaries = [...evidence.summaries].sort((a, b) => ordered.indexOf(a.method) - ordered.indexOf(b.method));
    const audit = node('div', undefined, 'quality-grid');
    audit.append(qualityItem(String(evidence.rows.length), t('历史回放次数', 'Historical replay runs'), t('6个参考日 × 5种固定方法', '6 reference days × 5 fixed methods')),
      qualityItem(fmt(evidence.rows.reduce((sum, row) => sum + row.unserved_kwh, 0), 2) + ' kWh', t('模拟未供能', 'Simulated unserved energy'), t('对应已审计历史轨迹', 'Within audited historical trajectories')),
      qualityItem(fmt(evidence.rows.reduce((sum, row) => sum + row.constraint_violations, 0), 0), t('已审计约束违规', 'Audited constraint violations'), t('质量限制随方案保留', 'Solver limitations retained')));
    $('#historyResults').replaceChildren(audit, table([t('方法', 'Method'), t('六日费用 USD', 'Six-day cost USD'), t('较规则降低', 'Cost reduction'), t('燃油 L', 'Fuel L'), t('启停次数', 'Starts'), t('最低备用 h', 'Min reserve h'), t('受限求解', 'Limited solves')], summaries.map(row => [methodName(row.method), fmt(row.cost_usd, 2), fmt(row.improvement_pct, 2) + '%', fmt(row.fuel_l, 1), fmt(row.starts, 0), fmt(row.minimum_critical_reserve_hours, 2), row.solver_count ? `${row.limited_solves}/${row.solver_count}` : '—'])));
    const cases = evidence.cases.map(item => item.name);
    const heatRows = summaries.map(summary => [methodName(summary.method), ...cases.map(caseId => {
      const row = evidence.rows.find(item => item.case === caseId && item.method === summary.method);
      const baseline = evidence.rows.find(item => item.case === caseId && item.method === 'rule');
      const reduction = baseline && row ? (baseline.cost_usd - row.cost_usd) / baseline.cost_usd * 100 : null;
      const cell = node('button', row ? `${fmt(row.cost_usd, 2)} · ${fmt(reduction, 1)}%` : '—', reduction >= 0 ? 'heat-positive' : 'heat-negative');
      cell.disabled = !row;
      cell.addEventListener('click', () => { $('#replayCase').value = caseId; $('#replayMethod').value = summary.method; loadReplay(); });
      return cell;
    })]);
    $('#historyHeatmap').replaceChildren(node('h3', t('逐日费用与相对规则改善 · 点击查看轨迹', 'Daily cost and reduction vs rule · Select a cell to inspect')), table([t('固定方法 / 日期', 'Fixed method / Date'), ...cases.map(id => id.slice(7).replace('_', '/'))], heatRows));
    const savedCase = $('#replayCase').value, savedMethod = $('#replayMethod').value;
    $('#replayCase').replaceChildren(...evidence.cases.map(item => { const option = node('option', item.start.slice(0, 10)); option.value = item.name; return option; }));
    $('#replayMethod').replaceChildren(...ordered.map(method => { const option = node('option', methodName(method)); option.value = method; return option; }));
    if (savedCase) $('#replayCase').value = savedCase;
    $('#replayMethod').value = savedMethod || 'nwp_corrected';
  }
  // ---- Forecast evaluation with filters: the backend filters window, method and baseline;
  // the lead-time filter is applied here because the error chart needs every lead time. ----
  const defaultFilters = { lead_hours: '48', split: '', method: '', baseline: '' };
  let evalFilters = { ...defaultFilters }, evalData = null, evalRevision = 0;
  const splitNames = { validation: ['验证（6月）', 'Validation (June)'], july_test: ['7月留出', 'July holdout'], august_test: ['8月留出', 'August holdout'] };
  const splitName = split => word(splitNames[split] || [split, split]);
  const filterSpecs = [
    ['#filterLead', 'lead_hours', () => charts.evidenceOptions.leads.map(lead => [String(lead), lead + ' h'])],
    ['#filterSplit', 'split', () => charts.evidenceOptions.splits.map(split => [split, splitName(split)])],
    ['#filterMethod', 'method', () => charts.evidenceOptions.methods.map(method => [method, methodName(method)])],
    ['#filterBaseline', 'baseline', () => charts.evidenceOptions.baselines.map(method => [method, methodName(method)])]
  ];
  function fillEvidenceFilters() {
    for (const [selector, key, options] of filterSpecs) {
      const select = $(selector);
      select.replaceChildren(...[['', t('全部', 'All')], ...options()].map(([value, label]) => { const option = node('option', label); option.value = value; return option; }));
      select.value = evalFilters[key];
    }
  }
  async function loadForecastEvidence() {
    const revision = ++evalRevision;
    $('#evidenceStatus').textContent = t('正在读取预测评价…', 'Loading forecast evaluation…');
    try {
      const { split, method, baseline } = evalFilters;
      const result = await getJSON('/api/energy/evidence' + charts.evidenceQuery({ split, method, baseline }));
      if (revision !== evalRevision) return;
      evalData = result;
      renderForecastEvidence();
    } catch (error) {
      if (revision !== evalRevision) return;
      evalData = null;
      $('#evidenceStatus').textContent = error.message;
      $('#forecastMetrics').replaceChildren(node('p', t('预测评价资料暂不可用', 'Forecast evaluation unavailable'), 'empty'));
    }
  }
  function renderForecastEvidence() {
    if (!evalData) return;
    const lead = evalFilters.lead_hours ? Number(evalFilters.lead_hours) : null;
    const inLead = row => lead === null || Number(row.lead_hours) === lead;
    const allMetrics = evalData.forecast_metrics || [];
    const metrics = allMetrics.filter(inLead), intervals = (evalData.forecast_intervals || []).filter(inLead);
    const crossing = intervals.filter(row => charts.intervalPosition(row) === 'crosses').length;
    $('#evidenceStatus').textContent = t(`${metrics.length}条误差记录 · ${intervals.length}个改善区间`, `${metrics.length} error rows · ${intervals.length} improvement intervals`);
    charts.drawLeadErrors($('#leadErrorChart'), allMetrics, { language, selectedLead: lead, label: row => `${splitName(row.split)} · ${methodName(row.method)}` });
    charts.drawIntervals($('#intervalChart'), intervals, { language, label: row => `${splitName(row.split)} · ${methodName(row.method)} ${t('对', 'vs')} ${methodName(row.baseline)} · ${row.lead_hours} h` });
    const view = [];
    if (!metrics.length) view.push(node('p', t('所选条件下没有误差记录。', 'No error rows for the selected filters.'), 'empty'));
    else view.push(table([t('样本窗口', 'Window'), t('方法', 'Method'), t('提前量', 'Lead'), 'MAE W/m²', 'RMSE W/m²', t('偏差 W/m²', 'Bias W/m²'), t('有效日', 'Target days'), t('样本数', 'Samples')],
      metrics.map(row => [splitName(row.split), methodName(row.method), row.lead_hours + ' h', fmt(row.mae_wm2, 2), fmt(row.rmse_wm2, 2), fmt(row.bias_wm2, 2), fmt(row.target_days, 0), fmt(row.n, 0)])));
    if (intervals.length) {
      const labels = { above: t('高于0', 'Above 0'), crosses: t('包含0', 'Includes 0'), below: t('低于0', 'Below 0') };
      view.push(node('h3', t('相对基线的MAE改善 · 95%目标日分块区间', 'MAE improvement over the baseline · 95% target-day block intervals')));
      view.push(node('p', t(`${crossing}/${intervals.length}个区间包含0：这些窗口内的改善尚未得到样本确认。改善为正表示该方法的误差低于基线。`,
        `${crossing} of ${intervals.length} intervals include zero: the improvement is not established in those windows. A positive improvement means the method has a lower error than the baseline.`), 'caption interval-warning'));
      view.push(table([t('样本窗口', 'Window'), t('方法', 'Method'), t('基线', 'Baseline'), t('提前量', 'Lead'), t('改善 %', 'Improvement %'), t('95%下限', '95% lower'), t('95%上限', '95% upper'), t('有效日', 'Target days'), t('区间位置', 'Interval position')],
        intervals.map(row => {
          const position = charts.intervalPosition(row), cell = node('span');
          cell.append(node('span', labels[position] || '—', 'interval-badge position-' + position), document.createTextNode(row.reading?.[language === 'en' ? 'en' : 'zh'] || ''));
          return [splitName(row.split), methodName(row.method), methodName(row.baseline), row.lead_hours + ' h', fmt(row.improvement_percent, 2), fmt(row.ci95_low, 2), fmt(row.ci95_high, 2), fmt(row.target_days, 0), cell];
        })));
    }
    $('#forecastMetrics').replaceChildren(...view);
  }
  filterSpecs.forEach(([selector, key]) => $(selector).addEventListener('change', event => {
    evalFilters[key] = event.target.value;
    if (key === 'lead_hours') renderForecastEvidence(); else loadForecastEvidence();
  }));
  $('#filterReset').addEventListener('click', () => { evalFilters = { ...defaultFilters }; fillEvidenceFilters(); loadForecastEvidence(); });
  async function loadReplay() {
    const revision = ++replayRevision;
    $('#replayStatus').textContent = t('正在读取15分钟轨迹…', 'Loading 15-minute trajectory…');
    try {
      const result = await getJSON(`/api/energy/replay?case_id=${encodeURIComponent($('#replayCase').value)}&method=${encodeURIComponent($('#replayMethod').value)}`);
      if (revision !== replayRevision) return;
      replayRows = result.hourly || [];
      $('#replayStatus').textContent = result.available ? t(`24小时 · ${replayRows.length}个15分钟时段 · 历史模拟执行`, `24h · ${replayRows.length} quarter-hour intervals · Historical simulation`) : t('该轨迹暂不可用', 'Trajectory unavailable');
      renderReplay();
    } catch (error) { if (revision === replayRevision) { replayRows = []; renderReplay(); $('#replayStatus').textContent = error.message; } }
  }
  function renderReplay() {
    charts.draw($('#replayChart'), replayRows, { kind: 'power', language });
    charts.draw($('#replaySoc'), replayRows, { kind: 'soc', language });
  }
  $('#replayCase').addEventListener('change', loadReplay);
  $('#replayMethod').addEventListener('change', loadReplay);
  window.addEventListener('energy:plan', event => {
    const newId = event.detail.plan.id;
    if (current && current.id !== newId) comparisonRevision++;
    current = event.detail.plan;
    language = event.detail.language;
    renderPlan();
    updateControls();
  });
  window.addEventListener('energy:previous', event => { previous = event.detail.plan; });
  window.addEventListener('energy:controls', event => {
    if ((event.detail.dirty && !controlState.dirty) || (event.detail.busy && !controlState.busy)) comparisonRevision++;
    controlState = event.detail;
    updateControls();
  });
  window.addEventListener('energy:language', event => {
    language = event.detail.language;
    showPage(page, true);
    if (!current) renderSelection();
    renderPlan();
    renderHistory();
    renderReplay();
    fillEvidenceFilters();
    renderForecastEvidence();
  });
  showPage(page);
  renderSelection();
  renderSources();
  renderModels();
  renderComparison();
  fillEvidenceFilters();
  loadForecastEvidence();
  getJSON('/api/energy/evidence').then(result => { evidence = result; renderHistory(); if (result.available) loadReplay(); }).catch(error => {
    $('#historyResults').replaceChildren(node('p', error.message, 'empty'));
    $('#forecastMetrics').replaceChildren(node('p', t('研究资料暂不可用', 'Research artifacts unavailable'), 'empty'));
  });
})();
