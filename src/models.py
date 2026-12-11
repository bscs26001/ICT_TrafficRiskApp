"""Validated, small domain models for the dashboard and ingestion scripts."""
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

VALID_ACCIDENT_TYPES = {'vehicle_collision','pedestrian','single_vehicle','other'}
VALID_LIGHTING = {'daylight','dusk_dawn','dark','unknown'}
VALID_LIGHTING_SOURCES = {'dataset','derived_sun','manual'}
VALID_WEATHER = {'clear','rain','fog','wind','dust_haze','other','unknown'}
VALID_WEATHER_SOURCES = {'dataset','open_meteo_archive','open_meteo_live','manual'}

def map_weather_code(code):
    if code is None: return 'unknown'
    if code == 0: return 'clear'
    if code in (45,48): return 'fog'
    if code in (51,53,55,56,57,61,63,65,66,67,80,81,82): return 'rain'
    if code in (71,73,75,77,85,86): return 'other'
    if code in (95,96,99): return 'rain'
    if code in (1,2,3): return 'other'
    return 'unknown'

def derive_lighting(occurred_at, sunrise=None, sunset=None, twilight_minutes=35, latitude=None, longitude=None):
    dt = occurred_at if isinstance(occurred_at, datetime) else datetime.fromisoformat(str(occurred_at).replace('Z','+00:00'))
    if sunrise is None or sunset is None:
        try:
            from astral import Observer
            from astral.sun import sun
            if latitude is None or longitude is None: raise ValueError('coordinates required')
            from zoneinfo import ZoneInfo
            ss = sun(Observer(latitude=float(latitude), longitude=float(longitude)), date=dt.date(), tzinfo=ZoneInfo('Asia/Karachi'))
            sunrise, sunset = ss['sunrise'], ss['sunset']
        except Exception:
            h=dt.hour+dt.minute/60
            return 'daylight' if 7 <= h < 17 else ('dusk_dawn' if 6 <= h < 7 or 17 <= h < 18 else 'dark')
    sunrise = sunrise if isinstance(sunrise, datetime) else datetime.fromisoformat(str(sunrise).replace('Z','+00:00'))
    sunset = sunset if isinstance(sunset, datetime) else datetime.fromisoformat(str(sunset).replace('Z','+00:00'))
    if dt.tzinfo is None and sunrise.tzinfo: dt=dt.replace(tzinfo=sunrise.tzinfo)
    minutes=(dt-sunrise).total_seconds()/60
    after=(sunset-dt).total_seconds()/60
    if minutes < -twilight_minutes or after < -twilight_minutes: return 'dark'
    if minutes < twilight_minutes or after < twilight_minutes: return 'dusk_dawn'
    return 'daylight'

@dataclass
class RoadSegment:
    road_name:str; road_class:str='unknown'; junction_type:str='unknown'; latitude:Optional[float]=None; longitude:Optional[float]=None
    def __post_init__(self):
        if not self.road_name.strip(): raise ValueError('road_name cannot be empty')

@dataclass
class AccidentRecord:
    road_name:str; occurred_at:datetime; accident_type:str='other'; road_class:str='unknown'; junction_type:str='unknown'; severity:str='unknown'; lighting:str='unknown'; lighting_source:str='dataset'; weather_condition:str='unknown'; weather_source:str='dataset'; latitude:Optional[float]=None; longitude:Optional[float]=None; source_dataset:str='seed_demo'; is_proxy:int=0; source_record_id:Optional[str]=None; ec_number:Optional[str]=None; data_grain:str='incident'; accident_class:Optional[str]=None; injury_type:Optional[str]=None; patient_status:Optional[str]=None; cause:Optional[str]=None
    def __post_init__(self):
        if isinstance(self.occurred_at,str): self.occurred_at=datetime.fromisoformat(self.occurred_at.replace('Z','+00:00'))
        if self.accident_type not in VALID_ACCIDENT_TYPES: self.accident_type='other'
        if self.lighting not in VALID_LIGHTING or self.lighting_source not in VALID_LIGHTING_SOURCES: raise ValueError('invalid lighting')
        if self.weather_condition not in VALID_WEATHER or self.weather_source not in VALID_WEATHER_SOURCES: raise ValueError('invalid weather')
        if self.is_proxy not in (0,1): raise ValueError('is_proxy must be 0 or 1')
    @property
    def hour_of_day(self): return self.occurred_at.hour
    @property
    def day_of_week(self): return self.occurred_at.weekday()

@dataclass
class WeatherSnapshot:
    observed_at:str; weather_condition:str='unknown'; temperature_c:Optional[float]=None; precipitation_mm:Optional[float]=None; source:str='open_meteo_live'

@dataclass
class RegionalContext:
    year:int; region:str; metric:str; value:float; source:str='sample/illustrative'; is_sample:int=1

@dataclass
class RiskAssessment:
    risk_probability:float; type_probabilities:dict; model_version:str
    def __post_init__(self):
        if not 0 <= self.risk_probability <= 1: raise ValueError('risk probability must be within [0,1]')
        total=sum(max(0,float(v)) for v in self.type_probabilities.values())
        if total: self.type_probabilities={k:max(0,float(v))/total for k,v in self.type_probabilities.items()}
