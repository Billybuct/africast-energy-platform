(() => {
  const WIDTH = 520, HEIGHT = 676, TILE_ZOOM = 11;
  const KIND = { observation_station: ['观测站', 'Observation station'], research_reference_facility: ['研究参考设施', 'Research-reference facility'], customer_facility: ['已授权客户设施', 'Authorised customer facility'] };
  const STATUS = { project_sources: ['坐标见于项目资料', 'Coordinates from project sources'], approximate: ['近似（地名位置）', 'Approximate (locality)'], region: ['仅岛屿级位置', 'Island-level only'] };

  // Equirectangular frame over the bounds: fine for a map half a degree wide near the equator.
  function project(latitude, longitude, bounds, width = WIDTH, height = HEIGHT) {
    return { x: ((longitude - bounds.west) / (bounds.east - bounds.west)) * width, y: ((bounds.north - latitude) / (bounds.north - bounds.south)) * height };
  }
  function tileBounds(x, y, zoom) {
    const n = 2 ** zoom, lon = value => (value / n) * 360 - 180, lat = value => (Math.atan(Math.sinh(Math.PI * (1 - (2 * value) / n))) * 180) / Math.PI;
    return { west: lon(x), east: lon(x + 1), north: lat(y), south: lat(y + 1) };
  }
  function tileRange(bounds, zoom) {
    const n = 2 ** zoom, column = lon => Math.floor(((lon + 180) / 360) * n);
    const row = lat => Math.floor(((1 - Math.log(Math.tan((lat * Math.PI) / 180) + 1 / Math.cos((lat * Math.PI) / 180)) / Math.PI) / 2) * n);
    return { x0: column(bounds.west), x1: column(bounds.east), y0: row(bounds.north), y1: row(bounds.south) };
  }
  function tileUrl(template, x, y, zoom) { return String(template).replace('{z}', zoom).replace('{x}', x).replace('{y}', y); }
  // A round scale length that fits in about a fifth of the frame.
  function scaleBar(bounds, width = WIDTH) {
    const middle = (bounds.north + bounds.south) / 2, kmPerUnit = ((bounds.east - bounds.west) * 111.32 * Math.cos((middle * Math.PI) / 180)) / width;
    const target = (width / 5) * kmPerUnit, nice = [1, 2, 5, 10, 20, 50].filter(value => value <= target).pop() || 1;
    return { km: nice, length: nice / kmPerUnit };
  }
  function graticule(bounds, step = 0.1) {
    const lines = [], round = value => Math.round(value * 1000) / 1000;
    for (let lon = Math.ceil(bounds.west / step) * step; lon <= bounds.east + 1e-9; lon += step) lines.push({ axis: 'lon', value: round(lon) });
    for (let lat = Math.ceil(bounds.south / step) * step; lat <= bounds.north + 1e-9; lat += step) lines.push({ axis: 'lat', value: round(lat) });
    return lines;
  }
  function formatCoordinate(latitude, longitude) {
    const lat = Math.abs(latitude).toFixed(6), lon = Math.abs(longitude).toFixed(6);
    return `${lat}° ${latitude < 0 ? 'S' : 'N'}, ${lon}° ${longitude < 0 ? 'W' : 'E'}`;
  }
  function markerShape(status) { return status === 'project_sources' ? 'circle' : status === 'approximate' ? 'ring' : 'diamond'; }
  function safeLink(url) { return typeof url === 'string' && /^https:\/\/[^\s]+$/.test(url) ? url : null; }
  function describeFootprint(fengyun, language) {
    if (!fengyun) return '';
    if (fengyun.footprint) return (language === 'en' ? 'Provisional footprint drawn. ' : '已绘制临时像元范围。') + (fengyun.note?.[language] || '');
    return fengyun.note?.[language] || '';
  }
  if (typeof module !== 'undefined') module.exports = { project, tileBounds, tileRange, tileUrl, scaleBar, graticule, formatCoordinate, markerShape, safeLink, describeFootprint, KIND, STATUS, WIDTH, HEIGHT, TILE_ZOOM };
  if (typeof document === 'undefined') return;

  const $ = selector => document.querySelector(selector);
  let language = localStorage.getItem('africast.language') === 'en' ? 'en' : 'zh', overview = null, plan = null, selected = null, revision = 0, tilesOn = false;
  try { tilesOn = localStorage.getItem('africast.map.tiles') === 'on'; } catch { tilesOn = false; }
  const t = (zh, en) => (language === 'en' ? en : zh);
  const label = (table, key) => (table[key] || [key, key])[language === 'en' ? 1 : 0];
  const node = (tag, text, className) => { const n = document.createElement(tag); if (text !== undefined) n.textContent = text; if (className) n.className = className; return n; };
  const svg = (tag, attributes = {}) => { const n = document.createElementNS('http://www.w3.org/2000/svg', tag); for (const [key, value] of Object.entries(attributes)) n.setAttribute(key, value); return n; };
  async function getJSON(path) {
    let response = await fetch(path, { credentials: 'same-origin', cache: 'no-store' });
    if (response.status === 401) { await fetch('/api/energy/status', { credentials: 'same-origin', cache: 'no-store' }); response = await fetch(path, { credentials: 'same-origin', cache: 'no-store' }); }
    let data; try { data = await response.json(); } catch { throw Error(t('服务返回异常', 'Unexpected response')); }
    if (!response.ok) throw Error(typeof data.detail === 'string' ? data.detail : t('请求失败', 'Request failed'));
    return data;
  }
  function drawTiles(layer) {
    const basemap = overview.basemap, status = $('#mapStatus');
    if (!tilesOn || !basemap?.tiles) return;
    const range = tileRange(overview.bounds, TILE_ZOOM);
    for (let x = range.x0; x <= range.x1; x += 1) for (let y = range.y0; y <= range.y1; y += 1) {
      const box = tileBounds(x, y, TILE_ZOOM), a = project(box.north, box.west, overview.bounds), b = project(box.south, box.east, overview.bounds);
      const image = svg('image', { x: a.x, y: a.y, width: b.x - a.x, height: b.y - a.y, href: tileUrl(basemap.tiles, x, y, TILE_ZOOM), preserveAspectRatio: 'none', class: 'map-tile' });
      image.addEventListener('error', () => { image.remove(); status.textContent = t('部分地图瓦片无法加载（可能离线）；已保留示意框架。', 'Some map tiles could not be loaded (perhaps offline); the schematic frame stays.'); });
      layer.append(image);
    }
  }
  function drawMap() {
    const frame = $('#mapSvg'); if (!frame || !overview) return;
    frame.replaceChildren();
    frame.append(svg('rect', { x: 0, y: 0, width: WIDTH, height: HEIGHT, class: 'map-bg' }));
    const tiles = svg('g', { class: 'map-tiles' }); frame.append(tiles); drawTiles(tiles);
    for (const line of graticule(overview.bounds)) {
      const a = line.axis === 'lon' ? project(overview.bounds.north, line.value, overview.bounds) : project(line.value, overview.bounds.west, overview.bounds);
      const b = line.axis === 'lon' ? project(overview.bounds.south, line.value, overview.bounds) : project(line.value, overview.bounds.east, overview.bounds);
      frame.append(svg('line', { x1: a.x, y1: a.y, x2: b.x, y2: b.y, class: 'map-grid' }));
      const text = svg('text', { x: line.axis === 'lon' ? a.x + 2 : 3, y: line.axis === 'lon' ? 11 : a.y - 2, class: 'map-grid-label' });
      text.textContent = `${Math.abs(line.value).toFixed(1)}°${line.axis === 'lon' ? 'E' : 'S'}`; frame.append(text);
    }
    const fy = overview.fengyun;
    if (fy?.footprint?.corners) {
      const points = fy.footprint.corners.map(([lat, lon]) => { const p = project(lat, lon, overview.bounds); return `${p.x},${p.y}`; }).join(' ');
      const polygon = svg('polygon', { points, class: 'map-footprint' }); const title = svg('title'); title.textContent = t('风云像元范围（临时几何）', 'Fengyun pixel footprint (provisional geometry)'); polygon.append(title); frame.append(polygon);
    }
    for (const item of overview.objects) {
      const p = project(item.latitude, item.longitude, overview.bounds), shape = markerShape(item.position_status), on = item.id === selected;
      const group = svg('g', { tabindex: 0, role: 'button', class: `map-object ${shape}${on ? ' selected' : ''}`, 'aria-pressed': String(on),
        'aria-label': `${item.name[language]} — ${label(KIND, item.kind)} — ${label(STATUS, item.position_status)}` });
      group.append(shape === 'diamond' ? svg('rect', { x: p.x - 9, y: p.y - 9, width: 18, height: 18, transform: `rotate(45 ${p.x} ${p.y})` }) : svg('circle', { cx: p.x, cy: p.y, r: 9 }));
      const text = svg('text', { x: p.x + 14, y: p.y + (shape === 'diamond' ? 24 : 4) }); text.textContent = item.name[language].split('（')[0].split(' (')[0]; group.append(text);
      const pick = () => select(item.id);
      group.addEventListener('click', pick); group.addEventListener('keydown', event => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); pick(); } });
      frame.append(group);
    }
    const bar = scaleBar(overview.bounds), y = HEIGHT - 18;
    frame.append(svg('line', { x1: 14, y1: y, x2: 14 + bar.length, y2: y, class: 'map-scale' }));
    const scale = svg('text', { x: 14, y: y - 5, class: 'map-grid-label' }); scale.textContent = `${bar.km} km`; frame.append(scale);
    const north = svg('text', { x: WIDTH - 24, y: 22, class: 'map-north', 'text-anchor': 'middle' }); north.textContent = '↑ N'; frame.append(north);
    $('#mapSchematic').hidden = tilesOn && !!overview.basemap?.tiles;
    const attribution = $('#mapAttribution');
    attribution.replaceChildren();
    if (tilesOn && overview.basemap?.tiles) {
      const link = node('a', overview.basemap.attribution); link.href = safeLink(overview.basemap.attribution_url) || '#'; link.target = '_blank'; link.rel = 'noopener noreferrer'; attribution.append(link);
    }
  }
  function drawLists() {
    const list = $('#mapList'); list.replaceChildren();
    for (const item of overview.objects) {
      const entry = node('li'), button = node('button', `${item.name[language]} · ${label(KIND, item.kind)} · ${label(STATUS, item.position_status)}`); button.type = 'button'; button.setAttribute('aria-pressed', String(item.id === selected));
      button.addEventListener('click', () => select(item.id)); entry.append(button); list.append(entry);
    }
    const legend = $('#mapLegend'); legend.replaceChildren();
    for (const category of overview.categories) legend.append(node('li', `${category.name[language]}: ${category.count}${category.state ? ' — ' + (category.state === 'pending external authorization' ? t('待外部授权', 'pending external authorization') : category.state) : ''}`));
    $('#mapFootprint').textContent = describeFootprint(overview.fengyun, language);
    const tiles = $('#mapTiles'); tiles.checked = tilesOn && !!overview.basemap?.tiles; tiles.disabled = !overview.basemap?.tiles;
    $('#mapBasemapNote').textContent = overview.basemap?.tiles ? t('默认为示意框架，不联网。打开后，浏览器会向地图提供方请求瓦片。', 'The schematic frame is the default and needs no network. When switched on, the browser requests tiles from the provider.') : (overview.basemap?.note || '');
  }
  async function select(id) {
    selected = id; const my = ++revision, box = $('#mapDetails'); drawMap(); drawLists();
    box.replaceChildren(node('p', t('正在读取…', 'Loading…'), 'caption'));
    try {
      const found = await getJSON('/api/energy/sites/object?id=' + encodeURIComponent(id) + (plan ? '&plan_id=' + encodeURIComponent(plan.id) : ''));
      if (my !== revision) return; renderDetails(found);
    } catch (error) { if (my === revision) box.replaceChildren(node('p', error.message, 'empty')); }
  }
  function renderDetails(found) {
    const box = $('#mapDetails'), item = found.object; box.replaceChildren();
    const head = node('div', undefined, 'kg-head'); head.append(node('h3', item.name[language]), node('span', label(KIND, item.kind), 'badge')); box.append(head);
    const facts = node('dl', undefined, 'facts'), add = (key, value) => { facts.append(node('dt', key)); facts.append(node('dd', value)); };
    add(t('位置', 'Position'), formatCoordinate(item.latitude, item.longitude));
    add(t('位置状态', 'Position status'), label(STATUS, item.position_status));
    add(t('位置依据', 'Position basis'), item.position_basis[language]);
    add(t('对象编号', 'Object id'), item.id); box.append(facts);
    if (found.external_references.length) {
      const refs = node('ul', undefined, 'kg-sources');
      for (const ref of found.external_references) { const li = node('li'); const url = safeLink(ref.url); if (url) { const a = node('a', ref.title); a.href = url; a.target = '_blank'; a.rel = 'noopener noreferrer'; li.append(a); } else li.append(node('span', ref.title)); li.append(node('small', ` ${t('读取日期', 'read')} ${ref.retrieved} · ${ref.read_as}`)); refs.append(li); }
      box.append(node('h4', t('外部参考', 'External references')), refs);
    }
    box.append(node('h4', t('设备配置', 'Equipment configuration')));
    if (found.equipment.length) {
      const table = node('table'), body = node('tbody');
      for (const equipment of found.equipment) for (const p of equipment.parameters) { const row = node('tr'); row.append(node('td', equipment.name[language]), node('td', p.key), node('td', `${p.value} ${p.unit && p.unit !== 'fraction' ? p.unit : ''}`.trim())); body.append(row); }
      table.append(body); const wrap = node('div', undefined, 'table-scroll'); wrap.append(table); box.append(wrap);
    } else box.append(node('p', found.equipment_note?.[language] || '—', 'caption'));
    box.append(node('h4', t('数据来源覆盖', 'Source coverage')));
    const sources = node('ul', undefined, 'kg-sources');
    for (const source of found.sources) {
      const li = node('li'); li.append(node('strong', source.name[language]));
      const attributes = source.attributes || {}, quality = attributes.quality;
      const detail = [attributes.status && String(attributes.status).slice(0, 160), quality?.rows ? `${quality.rows} ${t('行', 'rows')}, ${(100 * quality.valid_ghi_rows / quality.rows).toFixed(1)}% ${t('有效辐照度', 'valid irradiance')}` : null,
        source.source ? `${source.source.title}${source.source.version ? ' · ' + source.source.version : ''}` : null].filter(Boolean).join(' · ');
      li.append(node('small', ' ' + detail)); sources.append(li);
    }
    box.append(sources);
    box.append(node('h4', t('相关方案', 'Related plans')));
    if (found.plans.length) {
      const plans = node('ul', undefined, 'kg-sources');
      for (const p of found.plans) plans.append(node('li', `${p.id.slice(0, 8)} · ${p.case_id} · ${p.method} · ${p.adopted ? t('已采纳', 'adopted') : t('未采纳', 'not adopted')} · ${p.configuration_version || t('配置未记录', 'configuration not recorded')}${plan && p.id === plan.id ? ' · ' + t('当前方案', 'current plan') : ''}`));
      box.append(plans);
    } else box.append(node('p', t('没有与该对象相关的方案。', 'No plan of yours relates to this object.'), 'caption'));
    box.append(node('p', plan ? (found.current_plan_linked ? t('当前方案与该对象相关；切换对象不会更换当前方案。', 'The current plan relates to this object; switching objects does not change the current plan.') : t('当前方案与该对象无关；切换对象不会更换当前方案。', 'The current plan does not relate to this object; switching objects does not change the current plan.')) : '', 'caption'));
    const footprint = describeFootprint(found.fengyun, language); if (footprint) box.append(node('p', footprint, 'caption'));
  }
  async function load() {
    const my = ++revision, status = $('#mapStatus'); if (!status) return;
    try {
      overview = await getJSON('/api/energy/sites'); if (my !== revision) return;
      status.textContent = `${t('知识图谱版本', 'Graph version')} ${overview.graph_version.slice(0, 12)}`;
      drawMap(); drawLists(); if (!selected) select(overview.objects.find(o => o.kind === 'research_reference_facility')?.id || overview.objects[0].id);
    } catch (error) { status.textContent = error.message; }
  }
  $('#mapTiles')?.addEventListener('change', event => { tilesOn = event.target.checked; try { localStorage.setItem('africast.map.tiles', tilesOn ? 'on' : 'off'); } catch { /* the choice just is not remembered */ } $('#mapStatus').textContent = ''; drawMap(); });
  window.addEventListener('energy:plan', event => { const changed = !plan || plan.id !== event.detail.plan.id; plan = event.detail.plan; language = event.detail.language; if (overview && changed && selected) select(selected); });
  window.addEventListener('energy:language', event => { language = event.detail.language; if (overview) { drawMap(); drawLists(); if (selected) select(selected); } });
  fetch('/api/energy/status', { credentials: 'same-origin', cache: 'no-store' }).catch(() => {}).finally(load);
})();
