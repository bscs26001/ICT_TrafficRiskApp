"""Flexible CSV/XLSX ingestion and deterministic demo data generation."""
import argparse, re
from datetime import datetime
from pathlib import Path
import pandas as pd
from .db import init_db, insert_accident, upsert_regional_context
from .models import AccidentRecord, RegionalContext, derive_lighting

ROOT=Path(__file__).resolve().parents[1]
DEFAULT_LAT,DEFAULT_LON=33.5651,73.0169
ALIASES={'road_name':['road','street','location','corridor','route'],'road_class':['road class','road type','highway'],'junction_type':['junction','intersection'],'category':['accident type','category','nature'],'severity':['severity','injury','fatality'],'date':['timestamp','occurred at','datetime','date'],'time':['time'],'latitude':['latitude','lat'],'longitude':['longitude','lon','lng'],'lighting':['lighting','light condition','light'],'weather':['weather','weather condition']}
def _norm(x): return re.sub(r'[^a-z0-9]+','',str(x).lower())
def infer_columns(columns):
    result={}; normalized={_norm(c):c for c in columns}
    for key,opts in ALIASES.items():
        for opt in opts:
            match=next((c for n,c in normalized.items() if _norm(opt) in n or n in _norm(opt)),None)
            if match: result[key]=match; break
    return result
def canonical_type(value):
    s=str(value).lower()
    if any(x in s for x in ('pedestrian','pedestr','walker')): return 'pedestrian'
    if any(x in s for x in ('single','overturn','rollover','fall')): return 'single_vehicle'
    if any(x in s for x in ('collision','crash','vehicle','motor')): return 'vehicle_collision'
    return 'other'

def _clean(value):
    if value is None or pd.isna(value): return ''
    value=str(value).strip()
    return '' if value.lower() in ('nan','none','null','na','n/a') else value

def _rta_time_hour(value):
    """Convert Rescue 1122 six-hour bins to their midpoint hour."""
    s=_clean(value)
    match=re.fullmatch(r'(\d{1,2})\s*(?:to|[-–])\s*(\d{1,2})',s,re.I)
    if match:
        start,end=map(int,match.groups())
        if 0 <= start <= 23 and 1 <= end <= 24 and end > start:
            return int((start+end)/2) % 24
    try:
        return pd.to_datetime(s).hour
    except Exception:
        return 12

def _rta_weather(value):
    s=_clean(value).lower()
    if s in ('sunny','clear','fair'): return 'clear'
    if s in ('rain','rainy','showers'): return 'rain'
    if s in ('fog','foggy','mist'): return 'fog'
    if s in ('wind','windy'): return 'wind'
    if s in ('dust','dusty','haze','dust haze'): return 'dust_haze'
    if s in ('overcast','cloudy'): return 'other'
    return 'unknown'

def _ingest_rawalpindi_rta(df,conn,source_dataset='rawalpindi_rescue1122'):
    """Import the supplied Rescue 1122 schema, preserving every source row.

    EcNumber is not globally unique in this file (it recurs on other dates),
    and there is no road/location or coordinate field. Therefore source rows
    are retained with row-based IDs; no unsupported incident merge is made.
    """
    cols={_norm(c):c for c in df.columns}
    required=('ecnumber','year','month','date','time')
    missing=[k for k in required if k not in cols]
    if missing: raise ValueError(f'RTA.csv is missing required columns: {missing}')
    def cell(row,key):
        col=cols.get(_norm(key)); return _clean(row[col]) if col else ''
    road_name='Rawalpindi RTA records (road location unavailable)'
    imported=0
    for row_number,(_,row) in enumerate(df.iterrows(),start=1):
        try:
            year=int(float(cell(row,'Year'))); month=int(float(cell(row,'Month'))); day=int(float(cell(row,'Date')))
            hour=_rta_time_hour(cell(row,'Time'))
            dt=datetime(year,month,day,hour)
        except (TypeError,ValueError,OverflowError):
            continue
        light_raw=cell(row,'Light').lower()
        light={'day':'daylight','daylight':'daylight','night':'dark','dark':'dark','dusk':'dusk_dawn','dawn':'dusk_dawn'}.get(light_raw,'unknown')
        weather=_rta_weather(cell(row,'Weather'))
        injury=cell(row,'InjuryType') or None
        patient_status=cell(row,'PatientStatus') or None
        accident_class=cell(row,'ACCLASS') or None
        cause=cell(row,'Cause') or None
        ec=cell(row,'EcNumber') or None
        record=AccidentRecord(
            road_name=road_name, occurred_at=dt, accident_type='other',
            road_class='unknown', junction_type='unknown',
            severity=injury or accident_class or 'unknown', lighting=light,
            lighting_source='dataset', weather_condition=weather,
            weather_source='dataset', latitude=None, longitude=None,
            source_dataset=source_dataset, is_proxy=0,
            source_record_id=f'{source_dataset}:row:{row_number:06d}',
            ec_number=ec, data_grain='source_record', accident_class=accident_class,
            injury_type=injury, patient_status=patient_status, cause=cause)
        imported += int(insert_accident(conn,record)>0)
    conn.commit()
    return imported

def ingest_file(path,conn,source_dataset='rawalpindi_dataverse',is_proxy=0):
    p=Path(path); df=pd.read_excel(p) if p.suffix.lower() in ('.xlsx','.xls') else pd.read_csv(p); m=infer_columns(df.columns); count=0
    normalized={_norm(c) for c in df.columns}
    if {'ecnumber','year','month','date','time'}.issubset(normalized):
        return _ingest_rawalpindi_rta(df,conn,source_dataset='rawalpindi_rescue1122')
    for _,row in df.iterrows():
        date=row.get(m.get('date')) if m.get('date') else None
        if pd.isna(date): continue
        try: dt=pd.to_datetime(date,dayfirst=True).to_pydatetime()
        except Exception: continue
        if m.get('time') and not pd.isna(row.get(m['time'])):
            try: dt=pd.to_datetime(f'{dt.date()} {row[m["time"]]}',dayfirst=True).to_pydatetime()
            except Exception: pass
        val=lambda k,default: row.get(m[k],default) if m.get(k) else default
        lat=pd.to_numeric(val('latitude',DEFAULT_LAT),errors='coerce'); lon=pd.to_numeric(val('longitude',DEFAULT_LON),errors='coerce')
        lat=DEFAULT_LAT if pd.isna(lat) else lat; lon=DEFAULT_LON if pd.isna(lon) else lon
        raw=val('category','other'); light=str(val('lighting','unknown')).lower(); light=light if light in ('daylight','dusk_dawn','dark') else derive_lighting(dt,latitude=lat,longitude=lon)
        weather=str(val('weather','unknown')).lower(); weather=weather if weather in ('clear','rain','fog','wind','dust_haze','other') else 'unknown'
        a=AccidentRecord(str(val('road_name','Rawalpindi corridor')),dt,canonical_type(raw),str(val('road_class','unknown')),str(val('junction_type','unknown')),str(val('severity','unknown')),light,'dataset' if light!='unknown' else 'derived_sun',weather,'dataset',float(lat),float(lon),source_dataset,is_proxy)
        count += int(insert_accident(conn,a)>0)
    conn.commit(); return count
def seed_demo(conn):
    import random
    from datetime import datetime,timedelta
    rng=random.Random(2025); roads=['Murree Road','Airport Road','Peshawar Road','Adiala Road','Saddar corridor']; kinds=['vehicle_collision','vehicle_collision','pedestrian','single_vehicle','other']; now=datetime(2023,7,1); n=0
    for i in range(180):
        dt=now-timedelta(days=rng.randrange(1250),hours=rng.randrange(24)); road=roads[i%len(roads)]; light=derive_lighting(dt,latitude=DEFAULT_LAT,longitude=DEFAULT_LON)
        a=AccidentRecord(road,dt,rng.choice(kinds),rng.choice(['arterial','collector','unknown']),rng.choice(['signalized','unsignalized','midblock']),rng.choice(['minor','serious','fatal']),light,'derived_sun',rng.choice(['clear','rain','fog','unknown']),'dataset',DEFAULT_LAT+rng.uniform(-.03,.03),DEFAULT_LON+rng.uniform(-.03,.03),'seed_demo',0,source_record_id=f'seed_demo:row:{i+1:06d}',data_grain='synthetic_demo')
        insert_accident(conn,a); n+=1
    conn.commit(); return n
def ingest_regional_context(path,conn):
    df=pd.read_csv(path); count=0
    for _,r in df.iterrows(): upsert_regional_context(conn,RegionalContext(int(r.year),str(r.region),str(r.metric),float(r.value),str(r.get('source','sample/illustrative')),int(r.get('is_sample',1)))); count+=1
    conn.commit(); return count
def ensure_demo(db_path=None):
    c=init_db(db_path); n=c.execute('SELECT COUNT(*) FROM accidents WHERE is_proxy=0').fetchone()[0]
    if not n: seed_demo(c)
    p=ROOT/'data/regional_context.csv'
    if p.exists() and not c.execute('SELECT COUNT(*) FROM regional_context').fetchone()[0]: ingest_regional_context(p,c)
    return c
if __name__=='__main__':
    ap=argparse.ArgumentParser(); ap.add_argument('--file'); ap.add_argument('--source-dataset',default='rawalpindi_dataverse'); ap.add_argument('--seed-demo',action='store_true'); ap.add_argument('--db'); args=ap.parse_args(); c=init_db(args.db)
    if args.file: print('Imported',ingest_file(args.file,c,source_dataset=args.source_dataset),'source records')
    elif args.seed_demo: print('Created',seed_demo(c),'demo records')
    else: print('Use --file PATH or --seed-demo')
