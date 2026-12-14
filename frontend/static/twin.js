/* Island view. All power and status values come from the active plan's local hour. */
(() => {
  'use strict';
  const $ = selector => document.querySelector(selector);
  const svg = (name, attrs = {}) => {
    const el = document.createElementNS('http://www.w3.org/2000/svg', name);
    for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, value);
    return el;
  };
  const paths = {
    cube:'M12 2 3 7v10l9 5 9-5V7L12 2Zm0 10 9-5m-9 5L3 7m9 5v10m-4.5-17.5 9 5',
    trend:'M3 3v17h18M6 14l5-5 4 3 6-7',
    compare:'M4 20V10h5v10zM15 20V4h5v16z',
    data:'M3 6a9 3.6 0 1 0 18 0 9 3.6 0 1 0-18 0v12c0 5 18 5 18 0V6M3 12c0 5 18 5 18 0',
    report:'M15 2H5v20h14V6l-4-4v5h4M8 11h7m-7 5h5',
    sliders:'M3 7h3m5 0h10M3 17h10m5 0h3M6 7a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0Zm7 10a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0Z',
    gear:'M10 2h4l.8 2.6 2 .9 2.5-.9 2 3.6-2 2v3.6l2 2-2 3.6-2.5-.9-2 .9L14 22h-4l-.8-2.6-2-.9-2.5.9-2-3.6 2-2v-3.6l-2-2 2-3.6 2.5.9 2-.9L10 2Zm-1.6 10a3.6 3.6 0 1 0 7.2 0 3.6 3.6 0 1 0-7.2 0',
    pin:'M12 22S4 14 4 10a8 8 0 1 1 16 0c0 4-8 12-8 12ZM9 10a3 3 0 1 0 6 0 3 3 0 1 0-6 0',
    tag:'M3 3h9l10 10-9 9L3 12ZM7 7h1v1H7Z',
    route:'M5 10V6a3 3 0 0 1 6 0v12a3 3 0 0 0 6 0v-4M2 16a3 3 0 1 0 6 0 3 3 0 1 0-6 0M14 8l3-3 3 3M17 5v10',
    plus:'M5 12h14M12 5v14',minus:'M5 12h14',focus:'M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5M8 12a4 4 0 1 0 8 0 4 4 0 1 0-8 0',
    expand:'M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5',shrink:'M9 4v5H4m11-5v5h5M4 15h5v5m6 0v-5h5',
    prev:'M5 5v14m14-14L8 12l11 7Z',next:'M19 5v14M5 5l11 7-11 7Z',play:'M6 4v16l13-8Z',pause:'M6 5h4v14H6zm8 0h4v14h-4z',
    activity:'M2 12h5l4-9 4 18 3-9h4',arrow:'M5 19 19 5H7m12 0v12',fold:'m6 6 6 6-6 6m7-12 6 6-6 6',
    right:'m9 5 7 7-7 7',left:'m15 5-7 7 7 7',close:'m6 6 12 12M6 18 18 6',
    chat:'M5 17c-6-5-2-14 7-14 5 0 10 3 10 8s-5 9-10 9l-4-.6-5 2Z M8 11h.2m3.8 0h.2m3.8 0h.2',
    sun:'M7 12a5 5 0 1 0 10 0 5 5 0 1 0-10 0ZM12 1v3m0 16v3M1 12h3m16 0h3M4 4l2 2m12 12 2 2m0-16-2 2M6 18l-2 2',
    bolt:'M14 2 4 14h7l-1 8 10-13h-7Z',
    solar:'M4 6h16l2 12H2ZM3 12h18M10 6 9 18m5-12 1 12M12 18v3m-5 0h10M8 2h8',
    battery:'M3 6h15a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1Zm19 4v4M6 10v4m4-4v4m4-4v4',
    diesel:'M2 8h17v12H2ZM5 8V4h5v4m5 0V3h3M5 12h4m-4 4h4m5-4v4m5-4h3v5h-3',
    water:'M12 2c-1 3-8 9-8 13a8 7 0 1 0 16 0c0-4-7-10-8-13ZM8 15q0 3 3 3',
    home:'M2 11 12 3l10 8M5 9v12h14V9M10 21v-7h4v7',
    leaf:'M3 21 15 9M6 18C-1 5 15 6 21 2c0 9-1 21-15 16Z'
  };
  function icon(name) {
    const el = svg('svg', {viewBox:'0 0 24 24', fill:['prev','next','play','pause'].includes(name)?'currentColor':'none',
      stroke:'currentColor', 'stroke-width':1.85, 'stroke-linejoin':'round', 'stroke-linecap':'round', 'aria-hidden':true, class:'symbol'});
    el.append(svg('path',{d:paths[name]}));
    return el;
  }
  document.querySelectorAll('[data-icon]').forEach(el => el.replaceChildren(icon(el.dataset.icon)));
  const make = (tag, cls, text) => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== undefined) el.textContent = text;
    return el;
  };
  const twin = $('.twin'), viewport = $('#viewport'), world = $('#world');
  const mobile = matchMedia('(max-width: 800px)');
  let en = false, rows = [], record, hour = 12, selected, timer, rate = 1, locked = true;
  const t = (zh, english) => en ? english : zh;
  const fmt = v => Number.isFinite(v) ? (Math.abs(v)<.05 ? 0 : v).toFixed(1) : '—';
  const label = (id, value) => {
    const el = $('#'+id);
    el.title = value;
    el.setAttribute('aria-label', value);
  };
  function translate() {
    const text = {
      zoomIn:['放大','Zoom in'],zoomOut:['缩小','Zoom out'],resetMap:['恢复全景','Recenter'],
      expandMap:['专注视图','Focus view'],prevHour:['上一小时','Previous hour'],nextHour:['下一小时','Next hour'],
      play:timer?['暂停','Pause']:['播放排程','Play plan'],rate:['播放速度','Playback speed'],
      fold:['收起看板','Collapse monitor'],closeChat:['关闭助手','Close assistant'],
      openModelSettings:['模型设置','Model settings'],labels:['设备标签','Labels'],lines:['能量流','Flow'],
      playhead:['仿真时刻','Plan hour'],powerTrend:['功率趋势','Power trend']
    };
    for(const [key,value] of Object.entries(text)) label(key,t(...value));
    viewport.setAttribute('aria-label',t('拖动平移，滚轮缩放，双击复位。键盘可用方向键和加减键。','Drag to pan, scroll to zoom, double click to reset. Use arrows and plus or minus.'));
    document.title=t('海岛能源仿真平台 · AfriCast','AfriCast · Island Energy');
  }

  // Map coordinates and connections are registered to the rendered island, in thousandths.

  const assets = [
    {id:'solar', name:['光伏电站','Solar farm'], x:316,y:420, color:'#e59817', crop:'8% 35%', path:'M316 420 Q420 515 510 495',
      power:r=>r.pv_kw, status:()=>t('发电中','Generating')},
    {id:'battery', name:['储能电站','Battery'], x:330,y:579, color:'#0ba276', crop:'10% 66%', path:'M330 579 Q396 495 510 495',
      power:r=>r.discharge_kw-r.charge_kw, status:r=>r.charge_kw>.05?t('充电中','Charging'):t('放电中','Discharging')},
    {id:'diesel', name:['柴油机组','Diesel'], x:511,y:606, color:'#ec8141', crop:'55% 66%', path:'M511 606 Q488 556 510 495',
      power:r=>r.diesel_kw, status:()=>t('发电中','Generating')},
    {id:'water', name:['水处理站','Water plant'], x:685,y:550, color:'#198fe2', crop:'94% 61%', path:'M510 495 Q612 460 685 550',
      power:r=>r.water_kw, status:()=>t('运行中','Running')},
    {id:'home', name:['用电负荷区','Fixed load'], x:674,y:377, color:'#8464db', crop:'91% 24%', path:'M510 495 Q614 490 674 377',
      power:r=>r.fixed_load_kw, status:()=>t('用电中','Active')}
  ];
  function marker(a) {
    const pin = make('button','pin');
    pin.style.cssText = '--accent:'+a.color+';left:'+a.x/10+'%;top:'+a.y/10+'%';
    pin.append(icon(a.id),make('b'),make('i','location'));
    pin.addEventListener('click',()=>a.id==='cube'?$('#summaryOpen').click():focusAsset(a));
    $('#markers').append(pin);
    return pin;
  }
  const center = marker({id:'cube',color:'#008b70',x:510,y:440});
  for (const a of assets) {
    a.pin=marker(a);
    a.btn=make('button','device');
    a.btn.style.setProperty('--accent',a.color);
    const badge=make('i','glyph');
    badge.append(icon(a.id));
    a.btn.append(badge,make('b'),make('span','state'),make('strong'),icon('right'));
    a.btn.addEventListener('click',()=>focusAsset(a));
    $('#devices').append(a.btn);
    a.line=svg('g');
    a.line.append(...['rail','current'].map(cls=>svg('path',{d:a.path,class:cls,'vector-effect':'non-scaling-stroke'})));
    $('#routes').append(a.line);
  }
  const light = make('div','beacon');
  world.append(light);

  // World transforms leave controls and labels at readable screen sizes.
  let zoom=1, dx=0, dy=0, width=0, height=0, cx=0, cy=0;
  const clamp=(val,min,max)=>Math.max(min,Math.min(max,val));
  function layout() {
    const rect=$('.scene-ui').getBoundingClientRect(), view=viewport.getBoundingClientRect();
    if (!rect.width) return;
    width = Math.min(rect.width * (mobile.matches?1.51:1.4), (rect.height-(mobile.matches?105:122))*2.46);
    width=Math.max(420,width);
    height=width/1.5;
    cx=rect.width/2;
    cy=(rect.top-view.top)+rect.height/2-(mobile.matches?0:9);
    drawWorld();
  }
  function drawWorld() {
    const w=width*zoom,h=height*zoom;
    dx=clamp(dx,-w*.34,w*.34);
    dy=clamp(dy,-h*.32,h*.32);
    // Size at the final zoom level. Scaling a cached texture here blurs both labels and buildings.
    world.style.width=Math.round(w)+'px';
    world.style.height=Math.round(h)+'px';
    world.style.transform='translate3d('+Math.round(cx+dx-w/2)+'px,'+Math.round(cy+dy-h/2)+'px,0)';
    world.classList.toggle('compact', w<885);
    world.classList.toggle('tiny',w<510);
    $('#zoomIn').disabled=zoom>=2.8;
    $('#zoomOut').disabled=zoom<=.7;
  }
  function move(scale,x=cx,y=cy) {
    const next=clamp(scale,.7,2.8);
    dx=x-cx-(x-cx-dx)*next/zoom;
    dy=y-cy-(y-cy-dy)*next/zoom;
    zoom=next;
    drawWorld();
  }
  function reset() { zoom=1;dx=dy=0;layout(); }
  function fold(collapsed) {
    twin.classList.toggle('folded',collapsed);
    layout();
  }
  function focusAsset(asset) {
    selected=asset;
    fold(false);
    renderDetail();
    for(const a of assets) a.pin.classList.toggle('selected',asset===a);
    zoom=1.55;
    dx=(.5-asset.x/1000)*width*zoom;
    dy=(.52-asset.y/1000)*height*zoom;
    drawWorld();
    $('.monitor').scrollTop=0;
  }
  function clearAsset(){
    selected=null;
    for(const a of assets) a.pin.classList.remove('selected');
    renderDetail();
    reset();
  }
  $('#backAssets').onclick=clearAsset;
  $('#fold').onclick=()=>fold(true);
  $('#restoreMonitor').onclick=()=>fold(false);
  $('#zoomIn').onclick=()=>move(zoom*1.2);
  $('#zoomOut').onclick=()=>move(zoom/1.2);
  $('#resetMap').onclick=clearAsset;
  function expand() {
    const full=document.body.classList.toggle('immersive');
    $('#expandMap').replaceChildren(icon(full?'shrink':'expand'));
    fold(full);
  }
  $('#expandMap').onclick=expand;
  document.addEventListener('keydown',e=>{
    if (e.key==='Escape' && !document.querySelector('dialog[open]') && document.body.classList.contains('immersive')) expand();
  });
  function summary(open) {
    if (document.body.classList.contains('immersive')) expand();
    stop();
    document.body.classList.toggle('summary-mode',open);
    $('#summaryView').hidden=!open;
    window.scrollTo(0,0);
    if (!open) layout();
  }
  $('#summaryOpen').onclick=()=>summary(true);
  $('#summaryClose').onclick=()=>summary(false);
  for (const [button,target] of [['labels','markers'],['lines','routes']]) {
    $('#'+button).onclick=e=>{
      const on=e.currentTarget.getAttribute('aria-pressed')!=='true';
      e.currentTarget.setAttribute('aria-pressed',String(on));
      $('#'+target).style.display=on?'':'none';
    };
  }
  new ResizeObserver(layout).observe($('.scene-ui'));
  viewport.addEventListener('wheel',e=>{
    if(e.ctrlKey) return;
    e.preventDefault();
    const r=viewport.getBoundingClientRect();
    move(zoom*Math.exp(-clamp(e.deltaY,-180,180)*.0016),e.clientX-r.left,e.clientY-r.top);
  },{passive:false});
  const pointers=new Map();
  function gesture(){
    const [a,b]=pointers.values();
    if(!b) return {...a,dist:0};
    return {x:(a.x+b.x)/2,y:(a.y+b.y)/2,dist:Math.hypot(a.x-b.x,a.y-b.y)};
  }
  viewport.onpointerdown=e=>{
    if(e.target.closest('button') || e.button!==0) return;
    viewport.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId,{x:e.clientX,y:e.clientY});
  };
  viewport.onlostpointercapture=e=>pointers.delete(e.pointerId);
  viewport.onpointermove=e=>{
    if(!pointers.has(e.pointerId))return;
    const before=gesture();
    pointers.set(e.pointerId,{x:e.clientX,y:e.clientY});
    const after=gesture(), r=viewport.getBoundingClientRect();
    dx+=after.x-before.x;dy+=after.y-before.y;
    move(before.dist?zoom*after.dist/before.dist:zoom,after.x-r.left,after.y-r.top);
  };
  viewport.ondblclick=e=>{if(!e.target.closest('button'))clearAsset();};
  viewport.onkeydown=e=>{
    if(e.target!==viewport)return;
    switch(e.key){
      case 'ArrowUp':dy-=32;break; case 'ArrowDown':dy+=32;break;
      case 'ArrowLeft':dx-=32;break;case 'ArrowRight':dx+=32;break;
      case '+':case '=':move(zoom*1.2);break;case '-':move(zoom/1.2);break;
      case 'Home':clearAsset();break;default:return;
    }
    drawWorld();
    e.preventDefault();
  };
  function updateDevices(row) {
    center.querySelector('b').textContent=t('调度中心','Control hub');
    for(const a of assets){
      const name=t(...a.name),power=row?a.power(row):null;
      const active=Math.abs(power)>.05;
      a.pin.querySelector('b').textContent=name;
      a.pin.title=name+' · '+(row?fmt(Math.abs(power))+' kW':'—');
      a.line.style.display=active?'':'none';
      a.line.classList.toggle('reverse',power<0);
      a.btn.querySelector('b').textContent=name;
      a.btn.querySelector('.state').textContent=!row?'—':active?a.status(row):t('待机','Idle');
      a.btn.classList.toggle('idle',!active);
      a.btn.querySelector('strong').textContent=(row?fmt(Math.abs(power)):'—')+' kW';
    }
    renderDetail();
  }
  function renderDetail() {
    $('.monitor').classList.toggle('detail',!!selected);
    $('#assetDetail').hidden=!selected;
    if(!selected)return;
    const a=selected, row=rows[hour], panel=$('#assetBody'), img=make('div','close-up');
    img.style.backgroundPosition=a.crop;
    const name=make('h3',null,t(...a.name));
    name.prepend(icon(a.id));
    panel.replaceChildren(img,name);
    const info=(key,val)=>{
      const item=make('div','asset-info');
      item.append(make('span',null,key),make('strong',null,val));
      panel.append(item);
    };
    if(!row){info(t('运行状态','Status'),t('暂无可行排程','Awaiting plan'));return;}
    info(t('当地时间','Local time'),row.time.slice(5,16).replace('T',' '));
    info(t('运行状态','Status'),a.btn.querySelector('.state').textContent);
    info(t('当前功率','Power'),fmt(Math.abs(a.power(row)))+' kW');
    const ass=record.packet.assumptions || {};
    if(a.id==='battery'){
      info(t('电池荷电状态','State of charge'),fmt(row.soc*100)+'%');
      info(t('电池容量','Capacity'),fmt(ass.battery_kwh)+' kWh');
    }else{
      if(a.id==='solar')info(t('光伏装机','Installed PV'),fmt(ass.pv_dc_kwp)+' kWp');
      if(a.id==='diesel' && Array.isArray(ass.diesel_units_kw))info(t('机组容量','Unit capacities'),ass.diesel_units_kw.join(' + ')+' kW');
      info(a.id==='home'||a.id==='water'?t('计划总用电','Plan consumption'):t('计划总发电','Plan generation'),fmt(rows.reduce((n,r)=>n+a.power(r),0))+' kWh');
    }
    const peak=rows.reduce((p,r)=>Math.abs(a.power(p))>=Math.abs(a.power(r))?p:r);
    info(t('计划峰值','Peak power'),fmt(Math.abs(a.power(peak)))+' kW');
    if(Math.abs(a.power(peak))>.05) {
      const jump=make('button','peak',t('定位峰值时段','Go to peak')+'  '+peak.time.slice(5,16).replace('T',' '));
      jump.onclick=()=>seek(rows.indexOf(peak));
      panel.append(jump);
    }
  }
  function metrics(row) {
    const generation=row && row.pv_kw+row.diesel_kw;
    const list=[
      ['bolt','#00986c',t('总发电功率','Generation'),generation,'kW'],
      ['activity','#3181db',t('总负荷功率','Total load'),row && row.fixed_load_kw+row.water_kw,'kW'],
      ['battery','#0d9c98',t('电池电量','Battery SOC'),row && 100*row.soc,'%'],
      ['leaf','#77ab25',t('光伏发电占比','Solar share'),generation>.05?100*row.pv_kw/generation:null,'%']
    ];
    $('#liveMetrics').replaceChildren(...list.map(([id,color,title,val,unit])=>{
      const card=make('div','reading'),heading=make('span',null,title);
      card.style.setProperty('--accent',color);
      heading.prepend(icon(id));
      card.append(heading,make('strong',null,fmt(val)),make('small',null,unit));
      return card;
    }));
  }
  function trend() {
    const chart=$('#powerTrend');
    chart.replaceChildren();
    chart.setAttribute('aria-valuenow',hour);
    const add=(tag,attrs,text)=>{
      const el=svg(tag,attrs);
      if(text!==undefined)el.textContent=text;
      chart.append(el);
      return el;
    };
    if(!rows.length){
      add('text',{x:155,y:72,'text-anchor':'middle'},t('暂无排程数据','No dispatch data'));
      return;
    }
    const series=[rows.map(r=>r.pv_kw),rows.map(r=>r.fixed_load_kw+r.water_kw)];
    const max=Math.max(60,Math.ceil(Math.max(...series.flat())/60)*60);
    const x=i=>30+270*i/(rows.length-1),y=v=>108-98*v/max;
    for(let i=0;i<=3;i++){
      const v=i*max/3;
      add('line',{x1:30,x2:300,y1:y(v),y2:y(v),stroke:'#cbdfd9','stroke-dasharray':'4 4'});
      add('text',{x:24,y:y(v)+4,'text-anchor':'end'},v);
    }
    for(const i of [0,12,24,36,47])if(rows[i])add('text',{x:x(i),y:128,'text-anchor':i===47?'end':'middle'},rows[i].time.slice(11,16));
    add('line',{x1:x(hour),x2:x(hour),y1:6,y2:108,stroke:'#699b91','stroke-dasharray':'3 3'});
    series.forEach((values,index)=>{
      const color=index?'#3988e7':'#00ac74',id='wash'+index;
      const gradient=add('linearGradient',{id,x1:0,x2:0,y1:0,y2:1});
      gradient.append(svg('stop',{'stop-color':color,'stop-opacity':.26}),svg('stop',{offset:1,'stop-color':color,'stop-opacity':.01}));
      const d='M'+values.map((v,i)=>x(i)+' '+y(v)).join(' L');
      add('path',{d:d+' L300 108 H30Z',fill:'url(#'+id+')'});
      add('path',{d,stroke:color,'stroke-width':2.2,fill:'none','stroke-linejoin':'round'});
      add('circle',{cx:x(hour),cy:y(values[hour]),r:4,fill:color,stroke:'white','stroke-width':1.7});
    });
  }
  function seek(i,manual=true){
    if(!rows.length)return;
    if(manual)stop();
    const slider=$('#flowHour');
    slider.value=clamp(i,0,rows.length-1);
    slider.dispatchEvent(new Event('input'));
  }
  function stop(){
    clearInterval(timer);timer=null;
    $('#play').replaceChildren(icon('play'));
    label('play',t('播放排程','Play plan'));
  }
  function play(){
    if(!rows.length)return;
    if(hour>=rows.length-1)seek(0);
    $('#play').replaceChildren(icon('pause'));
    label('play',t('暂停','Pause'));
    timer=setInterval(()=>{
      seek(hour+1,false);
      if(hour>=rows.length-1)stop();
    },1500/rate);
  }
  $('#rate').onclick=()=>{
    rate=rate===4?.5:rate*2;
    $('#rate').textContent=rate+'×';
    if(timer){stop();play();}
  };
  $('#play').onclick=()=>timer?stop():play();
  $('#nextHour').onclick=()=>seek(hour+1);
  $('#prevHour').onclick=()=>seek(hour-1);
  $('#playhead').oninput=e=>seek(Number(e.target.value));
  $('#powerTrend').onclick=e=>{
    const pt=new DOMPoint(e.clientX,e.clientY).matrixTransform($('#powerTrend').getScreenCTM().inverse());
    seek(Math.round((pt.x-30)/270*(rows.length-1)));
  };
  $('#powerTrend').onkeydown=e=>{
    if(['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();seek(hour+(e.key==='ArrowLeft'?-1:1));}
  };
  function ask(){
    stop();
    $('#askHour').click();
    if(selected && rows[hour]){
      const time=rows[hour].time.slice(0,16).replace('T',' ');
      $('#question').value=t('请结合 '+time+' 的供需情况，解释'+t(...selected.name)+'的运行状态。','Explain the '+t(...selected.name)+' at '+time+' in the context of supply and demand.');
    }
  }
  $('#askCurrent').onclick=ask;
  $('#askAsset').onclick=ask;
  function controls(){
    $('#askAsset').disabled=$('#askCurrent').disabled=locked||!rows.length;
    $('#playhead').disabled=$('#play').disabled=!rows.length;
    $('#prevHour').disabled=!rows.length||hour===0;
    $('#nextHour').disabled=!rows.length||hour===rows.length-1;
  }
  window.addEventListener('energy:controls',e=>{
    locked=e.detail.busy||e.detail.dirty||!e.detail.hasPlan;
    if(locked)stop();
    controls();
  });
  document.querySelectorAll('[data-page],[data-jump],#toggleAssistant,#openConditions,#openModelSettings').forEach(el=>el.addEventListener('click',()=>{
    if(el.dataset.jump && document.body.classList.contains('immersive'))expand();
    stop();
  }));
  document.addEventListener('visibilitychange',()=>{if(document.hidden)stop();});
  function sync(current,index,language){
    if(record?.id!==current?.id)stop();
    record=current;rows=current?.packet.plan?.hourly||[];en=language==='en';hour=index;
    if(current && !rows.length) {
      $('#siteDate').textContent=t('暂无可行方案，请调整仿真设置','No feasible plan. Adjust Scenario.');
    }
    const row=rows[hour];
    translate();
    if(row||!current)$('#siteDate').textContent=row?row.time.slice(0,10).replaceAll('-','.')+'  ·  '+t('当地时间','Local time')+' UTC+4':t('普拉兰参考设施 · UTC+4','Praslin reference · UTC+4');
    const localHour=Number(row?.time.slice(11,13) ?? 12);
    const night=localHour<6||localHour>=19;
    twin.classList.toggle('night',night);
    $('#clock').textContent=row?row.time.slice(11,16):'—';
    $('#playhead').value=hour;
    $('#playhead').style.setProperty('--progress',100*hour/47+'%');
    $('#ticks').replaceChildren(...[0,6,12,18,24,30,36,42,47].map(i=>{
      const tick=make('span',null,rows[i]?.time.slice(11,16)||'—');
      tick.style.left=i/47*100+'%';
      if (i===24 && rows[i]) {
        tick.classList.add('next-day');
        tick.textContent=t('次日','Day 2');
      }
      return tick;
    }));
    controls();
    updateDevices(row);
    metrics(row);
    trend();
  }
  window.EnergyTwin={sync};
  layout();
})();
