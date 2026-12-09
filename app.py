"""Streamlit road accident risk dashboard. Run: streamlit run app.py"""
import streamlit as st
import pandas as pd
from src.ingest import ensure_demo
from src.db import load_roads_df,load_accidents_df,load_regional_context_df,log_risk_assessment
from src.scoring import load_model_bundle,score_road_risk,explain_risk_factors
from src.weather_api import fetch_live_weather
from src.models import derive_lighting

st.set_page_config(page_title='Road Risk | Rawalpindi',page_icon='🚦',layout='wide')
st.title('🚦 Road Accident & Type Risk Assessment')
st.caption('Educational decision-support prototype • Rawalpindi, Pakistan')
st.info('Limitations: crash records can be under-reported. Lighting/weather may be derived or sampled. Risk shares describe patterns in the available data; they do not establish cause or predict an individual crash.')
try:
    conn=ensure_demo(); roads=load_roads_df(conn); accidents=load_accidents_df(conn); regional=load_regional_context_df(conn)
except Exception as e:
    st.error(f'Database could not be initialized: {e}'); st.stop()
if roads.empty or accidents.empty:
    st.warning('Database is empty. Run `python -m src.ingest --seed-demo`, then reload this page. To import real records: `python -m src.ingest --file data/rawalpindi_rta.csv`.'); st.stop()
with st.sidebar:
    st.header('Scenario')
    road_name=st.selectbox('Road / corridor',roads.road_name.tolist())
    hour=st.slider('Hour of day',0,23,17); dow=st.selectbox('Day of week',list(range(7)),format_func=lambda x:['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday'][x])
    road=roads[roads.road_name==road_name].iloc[0]
    automatic_light=derive_lighting(pd.Timestamp.now(tz='Asia/Karachi').replace(hour=hour,minute=0).to_pydatetime(),latitude=road.latitude or 33.5651,longitude=road.longitude or 73.0169)
    light=st.selectbox('Lighting (derived default; editable)', ['daylight','dusk_dawn','dark','unknown'],index=['daylight','dusk_dawn','dark','unknown'].index(automatic_light))
    live=fetch_live_weather(float(road.latitude or 33.5651),float(road.longitude or 73.0169),conn)
    weather=st.selectbox('Weather (live default; editable)',['clear','rain','fog','wind','dust_haze','other','unknown'],index=['clear','rain','fog','wind','dust_haze','other','unknown'].index(live.weather_condition if live.weather_condition in ['clear','rain','fog','wind','dust_haze','other','unknown'] else 'unknown'))
    st.caption(f'Weather source: {live.source} • {live.observed_at}')
bundle=load_model_bundle(); result=score_road_risk(road.road_class,road.junction_type,hour,dow,light,weather,bundle)
try: log_risk_assessment(conn,int(road.road_id),hour,dow,light,weather,result['risk_probability'],result['type_probabilities'],result['model_version']); conn.commit()
except Exception: pass
c1,c2,c3=st.columns(3); c1.metric('Relative incident risk index',f"{result['risk_probability']:.0%}"); c2.metric('Model',result['model_version']); c3.metric('Incidents in database',f'{len(accidents):,}')
st.subheader('Incident type risk shares')
names={'vehicle_collision':'Vehicle collision','pedestrian':'Pedestrian','single_vehicle':'Single vehicle','other':'Other'}
shares=pd.DataFrame({'Incident type':[names.get(k,k) for k in result['type_probabilities']],'Relative share':list(result['type_probabilities'].values())}).set_index('Incident type')
st.bar_chart(shares)
left,right=st.columns(2)
with left:
    st.subheader('Factors to review');
    for item in explain_risk_factors(road_class=road.road_class,junction_type=road.junction_type,hour_of_day=hour,day_of_week=dow,lighting=light,weather_condition=weather): st.write('• '+item)
with right:
    st.subheader('Observed hotspot records')
    filtered=accidents[(accidents.is_proxy==0)&(accidents.road_name==road_name)]
    coords=filtered.dropna(subset=['latitude','longitude'])
    if not coords.empty: st.map(coords.rename(columns={'latitude':'lat','longitude':'lon'})[['lat','lon']])
    st.dataframe(filtered[['occurred_at','accident_type','severity','lighting','weather_condition']].head(30),use_container_width=True,hide_index=True)
st.subheader('Regional context (kept separate from incident-level training)')
if regional.empty: st.caption('No regional context rows loaded yet.')
else:
    st.dataframe(regional,use_container_width=True,hide_index=True)
    st.caption('Sample/illustrative rows are explicitly flagged. Replace with verified official aggregate data when available.')
st.caption('Data provenance: Rawalpindi incident seed records are synthetic until a real dataset is imported. Public dataset reference: Harvard Dataverse DOI 10.7910/DVN/4VGTDR. Weather API: Open-Meteo. Proxy records are excluded from this view and training workflow.')
