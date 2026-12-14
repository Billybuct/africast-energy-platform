"""One bounded JSON request per process. No network, keys, device commands or training."""
from pathlib import Path
import sys,json,hashlib,math
import numpy as np
import pandas as pd
import joblib
from features import ROOT,load_observations,load_external,build_pairs
from run_energy import forecast_pv
from constraint_model import load_spec,initial_state,fixed_load
from stable_dispatch import stable_solve

def calculate(payload):
 cases={x['name']:x for x in json.loads((ROOT/'operating_windows.json').read_text())}
 candidate=ROOT/'fengyun_cases.json'
 if candidate.exists():cases.update({x['name']:x for x in json.loads(candidate.read_text())})
 case=payload.get('case_id');method=payload.get('method','nwp_corrected');factor=float(payload.get('load_factor',1));soc=float(payload.get('initial_soc',.6))
 if case not in cases or method not in {'smart_persistence','nwp_raw','nwp_corrected','hgb','lightgbm','fengyun_blend'} or not math.isfinite(factor) or not .9<=factor<=1.5 or not math.isfinite(soc) or not .35<=soc<=.9:raise ValueError('Invalid scenario')
 freeze=json.loads((ROOT/'input_freeze.json').read_text())
 if hashlib.sha256((ROOT/'outputs/models.joblib').read_bytes()).hexdigest()!=freeze['model_sha256']:raise ValueError('Model checksum mismatch')
 models=joblib.load(ROOT/'outputs/models.joblib');obs=load_observations();nwp,sat=load_external()
 diagnostics={}
 origin=pd.Timestamp(cases[case]['start']);forecast,missing=forecast_pv(obs,nwp,sat,models,origin,method,diagnostics)
 _,m=build_pairs(obs,nwp,sat,[origin],[1]);idx=pd.date_range(origin,periods=48,freq='h')
 spec=load_spec();spec['simulation_parameters']['battery']['initial_soc']=soc
 state=initial_state(spec);load=fixed_load(idx,spec)*factor
 result=stable_solve(idx,forecast.reshape(48,4).mean(axis=1),load,state,spec)
 common={'input':{'case_id':case,'method':method,'load_factor':factor,'initial_soc':soc},'scope':'historical_reference','origin':origin.isoformat(),'timezone':'Indian/Mahe','feasible':result['feasible'],'quality':result['quality'],'source':{'station':'Amitie, Praslin','latitude':-4.321022,'longitude':55.693361,'weather':'GFS via Open-Meteo','satellite':'EUMETSAT IODC via Open-Meteo','fengyun_used':False,'run_init_time':str(m.init_time.iloc[0]),'run_available_assumed':str(m.available_time_assumed.iloc[0]),'delay_basis':'GFS init+6h; satellite interval end+2h; assumed, not receipt logs','model_sha256':freeze['model_sha256'],'forecast_manifest_sha256':hashlib.sha256((ROOT/'forecast_archive_manifest.json').read_bytes()).hexdigest()},'forecast':{'pv_kwh_48h':float(forecast.sum()*.25),'missing_fallback_hours':missing,'hourly_pv_kw':forecast.reshape(48,4).mean(axis=1).tolist(),'hourly_start':[t.isoformat() for t in idx]},'assumptions':{'pv_dc_kwp':360,'pv_ac_kw':300,'battery_kwh':1100,'diesel_units_kw':[200,200],'fuel_usd_l':1.25,'battery_wear_usd_kwh':.05,'critical_load_kw':60,'facility':'synthetic reference, not measured site assets','terminal_soc':.6}}
 if 'fengyun' in diagnostics:
  common['source']['fengyun_used']=diagnostics['fengyun']['used']
  common['source']['fengyun']=diagnostics['fengyun']
  common['source']['fengyun_code_sha256']={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in ['fengyun_data.py','fengyun_forecast.py','run_energy.py']}
  common['forecast']['experimental']=True
  common['forecast']['candidate_scope']='single_origin_smoke_test_not_validated_skill'
 if not result['feasible']:return common|{'plan':None,'attempts':result['attempts']}
 plan=result['plan'];soc_series=plan.energy_kwh/1100
 rows=[]
 for t,row in plan.iterrows():rows.append({'time':t.isoformat(),'pv_kw':float(forecast.reshape(48,4).mean(axis=1)[len(rows)]),'fixed_load_kw':float(load[len(rows)]),'water_kw':float(row.water_kw),'diesel_kw':float(row.gen0_kw+row.gen1_kw),'charge_kw':float(row.charge_kw),'discharge_kw':float(row.discharge_kw),'soc':float(row.energy_kwh/1100)})
 return common|{'plan':{'cost_usd_48h':result['objective_usd'],'min_soc':float(soc_series.min()),'end_soc':float(soc_series.iloc[-1]),'critical_reserve_hours_at_min_soc':float((soc_series.min()-.2)*1100*.95/60),'mip_gap':result['mip_gap'],'max_constraint_residual':result['max_constraint_residual'],'solver_seconds':result['elapsed_seconds'],'water_kwh':float(plan.water_kw.sum()),'hourly':rows},'attempts':result['attempts']}

if __name__=='__main__':
 try:
  data=sys.stdin.read(4097)
  if len(data)>4096:raise ValueError('Request too large')
  result=calculate(json.loads(data));print(json.dumps(result,allow_nan=False,default=str))
 except Exception:
  print(json.dumps({'error':'Energy calculation unavailable; verify scenario and data coverage'}));sys.exit(2)
