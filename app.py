"""Road crash history explorer with a built-in, interactive heatmap."""
from pathlib import Path

import pandas as pd
import pydeck as pdk
import streamlit as st

from src.db import init_db, load_accidents_df
from src.road_view import prepare_geolocated_crashes


ROOT = Path(__file__).resolve().parent
TORONTO_CSV = ROOT / "data" / "Motor Vehicle Collisions with KSI Data - 4326.csv"


@st.cache_data(show_spinner="Loading the included crash map data…")
def load_included_map(path, modified):
    raw = pd.read_csv(path, low_memory=False)
    return prepare_geolocated_crashes(raw, "Toronto, Canada")


st.set_page_config(page_title="Road safety heatmap", page_icon="🛣️", layout="wide")
st.title("🛣️ Road safety heatmap")
st.write("See where serious road crashes have been recorded, which roads they involved, and the crash types reported.")
st.caption("This map shows past reports. It does not predict your personal chance of a crash.")

try:
    conn = init_db()
    accidents = load_accidents_df(conn)
except Exception as exc:
    st.error(f"The local project data could not be opened: {exc}")
    st.stop()

with st.sidebar:
    st.header("Map options")
    uploaded = st.file_uploader("Optional: use another geolocated crash file", type=["csv", "xlsx"])

try:
    if uploaded is None:
        if not TORONTO_CSV.exists():
            st.error(f"The included map dataset is missing: {TORONTO_CSV.name}. Keep it in the project's data folder.")
            st.stop()
        source, stats = load_included_map(str(TORONTO_CSV), TORONTO_CSV.stat().st_mtime)
        source_label = "Toronto, Canada — killed or seriously injured crashes"
    else:
        incoming = pd.read_excel(uploaded) if uploaded.name.lower().endswith(".xlsx") else pd.read_csv(uploaded, low_memory=False)
        source, stats = prepare_geolocated_crashes(incoming, uploaded.name.rsplit(".", 1)[0])
        source_label = uploaded.name
except (ValueError, OSError, pd.errors.ParserError) as exc:
    st.error(f"Could not prepare the map data: {exc}")
    st.stop()

if uploaded is None:
    st.info("The heatmap is ready from the dataset included with the project. This map is Toronto, Canada; the supplied Pakistan file has no road names or coordinates, so it cannot yet create a Pakistan road heatmap.")
st.caption(f"Source rows: {stats['source_rows']:,} → {stats['crashes']:,} mapped crash events after grouping repeated collision IDs; {stats['invalid_location_rows']:,} rows with unusable coordinates are omitted.")

valid_dates = source["date"].dropna()
if not valid_dates.empty:
    min_year, max_year = int(valid_dates.dt.year.min()), int(valid_dates.dt.year.max())
    if min_year < max_year:
        chosen_years = st.slider("Years to show", min_year, max_year, (min_year, max_year))
        source = source[source["date"].isna() | source["date"].dt.year.between(*chosen_years)]

types = sorted(source["crash_type"].dropna().unique().tolist())
selected_type = st.selectbox("Show crash type", ["All crash types"] + types)
view = source if selected_type == "All crash types" else source[source["crash_type"] == selected_type]

if view.empty:
    st.warning("No crash records match these filters. Choose a wider year range or another crash type.")
    st.stop()

summary_cols = st.columns(3)
summary_cols[0].metric("Crashes in view", f"{len(view):,}")
summary_cols[1].metric("Roads / intersections", f"{view['road'].nunique():,}")
summary_cols[2].metric("Dataset", "Toronto KSI" if uploaded is None else "Uploaded file")

st.subheader(f"Crash concentration — {source_label}")
st.write("Brighter, warmer areas mean more recorded crashes are close together. Use the crash-type and year filters to explore patterns.")
show_points = st.checkbox("Show individual crash points over the heatmap", value=False)
heat = pdk.Layer(
    "HeatmapLayer",
    data=view,
    get_position="[longitude, latitude]",
    get_weight=1,
    radius_pixels=42,
    intensity=1.15,
    threshold=0.035,
    pickable=False,
)
layers = [heat]
if show_points:
    layers.append(pdk.Layer(
        "ScatterplotLayer", data=view, get_position="[longitude, latitude]",
        get_radius=32, get_fill_color=[26, 75, 160, 150], pickable=True,
    ))
center = [float(view["longitude"].median()), float(view["latitude"].median())]
deck = pdk.Deck(
    layers=layers,
    initial_view_state=pdk.ViewState(latitude=center[1], longitude=center[0], zoom=11, pitch=0),
    tooltip={"text": "{road}\nCrash type: {crash_type}"},
    map_style="light",
)
st.pydeck_chart(deck, width="stretch", height=560)
st.caption("Heatmap intensity shows clusters of recorded crashes, not crashes per driver or per kilometre. This dataset contains killed-or-seriously-injured cases only.")

left, right = st.columns([3, 2])
with left:
    st.subheader("Roads with the most recorded crashes")
    road_counts = (view.groupby("road", dropna=False)
                   .agg(**{"Recorded crashes": ("road", "size"), "Most common crash type": ("crash_type", lambda s: s.mode().iloc[0] if not s.mode().empty else "Not recorded")})
                   .sort_values("Recorded crashes", ascending=False)
                   .head(25).reset_index().rename(columns={"road": "Road / intersection"}))
    st.dataframe(road_counts, width="stretch", hide_index=True)
with right:
    st.subheader("Crash types in view")
    st.bar_chart(view["crash_type"].value_counts().rename_axis("Crash type"))

with st.expander("Pakistan data included with the project"):
    pakistan = accidents[accidents["source_dataset"].eq("rawalpindi_rescue1122")].copy() if "source_dataset" in accidents else pd.DataFrame()
    if pakistan.empty:
        st.write("The Pakistan CSV is included, but has not yet been imported into the project's local database.")
        st.code("python -m src.ingest --file data/RTA.csv", language="powershell")
    else:
        st.write("These Rawalpindi Rescue 1122 source rows provide Pakistan injury and cause patterns. They have no road names or map coordinates, so they cannot be plotted on the road heatmap.")
        a, b, c = st.columns(3)
        a.metric("Pakistan source rows", f"{len(pakistan):,}")
        b.metric("Rows marked fatal", f"{int(pakistan['accident_class'].fillna('').str.casefold().eq('fatal').sum()):,}")
        c.metric("Road locations in file", "0")
        p1, p2 = st.columns(2)
        with p1:
            st.write("Recorded injury types")
            st.bar_chart(pakistan["injury_type"].fillna("Not recorded").value_counts())
        with p2:
            st.write("Recorded causes")
            st.bar_chart(pakistan["cause"].fillna("Not recorded").value_counts().head(12))
        st.caption("Repeated EcNumber values mean these are source-row counts, not verified unique-crash totals. The international Toronto heatmap must not be described as Pakistan road data.")

with st.expander("Data source and how to read this map"):
    st.markdown("""
The default dataset is the [City of Toronto killed-or-seriously-injured collision dataset](https://open.toronto.ca/dataset/motor-vehicle-collisions-involving-killed-or-seriously-injured-persons/), already included in `data/`. It provides collision locations, road names, and impact type. Its source rows can represent people involved in the same collision; this app groups rows by collision ID before counting crashes.

Road totals describe this dataset and its years. They are not adjusted for traffic volume, road length, or reporting coverage, so higher totals mean more records—not necessarily higher danger per trip. The Pakistan Rescue 1122 file remains the local priority, but needs geocoded road locations before a Pakistan heatmap can be made accurately.
""")
