from pathlib import Path
import pandas as pd,json,hashlib
from features import load_observations
ROOT=Path(__file__).resolve().parent
frame=load_observations('15min');cases=[];coverage=[]
for month in [7,8,9]:
 count=0
 for day in pd.date_range(f'2026-{month:02d}-03',f'2026-{month:02d}-28',freq='D',tz='Indian/Mahe'):
  for hours in [24,48]:
   idx=pd.date_range(day+pd.Timedelta(minutes=15),periods=hours*4,freq='15min')
   missing=int(frame.reindex(idx).ghi.isna().sum())
   coverage.append({'start':day.isoformat(),'hours':hours,'missing_ghi_bins':missing})
   if hours==24 and missing==0 and count<2:
    cases.append({'name':f'amitie_{month:02d}_{day.day:02d}','start':day.isoformat(),'hours':24,'selection':'first two complete local-midnight windows per month, coverage only; known holdout regression'});count+=1
(ROOT/'operating_windows.json').write_text(json.dumps(cases,indent=2),encoding='utf-8')
(ROOT/'coverage.json').write_text(json.dumps(coverage,indent=2),encoding='utf-8')
(ROOT/'input_freeze.json').write_text(json.dumps({'cases':cases,'model_sha256':hashlib.sha256((ROOT/'outputs/models.joblib').read_bytes()).hexdigest(),'observation_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'raw').glob('obs_amitie_2026*')},'protocol_sha256':hashlib.sha256((ROOT/'PLAN.md').read_bytes()).hexdigest(),'models_retrained':False},indent=2),encoding='utf-8')
print(json.dumps(cases,indent=2))
