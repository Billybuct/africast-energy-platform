const assert=require('node:assert/strict');
const charts=require('../frontend/static/energy-charts.js');
const ui=require('../frontend/static/energy.js');
const {record,status,clone}=require('./helpers/v3-fixtures.cjs');
const {harness,deferred,settle}=require('./helpers/v3-harness.cjs');
const tests=[];const test=(name,fn)=>tests.push({name,fn});
function backend({old=record(0),target=record(1),intercept=()=>undefined}={}){
  const plans=new Map([[old.id,old],[target.id,target]]);let selections=0,reviews=0;
  const respond=async(url,options)=>{
    const result=intercept(url,options);if(result!==undefined)return await result;
    if(url==='/api/energy/status')return status;
    if(url.startsWith('/api/energy/assistant/'))return [];
    if(url.startsWith('/api/energy/plans/'))return clone(plans.get(url.split('/').at(-1)));
    const payload=options.body?JSON.parse(options.body):null;
    if(url==='/api/energy/selections'){const plan=plans.get(payload.plan_id);plan.selection={...payload,selection_id:++selections,input_hash:plan.input_hash,quality:plan.packet.quality,mip_gap:plan.packet.plan.mip_gap,created_at:'2026-11-03T12:00:00Z'};return clone(plan.selection);}
    if(url==='/api/energy/reviews'){reviews++;const review={...payload,created_at:'2026-11-03T12:00:00Z'};plans.get(payload.plan_id).reviews.push(review);return clone(review);}
    throw Error('Unexpected request '+url);
  };return{respond,plans,get selections(){return selections;},get reviews(){return reviews;}};
}

test('same-condition comparison requires matching facility, dates, inputs and complete 48h timeline',()=>{
  const a=record(),b=record(1);assert.equal(charts.comparisonIssue(a,b),null);
  for(const [key,value] of [['case_id','different'],['load_factor',1.2],['initial_soc',.7]]){const changed=clone(b);changed.packet.input[key]=value;assert.equal(charts.comparisonIssue(a,changed),'conditions');}
  for(const key of ['origin','timezone','scope']){const changed=clone(b);changed.packet[key]='different';assert.equal(charts.comparisonIssue(a,changed),'conditions');}
  const changed=clone(b);changed.packet.assumptions.battery_kwh=1200;assert.equal(charts.comparisonIssue(a,changed),'assumptions');
  delete changed.packet.assumptions;assert.equal(charts.comparisonIssue(a,changed),'assumptions');
  const quarter=clone(b);quarter.packet.plan.hourly=quarter.packet.plan.hourly.slice(0,24);assert.equal(charts.comparisonIssue(a,quarter),'timeline');
  const missing=clone(b);missing.packet.plan.hourly[3].soc=null;assert.equal(charts.comparisonIssue(a,missing),'timeline');
  const offset=clone(b);offset.packet.plan.hourly[3].time=offset.packet.plan.hourly[4].time;assert.equal(charts.comparisonIssue(a,offset),'timeline');
  assert.equal(charts.comparisonIssue(a,a),'plans');assert.equal(charts.comparisonIssue(a,record(1,{packet:{feasible:false}})),'plans');
  b.packet.assumptions=Object.fromEntries(Object.entries(b.packet.assumptions).reverse());assert.equal(charts.comparisonIssue(a,b),null);
});
test('saved-packet metric differences are B minus A; no numerical packet is mutated',()=>{
  const a=record(),b=record(1),before=JSON.stringify([a,b]);const m=charts.comparisonMetrics(a,b);
  assert.deepEqual(m.difference,{cost_usd:50,diesel_kwh:240,reserve_hours:1,water_kwh:0});assert.equal(m.a.water_kwh,160);assert.equal(JSON.stringify([a,b]),before);
  b.packet.plan.cost_usd_48h=null;assert.equal(charts.comparisonMetrics(a,b).difference.cost_usd,null);
});
test('review states and bilingual check summaries support old records without duplicate prefixes',()=>{
  assert.equal(ui.reviewSummary([]),'pending');assert.equal(ui.reviewSummary([{status:'reviewed'},{status:'needs_data'}]),'needs_data');
  assert.equal(ui.reviewSummary([{status:'needs_data'},{status:'reviewed'}]),'reviewed');
  const once=ui.withChecks('Original note',{equipment:true},'en');assert.equal(ui.withChecks(once,{equipment:true},'en'),once);
  const chinese=ui.withChecks(once,{water:true},'zh');assert.ok(!chinese.includes('[Site checks]'));assert.ok(chinese.endsWith('Original note'));
  assert.equal(ui.withChecks(chinese,{},'en'),'Original note');
});
test('adoption saves then re-reads, switches forms/storage/history and preserves old reviews',async()=>{
  const old=record(),target=record(1);old.reviews=[{reviewer:'Old operator',status:'reviewed',note:'Old note'}];
  target.reviews=[{reviewer:'New operator',status:'needs_data',note:'New note',checks:{equipment:true,fuel:false,water:true}}];
  const db=backend({old,target}),app=harness(db.respond,{saved:old.id});await settle();
  assert.equal(await app.window.EnergyApp.adopt(target,'Lower diesel risk'),true);await settle();
  assert.equal(app.current().id,target.id);assert.equal(app.storage.get('africast.energy.plan'),target.id);assert.equal(app.element('#method').value,'nwp_raw');
  assert.equal(app.element('#reviewer').value,'New operator');assert.deepEqual(app.checks.map(b=>b.checked),[true,false,true]);
  assert.equal(app.current().selection.rationale,'Lower diesel risk');assert.equal(old.reviews.length,1);assert.equal(db.selections,1);
  assert.ok(app.calls.some(c=>c.url.startsWith('/api/energy/assistant/'+target.id)));
  const refresh=harness(db.respond,{saved:target.id});await settle();assert.equal(refresh.current().selection.rationale,'Lower diesel risk');assert.deepEqual(refresh.checks.map(b=>b.checked),[true,false,true]);
});
test('adoption rejects infeasible plans and invalid rationale without POST',async()=>{
  const db=backend(),app=harness(db.respond,{saved:record().id});await settle();
  for(const reason of ['', ' ', 'x'.repeat(1001)])await assert.rejects(app.window.EnergyApp.adopt(record(1),reason),/1–1000/);
  await assert.rejects(app.window.EnergyApp.adopt(record(1,{packet:{feasible:false}}),'why'),/infeasible/);assert.equal(db.selections,0);
});
test('403/404/409 and network errors preserve the current plan and release controls',async()=>{
  for(const error of [{__error:true,status:403,detail:'Editor required'},{__error:true,status:404,detail:'Not found'},{__error:true,status:409,detail:'Infeasible'},new Error('offline')]){
    const db=backend({intercept:url=>{if(url==='/api/energy/selections'){if(error instanceof Error)return Promise.reject(error);return error;}}});
    const app=harness(db.respond,{saved:record().id});await settle();await assert.rejects(app.window.EnergyApp.adopt(record(1),'why'));
    assert.equal(app.current().id,record().id);assert.equal(app.controls().busy,false);assert.equal(app.storage.get('africast.energy.plan'),record().id);
  }
});
test('duplicate adoption clicks are locked and input changes invalidate a pending adoption',async()=>{
  const save=deferred();const db=backend({intercept:url=>url==='/api/energy/selections'?save.promise:undefined});
  const app=harness(db.respond,{saved:record().id});await settle();
  const first=app.window.EnergyApp.adopt(record(1),'why');assert.equal(await app.window.EnergyApp.adopt(record(1),'why'),false);
  app.element('#load').value='1.2';await app.element('#scenarioForm').fire('input');save.resolve({selection_id:1});assert.equal(await first,false);
  assert.equal(app.current().id,record().id);assert.equal(app.element('#load').value,'1.2');assert.equal(app.controls().dirty,true);
  assert.equal(app.calls.filter(c=>c.url==='/api/energy/selections').length,1);
});
test('old calculation result/finally cannot overwrite or unlock a pending adoption',async()=>{
  const calc=deferred(),save=deferred();const db=backend({intercept:url=>url==='/api/energy/plans'?calc.promise:url==='/api/energy/selections'?save.promise:undefined});
  const app=harness(db.respond,{saved:record().id});await settle();const calculation=app.element('#scenarioForm').fire('submit');
  const adopting=app.window.EnergyApp.adopt(record(1),'why');calc.resolve(record(3));await calculation;
  assert.equal(app.controls().busy,true);assert.equal(app.current().id,record().id);
  db.plans.get(record(1).id).selection={rationale:'why'};save.resolve({});assert.equal(await adopting,true);assert.equal(app.current().id,record(1).id);
});
test('late assistant/review responses cannot leak into adopted plan',async()=>{
  const chat=deferred(),review=deferred();const db=backend({intercept:url=>url==='/api/energy/assistant'?chat.promise:url==='/api/energy/reviews'?review.promise:undefined});
  const app=harness(db.respond,{saved:record().id});await settle();app.element('#question').value='Old question';const asking=app.element('#chatForm').fire('submit');
  app.element('#reviewer').value='Old';app.element('#reviewStatus').value='reviewed';app.element('#reviewNote').value='Old note';const reviewing=app.element('#reviewForm').fire('submit');
  await app.window.EnergyApp.adopt(record(1),'why');chat.resolve({question:'Old',answer:'STALE',mode:'local_retrieval'});review.resolve({reviewer:'Old',note:'STALE',status:'reviewed'});await Promise.all([asking,reviewing]);
  assert.equal(app.current().id,record(1).id);assert.equal(app.current().reviews.length,0);assert.ok(!JSON.stringify(app.element('#messages').children).includes('STALE'));
});
test('adoption retry re-reads saved selection after lost POST response without duplicating',async()=>{
  let lost=true;const db=backend();const respond=async(url,options)=>{const value=await db.respond(url,options);if(url==='/api/energy/selections'&&lost){lost=false;throw Error('Connection lost after save');}return value;};
  const app=harness(respond,{saved:record().id});await settle();await assert.rejects(app.window.EnergyApp.adopt(record(1),'why'));assert.equal(db.selections,1);
  assert.equal(await app.window.EnergyApp.adopt(record(1),'why'),true);assert.equal(db.selections,1);
});
test('structured reviews restore and retry without duplicates across language changes',async()=>{
  let lost=true;const db=backend();const respond=async(url,options)=>{const value=await db.respond(url,options);if(url==='/api/energy/reviews'&&lost){lost=false;throw Error('Connection lost after save');}return value;};
  const app=harness(respond,{saved:record().id});await settle();app.checks[0].checked=true;app.checks[2].checked=true;
  app.element('#reviewer').value='QA reviewer';app.element('#reviewStatus').value='needs_data';app.element('#reviewNote').value='Await site fuel data';
  await app.element('#reviewForm').fire('submit');assert.equal(db.reviews,1);app.window.AfriI18n.setLanguage('zh');await app.element('#reviewForm').fire('submit');
  assert.equal(db.reviews,1);assert.equal(app.current().reviews.length,1);assert.deepEqual(app.checks.map(b=>b.checked),[true,false,true]);
  const payload=JSON.parse(app.calls.find(c=>c.url==='/api/energy/reviews').options.body);assert.deepEqual(payload.checks,{equipment:true,fuel:false,water:true});assert.match(payload.note,/Site checks/);
});
test('failed review keeps draft and old records restore with unchecked structured fields',async()=>{
  const old=record();old.reviews=[{reviewer:'Legacy',status:'needs_data',note:'Historical note'}];
  const db=backend({old,intercept:url=>url==='/api/energy/reviews'?{__error:true,status:422,detail:[]}:undefined}),app=harness(db.respond,{saved:old.id});await settle();
  assert.deepEqual(app.checks.map(b=>b.checked),[false,false,false]);assert.match(app.element('#reviewFeedback').textContent,/Legacy record/);
  app.element('#reviewNote').value='Draft';await app.element('#reviewForm').fire('submit');assert.equal(app.element('#reviewNote').value,'Draft');assert.match(app.element('#notice').textContent,/V3 backend/);
});

test('post-save GET failure retries the read, never the successful selection POST',async()=>{
  let fail=true,saved=false;const db=backend();const respond=async(url,options)=>{
    if(saved&&fail&&url==='/api/energy/plans/'+record(1).id){fail=false;throw Error('GET failed');}
    const value=await db.respond(url,options);if(url==='/api/energy/selections')saved=true;return value;
  };
  const app=harness(respond,{saved:record().id});await settle();await assert.rejects(app.window.EnergyApp.adopt(record(1),'why'),/GET failed/);
  assert.equal(app.current().id,record().id);assert.equal(await app.window.EnergyApp.adopt(record(1),'why'),true);assert.equal(db.selections,1);
});
test('repeated successful review clicks remain deduplicated after switching languages',async()=>{
  const db=backend(),app=harness(db.respond,{saved:record().id});await settle();app.element('#reviewer').value='QA';app.element('#reviewStatus').value='reviewed';app.element('#reviewNote').value='Checked';app.checks[0].checked=true;
  await app.element('#reviewForm').fire('submit');await app.element('#reviewForm').fire('submit');app.window.AfriI18n.setLanguage('zh');await app.element('#reviewForm').fire('submit');assert.equal(db.reviews,1);
});
test('review note limit includes generated check text and keeps the original draft',async()=>{
  const db=backend(),app=harness(db.respond,{saved:record().id});await settle();app.element('#reviewNote').value='x'.repeat(990);app.checks[0].checked=true;
  await app.element('#reviewForm').fire('submit');assert.equal(db.reviews,0);assert.equal(app.element('#reviewNote').value.length,990);assert.match(app.element('#notice').textContent,/1–1000/);
});
test('late restored history cannot replace a new assistant answer',async()=>{
  const history=deferred();const db=backend({intercept:url=>url.startsWith('/api/energy/assistant/')?history.promise:url==='/api/energy/assistant'?{question:'New',answer:'NEW ANSWER',mode:'local_retrieval'}:undefined});
  const app=harness(db.respond,{saved:record().id});await settle();app.element('#question').value='New';await app.element('#chatForm').fire('submit');history.resolve([{question:'old',answer:'STALE HISTORY'}]);await settle();
  assert.ok(JSON.stringify(app.element('#messages').children).includes('NEW ANSWER'));assert.ok(!JSON.stringify(app.element('#messages').children).includes('STALE HISTORY'));
});
test('overlay uses shared scale, paired equipment lanes, bounded keyboard selection and finite SVG',()=>{
  class Element{constructor(tag,document){this.tagName=tag;this.ownerDocument=document;this.children=[];this.attributes={};this.listeners={};this.style={};}setAttribute(k,v){this.attributes[k]=String(v);}append(n){this.children.push(n);}replaceChildren(){this.children=[];}contains(target){return this===target||this.children.some(n=>n.contains(target));}addEventListener(k,fn){this.listeners[k]=fn;}focus(){this.ownerDocument.activeElement=this;}getBoundingClientRect(){return{left:0,width:900};}}
  const document={createElementNS:(_,tag)=>new Element(tag,document)},svg=new Element('svg',document),a=record(),b=record(1);let selected;
  charts.drawComparison(svg,a,b,{kind:'power',language:'en',onSelect:i=>{selected=i;}});
  const lines=svg.children.filter(n=>n.tagName==='polyline');assert.equal(lines.length,10);assert.equal(lines.filter(n=>n.attributes['stroke-dasharray']==='7 5').length,5);
  const load=lines.filter(n=>n.attributes['data-series']==='load');assert.equal(load[0].attributes.points,load[1].attributes.points,'identical values must have identical shared-axis coordinates');
  assert.ok(svg.children.every(n=>!Object.values(n.attributes).some(v=>/NaN|Infinity/.test(v))));
  const slider=svg.children.find(n=>n.attributes.role==='slider');slider.listeners.keydown({key:'End',preventDefault(){}});assert.equal(selected,47);
  slider.focus();charts.drawComparison(svg,a,b,{kind:'soc',selectedIndex:47});assert.equal(document.activeElement.attributes.role,'slider');assert.equal(svg.children.filter(n=>n.tagName==='polyline')[0].attributes.points.split(' ').length,49);
  charts.drawComparison(svg,a,b,{kind:'tasks'});assert.equal(svg.children.filter(n=>n.textContent==='A').length,4);assert.equal(svg.children.filter(n=>n.textContent==='B').length,4);
  charts.drawComparison(svg,a,a);assert.equal(svg.children.filter(n=>n.tagName==='polyline').length,0);
});

module.exports=async()=>{for(const {name,fn} of tests){await fn();console.log('PASS '+name);}return `V3 frontend: ${tests.length} tests passed`;};
if(require.main===module)module.exports().then(console.log).catch(error=>{console.error(error);process.exitCode=1;});
