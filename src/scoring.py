"""Model loading and transparent fallback scoring."""
from pathlib import Path
import json
FEATURE_COLS=['road_class','junction_type','hour_of_day','day_of_week','lighting','weather_condition']
def load_model_bundle(artifact_path=None):
    p=Path(artifact_path or Path(__file__).resolve().parents[1]/'artifacts/risk_model.joblib')
    if p.exists():
        import joblib
        return joblib.load(p)
    return None
def score_road_risk(road_class='unknown',junction_type='unknown',hour_of_day=12,day_of_week=0,lighting='daylight',weather_condition='clear',model_bundle=None):
    x={'road_class':road_class,'junction_type':junction_type,'hour_of_day':int(hour_of_day),'day_of_week':int(day_of_week),'lighting':lighting,'weather_condition':weather_condition}
    if model_bundle is not None:
        model=model_bundle.get('model',model_bundle) if isinstance(model_bundle,dict) else model_bundle
        pred=model.predict_proba([{k:x[k] for k in FEATURE_COLS}])[0]; classes=list(getattr(model,'classes_',[])); labels=['vehicle_collision','pedestrian','single_vehicle','other']; probs={k:0.0 for k in labels}
        for cls,val in zip(classes,pred):
            key=str(cls); probs[key if key in probs else 'other']=float(val)
        s=sum(probs.values()); probs={k:v/s for k,v in probs.items()} if s else {k:.25 for k in labels}
        return {'type_probabilities':probs,'risk_probability':1-probs.get('other',0),'model_version':model_bundle.get('model_version','trained-model') if isinstance(model_bundle,dict) else 'trained-model'}
    weights={'vehicle_collision':.48,'pedestrian':.22,'single_vehicle':.18,'other':.12}; mult=1.0
    if hour_of_day in (7,8,9,16,17,18,19): mult*=1.3
    if lighting=='dark': mult*=1.22
    elif lighting=='dusk_dawn': mult*=1.08
    if weather_condition in ('rain','fog','dust_haze'): mult*=1.18
    if 'arterial' in str(road_class).lower(): mult*=1.12
    if 'signal' in str(junction_type).lower(): mult*=1.05
    total=sum(weights.values()); probs={k:v/total for k,v in weights.items()}
    return {'type_probabilities':probs,'risk_probability':min(.95,.28*mult),'model_version':'heuristic-v0.1'}
def explain_risk_factors(**conditions):
    current=score_road_risk(**conditions)['risk_probability']; base=score_road_risk(road_class=conditions.get('road_class','unknown'),junction_type=conditions.get('junction_type','unknown'),hour_of_day=12,day_of_week=conditions.get('day_of_week',0),lighting='daylight',weather_condition='clear')['risk_probability']
    factors=[]
    for label,key,value in [('Time of day','hour_of_day',conditions.get('hour_of_day',12)),('Lighting','lighting',conditions.get('lighting','daylight')),('Weather','weather_condition',conditions.get('weather_condition','clear'))]:
        if (key=='hour_of_day' and value in (7,8,9,16,17,18,19)) or (key=='lighting' and value in ('dark','dusk_dawn')) or (key=='weather_condition' and value in ('rain','fog','dust_haze')): factors.append(f'{label}: {value} raises the heuristic relative to a clear midday baseline.')
    return factors or ['No selected condition raises the transparent heuristic above the clear midday baseline.']
