import numpy as np

def fill_missing(forecast,clear):
 # pandas 3 may expose read-only NumPy arrays; preserve source data and fill functionally.
 return np.where(np.isfinite(forecast),forecast,np.asarray(clear)*.5)

def distribute_hourly(hourly,quarter_clear):
 h=np.asarray(hourly,dtype=float);c=np.asarray(quarter_clear,dtype=float)
 if len(c)!=4*len(h) or not np.isfinite(h).all() or not np.isfinite(c).all():raise ValueError('invalid hourly radiation or solar shape')
 sums=c.reshape(-1,4).sum(axis=1)
 weights=np.divide(c.reshape(-1,4),sums[:,None],out=np.zeros((len(h),4)),where=sums[:,None]>0)
 return (h[:,None]*4*weights).ravel()
