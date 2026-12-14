"""Bounded quality-aware solve policy; physical constraints are unchanged."""
import math,time
from constraint_model import solve_plan

def stable_solve(idx,pv,load,state,spec,solver=solve_plan,budgets=(1.5,5.),target_gap=.02):
 attempts=[];best=None;start=time.monotonic()
 for seconds in budgets:
  result=solver(idx,pv,load,state,spec,time_limit=seconds)
  feasible=bool(result.get('feasible')) and math.isfinite(result.get('objective_usd',float('nan'))) and math.isfinite(result.get('mip_gap',float('nan')))
  attempts.append({k:v for k,v in result.items() if k!='plan'}|{'budget_seconds':seconds,'elapsed_seconds':time.monotonic()-start,'accepted_feasible':feasible})
  if feasible and (best is None or result['objective_usd']<best['objective_usd']):best=result
  if best is not None and best['mip_gap']<=target_gap+1e-9:break
 if best is None:return {'feasible':False,'quality':'failed','reason':'No audited feasible plan','attempts':attempts,'elapsed_seconds':time.monotonic()-start}
 return {**best,'quality':'converged' if best['mip_gap']<=target_gap+1e-9 else 'limited','attempts':attempts,'elapsed_seconds':time.monotonic()-start,'target_gap':target_gap}
