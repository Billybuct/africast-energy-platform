(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.EnergyCharts = api;
})(typeof window !== 'undefined' ? window : null, function () {
  'use strict';
  const colors = { pv_kw: '#0c9f91', load: '#44677b', diesel_kw: '#c58c47', charge_kw: '#5b98c9', discharge_kw: '#9b83b4', water_kw: '#58aeb5', soc: '#0c9f91' };
  const finite = value => typeof value === 'number' && Number.isFinite(value);
  const number = value => finite(value) ? value : 0;
  const rowsOf = rows => Array.isArray(rows) ? rows.map(row => row || {}) : [];
  const translate = (language, zh, en) => language === 'en' ? en : zh;
  const power = (row, key) => key === 'load' ? number(row.fixed_load_kw) + number(row.water_kw) : number(row[key]);

  function reserveHours(soc, battery = 1100, floor = .2, efficiency = .95, load = 60) {
    if (![soc, battery, floor, efficiency, load].every(finite) || load <= 0 || battery < 0 || efficiency < 0) return null;
    return Math.max(0, soc - floor) * battery * efficiency / load;
  }

  function summarize(hourly) {
    const rows = rowsOf(hourly);
    const intervals = rows.slice(1).map((row, index) => (Date.parse(row.time) - Date.parse(rows[index].time)) / 3600000).filter(value => finite(value) && value > 0);
    const duration = intervals.length ? intervals.sort((a, b) => a - b)[Math.floor(intervals.length / 2)] : 1;
    const validSoc = rows.map(row => row.soc).filter(finite);
    return {
      pv_kwh: rows.reduce((total, row) => total + number(row.pv_kw) * duration, 0),
      diesel_kwh: rows.reduce((total, row) => total + number(row.diesel_kw) * duration, 0),
      water_kwh: rows.reduce((total, row) => total + number(row.water_kw) * duration, 0),
      min_soc: validSoc.length ? Math.min(...validSoc) : null,
      end_soc: validSoc.length ? validSoc[validSoc.length - 1] : null
    };
  }

  function delta(currentPacket, previousPacket) {
    const current = currentPacket?.packet?.plan || currentPacket?.plan || {};
    const previous = previousPacket?.packet?.plan || previousPacket?.plan || {};
    const difference = key => finite(current[key]) && finite(previous[key]) ? current[key] - previous[key] : null;
    return { cost_usd: difference('cost_usd_48h'), min_soc: difference('min_soc'), reserve_hours: difference('critical_reserve_hours_at_min_soc') };
  }

  function element(document, tag, attributes = {}, content) {
    const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
    Object.entries(attributes).forEach(([key, value]) => node.setAttribute(key, String(value)));
    if (content !== undefined) node.textContent = content;
    return node;
  }

  function localTime(row) {
    const time = typeof row?.time === 'string' ? row.time : '';
    return time.length >= 16 ? time.slice(5, 16).replace('T', ' ') : '—';
  }

  // Monotone cubic interpolation keeps the curve inside adjacent hourly values.
  // Samples remain the saved hourly averages; interpolation is visual only.
  function smoothPath(points) {
    if (points.length < 2) return points.length ? `M ${points[0][0]} ${points[0][1]}` : '';
    const slopes = points.slice(1).map((p, i) => (p[1] - points[i][1]) / (p[0] - points[i][0]));
    const tangents = points.map((_, i) => {
      if (i === 0) return slopes[0];
      if (i === points.length - 1) return slopes.at(-1);
      if (slopes[i - 1] * slopes[i] <= 0) return 0;
      return Math.sign(slopes[i]) * Math.min(Math.abs(slopes[i - 1]), Math.abs(slopes[i]), .5 * Math.abs(slopes[i - 1] + slopes[i]));
    });
    let d = `M ${points[0][0]} ${points[0][1]}`;
    for (let i = 0; i < points.length - 1; i++) {
      const [x0, y0] = points[i], [x1, y1] = points[i + 1], third = (x1 - x0) / 3;
      d += ` C ${x0 + third} ${y0 + tangents[i] * third} ${x1 - third} ${y1 - tangents[i + 1] * third} ${x1} ${y1}`;
    }
    return d;
  }

  function draw(svg, hourly, options = {}) {
    if (!svg) return;
    const rows = rowsOf(hourly);
    const { kind = 'power', language = 'zh', onSelect } = options;
    const height = kind === 'soc' ? 180 : kind === 'tasks' ? 174 : 250;
    const document = svg.ownerDocument;
    const restoreFocus = svg.contains(document.activeElement);
    const add = (tag, attrs, content) => { const node = element(document, tag, attrs, content); svg.append(node); return node; };
    const text = (x, y, content, attrs = {}) => add('text', { x, y, fill: '#617b85', 'font-size': 11, 'font-family': 'system-ui, sans-serif', ...attrs }, content);
    svg.replaceChildren();
    svg.setAttribute('viewBox', `0 0 900 ${height}`);
    svg.setAttribute('role', 'img');
    svg.setAttribute('aria-label', translate(language, kind === 'soc' ? '电池荷电状态' : kind === 'tasks' ? '设备运行时段' : '能源功率曲线', kind === 'soc' ? 'Battery state of charge' : kind === 'tasks' ? 'Equipment schedule' : 'Energy power curves'));
    svg.style.width = '100%';
    svg.style.display = 'block';
    if (!rows.length) {
      text(450, height / 2, translate(language, '暂无可显示的排程数据', 'No schedule data available'), { 'text-anchor': 'middle', 'font-size': 13 });
      return;
    }
    const left = 64;
    const right = 836;
    const top = kind === 'power' ? 28 : kind === 'soc' ? 27 : 16;
    const bottom = height - 37;
    // Each row covers one interval [index, index + 1]; x() maps interval boundaries so that
    // power, SOC and equipment lanes share a single time axis.
    const x = boundary => left + (right - left) * boundary / rows.length;
    const selected = Math.min(rows.length - 1, Math.max(0, Math.round(number(options.selectedIndex))));
    add('rect', { x: x(selected), y: top - 4, width: x(1) - x(0), height: bottom - top + 8, rx: 7, fill: '#e3f4ef', opacity: .82, 'pointer-events': 'none' });
    const label = key => ({ pv_kw: translate(language, '光伏', 'PV'), load: translate(language, '总负荷', 'Load'), diesel_kw: translate(language, '柴油', 'Diesel'), charge_kw: translate(language, '充电', 'Charge'), discharge_kw: translate(language, '放电', 'Discharge') })[key];
    if (kind === 'tasks') {
      ['diesel_kw', 'water_kw', 'charge_kw', 'discharge_kw'].forEach((key, rowIndex) => {
        const y = 18 + rowIndex * 30;
        text(2, y + 15, key === 'water_kw' ? translate(language, '制水', 'Water') : label(key), { fill: '#405d67', 'font-weight': 600 });
        add('rect', { x: left, y, width: right - left, height: 19, rx: 9.5, fill: '#edf3f4' });
        let start = -1;
        for (let index = 0; index <= rows.length; index++) {
          const active = index < rows.length && power(rows[index], key) > .01;
          if (active && start < 0) start = index;
          if (!active && start >= 0) {
            add('rect', { x: x(start) + 1, y: y + 1, width: Math.max(2, x(index) - x(start) - 2), height: 17, rx: 8.5, fill: colors[key], opacity: .94 });
            start = -1;
          }
        }
      });
    } else {
      const keys = kind === 'soc' ? ['soc'] : ['pv_kw', 'load', 'diesel_kw', 'charge_kw', 'discharge_kw'];
      const maximum = kind === 'soc' ? 100 : Math.max(100, ...rows.flatMap(row => keys.map(key => power(row, key)))) * 1.08;
      const y = value => bottom - Math.max(0, value) / maximum * (bottom - top);
      [0, 1, 2, 3, 4].forEach(index => {
        const value = maximum * index / 4;
        add('line', { x1: left, x2: right, y1: y(value), y2: y(value), stroke: '#dce9e8', 'stroke-dasharray': index ? '3 5' : '' });
        text(left - 10, y(value) + 3, Math.round(value) + (kind === 'soc' ? '%' : ''), { 'text-anchor': 'end' });
      });
      if (kind === 'power') text(6, 18, 'kW', { 'font-weight': 600 });
      if (kind === 'soc') {
        [[20, translate(language, '物理下限 20%', 'Physical floor 20%')], [60, translate(language, '期末目标 60%', 'Terminal target 60%')]].forEach(([value, content]) => {
          add('line', { x1: left, x2: right, y1: y(value), y2: y(value), stroke: value === 20 ? '#c38a48' : '#8a9bb0', 'stroke-dasharray': '5 4' });
          text(right - 3, y(value) - 5, content, { 'text-anchor': 'end', fill: value === 20 ? '#a7702e' : '#61788d' });
        });
      }
      const initial = kind === 'soc' && finite(options.initialSoc) ? number(options.initialSoc) * 100 : null;
      keys.forEach(key => {
        // SOC is the energy at the END of each interval. Power samples are hourly averages at interval centres.
        const coordinates = key === 'soc'
          ? [...(initial === null ? [] : [[x(0), y(initial)]]), ...rows.map((row, index) => [x(index + 1), y(number(row.soc) * 100)])]
          : rows.map((row, index) => [x(index + .5), y(power(row, key))]);
        if (!coordinates.length) return;
        const curve = smoothPath(coordinates);
        if (key === 'pv_kw' || key === 'soc') {
          const gradient = add('linearGradient', { id: `plan-${kind}-${key}`, x1: 0, y1: 0, x2: 0, y2: 1 });
          gradient.append(element(document, 'stop', { offset: '0%', 'stop-color': colors[key], 'stop-opacity': .16 }), element(document, 'stop', { offset: '100%', 'stop-color': colors[key], 'stop-opacity': .015 }));
          add('path', { d: `${curve} L ${coordinates.at(-1)[0]} ${bottom} L ${coordinates[0][0]} ${bottom} Z`, fill: `url(#plan-${kind}-${key})`, stroke: 'none', 'pointer-events': 'none' });
        }
        add('path', { d: curve, fill: 'none', stroke: colors[key], 'stroke-width': key === 'soc' || key === 'pv_kw' ? 2.8 : 2.2, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'vector-effect': 'non-scaling-stroke' });
        const current = key === 'soc' ? [x(selected + 1), y(number(rows[selected].soc) * 100)] : [x(selected + .5), y(power(rows[selected], key))];
        add('circle', { cx: current[0], cy: current[1], r: 4, fill: colors[key], stroke: '#fff', 'stroke-width': 2, 'pointer-events': 'none' });
      });
      if (initial !== null) {
        add('circle', { cx: x(0), cy: y(initial), r: 4, fill: colors.soc, stroke: '#fff', 'stroke-width': 1.5 });
        text(left, 11, translate(language, '初始SOC在0时；其余SOC为区间末值', 'Initial SOC at hour 0; later values are interval-end values'), { fill: '#385568' });
      }
    }
    const ticks = [...new Set([0, .25, .5, .75, 1].map(fraction => Math.round((rows.length - 1) * fraction)))];
    ticks.forEach((index, tickIndex) => text(x(index), height - 9, localTime(rows[index]), { 'text-anchor': tickIndex === 0 ? 'start' : tickIndex === ticks.length - 1 ? 'end' : 'middle' }));
    add('line', { x1: x(selected + .5), x2: x(selected + .5), y1: top - 3, y2: bottom + 3, stroke: '#6a9b99', 'stroke-width': 1.4, 'stroke-dasharray': '4 5', 'pointer-events': 'none' });
    const overlay = add('rect', { x: left, y: 0, width: right - left, height: bottom + 4, fill: 'transparent', tabindex: 0, role: 'slider', 'aria-label': translate(language, '选择当地时间', 'Select local time'), 'aria-valuemin': 0, 'aria-valuemax': rows.length - 1, 'aria-valuenow': selected, 'aria-valuetext': localTime(rows[selected]) });
    overlay.style.cursor = 'crosshair';
    const select = event => {
      const bounds = svg.getBoundingClientRect();
      if (!bounds.width) return;
      const index = Math.floor(((event.clientX - bounds.left) * 900 / bounds.width - left) / (right - left) * rows.length);
      if (typeof onSelect === 'function') onSelect(Math.max(0, Math.min(rows.length - 1, index)));
    };
    overlay.addEventListener('pointermove', select);
    overlay.addEventListener('click', select);
    overlay.addEventListener('keydown', event => {
      if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
      event.preventDefault();
      if (typeof onSelect === 'function') onSelect(Math.max(0, Math.min(rows.length - 1, selected + (event.key === 'ArrowRight' ? 1 : -1))));
    });
    if (restoreFocus) overlay.focus({ preventScroll: true });
  }

  function drawFlow(container, row, language = 'zh') {
    if (!container) return;
    const document = container.ownerDocument;
    const svg = element(document, 'svg', { viewBox: '0 0 600 320', role: 'img', 'aria-label': translate(language, '所选时刻设备功率与能量流向', 'Equipment power and energy direction at selected time') });
    svg.style.width = '100%';
    svg.style.display = 'block';
    container.replaceChildren(svg);
    const add = (tag, attrs, content) => { const node = element(document, tag, attrs, content); svg.append(node); return node; };
    if (!row) { add('text', { x: 300, y: 160, 'text-anchor': 'middle', fill: '#697f8e', 'font-size': 16 }, translate(language, '暂无设备功率数据', 'No equipment power data')); return; }
    add('rect', { x: 0, y: 0, width: 600, height: 320, rx: 16, fill: '#f5f9fb' });
    const arrow = (x1, y1, x2, y2, color, active) => {
      const opacity = active ? .9 : .23;
      add('line', { x1, y1, x2, y2, stroke: color, 'stroke-width': 3, opacity });
      const angle = Math.atan2(y2 - y1, x2 - x1);
      const points = [[x2, y2], [x2 - 10 * Math.cos(angle - .45), y2 - 10 * Math.sin(angle - .45)], [x2 - 10 * Math.cos(angle + .45), y2 - 10 * Math.sin(angle + .45)]].map(point => point.join(',')).join(' ');
      add('polygon', { points, fill: color, opacity });
    };
    const discharge = number(row.discharge_kw);
    const charge = number(row.charge_kw);
    arrow(187, 75, 212, 75, colors.pv_kw, number(row.pv_kw) > 0);
    arrow(387, 75, 413, 75, colors.load, number(row.fixed_load_kw) > 0);
    arrow(187, 230, 212, 105, colors.diesel_kw, number(row.diesel_kw) > 0);
    arrow(387, 105, 413, 230, '#48aab3', number(row.water_kw) > 0);
    if (charge > discharge) arrow(300, 130, 300, 190, colors.charge_kw, true);
    else arrow(300, 190, 300, 130, colors.discharge_kw, discharge > 0);
    const kw = value => finite(value) ? value.toFixed(1) + ' kW' : '— kW';
    const card = (x, y, color, title, value, details) => {
      add('rect', { x, y, width: 175, height: 110, rx: 12, fill: '#fff', stroke: '#dce7ed' });
      add('rect', { x: x + 12, y: y + 14, width: 4, height: 18, rx: 2, fill: color });
      add('text', { x: x + 24, y: y + 28, fill: '#577181', 'font-size': 14, 'font-family': 'system-ui, sans-serif' }, title);
      add('text', { x: x + 12, y: y + 60, fill: '#203f53', 'font-size': 25, 'font-weight': 650, 'font-family': 'system-ui, sans-serif' }, value);
      (Array.isArray(details) ? details : [details]).forEach((detail, index) => {
        add('text', { x: x + 12, y: y + 82 + index * 16, fill: '#708695', 'font-size': 12, 'font-family': 'system-ui, sans-serif' }, detail || '');
      });
    };
    const date = typeof row.time === 'string' ? row.time.slice(0, 10) : '—';
    const time = typeof row.time === 'string' && row.time.length >= 16 ? row.time.slice(11, 16) : '—';
    card(12, 20, colors.pv_kw, translate(language, '光伏发电', 'PV generation'), kw(row.pv_kw), translate(language, '光伏 → 母线', 'PV → bus'));
    card(212, 20, '#315c75', translate(language, '能源母线', 'Energy bus'), time, [date, translate(language, '当地时间 · 功率平衡', 'Local time · power balance')]);
    card(413, 20, colors.load, translate(language, '固定负荷', 'Fixed load'), kw(row.fixed_load_kw), translate(language, '母线 → 用电设备', 'Bus → fixed demand'));
    card(12, 190, colors.diesel_kw, translate(language, '柴油发电', 'Diesel generation'), kw(row.diesel_kw), translate(language, '柴油机 → 母线', 'Diesel → bus'));
    card(212, 190, charge > discharge ? colors.charge_kw : colors.discharge_kw, translate(language, '储能电池', 'Battery storage'), finite(row.soc) ? (row.soc * 100).toFixed(1) + '% SOC' : '— SOC', [translate(language, '充电 ', 'Charge ') + kw(row.charge_kw), translate(language, '放电 ', 'Discharge ') + kw(row.discharge_kw)]);
    card(413, 190, '#48aab3', translate(language, '柔性制水', 'Water production'), kw(row.water_kw), translate(language, '母线 → 制水设备', 'Bus → water plant'));
    return svg;
  }

  // Compare saved 48-hour forecast packets only. Fail closed on missing conditions.
  function canonical(value) {
    if (Array.isArray(value)) return '[' + value.map(canonical).join(',') + ']';
    if (value && typeof value === 'object') return '{' + Object.keys(value).sort().map(key => JSON.stringify(key) + ':' + canonical(value[key])).join(',') + '}';
    return JSON.stringify(value);
  }
  function comparisonIssue(a, b) {
    const p = a?.packet, q = b?.packet;
    if (!a?.id || !b?.id || a.id === b.id || !p?.feasible || !q?.feasible || !p.plan || !q.plan) return 'plans';
    if (!p.origin || p.origin !== q.origin || !p.timezone || p.timezone !== q.timezone || p.scope !== 'historical_reference' || q.scope !== p.scope ||
        ['case_id', 'load_factor', 'initial_soc'].some(key => p.input?.[key] == null || p.input[key] !== q.input?.[key])) return 'conditions';
    const required = ['pv_dc_kwp', 'pv_ac_kw', 'battery_kwh', 'diesel_units_kw', 'fuel_usd_l', 'battery_wear_usd_kwh', 'critical_load_kw', 'facility', 'terminal_soc'];
    if (required.some(key => p.assumptions?.[key] == null || q.assumptions?.[key] == null) || canonical(p.assumptions) !== canonical(q.assumptions)) return 'assumptions';
    const rows = p.plan.hourly, other = q.plan.hourly;
    const fields = ['pv_kw', 'fixed_load_kw', 'water_kw', 'diesel_kw', 'charge_kw', 'discharge_kw', 'soc'];
    if (!Array.isArray(rows) || !Array.isArray(other) || rows.length !== 48 || other.length !== 48 || !Number.isFinite(Date.parse(p.origin)) ||
        rows.some((row, i) => !row || !other[i] || row.time !== other[i].time || Date.parse(row.time) !== Date.parse(p.origin) + i * 3600000 || fields.some(key => !finite(row[key]) || !finite(other[i][key])))) return 'timeline';
    return null;
  }
  function comparisonMetrics(a, b) {
    if (comparisonIssue(a, b)) return null;
    const metrics = record => ({ cost_usd: finite(record.packet.plan.cost_usd_48h) ? record.packet.plan.cost_usd_48h : null,
      diesel_kwh: summarize(record.packet.plan.hourly).diesel_kwh,
      reserve_hours: finite(record.packet.plan.critical_reserve_hours_at_min_soc) ? record.packet.plan.critical_reserve_hours_at_min_soc : null,
      water_kwh: summarize(record.packet.plan.hourly).water_kwh });
    const first = metrics(a), second = metrics(b);
    return { a: first, b: second, difference: Object.fromEntries(Object.keys(first).map(key => [key, finite(first[key]) && finite(second[key]) ? second[key] - first[key] : null])) };
  }
  function drawComparison(svg, a, b, options = {}) {
    if (!svg) return;
    const { kind = 'power', language = 'zh', onSelect } = options;
    const document = svg.ownerDocument, focused = svg.contains(document.activeElement);
    const height = kind === 'tasks' ? 290 : 260;
    const add = (tag, attrs, content) => { const n = element(document, tag, attrs, content); svg.append(n); return n; };
    const text = (x, y, content, attrs = {}) => add('text', { x, y, fill: '#385568', 'font-size': 11, ...attrs }, content);
    svg.replaceChildren();svg.setAttribute('viewBox', `0 0 900 ${height}`);svg.setAttribute('role', 'group');
    svg.setAttribute('aria-label', translate(language, '两方案比较：', 'Two-plan comparison: ') + ({power: translate(language,'功率','Power'),soc: 'SOC',tasks: translate(language,'设备','Equipment')})[kind]);
    if (comparisonIssue(a, b)) { text(70, 80, translate(language, '请选择两份同条件的48小时可行方案', 'Select two feasible 48h plans with matching conditions')); return; }
    const rows = [a.packet.plan.hourly, b.packet.plan.hourly], left = 80, right = 850, top = 55, bottom = height - 35;
    const x = boundary => left + (right - left) * boundary / 48;
    const selected = Math.max(0, Math.min(47, Math.round(number(options.selectedIndex))));
    const label = key => ({pv_kw: translate(language,'光伏','PV'),load: translate(language,'总负荷','Load'),diesel_kw: translate(language,'柴油','Diesel'),charge_kw: translate(language,'充电','Charge'),discharge_kw: translate(language,'放电','Discharge'),water_kw: translate(language,'水处理','Water')})[key];
    add('rect', { x: x(selected), y: top, width: x(1)-x(0), height: bottom-top, fill: '#dcebea', opacity: .7 });
    if (kind === 'tasks') {
      text(left, 20, translate(language,'每种设备：上排A，下排B；区间功率 > 0.01 kW','Each device: A above B; interval power > 0.01 kW'));
      ['diesel_kw','water_kw','charge_kw','discharge_kw'].forEach((key, lane) => {
        text(2, top + lane * 48 + 15, label(key));
        rows.forEach((data, index) => {
          const y = top + lane * 48 + index * 20;
          text(left - 18, y + 12, index ? 'B' : 'A');
          add('rect', { x: left, y, width: right-left, height: 15, fill: '#eef3f4' });
          data.forEach((row,i) => { if (row[key] > .01) add('rect', { x:x(i), y, width:x(1)-x(0)-.5, height:15,
            fill:index?'none':colors[key]||'#48aab3', stroke:colors[key]||'#48aab3', 'stroke-dasharray':index?'3 2':'none', 'data-plan':index?b.id:a.id }); });
        });
      });
    } else {
      const keys = kind === 'soc' ? ['soc'] : ['pv_kw','load','diesel_kw','charge_kw','discharge_kw'];
      const maximum = kind === 'soc' ? 100 : Math.max(1,...rows.flatMap(data=>data.flatMap(row=>keys.map(key=>power(row,key))))) * 1.08;
      const y = value => bottom - value / maximum * (bottom-top);
      for(let i=0;i<=4;i++){const value=maximum*i/4;add('line',{x1:left,x2:right,y1:y(value),y2:y(value),stroke:'#e4ecf0'});text(left-8,y(value)+4,Math.round(value)+(kind==='soc'?'%':''),{'text-anchor':'end'});}
      if(kind==='power')keys.forEach((key,i)=>{add('line',{x1:left+i*145,x2:left+i*145+18,y1:20,y2:20,stroke:colors[key],'stroke-width':3});text(left+i*145+24,24,label(key));});
      else text(left,22,translate(language,'初始SOC在0时；其余SOC为区间末值','Initial SOC at hour 0; subsequent SOC values are interval-end values'));
      if(kind==='power')text(5,40,'kW');
      rows.forEach((data,index)=>keys.forEach(key=>{
        const points=kind==='soc'?[[x(0),y((index?b:a).packet.input.initial_soc*100)],...data.map((row,i)=>[x(i+1),y(row.soc*100)])]:data.flatMap((row,i)=>[[x(i),y(power(row,key))],[x(i+1),y(power(row,key))]]);
        add('polyline',{points:points.map(point=>point.join(',')).join(' '),fill:'none',stroke:colors[key],'stroke-width':index?2:2.8,'stroke-dasharray':index?'7 5':'none','data-plan':index?b.id:a.id,'data-series':key,'vector-effect':'non-scaling-stroke'});
      }));
      if(kind==='soc'){add('circle',{cx:x(0),cy:y(a.packet.input.initial_soc*100),r:4,fill:colors.soc});}
    }
    [0,12,24,36,48].forEach((i,j)=>{
      // Preserve the packet's local wall clock rather than using the browser timezone.
      const local = new Date(Date.parse(rows[0][0].time.slice(0,19)+'Z')+i*3600000).toISOString().slice(5,16).replace('T',' ');
      text(x(i),height-10,local,{'text-anchor':j===0?'start':j===4?'end':'middle'});
    });
    const hit=add('rect',{x:left,y:top,width:right-left,height:bottom-top,fill:'transparent',tabindex:0,role:'slider','aria-label':translate(language,'选择比较时段','Select comparison interval'),'aria-valuemin':0,'aria-valuemax':47,'aria-valuenow':selected,'aria-valuetext':localTime(rows[0][selected])});
    const select=index=>{if(typeof onSelect==='function')onSelect(Math.max(0,Math.min(47,index)));};
    hit.addEventListener('click',event=>{const bounds=svg.getBoundingClientRect();if(bounds.width)select(Math.floor(((event.clientX-bounds.left)*900/bounds.width-left)/(right-left)*48));});
    hit.addEventListener('keydown',event=>{if(['ArrowLeft','ArrowRight','Home','End'].includes(event.key)){event.preventDefault();select(event.key==='Home'?0:event.key==='End'?47:selected+(event.key==='ArrowRight'?1:-1));}});
    if(focused)hit.focus({preventScroll:true});
  }

  // ---- Critical events, handover actions and forecast-evidence helpers ----
  const evidenceOptions = {
    leads: [1, 3, 6, 24, 48],
    splits: ['validation', 'july_test', 'august_test'],
    methods: ['smart_persistence', 'nwp_raw', 'nwp_corrected', 'hgb', 'lightgbm'],
    baselines: ['smart_persistence', 'nwp_raw']
  };
  const positionColors = { above: '#2f9e7d', crosses: '#c48b24', below: '#c0564b' };
  const methodColors = { smart_persistence: '#5686ad', nwp_raw: '#8a9bb0', nwp_corrected: '#c48b24', hgb: '#16a085', lightgbm: '#8c65bb' };

  /** Plan-row index an event refers to, or null for events without an interval. */
  function eventIndex(event) {
    const value = finite(event?.index) ? event.index : event?.start_index;
    return Number.isInteger(value) && value >= 0 ? value : null;
  }

  /** Workspace page where an outstanding action is resolved. */
  function actionPage(action) {
    return { adopt_plan: 'compare', complete_review: 'review', provide_additional_data: 'review', confirm_check: 'review',
      review_solver_gap: 'data', check_forecast_fallback: 'data', resolve_infeasible: 'overview' }[action?.code] || 'overview';
  }

  /** Query string for /api/energy/evidence; throws on a value the backend would reject. */
  function evidenceQuery(filters = {}) {
    const params = [];
    const add = (key, value, allowed) => {
      if (value === undefined || value === null || value === '') return;
      const parsed = key === 'lead_hours' ? Number(value) : value;
      if (!allowed.includes(parsed)) throw new Error('Unknown ' + key);
      params.push(key + '=' + encodeURIComponent(parsed));
    };
    add('lead_hours', filters.lead_hours, evidenceOptions.leads);
    add('split', filters.split, evidenceOptions.splits);
    add('method', filters.method, evidenceOptions.methods);
    add('baseline', filters.baseline, evidenceOptions.baselines);
    return params.length ? '?' + params.join('&') : '';
  }

  /** Where the 95% interval sits relative to zero; uses the backend's reading when present. */
  function intervalPosition(row) {
    if (['above', 'crosses', 'below'].includes(row?.interval_position)) return row.interval_position;
    if (!finite(row?.ci95_low) || !finite(row?.ci95_high)) return null;
    return row.ci95_low > 0 ? 'above' : row.ci95_high < 0 ? 'below' : 'crosses';
  }

  /** Short overview sentence assembled only from the saved snapshot and its derived events. */
  function overviewSummary(record, language = 'zh') {
    const packet = record?.packet, events = Array.isArray(record?.events) ? record.events : [];
    if (!packet) return '';
    const zh = language !== 'en';
    const format = (value, digits = 0) => finite(value) ? value.toLocaleString(zh ? 'zh-CN' : 'en-US', { maximumFractionDigits: digits }) : '—';
    const say = event => event?.text?.[zh ? 'zh' : 'en'] || '';
    const parts = [];
    const infeasible = events.find(event => event.type === 'infeasible');
    if (infeasible) parts.push(say(infeasible));
    else if (packet.plan) {
      parts.push(zh ? `未来48小时：预测光伏${format(packet.forecast?.pv_kwh_48h)} kWh，计划费用${format(packet.plan.cost_usd_48h, 2)} USD。`
        : `Next 48 hours: forecast PV ${format(packet.forecast?.pv_kwh_48h)} kWh, estimated plan cost ${format(packet.plan.cost_usd_48h, 2)} USD.`);
      parts.push(say(events.find(event => event.type === 'minimum_soc')));
      const diesel = events.filter(event => event.type === 'diesel_window');
      const energy = diesel.reduce((sum, event) => sum + (finite(event.energy_kwh) ? event.energy_kwh : 0), 0);
      parts.push(diesel.length ? (zh ? `柴油机在${diesel.length}个时段发电，合计${format(energy)} kWh。` : `Diesel generation runs in ${diesel.length} window(s), ${format(energy)} kWh in total.`)
        : (zh ? '未安排柴油机发电。' : 'No diesel generation is planned.'));
      const water = events.filter(event => event.type === 'water_window');
      parts.push(water.length ? (zh ? `水处理安排在${water.length}个时段。` : `Water treatment is scheduled in ${water.length} window(s).`)
        : (zh ? '未安排水处理。' : 'No water treatment is scheduled.'));
    }
    for (const type of ['solver_limited', 'forecast_fallback']) parts.push(say(events.find(event => event.type === type)));
    return parts.filter(Boolean).join(' ');
  }

  function evidenceCanvas(svg, height, label) {
    const document = svg.ownerDocument;
    svg.replaceChildren();
    svg.setAttribute('viewBox', `0 0 900 ${height}`);
    svg.setAttribute('role', 'img');
    svg.setAttribute('aria-label', label);
    svg.style.width = '100%';
    svg.style.display = 'block';
    const add = (tag, attrs, content) => { const node = element(document, tag, attrs, content); svg.append(node); return node; };
    const text = (x, y, content, attrs = {}) => add('text', { x, y, fill: '#385568', 'font-size': 11, 'font-family': 'system-ui, sans-serif', ...attrs }, content);
    return { add, text };
  }

  /** 95% improvement intervals against the baseline: one row per interval, zero line, colour by position. */
  function drawIntervals(svg, rows, options = {}) {
    if (!svg) return;
    const { language = 'zh', label = () => '' } = options;
    const data = (Array.isArray(rows) ? rows : []).filter(row => [row?.improvement_percent, row?.ci95_low, row?.ci95_high].every(finite));
    const rowHeight = 28, top = 40, left = 390, right = 720;
    const height = top + Math.max(1, data.length) * rowHeight + 46;
    const { add, text } = evidenceCanvas(svg, height, translate(language, '相对基线的MAE改善及95%区间', 'MAE improvement over the baseline with 95% intervals'));
    if (!data.length) { text(450, height / 2, translate(language, '所选条件下没有区间数据', 'No interval data for the selected filters'), { 'text-anchor': 'middle', 'font-size': 13 }); return; }
    const low = Math.min(0, ...data.map(row => row.ci95_low)), high = Math.max(0, ...data.map(row => row.ci95_high));
    const pad = (high - low) * .06 || 1, min = low - pad, max = high + pad;
    const x = value => left + (right - left) * (value - min) / (max - min);
    const plotBottom = top + data.length * rowHeight;
    text(left, 16, translate(language, 'MAE相对基线的改善 %（越靠右越好）', 'MAE improvement over the baseline, % (further right is better)'), { fill: '#697f8e' });
    for (let i = 0; i <= 4; i++) {
      const value = min + (max - min) * i / 4;
      add('line', { x1: x(value), x2: x(value), y1: top - 8, y2: plotBottom, stroke: '#e4ecf0' });
      text(x(value), plotBottom + 14, Math.round(value) + '%', { 'text-anchor': 'middle', fill: '#697f8e', 'font-size': 10 });
    }
    add('line', { x1: x(0), x2: x(0), y1: top - 8, y2: plotBottom, stroke: '#244c65', 'stroke-width': 1.5 });
    data.forEach((row, index) => {
      const y = top + index * rowHeight + rowHeight / 2, position = intervalPosition(row), color = positionColors[position] || '#8a9bb0';
      text(left - 12, y + 4, label(row), { 'text-anchor': 'end' });
      add('line', { x1: x(row.ci95_low), x2: x(row.ci95_high), y1: y, y2: y, stroke: color, 'stroke-width': 3, 'stroke-linecap': 'round', 'data-position': position });
      add('circle', { cx: x(row.improvement_percent), cy: y, r: 4.5, fill: color, stroke: '#fff', 'stroke-width': 1.5 });
      text(right + 12, y + 4, `${row.improvement_percent.toFixed(1)}% [${row.ci95_low.toFixed(1)}, ${row.ci95_high.toFixed(1)}]`);
    });
    [['above', translate(language, '区间整体高于0', 'Interval above zero')], ['crosses', translate(language, '区间包含0（尚未确认）', 'Interval includes zero (not established)')], ['below', translate(language, '区间整体低于0', 'Interval below zero')]]
      .forEach(([position, content], index) => {
        const legendX = 60 + index * 290;
        add('circle', { cx: legendX, cy: height - 10, r: 4.5, fill: positionColors[position] });
        text(legendX + 10, height - 6, content);
      });
  }

  /** Daytime GHI error by forecast lead time, one line per window and method. */
  function drawLeadErrors(svg, rows, options = {}) {
    if (!svg) return;
    const { language = 'zh', label = row => row.method, selectedLead = null } = options;
    const leads = evidenceOptions.leads;
    const data = (Array.isArray(rows) ? rows : []).filter(row => leads.includes(Number(row?.lead_hours)) && finite(row?.mae_wm2));
    const series = new Map();
    data.forEach(row => { const key = row.split + '|' + row.method; if (!series.has(key)) series.set(key, []); series.get(key).push(row); });
    const height = 250 + Math.ceil(series.size / 3) * 16;
    const { add, text } = evidenceCanvas(svg, height, translate(language, '不同提前量的白天GHI平均绝对误差', 'Daytime GHI mean absolute error by lead time'));
    if (!data.length) { text(450, 125, translate(language, '所选条件下没有误差数据', 'No error data for the selected filters'), { 'text-anchor': 'middle', 'font-size': 13 }); return; }
    const left = 70, right = 840, top = 30, bottom = 205;
    const maximum = Math.max(...data.map(row => row.mae_wm2)) * 1.1;
    const x = lead => left + (right - left) * leads.indexOf(lead) / (leads.length - 1);
    const y = value => bottom - value / maximum * (bottom - top);
    text(5, 16, 'MAE W/m²', { 'font-weight': 600 });
    for (let i = 0; i <= 4; i++) {
      const value = maximum * i / 4;
      add('line', { x1: left, x2: right, y1: y(value), y2: y(value), stroke: '#e4ecf0' });
      text(left - 8, y(value) + 4, String(Math.round(value)), { 'text-anchor': 'end', fill: '#697f8e', 'font-size': 10 });
    }
    leads.forEach(lead => {
      if (lead === selectedLead) add('rect', { x: x(lead) - 18, y: top - 6, width: 36, height: bottom - top + 12, fill: '#dcebea', opacity: .7 });
      text(x(lead), bottom + 18, lead + ' h', { 'text-anchor': 'middle' });
    });
    const splitStyle = { validation: 'none', july_test: '7 4', august_test: '2 4' };
    let legendIndex = 0;
    series.forEach((items, key) => {
      const sorted = [...items].sort((a, b) => Number(a.lead_hours) - Number(b.lead_hours));
      const color = methodColors[items[0].method] || '#697f8e', dash = splitStyle[items[0].split] || 'none';
      add('polyline', { points: sorted.map(row => `${x(Number(row.lead_hours))},${y(row.mae_wm2)}`).join(' '), fill: 'none', stroke: color, 'stroke-width': 2.2, 'stroke-dasharray': dash, 'data-series': key, 'vector-effect': 'non-scaling-stroke' });
      sorted.forEach(row => add('circle', { cx: x(Number(row.lead_hours)), cy: y(row.mae_wm2), r: 3, fill: color }));
      const legendX = left + (legendIndex % 3) * 260, legendY = bottom + 36 + Math.floor(legendIndex / 3) * 16;
      add('line', { x1: legendX, x2: legendX + 22, y1: legendY - 4, y2: legendY - 4, stroke: color, 'stroke-width': 2.2, 'stroke-dasharray': dash });
      text(legendX + 28, legendY, label(items[0]));
      legendIndex += 1;
    });
  }

  return { summarize, delta, reserveHours, draw, drawFlow, comparisonIssue, comparisonMetrics, drawComparison,
    evidenceOptions, eventIndex, actionPage, evidenceQuery, intervalPosition, overviewSummary, drawIntervals, drawLeadErrors };
});

