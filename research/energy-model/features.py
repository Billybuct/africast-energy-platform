"""Causal hourly features; NWP and satellite retrieval times stay separate."""
from pathlib import Path
import json
import numpy as np
import pandas as pd
import pvlib
from data_contract import normalize_run,select_run

ROOT=Path(__file__).resolve().parent
NAMES=['kt_now','kt_1h','kt_3h','kt_same_solar_hour','ghi_now','ghi_1h','ghi_3h','ghi_same_solar_hour','temperature_now','wind_now','target_clear','target_zenith','target_hour_sin','target_hour_cos','lead_hours','nwp_ghi','nwp_diffuse','nwp_cloud','nwp_temperature','nwp_wind','run_age_hours','sat_latest_ghi','sat_age_hours','sat_delta_1h','sat_missing']

def load_observations(freq='h'):
 chunks=[]
 for f in sorted((ROOT/'raw').glob('obs_amitie_2026-*.body')):
  d=pd.read_csv(f);d.index=pd.to_datetime(d.pop('timestamp'),utc=True)
  columns={k:next(c for c in d if c.startswith(prefix)) for k,prefix in [('ghi','GHI_'),('temperature','TA_'),('wind','WS_')]}
  chunks.append(d[list(columns.values())].rename(columns={v:k for k,v in columns.items()}))
 raw=pd.concat(chunks).sort_index()
 if raw.index.has_duplicates:raise ValueError('duplicate observations across months')
 raw.ghi=raw.ghi.where(raw.ghi.between(0,1500));raw.temperature=raw.temperature.where(raw.temperature.between(-10,60));raw.wind=raw.wind.where(raw.wind.between(0,60))
 n=int(pd.Timedelta(freq if freq!='h' else '1h').total_seconds()/60)
 result=raw.resample(freq,closed='left',label='right').mean().where(raw.resample(freq,closed='left',label='right').count()>=int(np.ceil(n*.8)))
 full=pd.date_range(result.index[0],result.index[-1]+pd.Timedelta(hours=96),freq=freq)
 result=result.reindex(full)
 pos=pvlib.solarposition.get_solarposition(full-pd.Timedelta(minutes=n/2),-4.321022,55.693361)
 # Solar position is computed at the midpoint, while rows are labelled at interval end.
 # Assign positional arrays; pandas index alignment here would silently produce all NaNs.
 result['zenith']=pos.apparent_zenith.to_numpy();result['clear']=pvlib.clearsky.haurwitz(pos.apparent_zenith).ghi.to_numpy()
 # Astronomical night has zero solar production; mark separately from observed sensor coverage.
 result['night_zero_derived']=result.ghi.isna()&(result.zenith>=90)
 result.loc[result.zenith>=90,'ghi']=0.
 return result

def load_external():
 manifest=json.loads((ROOT/'forecast_archive_manifest.json').read_text(encoding='utf-8'))
 forecasts=[];sat=[]
 for r in manifest:
  if r.get('status')!=200:continue
  d=json.loads((ROOT/r['file']).read_text())
  if r['name'].startswith('gfs_amitie_'):
   from urllib.parse import parse_qs,urlsplit
   init=parse_qs(urlsplit(r['url']).query)['run'][0]
   forecasts.append(normalize_run(d,init,r['retrieved_at_utc']))
  elif r['name'].startswith('sat_iodc_amitie_'):
   sat.append(pd.Series(d['hourly']['shortwave_radiation'],index=pd.to_datetime(d['hourly']['time'],utc=True),dtype=float))
 return pd.concat(forecasts,ignore_index=True),pd.concat(sat).sort_index()

def build_pairs(obs,nwp,sat,origins,leads):
 features=[];meta=[]
 # Cache cycle tables for this batch; latest permitted cycle is still chosen for each origin.
 tables={t:g.set_index('valid_time') for t,g in nwp.groupby('init_time')}
 availability=nwp.groupby('init_time').available_time_assumed.first()
 for origin in origins:
  origin=pd.Timestamp(origin)
  eligible=availability.loc[availability<=origin]
  if eligible.empty or origin not in obs.index:continue
  init=eligible.index.max();run=tables[init]
  available_sat=sat.loc[sat.index<=origin-pd.Timedelta(hours=2)].dropna()
  # Never treat a long outage as a fresh cloud measurement.
  st=available_sat.index[-1] if len(available_sat) else None
  sage=(origin-st).total_seconds()/3600 if st is not None else np.nan
  sv=float(available_sat.iloc[-1]) if st is not None and sage<=5 else np.nan
  delta=sv-float(sat.get(st-pd.Timedelta(hours=1),np.nan)) if np.isfinite(sv) else np.nan
  for lead in leads:
   target=origin+pd.Timedelta(hours=int(lead))
   if target not in obs.index or target not in run.index:continue
   history=target-pd.Timedelta(days=int(np.ceil(lead/24)))
   def value(col,t):return float(obs.at[t,col]) if t in obs.index else np.nan
   def kt(t):return np.clip(value('ghi',t)/max(value('clear',t),50),0,2)
   row=run.loc[target]
   local=target.tz_convert('Indian/Mahe');angle=(local.hour+local.minute/60)*np.pi/12
   x=[kt(origin),kt(origin-pd.Timedelta(hours=1)),kt(origin-pd.Timedelta(hours=3)),kt(history),value('ghi',origin),value('ghi',origin-pd.Timedelta(hours=1)),value('ghi',origin-pd.Timedelta(hours=3)),value('ghi',history),value('temperature',origin),value('wind',origin),value('clear',target),value('zenith',target),np.sin(angle),np.cos(angle),lead]
   x += [row.get(k,np.nan) for k in ['shortwave_radiation','diffuse_radiation','cloud_cover','temperature_2m','wind_speed_10m']]
   x += [(origin-init).total_seconds()/3600,sv,sage if np.isfinite(sv) else np.nan,delta,float(not np.isfinite(sv))]
   smart=(kt(origin) if value('clear',origin)>50 else kt(history))*value('clear',target)
   features.append(x);meta.append({'origin':origin,'valid_time':target,'lead_hours':lead,'actual_ghi':value('ghi',target),'clear':value('clear',target),'smart_persistence':np.clip(smart,0,1500),'nwp_raw':row['shortwave_radiation'],'init_time':init,'available_time_assumed':eligible.loc[init]})
 return np.asarray(features,dtype=float).reshape(-1,len(NAMES)),pd.DataFrame(meta)
