"""Quick smoke checks: run with `python verify_project.py` after pip install."""
import json
from pathlib import Path
from src.db import init_db, load_accidents_df
from src.ingest import seed_demo
from src.scoring import score_road_risk

ROOT=Path(__file__).resolve().parent
db_path=ROOT/'data'/'verify_traffic_risk.db'
try:
    conn=init_db(db_path)
    if conn.execute('SELECT COUNT(*) FROM accidents').fetchone()[0] == 0:
        seed_demo(conn)
    rows=load_accidents_df(conn)
    assert len(rows)>0, 'sample ingestion produced no accident rows'
    score=score_road_risk(road_class='arterial',hour_of_day=18,lighting='dark',weather_condition='rain')
    assert 0 <= score['risk_probability'] <= 1
    assert abs(sum(score['type_probabilities'].values())-1)<1e-8
    with (ROOT/'notebooks'/'01_eda_and_train.ipynb').open(encoding='utf-8') as f:
        nb=json.load(f)
    assert nb['nbformat']==4 and nb['cells']
    print(f"OK: init_db; {len(rows)} sample accidents; scoring; notebook JSON ({len(nb['cells'])} cells)")
finally:
    try: conn.close()
    except NameError: pass
    if db_path.exists(): db_path.unlink()
    for suffix in ('-wal','-shm'):
        sidecar=Path(str(db_path)+suffix)
        if sidecar.exists(): sidecar.unlink()
