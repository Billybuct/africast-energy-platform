(() => {
  const modes={local_retrieval:['本地工具解释','Local tool explanation'],llm_tools:['个人大模型 · 工具解释','Personal model · grounded tools'],fallback:['本地回退','Local fallback']};
  function scenario(caseId,method,load,soc){const f=Number(load),s=Number(soc)/100;if(!Number.isFinite(f)||f<.9||f>1.5||!Number.isFinite(s)||s<.35||s>.9)throw Error('Invalid scenario');return{case_id:caseId,method,load_factor:f,initial_soc:s};}
  function modeText(mode,lang){return(modes[mode]||modes.local_retrieval)[lang==='en'?1:0];}
  function isCurrentReply(sent,current,revision,latest){return sent===current&&revision===latest;}
  // Review status is determined by the latest record, not merely by its existence.
  function reviewSummary(reviews){const latest=(reviews||[]).at(-1);return latest?.status==='reviewed'?'reviewed':latest?.status==='needs_data'?'needs_data':'pending';}
  function withChecks(note,checks,language){
    const labels=language==='en'?['Equipment availability and maintenance checked','Fuel and critical load checked','Water treatment and temporary tasks checked']:['已核对设备可用性与维护安排','已核对燃油与关键负荷','已核对水处理与临时任务'];
    // Replace only the generated first-line prefix, including one from the other language.
    const clean=note.replace(/^(?:\[Site checks\]|\[现场核对\])[^\n]*(?:\n|$)/,'').trim();
    const selected=['equipment','fuel','water'].flatMap((key,i)=>checks[key]?[labels[i]]:[]);
    return selected.length?'['+(language==='en'?'Site checks':'现场核对')+'] '+selected.join(' / ')+'\n'+clean:clean;
  }
  if(typeof module!=='undefined')module.exports={scenario,modeText,isCurrentReply,reviewSummary,withChecks};
  if(typeof document==='undefined')return;
  const $=s=>document.querySelector(s);let lang=localStorage.getItem('africast.language')==='en'?'en':'zh';let plan=null,rows=[],busy=false,chatBusy=false,reviewBusy=false,dirty=false,revision=0,mode='local_retrieval';
  let operation=0, adoptionBusy=false, selectionAttempt=null, reviewAttempt=null;
  const conversation=localStorage.getItem('africast.energy.conversation')||crypto.randomUUID();localStorage.setItem('africast.energy.conversation',conversation);
  const t=(zh,en)=>lang==='en'?en:zh;
  const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
  let noticeTimer;
  function notice(text, transient=false){
    window.clearTimeout?.(noticeTimer);
    $('#notice').textContent=text;
    if(transient)noticeTimer=window.setTimeout?.(()=>{$('#notice').textContent='';},3000);
  }
  async function request(path,method='GET',payload,key){
    const response=await fetch(path,{method,credentials:'same-origin',cache:'no-store',headers:payload?{'Content-Type':'application/json','Idempotency-Key':key||crypto.randomUUID()}:{},body:payload?JSON.stringify(payload):undefined});
    let data;try{data=await response.json();}catch{throw Error(t('服务返回异常，请稍后重试','Unexpected response; retry shortly'));}
    if(!response.ok){
      const hint=path==='/api/energy/selections'&&response.status===404?t('采纳接口不可用；需要V3后端，或方案已失效。','Selection API unavailable: V3 backend required, or plan no longer exists.'):
        path==='/api/energy/reviews'&&response.status===422?t('请核对复核字段；结构化核对需要V3后端。','Check review fields; structured checks require the V3 backend.'):
        typeof data.detail==='string'?data.detail:t('请求失败，请核对条件','Request failed; check conditions');
      throw Error(hint);
    }return data;
  }
  function controls(){
    window.dispatchEvent(new CustomEvent('energy:controls',{detail:{busy,dirty,hasPlan:!!plan}}));
    $('#calculate').disabled=busy;$('#send').disabled=busy||chatBusy||!plan||dirty;
    const reviewLocked=busy||reviewBusy||!plan||dirty;$('#reviewForm button').disabled=reviewLocked;
    document.querySelectorAll('#reviewForm input, #reviewForm select, #reviewForm textarea, [data-check]').forEach(field=>{field.disabled=reviewLocked;});
    $('#assistantMode').textContent=chatBusy?t('小屿正在核对方案…','Checking the plan…'):modeText(mode,lang);
    $('#question').placeholder=dirty?t('重新计算后就能继续提问','Recalculate to ask questions'):plan?t('想了解哪个时段或设备？','Ask about an hour or device…'):t('方案生成后就能提问','Waiting for a plan…');
  }
  function restoreReview(){
    const latest=(plan?.reviews||[]).at(-1);
    $('#reviewer').value=latest?.reviewer||'';$('#reviewStatus').value=latest?.status||'reviewed';$('#reviewNote').value=latest?.note||'';
    document.querySelectorAll('[data-check]').forEach(box=>{box.checked=latest?.checks?.[box.dataset.check]===true;});
  }
  // All calculations, refreshes and adoptions commit through this single transition.
  function setCurrentPlan(record,{keepPrevious=true}={}){
    if(keepPrevious)window.dispatchEvent(new CustomEvent('energy:previous',{detail:{plan}}));
    plan={...record,reviews:record.reviews||[]};rows=[];dirty=false;chatBusy=false;reviewBusy=false;mode='local_retrieval';reviewAttempt=null;
    const input=plan.packet.input;$('#case').value=input.case_id;$('#method').value=input.method;$('#load').value=input.load_factor;$('#soc').value=100*input.initial_soc;
    $('#question').value='';restoreReview();localStorage.setItem('africast.energy.plan',plan.id);renderResult();renderMessages();controls();
  }
  async function restoreHistory(pid,version){
    const initialRows=rows,initialLength=rows.length;
    try{const history=await request('/api/energy/assistant/'+encodeURIComponent(pid)+'?conversation_id='+encodeURIComponent(conversation));
      if(!isCurrentReply(pid,plan?.id,version,revision)||dirty||rows!==initialRows||rows.length!==initialLength)return;
      rows=history;if(rows.length)mode=rows.at(-1).mode;renderMessages();controls();
    }catch{/* A history failure never discards a valid saved plan. */}
  }
  async function adopt(record,rationale){
    if(adoptionBusy)return false;
    if(!record?.packet?.feasible||!record.packet.plan)throw Error(t('不可采纳不可行方案','An infeasible plan cannot be adopted'));
    rationale=String(rationale||'').trim();if(!rationale||rationale.length>1000)throw Error(t('采纳理由须为1至1000个字符','Enter a rationale of 1–1000 characters'));
    const payload={plan_id:record.id,rationale},signature=JSON.stringify(payload);
    if(selectionAttempt?.signature!==signature)selectionAttempt={signature,key:crypto.randomUUID(),attempted:false,saved:false};
    const attempt=selectionAttempt,version=++revision,op=++operation;
    adoptionBusy=true;busy=true;chatBusy=false;reviewBusy=false;controls();
    notice(t('正在保存采纳理由并读取方案…','Saving selection and loading the plan…'));
    try{
      // Reconcile an uncertain response before retrying; never automatically repeat a POST.
      if(attempt.attempted&&!attempt.saved){const found=await request('/api/energy/plans/'+encodeURIComponent(record.id));attempt.saved=found.selection?.rationale===rationale;}
      if(version!==revision)return false;
      if(!attempt.saved){attempt.attempted=true;await request('/api/energy/selections','POST',payload,attempt.key);attempt.saved=true;}
      if(version!==revision)return false;
      const fresh=await request('/api/energy/plans/'+encodeURIComponent(record.id));
      if(version!==revision)return false;
      if(fresh.id!==record.id||!fresh.packet?.feasible||!fresh.packet.plan||fresh.selection?.rationale!==rationale)throw Error(t('后端未返回一致的采纳记录；请重试读取','Backend did not return a consistent selection record; retry loading'));
      setCurrentPlan(fresh);selectionAttempt=null;$('#conditionsDialog')?.close();
      notice(t('已采纳方案；所有区域已更新。','Plan adopted; all sections now use this snapshot.'),true);
      void restoreHistory(plan.id,version);return true;
    }catch(error){if(version===revision)notice(error.message);throw error;}
    finally{adoptionBusy=false;if(op===operation){busy=false;controls();}}
  }
  window.EnergyApp={adopt,reviewSummary};
  function renderText(){document.documentElement.lang=lang==='en'?'en':'zh-CN';document.querySelectorAll('[data-zh]').forEach(n=>{n.textContent=lang==='en'?n.dataset.en:n.dataset.zh;});$('#lang').textContent=lang==='en'?'中文':'EN';$('#question').placeholder=t('先生成方案，再向助手提问…','Generate a plan, then ask a question…');controls();renderResult();renderMessages();window.dispatchEvent(new CustomEvent('energy:language',{detail:{language:lang}}));}
  window.AfriI18n={current:()=>lang,setLanguage:next=>{lang=next==='en'?'en':'zh';localStorage.setItem('africast.language',lang);renderText();window.dispatchEvent(new CustomEvent('africast:languagechange',{detail:{language:lang}}));}};
  $('#lang').addEventListener('click',()=>window.AfriI18n.setLanguage(lang==='en'?'zh':'en'));
  function renderResult(){
    $('#result').hidden=!plan;$('#reviewCard').hidden=!plan;if(!plan)return;
    const p=plan.packet,a=p.plan,f=p.forecast;$('#quality').textContent=!p.feasible?t('未生成可行方案','No feasible plan'):p.quality==='converged'?t('可行 · 达到求解目标','Feasible · gap target met'):t('可行 · 求解尚有限制','Feasible · solver limited');
    $('#stats').replaceChildren();for(const [value,label,unit] of [[f.pv_kwh_48h,t('48小时预测光伏发电','48h forecast PV energy'),'kWh'],[a?.cost_usd_48h,t('48小时方案预计成本','48h estimated plan cost'),'USD'],[a?100*a.min_soc:null,t('最低电池SOC','Minimum battery SOC'),'%'],[a?.critical_reserve_hours_at_min_soc,t('关键负荷电量备用','Critical-load energy reserve'),'h']]){const n=el('div',undefined,'stat');n.append(el('strong',value==null?'—':Number(value).toLocaleString(lang==='en'?'en-US':'zh-CN',{maximumFractionDigits:1})),el('small',unit),el('span',label));$('#stats').append(n);}
    $('#export').href='/api/energy/plans/'+encodeURIComponent(plan.id);const source=p.source||{},ass=p.assumptions||{};
    $('#evidence').textContent=[t('参考时刻：','Reference origin: ')+p.origin,t('气象起报：','Weather initialization: ')+source.run_init_time,t('假设可用时刻：','Assumed available time: ')+source.run_available_assumed,t('资料：','Sources: ')+(source.weather||'GFS')+' / '+(source.satellite||'EUMETSAT IODC'),t('本站点风云数据：待样本核验','Fengyun at this site: sample verification pending'),t('燃油单价：','Fuel price: ')+ass.fuel_usd_l+' USD/L',t('数值计算间隙：','Numerical solve gap: ')+(a?(100*a.mip_gap).toFixed(2)+'%':'—'),t('最低SOC对应的关键负荷备用：','Critical-load energy reserve at minimum SOC: ')+(a?a.critical_reserve_hours_at_min_soc.toFixed(2)+' h':'—'),t('预测缺测回退小时：','Forecast fallback hours: ')+f.missing_fallback_hours,t('输入指纹：','Input fingerprint: ')+plan.input_hash].join('\n');
    const headings=lang==='en'?['Local time','PV kW','Load kW','Diesel kW','Charge kW','Discharge kW','SOC %']:['当地时间','光伏 kW','负荷 kW','柴油 kW','充电 kW','放电 kW','SOC %'];$('#tableHead').replaceChildren(...headings.map(x=>el('th',x)));$('#hourly').replaceChildren();for(const row of a?.hourly||[]){const tr=el('tr');for(const v of [row.time.slice(5,16).replace('T',' '),row.pv_kw,row.fixed_load_kw+row.water_kw,row.diesel_kw,row.charge_kw,row.discharge_kw,100*row.soc])tr.append(el('td',typeof v==='number'?v.toFixed(1):v));$('#hourly').append(tr);}
    draw(a?.hourly||[]);window.dispatchEvent(new CustomEvent('energy:plan',{detail:{plan,language:lang}}));const reviews=plan.reviews||[];$('#reviewFeedback').textContent=reviews.length?reviews.map(r=>{
      const checks=r.checks?['equipment','fuel','water'].map((key,i)=>([t('设备','Equipment'),t('燃油','Fuel'),t('水处理','Water')][i])+': '+(r.checks[key]===true?t('已核对','Checked'):t('未核对','Not checked'))).join(' · '):t('旧记录：未保存结构化核对','Legacy record: structured checks not recorded');
      return `${r.reviewer} · ${r.status==='reviewed'?t('复核完成','Reviewed'):t('补充资料','Additional data required')} · ${r.created_at||''}\n${checks}\n${r.note}`;
    }).join('\n\n'):t('待复核','Review pending');
  }
  function draw(data){const svg=$('#chart');svg.replaceChildren();const ns='http://www.w3.org/2000/svg';const node=(tag,attrs)=>{const n=document.createElementNS(ns,tag);for(const[k,v]of Object.entries(attrs))n.setAttribute(k,String(v));return n;};if(!data.length)return;const max=Math.max(100,...data.flatMap(r=>[r.pv_kw,r.fixed_load_kw+r.water_kw,r.diesel_kw]));for(let i=0;i<=4;i++){const y=15+i*40;svg.append(node('line',{x1:40,x2:790,y1:y,y2:y,stroke:'#e6eef0'}));const text=node('text',{x:2,y:y+4,fill:'#8a9ba2','font-size':10});text.textContent=Math.round(max*(1-i/4));svg.append(text);}for(const[key,color]of [['pv_kw','#11a38e'],['fixed_load_kw','#5686ad'],['diesel_kw','#d39a45']]){const points=data.map((r,i)=>`${40+750*i/(data.length-1)},${175-160*(r[key]+(key==='fixed_load_kw'?r.water_kw:0))/max}`).join(' ');svg.append(node('polyline',{points,fill:'none',stroke:color,'stroke-width':2.5}));}for(const i of[0,12,24,36,47]){const n=node('text',{x:40+750*i/47,y:200,fill:'#8a9ba2','font-size':10,'text-anchor':i===47?'end':'start'});n.textContent=data[i].time.slice(5,16).replace('T',' ');svg.append(n);}}
  function renderMessages(){const box=$('#messages');box.replaceChildren();if(!rows.length)box.append(el('p',plan?t('你好，我是小屿！在岛上选一个时段，点「解释当前时段」，我就能帮你核对那一小时的发电、用电和电池余量。','Hi, I’m Xiaoyu! Select an hour on the island and tap “Explain this hour” to check generation, demand and battery levels.'):t('你好，我是小屿！等方案算好，我们就可以一起看海岛的用电安排了。','Generate a plan to start a grounded conversation.'),'caption'));for(const row of rows){box.append(el('div',row.question,'message user'));const [reply,...evidence]=row.answer.split(/\n\n(?=研究模型在整个时段内强制的约束|Constraints enforced by the research model)/);
      const answer=el('div',reply,'message');
      if(evidence.length){
        const detail=el('details');
        detail.append(el('summary',t('查看排程约束','Dispatch constraints')),el('p',evidence.join('\n\n')));
        answer.append(detail);
      }
      if(window.EnergyTrace&&row.tools?.length){answer.append(window.EnergyTrace.render(row,lang));}else if(row.tools?.length){const details=el('details');details.append(el('summary',t('查看本次调用依据','View tool evidence')));for(const item of row.tools)details.append(el('p',item.tool==='energy_forecast'?t('已读取本方案的预测与来源','Read this plan’s forecast and sources'):t('已读取数值排程、约束与输入快照','Read numerical plan, constraints and input snapshot')));answer.append(details);}box.append(answer);}const question=box.lastElementChild?.previousElementSibling;
    box.scrollTop=question ? question.offsetTop : 0;}
  $('#scenarioForm').addEventListener('input',()=>{if(plan||busy){dirty=true;revision++;chatBusy=false;notice(t('条件已修改，请重新计算；下方保留上一份方案。','Conditions changed. Recalculate; the previous plan remains below.'));controls();}});
  $('#scenarioForm').addEventListener('submit',async event=>{
    event.preventDefault();if(busy)return;busy=true;chatBusy=false;reviewBusy=false;const version=++revision,op=++operation;controls();
    notice(t('正在核对历史资料并计算48小时能源方案…','Checking reference data and solving the 48-hour plan…'));
    try{const payload=scenario($('#case').value,$('#method').value,$('#load').value,$('#soc').value);const result=await request('/api/energy/plans','POST',payload);
      if(version!==revision)return;setCurrentPlan(result);$('#conditionsDialog')?.close();notice(t('方案已生成。可查看逐小时安排、提问或记录复核。','Plan ready. Review the hourly schedule, ask questions or record a review.'),true);
    }catch(error){if(version===revision)notice(error.message);}finally{if(op===operation){busy=false;controls();}}
  });
  $('#chatForm').addEventListener('submit',async event=>{event.preventDefault();if(!plan||busy||chatBusy||dirty)return;let question=$('#question').value.trim();if(!question)return;
    const selected=plan.packet.plan?.hourly?.[Number($('#flowHour').value)];
    if(selected && question.length<970 && /现在|此时|这个时段|当前时段|right now|this hour/i.test(question) && !/\d:\d/.test(question)){
      question+=' ('+selected.time.slice(0,16).replace('T',' ')+')';
    }
    const pid=plan.id,version=revision;chatBusy=true;controls();$('#question').value='';try{const answer=await request('/api/energy/assistant','POST',{plan_id:pid,conversation_id:conversation,question,language:lang,use_llm:$('#useLlm').checked});if(!isCurrentReply(pid,plan?.id,version,revision)||dirty)return;rows.push(answer);mode=answer.mode;renderMessages();}catch(error){if(isCurrentReply(pid,plan?.id,version,revision)){notice(error.message);$('#question').value=question;}}finally{if(isCurrentReply(pid,plan?.id,version,revision))chatBusy=false;controls();}});
  document.querySelectorAll('[data-question]').forEach(button=>button.addEventListener('click',()=>{$('#question').value=button.textContent;$('#question').focus();}));
  async function refreshDerived(pid,version){
    try{
      const fresh=await request('/api/energy/plans/'+encodeURIComponent(pid));
      if(!isCurrentReply(pid,plan?.id,version,revision))return true;
      for(const key of ['events','review_state','outstanding'])if(key in fresh)plan[key]=fresh[key];
      return true;
    }catch{return false;}
  }
  $('#reviewForm').addEventListener('submit',async event=>{
    event.preventDefault();if(!plan||busy||reviewBusy||dirty)return;
    const pid=plan.id,version=revision,checks={equipment:false,fuel:false,water:false};
    document.querySelectorAll('[data-check]').forEach(box=>{checks[box.dataset.check]=box.checked;});
    let note=withChecks($('#reviewNote').value,checks,lang);
    if(!note||note.length>1000){notice(t('包含核对摘要的复核记录须为1至1000个字符，请缩短备注。','Review notes including the check summary must be 1–1000 characters; shorten the note.'));return;}
    let payload={plan_id:pid,status:$('#reviewStatus').value,reviewer:$('#reviewer').value.trim(),note,checks};
    // Keep the original payload/key on a retry even if the display language changed.
    const signature=JSON.stringify({...payload,note:$('#reviewNote').value.trim()});
    if(reviewAttempt?.signature!==signature)reviewAttempt={signature,payload,key:crypto.randomUUID(),attempted:false,count:plan.reviews.length};
    const attempt=reviewAttempt;payload=attempt.payload;note=payload.note;
    const sameReview=r=>r&&r.status===payload.status&&r.reviewer===payload.reviewer&&withChecks(r.note||'',{},'en')===withChecks(note,{},'en')&&['equipment','fuel','water'].every(key=>r.checks?.[key]===checks[key]);
    if(sameReview(plan.reviews.at(-1))){notice(t('相同复核已保存。','This review is already saved.'));return;}
    reviewBusy=true;controls();
    try{
      let review;
      if(attempt.attempted){const fresh=await request('/api/energy/plans/'+encodeURIComponent(pid));
        if(!isCurrentReply(pid,plan?.id,version,revision)||dirty)return;
        review=(fresh.reviews||[]).slice(attempt.count).find(sameReview);
        if(review)plan.reviews=fresh.reviews;
      }
      if(!review){attempt.attempted=true;review=await request('/api/energy/reviews','POST',payload,attempt.key);
        if(!isCurrentReply(pid,plan?.id,version,revision)||dirty)return;
        plan.reviews=[...(plan.reviews||[]),review];
      }
      reviewAttempt=null;
      // The server derives the handover state (events, review state, outstanding actions); read it back.
      const refreshed=await refreshDerived(pid,version);
      if(!isCurrentReply(pid,plan?.id,version,revision)||dirty)return;
      restoreReview();renderResult();notice(refreshed?t('复核已保存，并绑定本方案输入指纹。','Review saved and linked to this plan’s input fingerprint.'):t('复核已保存，但待办状态未能刷新，请刷新页面。','Review saved, but the outstanding status could not be refreshed; reload the page.'));
    }catch(error){if(isCurrentReply(pid,plan?.id,version,revision))notice(error.message);}
    finally{if(isCurrentReply(pid,plan?.id,version,revision))reviewBusy=false;controls();}
  });
  async function init(){
    renderText();const version=revision;
    try{const status=await request('/api/energy/status');if(version!==revision)return;
      $('#case').replaceChildren(...status.cases.map(c=>{const o=el('option',c.experimental?c.start.slice(0,16).replace('T',' ')+' · FY experiment':c.start.slice(0,10)+' · Praslin');o.value=c.name;return o;}));
      if((status.methods||[]).includes('fengyun_blend')){
        const option=el('option',t('风云短时融合（实验）','Fengyun short-term blend (experimental)'));
        option.value='fengyun_blend';option.dataset.zh='风云短时融合（实验）';option.dataset.en='Fengyun short-term blend (experimental)';
        $('#method').append(option);
      }
      if(!status.available){notice(t('能源工具尚未就绪，请检查资料与运行环境。','Energy tools are not ready. Check data and runtime.'));$('#calculate').disabled=true;return;}
      const saved=localStorage.getItem('africast.energy.plan');if(saved){try{
        const record=await request('/api/energy/plans/'+encodeURIComponent(saved));if(version!==revision)return;
        setCurrentPlan(record,{keepPrevious:false});void restoreHistory(saved,version);
      }catch{if(version!==revision)return;plan=null;localStorage.removeItem('africast.energy.plan');}}
      if(!plan)$('#scenarioForm').requestSubmit();
    }catch(error){if(version===revision)notice(error.message);}
  }
  init();
})();
