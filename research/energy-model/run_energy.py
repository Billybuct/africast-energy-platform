"""Same legacy dispatch solver and execution constraints; new data/forecast adapter only."""
from pathlib import Path
import copy,hashlib,json,sys,traceback
import numpy as np
import pandas as pd
import joblib
from features import ROOT,load_observations,load_external,build_pairs
from energy_adapter import distribute_hourly,fill_missing

LEGACY=ROOT
from constraint_model import load_spec,initial_state,execute_step,rule_command,water_fixed,fixed_load,audit_trace
from stable_dispatch import stable_solve
from data_model import pv_power,sun

OUT=ROOT/'outputs'
def forecast_pv(obs,nwp,sat,models,origin,method,diagnostics=None):
 x,m=build_pairs(obs,nwp,sat,[origin],list(range(1,49)))
 if len(m)!=48:raise ValueError('not all 48 forecast hours available')
 if method=='smart_persistence':g=m.smart_persistence.to_numpy()
 elif method=='nwp_raw':g=m.nwp_raw.to_numpy()
 elif method in {'nwp_corrected','fengyun_blend'}:g=np.clip(models['nwp_corrected'].predict(m[['nwp_raw']]),0,1500)
 else:g=np.clip(models[method].predict(x)*m['clear'].to_numpy(),0,1500)
 missing=~np.isfinite(g)
 g=fill_missing(g,m['clear'].to_numpy())
 if method=='fengyun_blend':
  from fengyun_data import data_root,load_registry
  from fengyun_forecast import blend_irradiance
  registry=None;failure=None
  try:registry=load_registry(data_root())
  except FileNotFoundError:failure='missing_registry_or_source'
  except (OSError,ValueError,KeyError,TypeError):failure='invalid_registry_or_source'
  g,trace=blend_irradiance(g,m['clear'].to_numpy(),origin,registry)
  if failure:trace['fallback_reason']=failure
  if failure:
   for hour in trace['hourly']:hour['fallback_reason']=failure
  if diagnostics is not None:diagnostics['fengyun']=trace
 ends=pd.date_range(origin+pd.Timedelta(minutes=15),periods=192,freq='15min')
 _,_,clear=sun(ends,-4.321022,55.693361)
 radiation=distribute_hourly(g,clear)
 temp=np.repeat(x[:,18],4);wind=np.repeat(x[:,19],4)
 ac=pv_power(ends,radiation,temp,wind,-4.321022,55.693361)
 return ac,int(missing.sum())

def simulate(case,obs,quarter,nwp,sat,models,method):
 spec=copy.deepcopy(load_spec());start=pd.Timestamp(case['start']);end=start+pd.Timedelta(hours=case['hours'])
 idx=pd.date_range(start,end,freq='15min',inclusive='left');ref=quarter.reindex(idx+pd.Timedelta(minutes=15))
 actual=pv_power(ref.index,ref.ghi.to_numpy(),ref.temperature.to_numpy(),ref.wind.to_numpy(),-4.321022,55.693361)
 if not np.isfinite(actual).all():raise ValueError('reference PV missing')
 state=initial_state(spec);state['evaluation_end']=end.isoformat();rows=[];solves=[];plan=None;fallbacks=0;weather=0
 for k,t in enumerate(idx):
  load=fixed_load(pd.DatetimeIndex([t]),spec)[0]
  if method!='rule' and k%4==0:
   diagnostics={}
   forecast,missing=forecast_pv(obs,nwp,sat,models,t,method,diagnostics);weather+=missing
   horizon=pd.date_range(t,periods=48,freq='h')
   result=stable_solve(horizon,forecast.reshape(48,4).mean(axis=1),fixed_load(horizon,spec),state,spec)
   solves.append({key:v for key,v in result.items() if key!='plan'})
   if diagnostics:solves[-1]['forecast_diagnostics']=diagnostics
   if result['feasible']:
    first=result['plan'].iloc[0];plan=pd.DataFrame([first.copy() for _ in range(4)],index=pd.date_range(t,periods=4,freq='15min'))
    plan['energy_kwh']=state['energy_kwh']+(first['energy_kwh']-state['energy_kwh'])*np.arange(1,5)/4
   else:plan=None;fallbacks+=1
  if method=='rule' or plan is None:
   water=water_fixed(t,state);command=rule_command(t,actual[k],load,water,state,spec,final_window=t>=end-pd.Timedelta(hours=6))
  else:command=plan.loc[t];water=float(command['water_kw'])
  row=execute_step(t,actual[k],load,water,command,state,spec,final=k==len(idx)-1)
  row.update(case=case['name'],method=method);rows.append(row)
 trace=pd.DataFrame(rows);trace.to_csv(OUT/f"energy_trace_{case['name']}_{method}.csv",index=False)
 (OUT/f"energy_solves_{case['name']}_{method}.json").write_text(json.dumps(solves,indent=2,default=str),encoding='utf-8')
 audit=audit_trace(trace,spec)
 assert audit['constraint_violations']==0 and audit['max_balance_error_kw']<1e-5 and audit['max_energy_error_kwh']<1e-5,audit
 return {'case':case['name'],'method':method,'hours':case['hours'],**audit,'solver_count':len(solves),'limited_solves':sum(x.get('quality')!='converged' for x in solves),'max_mip_gap':max([x.get('mip_gap',0) for x in solves] or [0]),'retry_count':sum(len(x.get('attempts',[]))>1 for x in solves),'solver_seconds':sum(x.get('elapsed_seconds',0) for x in solves),'minimum_soc':float(trace.soc.min()),'minimum_critical_reserve_hours':float(((trace.soc.min()-.2)*1100*.95)/60),'plan_fallbacks':fallbacks,'weather_fallback_values':weather,'night_zero_derived_reference_bins':int(ref.night_zero_derived.sum())}

def main():
 obs=load_observations();quarter=load_observations('15min');nwp,sat=load_external();models=joblib.load(OUT/'models.joblib')
 cases=json.loads((ROOT/'operating_windows.json').read_text());results=[];failures=[]
 for case in cases:
  nwp,sat=load_external()
  for method in ['rule','smart_persistence','nwp_corrected','hgb','lightgbm']:
   try:
    result=simulate(case,obs,quarter,nwp,sat,models,method);results.append(result)
    print('RUN',case['name'],method,'cost',round(result['cost_usd'],2),'violations',result['constraint_violations'],flush=True)
   except Exception as e:
    failures.append({'case':case['name'],'method':method,'error':str(e),'traceback':traceback.format_exc()});print('FAIL',failures[-1],flush=True)
   (OUT/'energy_results.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
   (OUT/'energy_failures.json').write_text(json.dumps(failures,indent=2),encoding='utf-8')
 pd.DataFrame(results).to_csv(OUT/'energy_metrics.csv',index=False)
 (OUT/'energy_source_hashes.json').write_text(json.dumps({str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in [ROOT/'constraint_model.py',ROOT/'data_model.py',ROOT/'run_energy.py',ROOT/'energy_adapter.py']},indent=2),encoding='utf-8')
 if failures:raise SystemExit(2)

if __name__=='__main__':main()
