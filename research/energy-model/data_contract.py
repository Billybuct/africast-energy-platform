"""Explicit meteorological time contracts, with no fabricated availability logs."""
import numpy as np
import pandas as pd

def utc(value):
 t=pd.Timestamp(value)
 return t.tz_localize('UTC') if t.tzinfo is None else t.tz_convert('UTC')

def normalize_run(document,init_time,retrieved_at,delay_hours=6):
 h=document['hourly'];n=len(h['time'])
 if any(len(v)!=n for v in h.values()):raise ValueError('misaligned hourly arrays')
 frame=pd.DataFrame(h).rename(columns={'time':'valid_time'})
 frame['valid_time']=pd.to_datetime(frame.valid_time,utc=True)
 frame['init_time']=utc(init_time)
 frame['available_time_assumed']=utc(init_time)+pd.Timedelta(hours=delay_hours)
 frame['retrieved_at']=utc(retrieved_at)
 frame['availability_basis']='assumed_delay_not_historical_log'
 frame['lead_hours']=(frame.valid_time-frame.init_time).dt.total_seconds()/3600
 frame['interval_minutes']=60
 return frame

def select_run(frame,origin):
 eligible=frame.loc[frame.available_time_assumed<=utc(origin)]
 if eligible.empty:return None
 return eligible.loc[eligible.init_time==eligible.init_time.max()].copy()

def summarize_observations(frame):
 t=pd.to_datetime(frame.timestamp,utc=True)
 col=next(c for c in frame if c.startswith('GHI_'))
 g=pd.to_numeric(frame[col],errors='coerce');ok=g.between(0,1500)
 unique=pd.DatetimeIndex(t).unique().sort_values()
 expected=int((unique[-1]-unique[0]).total_seconds()/60)+1
 return {'rows':len(frame),'first':t.min().isoformat(),'last':t.max().isoformat(),
  'duplicate_timestamps':int(t.duplicated().sum()),'missing_timeline_minutes':expected-len(unique),
  'valid_ghi_rows':int(ok.sum()),'invalid_or_missing_ghi_fraction':float(1-ok.mean()),
  'valid_ghi_first':t[ok].min().isoformat() if ok.any() else None,
  'valid_ghi_last':t[ok].max().isoformat() if ok.any() else None,
  'ghi_column':col}
