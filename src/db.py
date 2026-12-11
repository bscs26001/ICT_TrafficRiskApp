"""SQLite persistence helpers."""
import sqlite3, json
from pathlib import Path
import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
def get_connection(db_path=None):
    p=Path(db_path or ROOT/'data/traffic_risk.db'); p.parent.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(p); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON'); return c
def init_db(db_path=None,schema_path=None):
    c=get_connection(db_path)
    _migrate_accidents_table(c)
    c.executescript(Path(schema_path or ROOT/'src/schema.sql').read_text(encoding='utf-8')); c.commit(); return c

def _migrate_accidents_table(c):
    """Replace the early demo table, whose timestamp uniqueness dropped real rows."""
    exists=c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='accidents'").fetchone()
    if not exists: return
    cols={r['name'] for r in c.execute('PRAGMA table_info(accidents)')}
    if 'source_record_id' in cols: return
    for name in ('idx_accidents_time','idx_accidents_road','idx_accidents_type','idx_accidents_proxy','idx_accidents_source','idx_accidents_ec_number','idx_accidents_source_record'):
        c.execute(f'DROP INDEX IF EXISTS {name}')
    c.execute('''CREATE TABLE accidents_new (
        accident_id INTEGER PRIMARY KEY,
        road_id INTEGER REFERENCES roads(road_id) ON DELETE CASCADE,
        source_dataset TEXT NOT NULL DEFAULT 'seed_demo', source_record_id TEXT,
        ec_number TEXT, data_grain TEXT NOT NULL DEFAULT 'incident', accident_class TEXT,
        injury_type TEXT, patient_status TEXT, cause TEXT,
        is_proxy INTEGER NOT NULL DEFAULT 0 CHECK(is_proxy IN (0,1)),
        occurred_at TEXT NOT NULL, hour_of_day INTEGER NOT NULL CHECK(hour_of_day BETWEEN 0 AND 23),
        day_of_week INTEGER NOT NULL CHECK(day_of_week BETWEEN 0 AND 6), accident_type TEXT NOT NULL,
        raw_category TEXT, severity TEXT, lighting TEXT NOT NULL DEFAULT 'unknown',
        lighting_source TEXT NOT NULL DEFAULT 'dataset', weather_condition TEXT NOT NULL DEFAULT 'unknown',
        weather_source TEXT NOT NULL DEFAULT 'dataset', latitude REAL, longitude REAL)''')
    c.execute('''INSERT INTO accidents_new(accident_id,road_id,source_dataset,is_proxy,occurred_at,hour_of_day,day_of_week,accident_type,raw_category,severity,lighting,lighting_source,weather_condition,weather_source,latitude,longitude)
        SELECT accident_id,road_id,source_dataset,is_proxy,occurred_at,hour_of_day,day_of_week,accident_type,raw_category,severity,lighting,lighting_source,weather_condition,weather_source,latitude,longitude FROM accidents''')
    c.execute('DROP TABLE accidents')
    c.execute('ALTER TABLE accidents_new RENAME TO accidents')
    c.commit()
def upsert_road(c,road):
    c.execute('INSERT INTO roads(road_name,road_class,junction_type,latitude,longitude) VALUES(?,?,?,?,?) ON CONFLICT(road_name) DO UPDATE SET road_class=excluded.road_class,junction_type=excluded.junction_type,latitude=excluded.latitude,longitude=excluded.longitude',(road.road_name,road.road_class,road.junction_type,road.latitude,road.longitude)); return c.execute('SELECT road_id FROM roads WHERE road_name=?',(road.road_name,)).fetchone()[0]
def insert_accident(c,a):
    rid=upsert_road(c,__import__('src.models',fromlist=['RoadSegment']).RoadSegment(a.road_name,a.road_class,a.junction_type,a.latitude,a.longitude))
    cur=c.execute('''INSERT OR IGNORE INTO accidents(road_id,source_dataset,source_record_id,ec_number,data_grain,accident_class,injury_type,patient_status,cause,is_proxy,occurred_at,hour_of_day,day_of_week,accident_type,raw_category,severity,lighting,lighting_source,weather_condition,weather_source,latitude,longitude)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',(rid,a.source_dataset,a.source_record_id,a.ec_number,a.data_grain,a.accident_class,a.injury_type,a.patient_status,a.cause,a.is_proxy,a.occurred_at.isoformat(),a.hour_of_day,a.day_of_week,a.accident_type,a.cause or a.accident_type,a.severity,a.lighting,a.lighting_source,a.weather_condition,a.weather_source,a.latitude,a.longitude)); return cur.rowcount
def upsert_regional_context(c,r):
    c.execute('INSERT OR REPLACE INTO regional_context(year,region,metric,value,source,is_sample) VALUES(?,?,?,?,?,?)',(r.year,r.region,r.metric,r.value,r.source,r.is_sample))
def insert_weather_snapshot(c,s,lat,lon):
    c.execute('INSERT OR REPLACE INTO weather_cache(latitude,longitude,observed_at,temperature_c,precipitation_mm,weather_condition,source,fetched_at) VALUES(?,?,?,?,?,?,?,CURRENT_TIMESTAMP)',(lat,lon,s.observed_at,s.temperature_c,s.precipitation_mm,s.weather_condition,s.source))
def get_latest_cached_weather(c,lat,lon,max_age_minutes=180):
    return c.execute("SELECT * FROM weather_cache WHERE ABS(latitude-?)<0.05 AND ABS(longitude-?)<0.05 AND datetime(fetched_at)>=datetime('now',?) ORDER BY fetched_at DESC LIMIT 1",(lat,lon,f'-{int(max_age_minutes)} minutes')).fetchone()
def log_risk_assessment(c,road_id,hour_of_day,day_of_week,lighting,weather_condition,risk_probability,type_probabilities,model_version):
    c.execute('INSERT INTO risk_assessments(road_id,hour_of_day,day_of_week,lighting,weather_condition,risk_probability,type_probabilities,model_version) VALUES(?,?,?,?,?,?,?,?)',(road_id,hour_of_day,day_of_week,lighting,weather_condition,risk_probability,json.dumps(type_probabilities),model_version))
def _df(c,sql): return pd.read_sql_query(sql,c)
def load_roads_df(c): return _df(c,'SELECT * FROM roads ORDER BY road_name')
def load_accidents_df(c): return _df(c,'SELECT a.*,r.road_name,r.road_class,r.junction_type FROM accidents a LEFT JOIN roads r USING(road_id)')
def load_regional_context_df(c): return _df(c,'SELECT * FROM regional_context ORDER BY year,region')
