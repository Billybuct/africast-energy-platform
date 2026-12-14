from pathlib import Path
import hashlib,json
import numpy as np
import pandas as pd
import pvlib

ROOT=Path(__file__).resolve().parent
DATA=ROOT.parent/'塞舌尔能源_数据核验_20261102'
SITES={'anse':(-4.710958,55.484732),'amitie':(-4.321022,55.693361)}
FILES={'jan':'ios_anse_2025_01','jul':'ios_anse_2025_07','amitie':'ios_amitie_2026_09_complete'}

def sun(times,lat,lon):
 center=times-pd.Timedelta(minutes=7.5)
 pos=pvlib.solarposition.get_solarposition(center,lat,lon)
 clear=pvlib.clearsky.haurwitz(pos['apparent_zenith'])['ghi'].to_numpy()
 return pos['apparent_zenith'].to_numpy(),pos['azimuth'].to_numpy(),clear

def pv_power(times,ghi,temperature,wind,lat,lon):
 """Observation-driven reference AC kW, not measured facility output."""
 z,az,_=sun(times,lat,lon)
 ghi=np.asarray(ghi,dtype=float); daytime=z<90
 safe=np.where(daytime,np.nan_to_num(ghi,nan=0),0)
 erbs=pvlib.irradiance.erbs(safe,z,times.dayofyear)
 poa=pvlib.irradiance.get_total_irradiance(10,0,z,az,np.asarray(erbs['dni']),safe,np.asarray(erbs['dhi']),albedo=.2,model='isotropic')['poa_global']
 poa=np.clip(np.asarray(poa),0,2000)
 module=pvlib.temperature.faiman(poa,np.nan_to_num(temperature,nan=25.),np.nan_to_num(wind,nan=1.))
 dc=pvlib.pvsystem.pvwatts_dc(poa,np.asarray(module)+3,360.,-.004)*(1-.14)
 ac=np.clip(np.asarray(dc)*.96,0,300)
 ac=np.where(daytime & ~np.isfinite(ghi),np.nan,ac)
 return ac

def prepare_observations():
 quality={q['name']:q for q in json.loads((DATA/'sample_quality.json').read_text(encoding='utf-8'))}
 frames={};records=[]
 for label,name in FILES.items():
  path=DATA/'samples'/(name+'.csv');raw=path.read_bytes()
  assert hashlib.sha256(raw).hexdigest()==quality[name]['sha256']
  d=pd.read_csv(path);d.index=pd.to_datetime(d.pop('timestamp'),utc=True)
  cols={k:next(c for c in d if c.startswith(prefix)) for k,prefix in [('ghi','GHI_'),('temperature','TA_'),('wind','WS_')]}
  a=d[list(cols.values())].rename(columns={v:k for k,v in cols.items()})
  a['ghi']=a['ghi'].where(a['ghi'].between(0,1500))
  a['temperature']=a['temperature'].where(a['temperature'].between(-10,60))
  a['wind']=a['wind'].where(a['wind'].between(0,60))
  r=a.resample('15min',closed='left',label='right').mean()
  count=a.resample('15min',closed='left',label='right').count()
  r=r.where(count>=12)
  lat,lon=SITES['amitie' if label=='amitie' else 'anse']
  # Add future solar geometry only; future meteorology stays missing.
  full=pd.date_range(r.index[0],r.index[-1]+pd.Timedelta(hours=48),freq='15min')
  r=r.reindex(full);z,az,clear=sun(r.index,lat,lon)
  r['zenith']=z;r['azimuth']=az;r['clear']=clear
  r.loc[(z>=90)&r.ghi.notna(),'ghi']=0.
  r['pv_kw']=pv_power(r.index,r.ghi.to_numpy(),r.temperature.to_numpy(),r.wind.to_numpy(),lat,lon)
  r.attrs.update(lat=lat,lon=lon,original_end=str(count.index[-1]),source=name)
  frames[label]=r
  records.append({'label':label,'source':str(path),'sha256':hashlib.sha256(raw).hexdigest(),'raw_rows':len(d),'observed_bins':len(count),'ghi_valid_bins':int(r.ghi.notna().sum()),'daylight_valid_bins':int(((r['clear']>50)&r.ghi.notna()).sum())})
 (ROOT/'outputs').mkdir(exist_ok=True)
 (ROOT/'outputs'/'data_manifest.json').write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf-8')
 return frames
