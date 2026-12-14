// Synthetic frontend test data only. Never used by the application/runtime.
const methods = ['smart_persistence','nwp_raw','nwp_corrected','hgb','lightgbm'];
function record(index=0, overrides={}) {
  const hourly=Array.from({length:48},(_,i)=>({time:new Date(Date.UTC(2026,6,4,i)).toISOString().slice(0,19)+'+04:00',pv_kw:Math.max(0,Math.sin((i%24-6)*Math.PI/12)*180)+index,fixed_load_kw:60,water_kw:i%24<4?20:0,diesel_kw:20+index*5,charge_kw:i%24>10&&i%24<16?15:0,discharge_kw:i%24<6?10:0,soc:.6-.15*Math.sin(i*Math.PI/24)}));
  return {id:`00000000-0000-4000-8000-${String(index+1).padStart(12,'0')}`,input_hash:'test-input-'+index,created_at:'2026-11-03T10:00:00Z',reviews:[],selection:null,packet:{input:{case_id:'amitie_07_04',method:methods[index%5],load_factor:1,initial_soc:.6},scope:'historical_reference',origin:hourly[0].time,timezone:'Indian/Mahe',feasible:true,quality:index===1?'limited':'converged',source:{model_sha256:'test-model',weather:'TEST GFS',run_init_time:'2026-07-03T12:00:00Z',run_available_assumed:'2026-07-03T18:00:00Z'},forecast:{pv_kwh_48h:2000,missing_fallback_hours:0},assumptions:{pv_dc_kwp:360,pv_ac_kw:300,battery_kwh:1100,diesel_units_kw:[200,200],fuel_usd_l:1.25,battery_wear_usd_kwh:.05,critical_load_kw:60,facility:'synthetic reference, not measured site assets',terminal_soc:.6},plan:{cost_usd_48h:600+index*50,min_soc:.45,end_soc:hourly.at(-1).soc,critical_reserve_hours_at_min_soc:4+index,mip_gap:index===1?.08:.01,max_constraint_residual:0,water_kwh:160,hourly}},...overrides};
}
const status={available:true,cases:[{name:'amitie_07_04',start:'2026-07-04T00:00:00+04:00'}]};
const clone=value=>JSON.parse(JSON.stringify(value));
module.exports={record,methods,status,clone};
