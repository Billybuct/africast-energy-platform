"""15-minute energy scheduling and audited discrete-time execution.

No grid-frequency model, no hardware commands and no measured facility costs.
"""
from pathlib import Path
import itertools,json
import numpy as np
import pandas as pd
from scipy.optimize import milp,Bounds,LinearConstraint
from scipy.sparse import coo_matrix

ROOT=Path(__file__).resolve().parent
DT=.25

def load_spec():
 return json.loads((ROOT/'case_spec.json').read_text(encoding='utf-8'))

def initial_state(spec):
 a=spec['simulation_parameters']
 return {'energy_kwh':a['battery']['initial_soc']*a['battery']['nominal_energy_kwh'],'on':[False,False],'age':[10000,10000],'starts':{},'water_started':{}}

def available(t,spec):
 a=np.ones(2,dtype=int)
 window=spec.get('unavailable_window')
 if window and pd.Timestamp(window[0])<=t<pd.Timestamp(window[1]):a[1]=0
 return a

def fixed_load(idx,spec):
 out=[]
 for t in idx.tz_convert('Indian/Mahe'):
  v=next(b['kw'] for b in spec['simulation_parameters']['fixed_load']['blocks'] if b['start_hour']<=t.hour<b['end_hour_exclusive'])
  if spec.get('evening_multiplier') and 17<=t.hour<21:v*=spec['evening_multiplier']
  out.append(v)
 return np.asarray(out,dtype=float)

def water_fixed(t,state,start_hour=9):
 local=t.tz_convert('Indian/Mahe');key=str(local.date())
 start=pd.Timestamp(state['water_started'].get(key,local.normalize()+pd.Timedelta(hours=start_hour)))
 return 20. if start<=t<start+pd.Timedelta(hours=4) else 0.

def solve_plan(idx,pv,load,state,spec,terminal=True,time_limit=1.5):
 n=len(idx);a=spec['simulation_parameters'];b=a['battery'];g=a['diesel'];cap=b['nominal_energy_kwh']
 dt=(idx[1]-idx[0]).total_seconds()/3600 if n>1 else .25
 step_minutes=int(round(dt*60));up_steps=int(np.ceil(60/step_minutes));down_steps=int(np.ceil(30/step_minutes))
 lb=[];ub=[];cost=[];integ=[]
 def var(length,upper,price=0.,integer=False,lower=0.):
  v=np.arange(len(lb),len(lb)+length);lb.extend(np.broadcast_to(lower,length));ub.extend(np.broadcast_to(upper,length));cost.extend(np.broadcast_to(price,length));integ.extend([int(integer)]*length);return v
 ch=var(n,b['charge_limit_kw']);dis=var(n,b['discharge_limit_kw'],b['wear_cost_usd_per_kwh_discharged']*dt)
 energy=var(n,cap*b['soc_max'],lower=cap*b['planning_soc_min'])
 curtail=var(n,np.maximum(pv,0));direction=var(n,1,integer=True)
 on=[];power=[];start=[];stop=[]
 for unit in range(2):
  on.append(var(n,[available(t,spec)[unit] for t in idx],g['fuel_curve_l_per_hour']['intercept_per_running_unit']*dt*g['fuel_cost_usd_per_l'],True))
  power.append(var(n,g['unit_rated_kw'],g['fuel_curve_l_per_hour']['slope_per_kwh']*dt*g['fuel_cost_usd_per_l']))
  start.append(var(n,1,g['startup_fuel_l_per_event']*g['fuel_cost_usd_per_l'],True));stop.append(var(n,1,integer=True))
 water_terms=[{} for _ in idx];water_constant=np.zeros(n)
 rows=[];cols=[];vals=[];lo=[];hi=[]
 def row(mapping,lower=-np.inf,upper=np.inf):
  r=len(lo)
  for c,v in mapping.items():
   if v:rows.append(r);cols.append(int(c));vals.append(float(v))
  lo.append(float(lower));hi.append(float(upper))
 def eq(mapping,value):row(mapping,value,value)
 begin=idx[0];end=idx[-1]+pd.Timedelta(minutes=step_minutes)
 for day in pd.date_range(begin.normalize(),end.normalize(),freq='D'):
  key=str(day.date());window_end=day+pd.Timedelta(hours=17)
  if key in state['water_started']:
   s=pd.Timestamp(state['water_started'][key]);water_constant += ((idx>=s)&(idx<s+pd.Timedelta(hours=4)))*20
  elif window_end<=end and window_end>begin:
   candidates=pd.date_range(max(begin,day+pd.Timedelta(hours=9)),day+pd.Timedelta(hours=13),freq=f'{step_minutes}min')
   if not len(candidates):return {'feasible':False,'reason':'missed water-task start window'}
   choices=var(len(candidates),1,integer=True);eq({x:1 for x in choices},1)
   for x,s in zip(choices,candidates):
    for t in np.flatnonzero((idx>=s)&(idx<s+pd.Timedelta(hours=4))):water_terms[t][x]=20
  elif window_end>end:
   s=day+pd.Timedelta(hours=9);water_constant += ((idx>=s)&(idx<s+pd.Timedelta(hours=4)))*20
 for t in range(n):
  balance={power[u][t]:1 for u in range(2)};balance.update({dis[t]:1,ch[t]:-1,curtail[t]:-1})
  balance.update({x:-v for x,v in water_terms[t].items()});eq(balance,float(load[t]+water_constant[t]-pv[t]))
  erow={energy[t]:1,ch[t]:-b['charge_efficiency']*dt,dis[t]:dt/b['discharge_efficiency']}
  if t:erow[energy[t-1]]=-1;eq(erow,0)
  else:eq(erow,state['energy_kwh'])
  row({ch[t]:1,direction[t]:-b['charge_limit_kw']},upper=0)
  row({dis[t]:1,direction[t]:b['discharge_limit_kw']},upper=b['discharge_limit_kw'])
 for u in range(2):
  for t in range(n):
   row({power[u][t]:1,on[u][t]:-g['unit_rated_kw']},upper=0)
   row({power[u][t]:-1,on[u][t]:g['unit_rated_kw']*g['unit_min_output_fraction']},upper=0)
   trans={on[u][t]:1,start[u][t]:-1,stop[u][t]:1}
   if t:trans[on[u][t-1]]=-1;eq(trans,0)
   else:eq(trans,int(state['on'][u]))
   row({start[u][t]:1,stop[u][t]:1},upper=1)
   row({**{start[u][k]:1 for k in range(max(0,t-up_steps+1),t+1)},on[u][t]:-1},upper=0)
   row({**{stop[u][k]:1 for k in range(max(0,t-down_steps+1),t+1)},on[u][t]:1},upper=1)
  hold=int(np.ceil(max(0,(4 if state['on'][u] else 2)-state['age'][u])*15/step_minutes))
  for t in range(min(max(hold,0),n)):
   if available(idx[t],spec)[u]:eq({on[u][t]:1},int(state['on'][u]))
  days=np.array([str(t.date()) for t in idx])
  for day in sorted(set(days)):
   used=state['starts'].get(day,[0,0])[u]
   row({start[u][t]:1 for t in np.flatnonzero(days==day)},upper=g['maximum_starts_per_unit_per_day']-used)
 if terminal:eq({energy[-1]:1},cap*b['terminal_soc_min'])
 if state.get('evaluation_end'):
  for t in np.flatnonzero(idx+pd.Timedelta(minutes=step_minutes)==pd.Timestamp(state['evaluation_end'])):eq({energy[t]:1},cap*b['terminal_soc_min'])
 matrix=coo_matrix((vals,(rows,cols)),shape=(len(lo),len(lb))).tocsc()
 result=milp(np.asarray(cost),integrality=np.asarray(integ),bounds=Bounds(lb,ub),constraints=LinearConstraint(matrix,lo,hi),options={'time_limit':time_limit,'mip_rel_gap':.02})
 if result.x is None:return {'feasible':False,'reason':str(result.message),'solver_status':int(result.status)}
 x=result.x;v=matrix@x
 residual=max(float(np.maximum(np.asarray(lo)-v,0).max()),float(np.maximum(v-np.asarray(hi),0).max()),float(np.maximum(np.asarray(lb)-x,0).max()),float(np.maximum(x-np.asarray(ub),0).max()),float(np.abs(x[np.asarray(integ)==1]-np.round(x[np.asarray(integ)==1])).max()))
 if residual>1e-4:return {'feasible':False,'reason':'constraint residual','max_constraint_residual':residual}
 water=water_constant+np.array([sum(x[k]*z for k,z in r.items()) for r in water_terms])
 plan=pd.DataFrame({'charge_kw':x[ch],'discharge_kw':x[dis],'energy_kwh':x[energy],'curtail_kw':x[curtail],'water_kw':water,'on0':np.round(x[on[0]]),'on1':np.round(x[on[1]]),'gen0_kw':x[power[0]],'gen1_kw':x[power[1]]},index=idx)
 return {'feasible':True,'plan':plan,'objective_usd':float(result.fun),'solver_status':int(result.status),'mip_gap':float(result.mip_gap),'max_constraint_residual':residual,'solver_message':str(result.message)}

def execute_step(t,pv,load,water,planned,state,spec,final=False):
 """Common realized-interval recourse, obeying commitment and energy limits."""
 a=spec['simulation_parameters'];b=a['battery'];g=a['diesel'];cap=b['nominal_energy_kwh'];E=state['energy_kwh']
 emin=cap*(b['terminal_soc_min'] if final else b['planning_soc_min']);emax=cap*(b['terminal_soc_min'] if final else b['soc_max']);day=str(t.date());avail=available(t,spec)
 maxdis=min(b['discharge_limit_kw'],max(0,(E-emin)*b['discharge_efficiency']/DT))
 maxch=min(b['charge_limit_kw'],max(0,(emax-E)/(b['charge_efficiency']*DT)))
 mandatory_ch=max(0,(emin-E)/(b['charge_efficiency']*DT))
 target=float(planned['energy_kwh']);delta=target-E
 desired=load+water-pv+(delta/(b['charge_efficiency']*DT) if delta>=0 else delta*b['discharge_efficiency']/DT)
 candidates=[]
 for mask in itertools.product([0,1],repeat=2):
  ok=True;newstarts=[]
  for u in range(2):
   start=mask[u] and not state['on'][u];newstarts.append(int(start))
   if mask[u]>avail[u]:ok=False
   if bool(mask[u])!=state['on'][u] and avail[u] and state['age'][u]<(4 if state['on'][u] else 2):ok=False
   if start and state['starts'].get(day,[0,0])[u]>=4:ok=False
  if not ok:continue
  n=sum(mask);low=max(n*60.,load+water-pv-maxdis,load+water-pv+mandatory_ch if mandatory_ch else -np.inf)
  high=min(n*200.,load+water+maxch)
  if low>high+1e-7:continue
  pg=float(np.clip(desired,low,high));net=pv+pg-load-water
  ch=min(maxch,max(0,net));dis=max(0,-net);curtail=max(0,net-ch)
  if curtail>pv+1e-6:continue
  Enew=E+ch*b['charge_efficiency']*DT-dis/b['discharge_efficiency']*DT
  fuel=n*12*DT+.24*pg*DT+sum(newstarts)*2
  cost=fuel*1.25+dis*DT*.05
  penalty=10000*sum(int(mask[u])!=int(round(planned[f'on{u}'])) for u in range(2))+.001*abs(Enew-target)+cost
  candidates.append((penalty,mask,pg,ch,dis,curtail,Enew,fuel,cost,newstarts))
 if not candidates:raise RuntimeError(f'No feasible realized dispatch at {t}; E={E}, pv={pv}, load={load+water}')
 _,mask,pg,ch,dis,curtail,Enew,fuel,cost,starts=min(candidates,key=lambda x:x[0])
 per=[60.*v for v in mask];remaining=pg-sum(per)
 for u in range(2):
  extra=min(140.*mask[u],remaining);per[u]+=extra;remaining-=extra
  old=state['on'][u];state['on'][u]=bool(mask[u]);state['age'][u]=state['age'][u]+1 if old==bool(mask[u]) else 1
 state['starts'].setdefault(day,[0,0])
 for u in range(2):state['starts'][day][u]+=starts[u]
 if water>1 and day not in state['water_started']:state['water_started'][day]=t.isoformat()
 state['energy_kwh']=Enew
 return {'time':t.isoformat(),'pv_kw':float(pv),'fixed_load_kw':float(load),'water_kw':float(water),'gen0_kw':per[0],'gen1_kw':per[1],'on0':mask[0],'on1':mask[1],'start0':starts[0],'start1':starts[1],'charge_kw':ch,'discharge_kw':dis,'curtail_kw':curtail,'energy_before_kwh':E,'energy_kwh':Enew,'soc':Enew/cap,'fuel_l':fuel,'cost_usd':cost,'recourse_commitment_change':sum(mask[u]!=int(round(planned[f'on{u}'])) for u in range(2)),'available0':int(avail[0]),'available1':int(avail[1]),'unserved_kwh':0.}

def rule_command(t,pv,load,water,state,spec,final_window=False):
 b=spec['simulation_parameters']['battery'];E=state['energy_kwh'];cap=b['nominal_energy_kwh'];floor=b['planning_soc_min']*cap
 E_if_off=E+(max(0,pv-load-water)*b['charge_efficiency']-max(0,load+water-pv)/b['discharge_efficiency'])*DT
 need=E_if_off<floor+1e-6 or (any(state['on']) and E<.6*cap-1e-6) or (final_window and E_if_off<.6*cap)
 mask=[0,0]
 if need:
  order=sorted(range(2),key=lambda u:(not state['on'][u],u))
  unit=next((u for u in order if available(t,spec)[u]),None)
  if unit is not None:mask[unit]=1
 target=min(.6*cap,E+80*b['charge_efficiency']*DT) if need else max(floor,min(cap*.9,E_if_off))
 return {'energy_kwh':target,'on0':mask[0],'on1':mask[1]}

def audit_trace(trace,spec):
 a=spec['simulation_parameters'];b=a['battery'];g=a['diesel'];cap=b['nominal_energy_kwh'];x=trace
 balance=x.pv_kw+x.gen0_kw+x.gen1_kw+x.discharge_kw-x.charge_kw-x.curtail_kw-x.fixed_load_kw-x.water_kw
 er=x.energy_kwh-x.energy_before_kwh-x.charge_kw*b['charge_efficiency']*DT+x.discharge_kw/b['discharge_efficiency']*DT
 violations=0;min_updown=0;start_excess=0;water_incomplete=0
 for u in range(2):
  on=x[f'on{u}'].to_numpy();power=x[f'gen{u}_kw'].to_numpy();av=x[f'available{u}'].to_numpy()
  violations+=int(((power<-1e-6)|(power>200*on+1e-5)|(power<60*on-1e-5)|(on>av)).sum())
  age=10000;previous=0
  for k,v in enumerate(on):
   if v!=previous:
    if av[k] and age<(4 if previous else 2):min_updown+=1
    age=1
   else:age+=1
   previous=v
  dates=pd.to_datetime(x.time).dt.date
  start_excess+=int((x[f'start{u}'].groupby(dates).sum()>4).sum())
 dates=pd.to_datetime(x.time).dt.date
 for day,group in x.groupby(dates):
  if len(group)==96 and abs(group.water_kw.sum()*DT-80)>1e-5:water_incomplete+=1
  t=pd.DatetimeIndex(pd.to_datetime(group.time));active=group.water_kw.to_numpy()>1
  if active.any() and ((t.hour[active]<9)|(t.hour[active]>=17)).any():violations+=1
  if active.any():
   positions=np.flatnonzero(active)
   if len(positions)!=16 or (np.diff(positions)!=1).any():violations+=1
 simultaneous=int(((x.charge_kw>1e-6)&(x.discharge_kw>1e-6)).sum())
 violations+=int(((x.soc<b['planning_soc_min']-1e-6)|(x.soc>b['soc_max']+1e-6)|(x.charge_kw>b['charge_limit_kw']+1e-5)|(x.discharge_kw>b['discharge_limit_kw']+1e-5)|(x.curtail_kw>x.pv_kw+1e-5)).sum())
 terminal=float(x.soc.iloc[-1])
 violations+=min_updown+start_excess+water_incomplete+simultaneous+int(abs(terminal-b['terminal_soc_min'])>1e-6)
 return {'max_balance_error_kw':float(abs(balance).max()),'max_energy_error_kwh':float(abs(er).max()),'constraint_violations':violations,'min_up_down_violations':min_updown,'start_limit_violations':start_excess,'water_incomplete_days':water_incomplete,'simultaneous_charge_discharge_steps':simultaneous,'terminal_soc':terminal,'fuel_l':float(x.fuel_l.sum()),'cost_usd':float(x.cost_usd.sum()),'starts':int(x.start0.sum()+x.start1.sum()),'curtail_kwh':float(x.curtail_kw.sum()*DT),'battery_discharge_kwh':float(x.discharge_kw.sum()*DT),'unserved_kwh':float(x.unserved_kwh.sum()),'recourse_changes':int(x.recourse_commitment_change.sum())}
