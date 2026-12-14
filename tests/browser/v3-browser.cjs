/* Real Chromium + actual frontend files, with a synthetic V3 API contract mock.
   No research calculations, credentials, device calls or paid model calls here. */
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const http=require('node:http');
const {chromium}=require('playwright');
const {record,methods,status,clone}=require('../helpers/v3-fixtures.cjs');
const root=path.resolve(__dirname,'../..');
const output=process.env.AFRICAST_TEST_OUTPUT||path.join(__dirname,'test-results');fs.mkdirSync(output,{recursive:true});
const wait=(page,fn,arg)=>page.waitForFunction(fn,arg,{timeout:15000});
(async()=>{
  const server=http.createServer((req,res)=>{
    const url=new URL(req.url,'http://localhost');
    const relative=url.pathname==='/'?'energy.html':url.pathname.replace(/^\/static\//,'');
    const file=path.resolve(root,'frontend','static',relative);
    if(!file.startsWith(path.join(root,'frontend','static')+path.sep)||!fs.existsSync(file)){res.writeHead(404);res.end();return;}
    res.setHeader('Content-Type',file.endsWith('.js')?'text/javascript':file.endsWith('.css')?'text/css':'text/html');res.end(fs.readFileSync(file));
  });
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));const base=`http://127.0.0.1:${server.address().port}`;
  const browser=await chromium.launch({channel:process.env.BROWSER_CHANNEL || undefined});const errors=[];let count=0;
  const pass=name=>{count++;console.log('PASS '+name);};
  try{
    const context=await browser.newContext({viewport:{width:1440,height:1000}});const page=await context.newPage();page.on('pageerror',error=>errors.push(error.message));
    const initial=record(5);initial.reviews=[{reviewer:'Legacy operator',status:'reviewed',note:'Legacy check',created_at:'2026-11-02T12:00:00Z'}];
    const plans=new Map([[initial.id,initial]]);let sequence=1,selectionPosts=0,reviewPosts=0,lastReview=null,lastQuestion=null,selectionError=null,reviewError=null,loseSelection=false,loseReview=false,heldComparison=null;
    await context.addInitScript(id=>{if(!localStorage.getItem('africast.energy.plan'))localStorage.setItem('africast.energy.plan',id);if(!localStorage.getItem('africast.language'))localStorage.setItem('africast.language','en');},initial.id);
    await context.route('**/api/**',async route=>{
      const req=route.request(),url=new URL(req.url()),payload=req.postDataJSON();
      const json=(body,status=200)=>route.fulfill({status,contentType:'application/json',body:JSON.stringify(clone(body))});
      if(url.pathname==='/api/energy/status')return json(status);
      if(url.pathname==='/api/energy/evidence')return json({available:false});
      if(url.pathname==='/api/config')return json({language:'en',timezone:'Indian/Mahe'});
      if(url.pathname.includes('model-settings'))return json({configured:false,models:[]});
      if(url.pathname==='/api/energy/plans'&&req.method()==='POST'){
        const index=methods.indexOf(payload.method),plan=record(index);plan.packet.input=payload;
        if(index===1&&heldComparison)await heldComparison;
        if(index===3){plan.packet.feasible=false;plan.packet.quality='infeasible';plan.packet.plan=null;}
        plans.set(plan.id,plan);return json(plan);
      }
      if(url.pathname==='/api/energy/selections'){
        selectionPosts++;if(selectionError)return json({detail:selectionError.detail},selectionError.status);
        const plan=plans.get(payload.plan_id);plan.selection={...payload,selection_id:sequence++,created_at:'2026-11-03T12:00:00Z',input_hash:plan.input_hash,quality:plan.packet.quality,mip_gap:plan.packet.plan.mip_gap};
        if(loseSelection){loseSelection=false;return route.abort('connectionreset');}return json(plan.selection);
      }
      if(url.pathname==='/api/energy/reviews'){
        reviewPosts++;if(reviewError)return json({detail:reviewError.detail},reviewError.status);
        lastReview={...payload,created_at:'2026-11-03T12:00:00Z'};plans.get(payload.plan_id).reviews.push(lastReview);
        if(loseReview){loseReview=false;return route.abort('connectionreset');}return json(lastReview);
      }
      if(url.pathname==='/api/energy/assistant'){lastQuestion=payload;return json({question:payload.question,answer:'Synthetic evidence for '+payload.plan_id,mode:'local_retrieval',tools:[]});}
      if(url.pathname.startsWith('/api/energy/assistant/'))return json([]);
      if(url.pathname.startsWith('/api/energy/plans/'))return json(plans.get(url.pathname.split('/').at(-1))||{detail:'Not found'});
      return json({detail:'Unused mock endpoint'},404);
    });
    await page.goto(base);await wait(page,id=>document.querySelector('#contextVersion').textContent.includes(id.slice(0,8))&&document.querySelector('#reviewer').value==='Legacy operator',initial.id);
    assert.match(await page.locator('#reviewFeedback').textContent(),/Legacy record/);assert.equal(await page.locator('[data-check]:checked').count(),0);pass('legacy saved plan restores without new fields');
    await page.locator('[data-page=compare]').click();await page.locator('#runComparison').click();await wait(page,()=>!document.querySelector('#runComparison').disabled&&document.querySelectorAll('[data-adopt-plan]').length===4);
    assert.match(await page.locator('#compareResults').textContent(),/Solver limited/);assert.match(await page.locator('#compareResults').textContent(),/Cannot adopt/);
    assert.equal(await page.locator('[data-adopt-plan]:enabled').count(),0);assert.equal(await page.locator('#comparePower polyline').count(),10);assert.equal(await page.locator('#compareSoc polyline').count(),2);
    assert.equal(await page.locator('#compareSoc polyline').first().evaluate(el=>el.getAttribute('points').trim().split(' ').length),49);
    assert.match(await page.locator('#overlayMetrics').textContent(),/240/);pass('five-method comparison: infeasible blocked, limited gap visible, 10 power series and initial SOC boundary');
    await page.locator('#comparePower [role=slider]').focus();await page.keyboard.press('ArrowRight');assert.equal(await page.locator('#comparisonHour').inputValue(),'1');
    for(const id of ['comparePower','compareSoc','compareTasks'])assert.equal(await page.locator(`#${id} [role=slider]`).getAttribute('aria-valuenow'),'1');
    await page.locator('#comparePlanB').selectOption(record().id);assert.equal(await page.locator('#overlayContent').isHidden(),true);assert.match(await page.locator('#overlayStatus').textContent(),/different feasible/);
    await page.locator('#comparePlanB').selectOption(record(1).id);assert.equal(await page.locator('#overlayContent').isVisible(),true);pass('linked keyboard selection and same-plan comparison rejection');
    const chosen=record(1).id;const rationale='<img src=x onerror=alert(1)> Prefer reserve over cost';
    await page.locator(`[data-rationale-plan="${chosen}"]`).fill(rationale);await page.locator('#lang').click();assert.equal(await page.locator(`[data-rationale-plan="${chosen}"]`).inputValue(),rationale);
    await page.locator('#lang').click();await page.locator(`[data-adopt-plan="${chosen}"]`).click();await wait(page,id=>localStorage.getItem('africast.energy.plan')===id,chosen);
    assert.equal(selectionPosts,1);assert.equal(await page.locator('#method').inputValue(),'nwp_raw');assert.match(await page.locator('#adoptedSelection').textContent(),/Prefer reserve/);assert.equal(await page.locator('#adoptedSelection img').count(),0);
    assert.ok((await page.locator('#reportLink').getAttribute('href')).includes(chosen));assert.ok((await page.locator('#export').getAttribute('href')).includes(chosen));assert.match(await page.locator('#reviewContext').textContent(),/Raw GFS/);assert.match(await page.locator('#modelQuality').textContent(),/test-input-1/);assert.equal(await page.locator('#reviewer').inputValue(),'');
    await page.locator('#toggleAssistant').click();await page.locator('#question').fill('Why this adopted plan?');await page.locator('#useLlm').uncheck();await page.locator('#send').click();await wait(page,()=>document.querySelector('#messages').textContent.includes('Synthetic evidence'));
    assert.equal(lastQuestion.plan_id,chosen);pass('adoption synchronizes all five sections, assistant, report, inputs and localStorage; rationale rendered as text');
    await page.reload();await wait(page,()=>!document.querySelector('#adoptedSelection').hidden);assert.match(await page.locator('#adoptedSelection').textContent(),/Prefer reserve/);assert.equal(await page.locator('#method').inputValue(),'nwp_raw');pass('refresh restores adopted plan and selection rationale');
    await page.locator('[data-page=review]').click();await page.locator('[data-check=equipment]').check();await page.locator('[data-check=water]').check();await page.locator('#reviewer').fill('QA reviewer');await page.locator('#reviewStatus').selectOption('needs_data');await page.locator('#reviewNote').fill('Need fuel confirmation');
    loseReview=true;await page.locator('#reviewForm button').click();await wait(page,()=>document.querySelector('#notice').textContent.includes('fetch'));assert.equal(reviewPosts,1);
    await page.locator('#lang').click();await page.locator('#reviewForm button').click();await wait(page,()=>document.querySelector('#reviewFeedback').textContent.includes('QA reviewer'));assert.equal(reviewPosts,1);assert.deepEqual(lastReview.checks,{equipment:true,fuel:false,water:true});
    await page.locator('#lang').click();await page.reload();await wait(page,()=>document.querySelector('#reviewer').value==='QA reviewer');assert.equal(await page.locator('[data-check=equipment]').isChecked(),true);assert.equal(await page.locator('[data-check=fuel]').isChecked(),false);assert.equal(await page.locator('[data-check=water]').isChecked(),true);assert.match(await page.locator('#qualitySummary').textContent(),/Additional data required/);pass('structured checks, identity and notes persist; lost-response retry and language changes do not duplicate reviews');
    await page.locator('[data-page=review]').click();await page.locator('#reviewStatus').selectOption('reviewed');await page.locator('#reviewNote').fill('All checks complete');await page.locator('[data-check=fuel]').check();await page.locator('#reviewForm button').click();await wait(page,()=>document.querySelector('#qualitySummary').textContent.includes('Review completed'));pass('overview distinguishes additional-data and completed review');
    // Exercise explicit backend failures and retry from the real DOM.
    await page.locator('[data-page=compare]').click();await page.locator('#runComparison').click();await wait(page,()=>!document.querySelector('#runComparison').disabled&&document.querySelectorAll('[data-adopt-plan]').length===4);
    const next=record(4).id;await page.locator(`[data-rationale-plan="${next}"]`).fill('Alternative candidate');selectionError={status:403,detail:'Editor access required'};await page.locator(`[data-adopt-plan="${next}"]`).click();await wait(page,()=>document.querySelector('#adoptionFeedback').textContent.includes('Editor access'));
    assert.equal(await page.evaluate(()=>localStorage.getItem('africast.energy.plan')),chosen);selectionError=null;
    loseSelection=true;await page.locator(`[data-adopt-plan="${next}"]`).click();await wait(page,()=>document.querySelector('#adoptionFeedback').textContent.includes('fetch'));const postsBefore=selectionPosts;
    await page.locator(`[data-adopt-plan="${next}"]`).click();await wait(page,id=>localStorage.getItem('africast.energy.plan')===id,next);assert.equal(selectionPosts,postsBefore);pass('403 leaves old plan active; lost selection response reconciles without another POST');
    await page.locator('#comparePlanA').selectOption(record().id);await page.locator('#comparePlanB').selectOption(record(1).id);
    await page.locator('#compareResults').evaluate(el=>{el.scrollTop=0;el.scrollLeft=0;});await page.evaluate(()=>scrollTo(0,0));
    await page.screenshot({path:path.join(output,'comparison-desktop-en.png'),fullPage:true});
    await page.setViewportSize({width:390,height:844});
    for(const language of ['en','zh']){
      if(await page.evaluate(()=>document.documentElement.lang==='en'?'en':'zh')!==language)await page.locator('#lang').click();
      for(const area of ['overview','schedule','compare','data','review']){
        await page.locator(`[data-page=${area}]`).click();assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1),true,`${language}/${area}: page must not overflow at 390px`);
      }
      await page.locator('[data-page=compare]').click();await page.screenshot({path:path.join(output,`comparison-mobile-${language}.png`),fullPage:true});
    }
    pass('English and Chinese: all five sections fit 390px without whole-page horizontal overflow');
    await page.locator('.comparison-chart').first().evaluate(el=>{el.scrollLeft=120;});await wait(page,()=>[...document.querySelectorAll('.comparison-chart')].every(el=>Math.abs(el.scrollLeft-120)<2));pass('narrow-screen charts scroll together at a readable fixed minimum width');
    let releaseComparison;heldComparison=new Promise(resolve=>{releaseComparison=resolve;});
    await page.locator('#runComparison').click();await wait(page,()=>document.querySelectorAll('[data-adopt-plan]').length===1);
    await page.locator('#openConditions').click();await page.locator('#load').fill('1.2');await page.locator('#closeConditions').click();releaseComparison();heldComparison=null;
    await page.waitForTimeout(200);assert.equal(await page.locator('[data-adopt-plan]').count(),1);assert.equal(await page.locator('[data-adopt-plan]:enabled').count(),0);assert.equal(await page.locator('#load').inputValue(),'1.2');assert.equal(await page.evaluate(()=>localStorage.getItem('africast.energy.plan')),next);pass('late comparison result is discarded after editing conditions');
    assert.deepEqual(errors,[]);pass('no uncaught browser errors');
    console.log(`V3 browser: ${count} scenarios passed (Chromium, synthetic V3 API contract mock)`);
    fs.writeFileSync(path.join(output,'browser-summary.json'),JSON.stringify({passed:count,api:'synthetic V3 contract mock; not backend persistence validation',browser:browser.version(),errors},null,2));
    await context.close();
  }finally{await browser.close();await new Promise(resolve=>server.close(resolve));}
})().catch(error=>{console.error(error);process.exitCode=1;});
