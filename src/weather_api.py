"""Open-Meteo enrichment with local TTL cache and offline fallback."""
from datetime import datetime, timezone
import requests
from .models import WeatherSnapshot, map_weather_code
from .db import get_latest_cached_weather, insert_weather_snapshot

def fetch_historical_hourly_weather(latitude,longitude,start_date,end_date,timeout=12):
    params={'latitude':latitude,'longitude':longitude,'start_date':start_date,'end_date':end_date,'hourly':'temperature_2m,precipitation,weather_code','timezone':'Asia/Karachi'}
    r=requests.get('https://archive-api.open-meteo.com/v1/archive',params=params,timeout=timeout); r.raise_for_status(); j=r.json(); out={}
    h=j.get('hourly',{})
    for i,t in enumerate(h.get('time',[])):
        out[t[:13]]={'temperature_c':h.get('temperature_2m',[None]*len(h['time']))[i],'precipitation_mm':h.get('precipitation',[None]*len(h['time']))[i],'weather_condition':map_weather_code(h.get('weather_code',[None]*len(h['time']))[i]),'source':'open_meteo_archive'}
    return out

def fetch_live_weather(latitude,longitude,db_conn=None,max_cache_age_minutes=180,timeout=8):
    if db_conn:
        row=get_latest_cached_weather(db_conn,latitude,longitude,max_cache_age_minutes)
        if row: return WeatherSnapshot(row['observed_at'],row['weather_condition'],row['temperature_c'],row['precipitation_mm'],row['source'])
    try:
        r=requests.get('https://api.open-meteo.com/v1/forecast',params={'latitude':latitude,'longitude':longitude,'current':'temperature_2m,precipitation,weather_code','timezone':'Asia/Karachi'},timeout=timeout); r.raise_for_status(); cur=r.json().get('current',{}); s=WeatherSnapshot(cur.get('time',datetime.now().isoformat()),map_weather_code(cur.get('weather_code')),cur.get('temperature_2m'),cur.get('precipitation'),'open_meteo_live')
        if db_conn: insert_weather_snapshot(db_conn,s,latitude,longitude); db_conn.commit()
        return s
    except Exception:
        if db_conn:
            row=get_latest_cached_weather(db_conn,latitude,longitude,7*24*60)
            if row: return WeatherSnapshot(row['observed_at'],row['weather_condition'],row['temperature_c'],row['precipitation_mm'],row['source'])
        return WeatherSnapshot(datetime.now(timezone.utc).isoformat(),'unknown',None,None,'open_meteo_live')
