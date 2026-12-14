/* Run against a local platform. Uses a fresh browser profile and local assistant only. */
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const out = path.join(__dirname,'test-results');
fs.mkdirSync(out,{recursive:true});
(async()=>{
  const browser=await chromium.launch({channel:process.env.BROWSER_CHANNEL||undefined});
  try {
    const page=await browser.newPage({viewport:{width:1440,height:900}});
    const errors=[];
    page.on('pageerror',error=>{errors.push(error.message);console.log(error.message)});
    page.setDefaultTimeout(12000);
    const $=id=>page.locator(id);
    const shot=async name=>{
      await page.evaluate(()=>Promise.all(Array.from(document.images,img=>img.decode())));
      await page.screenshot({path:path.join(out,'twin-'+name+'.png')});
    };
    await page.goto(process.env.BASE_URL || 'http://127.0.0.1:8000');
    await page.waitForFunction(()=>document.querySelector('#clock').textContent.includes(':'),null,{timeout:90000});
    await page.waitForFunction(()=>!document.querySelector('#notice').textContent);
    await shot('desktop');
    await $('#playhead').press('Home');
    await $('.twin.night').waitFor();
    await shot('night');
    await $('#playhead').fill('12');
    assert.equal(await $('.twin.night').count(),0);
    await page.setViewportSize({width:1920,height:1080});
    await page.waitForTimeout(180);
    await shot('wide');
    await page.setViewportSize({width:1440,height:900});
    await page.waitForTimeout(180);
    console.log('Plan',await $('#clock').textContent(),await $('#liveMetrics').textContent());
    const transform=()=>$('#world').evaluate(el=>el.style.transform);
    const start=await transform();
    await $('#zoomIn').click();
    assert.notEqual(start,await transform());
    await $('#resetMap').click();
    assert.equal(start,await transform());
    await page.mouse.move(301,250);await page.mouse.down();await page.mouse.move(364,320);await page.mouse.up();
    assert.notEqual(start,await transform());
    await $('#resetMap').click();
    await $('#lines').click();assert.equal(await $('#routes').isVisible(),false);await $('#lines').click();
    await $('#labels').click();assert.equal(await $('.pin').first().isVisible(),false);await $('#labels').click();
    await $('#play').click();await page.waitForFunction(()=>document.querySelector('#playhead').value==='13');
    await $('#play').click();assert.equal(await $('#flowHour').inputValue(),'13');
    await $('#prevHour').click();
    await $('.pin').nth(2).click();await $('#assetDetail').waitFor();await shot('battery');
    await $('#askAsset').click();assert.match(await $('#question').inputValue(),/储能/);
    await $('#useLlm').uncheck();await $('#send').click();await $('.message:not(.user)').first().waitFor();
    assert.match(await $('#messages').textContent(),/当地时间/);await shot('assistant');
    await $('#closeChat').click();await $('#backAssets').click();
    await $('#summaryOpen').click();await $('#summaryView').waitFor();await shot('summary');
    await $('#summaryClose').click();
    await $('#fold').click();await $('#restoreMonitor').click();
    await $('#expandMap').click();await $('#restoreMonitor').click();
    await $('.assets [data-jump]').click();await $('.mast').waitFor();
    await shot('schedule');
    for (const area of ['compare','data','review','overview']) {
      await $('[data-page="'+area+'"]').click();
      await shot(area);
    }
    for(const [width,height] of [[1366,768],[1280,720],[1024,768],[390,844]]){
      await page.setViewportSize({width,height});
      await page.waitForTimeout(220);
      await shot(String(width));
      console.log(width,await $('.monitor').evaluate(el=>el.scrollHeight-el.clientHeight),await $('.mast').evaluate(el=>el.scrollWidth-el.clientWidth));
    }
    await $('.device').first().click();await $('#assetDetail').waitFor();await $('#backAssets').click();
    await $('#lang').click();await shot('mobile-en');
    assert.deepEqual(errors,[]);
    console.log('PASS island controls, plan playback, detail, local assistant and overview');
  } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
