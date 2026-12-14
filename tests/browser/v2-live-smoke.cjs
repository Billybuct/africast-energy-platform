/* Optional smoke test against a running, real packaged V2 backend.
   Launch the package first; no API mocks. Saves QA calculation snapshots only.
   This deliberately confirms the unimplemented V3 selection endpoint fails safely. */
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {chromium}=require('playwright');
const base=process.env.AFRICAST_BASE_URL||'http://127.0.0.1:8000';
const output=process.env.AFRICAST_TEST_OUTPUT||path.join(__dirname,'test-results');fs.mkdirSync(output,{recursive:true});
(async()=>{
  const browser=await chromium.launch();
  try{
    const context=await browser.newContext({viewport:{width:1440,height:1000}});await context.addInitScript(()=>localStorage.setItem('africast.language','en'));
    const page=await context.newPage(),errors=[];page.on('pageerror',error=>errors.push(error.message));
    const health=await (await context.request.get(base+'/api/health')).json();assert.equal(health.version,'1.2.0');assert.equal(health.energy_available,true);
    await page.goto(base);await page.waitForFunction(()=>localStorage.getItem('africast.energy.plan')||/busy|unavailable|timed out/i.test(document.querySelector('#notice').textContent),null,{timeout:60000});
    if(!await page.evaluate(()=>localStorage.getItem('africast.energy.plan'))){await page.locator('#openConditions').click();await page.locator('#calculate').click();await page.waitForFunction(()=>localStorage.getItem('africast.energy.plan'),null,{timeout:60000});}
    const original=await page.evaluate(()=>localStorage.getItem('africast.energy.plan'));
    const snapshot=await (await context.request.get(base+'/api/energy/plans/'+original)).json();assert.equal(snapshot.packet.feasible,true);assert.equal(snapshot.packet.plan.hourly.length,48);
    console.log('PASS real V2 startup, session, calculation and 48 hourly records');
    await page.locator('[data-page=compare]').click();await page.locator('#runComparison').click();await page.waitForFunction(()=>!document.querySelector('#runComparison').disabled,null,{timeout:240000});
    const candidates=await page.locator('[data-adopt-plan]').count();assert.ok(candidates>=2,'At least two real feasible comparison results are required');assert.equal(await page.locator('#overlayContent').isVisible(),true);assert.equal(await page.locator('#comparePower polyline').count(),10);
    console.log('PASS real saved-packet comparison: '+candidates+' feasible candidates, matching assumptions and aligned charts');
    const reason=page.locator('[data-rationale-plan]').first(),id=await reason.getAttribute('data-rationale-plan');await reason.fill('QA smoke test only: verify V2 rejects unimplemented V3 selection API');await page.locator(`[data-adopt-plan="${id}"]`).click();
    await page.waitForFunction(()=>document.querySelector('#adoptionFeedback').textContent.includes('V3 backend'),null,{timeout:10000});assert.equal(await page.evaluate(()=>localStorage.getItem('africast.energy.plan')),original);
    console.log('PASS unavailable V3 API is explicit and does not switch the current plan');
    await page.locator('#question').fill('Why this plan?');await page.locator('#useLlm').uncheck();await page.locator('#send').click();await page.waitForFunction(()=>document.querySelectorAll('#messages .message').length>=2,null,{timeout:15000});
    const report=await context.request.get(base+await page.locator('#reportLink').getAttribute('href'));assert.equal(report.status(),200);assert.match(await report.text(),/<!doctype html>/i);
    assert.deepEqual(errors,[]);await page.locator('#compareResults').evaluate(el=>{el.scrollTop=0;el.scrollLeft=0;});await page.screenshot({path:path.join(output,'real-v2-comparison.png'),fullPage:true});
    const result={backendVersion:health.version,planId:original,quality:snapshot.packet.quality,cost_usd:snapshot.packet.plan.cost_usd_48h,mip_gap:snapshot.packet.plan.mip_gap,comparisonCandidates:candidates,errors,v3Persistence:'not available in supplied V2 backend; adoption error path tested',assistant:'local only',report:'V2 report returned HTTP 200'};
    fs.writeFileSync(path.join(output,'live-v2-summary.json'),JSON.stringify(result,null,2));console.log('PASS real local assistant, V2 printable report and no browser exceptions');await context.close();
  }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
