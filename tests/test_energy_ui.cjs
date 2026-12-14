const assert=require('node:assert/strict');
module.exports=async()=>{
 const ui=require('../frontend/static/energy.js');
 assert.deepEqual(ui.scenario('amitie_07_04','hgb','1.2','65'),{case_id:'amitie_07_04',method:'hgb',load_factor:1.2,initial_soc:.65});
 for(const v of ['NaN','Infinity','2','0.8']) assert.throws(()=>ui.scenario('amitie_07_04','hgb',v,'60'));
 assert.equal(ui.modeText('fallback','en'),'Local fallback');
 assert.equal(ui.modeText('llm_tools','zh'),'个人大模型 · 工具解释');
 assert.equal(ui.isCurrentReply('a','b',1,1),false);
 assert.equal(ui.isCurrentReply('a','a',1,2),false);
 assert.equal(ui.isCurrentReply('a','a',2,2),true);
 return 'Energy UI: numeric input, modes and stale-response isolation passed';
};
if(require.main===module)module.exports().then(console.log).catch(e=>{console.error(e);process.exitCode=1});
