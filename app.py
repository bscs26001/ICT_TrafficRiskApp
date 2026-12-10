"""Road safety maps: Punjab district history and Toronto road-level crashes."""
from pathlib import Path
import re
import math
import json

import pandas as pd
import pydeck as pdk
import streamlit as st

from src.db import init_db, load_accidents_df
from src.road_view import prepare_geolocated_crashes, read_crash_file

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
TORONTO_FILE = DATA / "Motor Vehicle Collisions with KSI Data - 4326.csv"
PUNJAB_FILE = DATA / "punjab_district_accidents.xlsx"
PAKISTAN_BOUNDARIES = DATA / "pakistan_district_boundaries.geojson"


@st.cache_data(show_spinner="Loading Pakistan district records…")
def load_punjab_data(workbook_path, boundary_path, _modified):
    book = pd.ExcelFile(workbook_path)
    crashes = pd.read_excel(book, sheet_name="ROAD TRAFFIC ACCIDENTS")
    rates = pd.read_excel(book, sheet_name="Accident Ratios")
    crashes.columns = [str(c).strip() for c in crashes.columns]
    rates.columns = [str(c).strip() for c in rates.columns]
    crashes["YEAR"] = pd.to_numeric(crashes["YEAR"], errors="coerce")
    rates["YEAR"] = pd.to_numeric(rates["YEAR"], errors="coerce")
    crashes["DISTRICT"] = crashes["DISTRICT"].astype(str).str.strip()
    crashes["ACCIDENT/CAUSALITIES"] = crashes["ACCIDENT/CAUSALITIES"].astype(str).str.strip().str.upper()
    rates["DISTRICT"] = rates["DISTRICT"].astype(str).str.strip()
    boundaries = json.loads(Path(boundary_path).read_text(encoding="utf-8"))
    return crashes, rates, boundaries


def district_key(value):
    key = re.sub(r"[^a-z0-9]", "", str(value).casefold())
    aliases = {
        "rykhan": "rahimyarkhan", "dgkhan": "deraghazikhan",
        "ttsingh": "tobateksingh", "tasingh": "tobateksingh",
        "lhr": "lahore", "faisalabadcity": "faisalabad",
        "mandibahauddir": "mandibahauddin", "sheikhupura": "sheikhpura",
        "vehari": "vihari",
    }
    return aliases.get(key, key)


def district_heatmap(boundaries, values, title, number_label):
    maximum = max(values.values(), default=0)
    geojson = {"type": "FeatureCollection", "features": []}
    mapped_count = 0
    for original in boundaries.get("features", []):
        feature = json.loads(json.dumps(original))
        props = feature.setdefault("properties", {})
        district = str(props.get("shapeName", ""))
        value = values.get(district_key(district))
        if value is None:
            props.update({"has_data": False, "map_value": "No figure in this report", "red": 185, "green": 190, "blue": 198})
        else:
            mapped_count += 1
            intensity = math.log1p(max(value, 0)) / math.log1p(maximum) if maximum > 0 else 0
            props.update({"has_data": True, "map_value": f"{value:,.2f}", "red": 255, "green": int(245 - 190 * intensity), "blue": int(145 - 125 * intensity)})
        geojson["features"].append(feature)
    layer = pdk.Layer(
        "GeoJsonLayer", data=geojson, stroked=True, filled=True, pickable=True,
        get_fill_color="[properties.red, properties.green, properties.blue, 190]",
        get_line_color=[60, 65, 75, 130], line_width_min_pixels=0.7,
        auto_highlight=True,
    )
    deck = pdk.Deck(
        layers=[layer],
        initial_view_state=pdk.ViewState(latitude=31.1, longitude=72.7, zoom=4.5, pitch=0),
        tooltip={"html": f"<b>{{properties.shapeName}}</b><br/>{number_label}: {{properties.map_value}}", "style": {"backgroundColor": "#172033", "color": "white"}},
        map_style="light",
    )
    st.pydeck_chart(deck, width="stretch", height=560)
    return mapped_count


st.set_page_config(page_title="Road safety maps", page_icon="🛣️", layout="wide")
st.title("🛣️ Street-level crash map")
st.write("Find roads and intersections with recorded serious crashes. A separate Pakistan view summarizes the district records available for Punjab.")

try:
    connection = init_db()
    source_rows = load_accidents_df(connection)
except Exception as exc:
    st.error(f"Could not load this project's saved records: {exc}")
    st.stop()

with st.sidebar:
    with st.expander("Advanced: use your own map data"):
        uploaded = st.file_uploader("Choose a CSV or Excel file with roads and map coordinates", type=["csv", "xlsx"])
        st.caption("Optional. CSV exports in common Windows encodings are supported. Uploaded crash locations need real latitude and longitude values to appear on a street-level heatmap.")

toronto_tab, pak_tab = st.tabs(["Street-level map — Toronto", "Pakistan — Punjab district history"])

with pak_tab:
    st.subheader("Punjab, Pakistan — reported road crashes by district")
    st.caption("Select a year and crash outcome. Each colored area summarizes its district; the shade does not point to a particular street.")
    if not PUNJAB_FILE.exists() or not PAKISTAN_BOUNDARIES.exists():
        st.error("Pakistan map files are missing. Restore the two Pakistan files in the project's data folder, then restart the app.")
    else:
        try:
            crashes, ratios, boundaries = load_punjab_data(
                str(PUNJAB_FILE), str(PAKISTAN_BOUNDARIES), PUNJAB_FILE.stat().st_mtime
            )
            years = sorted(int(x) for x in crashes["YEAR"].dropna().unique())
            col_year, col_measure = st.columns(2)
            year = col_year.selectbox("Report year", years, index=years.index(2019) if 2019 in years else len(years) - 1)
            measure_labels = {
                "All reported crashes": "TOTAL ACCIDENTS",
                "Fatal crashes": "FATAL",
                "Non-fatal crashes": "NON-FATAL",
                "People killed": "KILLED",
                "People injured": "INJURED",
            }
            measure = col_measure.selectbox("Show", list(measure_labels))
            selected = crashes[(crashes["YEAR"] == year) & (crashes["ACCIDENT/CAUSALITIES"] == measure_labels[measure])]
            selected = selected.groupby("DISTRICT", as_index=False)["NO OF CASES"].sum()
            values = {district_key(row.DISTRICT): float(row["NO OF CASES"]) for _, row in selected.iterrows()}
            mapped_districts = district_heatmap(boundaries, values, "Punjab district reports", measure)
            a, b, c = st.columns(3)
            a.metric("Districts shaded", f"{mapped_districts:,}")
            b.metric("Reported total", f"{selected['NO OF CASES'].sum():,.0f}")
            c.metric("Year", str(year))
            st.caption("Gray areas have no matching figure in this Punjab report. The table below includes every district listed by the source.")
            ranked = selected.sort_values("NO OF CASES", ascending=False).rename(columns={"DISTRICT": "District", "NO OF CASES": measure})
            st.subheader("District records")
            st.dataframe(ranked, width="stretch", hide_index=True)
            with st.expander("Compare district rates"):
                factors = sorted(ratios["Factors"].dropna().astype(str).unique())
                factor = st.selectbox("Rate", factors, key="district_rate")
                rate_rows = ratios[(ratios["YEAR"] == year) & (ratios["Factors"].astype(str) == factor)]
                rate_values = {district_key(row.DISTRICT): float(row["Accident ratio"]) for _, row in rate_rows.iterrows() if pd.notna(row["Accident ratio"])}
                district_heatmap(boundaries, rate_values, "Punjab district rates", factor)
                st.caption("Rates use the population, vehicles, road length, or area values supplied with the source report.")
            with st.expander("Rawalpindi injury and cause patterns"):
                rawalpindi = source_rows[source_rows.get("source_dataset", pd.Series(dtype=str)).eq("rawalpindi_rescue1122")].copy()
                if rawalpindi.empty:
                    st.write("Import the included Rawalpindi records to show their injury and cause summaries.")
                    st.code("python -m src.ingest --file data/RTA.csv")
                else:
                    st.write("Rescue 1122 records from Rawalpindi")
                    c1, c2 = st.columns(2)
                    with c1:
                        st.write("Injury type")
                        st.bar_chart(rawalpindi["injury_type"].fillna("Not recorded").value_counts())
                    with c2:
                        st.write("Recorded cause")
                        st.bar_chart(rawalpindi["cause"].fillna("Not recorded").value_counts().head(12))
                    st.caption("These are Rawalpindi source-row summaries, separate from the older Punjab district report.")
            st.caption("Source: Punjab district accident and casualty report for 2011 and 2019. The map is district-level history, not live traffic or street-by-street crash locations.")
        except Exception as exc:
            st.error(f"Pakistan map data could not be read: {exc}")

with toronto_tab:
    st.subheader("Toronto, Canada — street and intersection crash history")
    st.caption("The included records contain road names and coordinates. Search for a road, choose a crash type, or narrow the year range.")
    if uploaded is None:
        if not TORONTO_FILE.exists():
            st.error("The included Toronto map file is missing from the project's data folder.")
            st.stop()
        @st.cache_data(show_spinner="Loading street-level crash records…")
        def load_toronto(path, modified):
            with open(path, "rb") as source:
                frame = read_crash_file(source, path)
            return prepare_geolocated_crashes(frame, "Toronto, Canada")
        road_data, data_counts = load_toronto(str(TORONTO_FILE), TORONTO_FILE.stat().st_mtime)
    else:
        try:
            incoming = read_crash_file(uploaded, uploaded.name)
            road_data, data_counts = prepare_geolocated_crashes(incoming, uploaded.name.rsplit(".", 1)[0])
        except Exception as exc:
            st.error(f"That file could not be mapped. Choose a file with latitude, longitude, and a road or street name. Details: {exc}")
            st.stop()
    min_date, max_date = road_data["date"].min(), road_data["date"].max()
    st.caption(f"{data_counts['crashes']:,} mapped crash events • {min_date:%Y}–{max_date:%Y} • repeated collision IDs counted once")
    if pd.notna(min_date) and pd.notna(max_date) and min_date.year < max_date.year:
        years = st.slider("Years to show", int(min_date.year), int(max_date.year), (int(min_date.year), int(max_date.year)), key="toronto_years")
        road_data = road_data[road_data["date"].isna() | road_data["date"].dt.year.between(*years)]
    type_choices = ["All crash types"] + sorted(road_data["crash_type"].dropna().unique().tolist())
    chosen_type = st.selectbox("Crash type", type_choices, key="toronto_type")
    if chosen_type != "All crash types":
        road_data = road_data[road_data["crash_type"] == chosen_type]
    road_choices = ["All roads and intersections"] + sorted(road_data["road"].dropna().unique().tolist())
    chosen_road = st.selectbox("Find a road or intersection", road_choices, key="toronto_road")
    if chosen_road != "All roads and intersections":
        road_data = road_data[road_data["road"] == chosen_road]
    points = st.checkbox("Show crash locations on the heatmap", value=True)
    if road_data.empty:
        st.info("No records match these choices. Widen the year range or choose another road or crash type.")
        st.stop()
    heat = pdk.Layer("HeatmapLayer", data=road_data, get_position="[longitude, latitude]", get_weight=1, radius_pixels=42, intensity=1.15, threshold=0.035)
    layers = [heat]
    if points:
        layers.append(pdk.Layer("ScatterplotLayer", data=road_data, get_position="[longitude, latitude]", get_radius=32, get_fill_color=[26, 75, 160, 150], pickable=True))
    center = [float(road_data["longitude"].median()), float(road_data["latitude"].median())]
    zoom = 13 if chosen_road != "All roads and intersections" else 11
    deck = pdk.Deck(layers=layers, initial_view_state=pdk.ViewState(latitude=center[1], longitude=center[0], zoom=zoom), tooltip={"text": "{road}\nCrash type: {crash_type}"}, map_style="light")
    st.pydeck_chart(deck, width="stretch", height=560)
    roads = road_data.groupby("road").agg(**{"Recorded crashes": ("road", "size"), "Most common type": ("crash_type", lambda x: x.mode().iloc[0] if not x.mode().empty else "Not recorded")}).sort_values("Recorded crashes", ascending=False).head(25).reset_index().rename(columns={"road": "Road / intersection"})
    st.subheader("Roads with the most records")
    st.dataframe(roads, width="stretch", hide_index=True)
    st.caption("These historical counts are not adjusted for traffic volume, so they are not a crash chance per journey.")

with st.expander("Sources and notes"):
    st.markdown("""
The Punjab district workbook is from [Open Data Pakistan](https://opendata.com.pk/dataset/punjab-accident-and-casualties/resource/c0932eb1-0048-4809-93b9-ab34fc7f2c98) (Creative Commons Attribution). It contains 2011 and 2019 district totals and rates. District shapes come from [geoBoundaries Pakistan ADM2](https://www.geoboundaries.org/api/current/gbOpen/PAK/ADM2/). Toronto data comes from the [City of Toronto Open Data Portal](https://open.toronto.ca/dataset/motor-vehicle-collisions-involving-killed-or-seriously-injured-persons/).

All maps summarize reports in their source coverage. They do not forecast individual crashes. Pakistan's included Rawalpindi file gives injury and cause patterns but not street locations, so it is shown separately from district-level maps.
""")
