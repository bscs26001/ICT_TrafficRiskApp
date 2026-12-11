"""Road safety maps: Toronto road-level crashes and custom data views."""
from pathlib import Path

import pandas as pd
import matplotlib.pyplot as plt
import pydeck as pdk
import streamlit as st

from src.road_view import prepare_geolocated_crashes, read_crash_file
from src.map_generator import (
    categorical_columns, coordinate_records, looks_like_data_dictionary,
    numeric_columns,
)

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
TORONTO_FILE = DATA / "Motor Vehicle Collisions with KSI Data - 4326.csv"
TORONTO_VIEW_BOUNDS = [[-80.1, 43.45], [-78.65, 44.0]]
TORONTO_BASE_ZOOM = 10.3


def bounded_map_view(bounds):
    return pdk.View(
        type="MapView",
        controller={
            "dragPan": True,
            "scrollZoom": True,
            "doubleClickZoom": True,
            "dragRotate": False,
            "maxBounds": bounds,
        },
    )


st.set_page_config(page_title="Road safety maps", page_icon="🛣️", layout="wide")
st.title("🛣️ Road safety maps")
st.write("Explore the included street heatmap or create a visualization from your own data.")

toronto_tab, generator_tab = st.tabs(["Street heatmap", "Generate a map"])

with toronto_tab:
    st.subheader("Toronto, Canada — street and intersection crash history")
    st.caption("The included records contain road names and coordinates. Search for a road, choose a crash type, or narrow the year range.")
    if not TORONTO_FILE.exists():
        st.error("The included Toronto map file is missing from the project's data folder.")
        st.stop()
    @st.cache_data(show_spinner="Loading street-level crash records…")
    def load_toronto(path, modified):
        with open(path, "rb") as source:
            frame = read_crash_file(source, path)
        return prepare_geolocated_crashes(frame, "Toronto, Canada")
    road_data, data_counts = load_toronto(str(TORONTO_FILE), TORONTO_FILE.stat().st_mtime)
    min_date, max_date = road_data["date"].min(), road_data["date"].max()
    st.caption(f"{data_counts['crashes']:,} mapped crash events • {min_date:%Y}–{max_date:%Y} • repeated collision IDs counted once")
    if pd.notna(min_date) and pd.notna(max_date) and min_date.year < max_date.year:
        years = st.slider("Years to show", int(min_date.year), int(max_date.year), (int(min_date.year), int(max_date.year)), key="toronto_years")
        road_data = road_data[road_data["date"].isna() | road_data["date"].dt.year.between(*years)]
    type_choices = ["All crash types"] + sorted(value for value in road_data["crash_type"].dropna().unique().tolist() if str(value).strip())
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
    if chosen_road != "All roads and intersections":
        center = [float(road_data["longitude"].median()), float(road_data["latitude"].median())]
        zoom = 13
    else:
        center = [-79.38, 43.72]
        zoom = TORONTO_BASE_ZOOM
    deck = pdk.Deck(
        layers=layers,
        views=[bounded_map_view(TORONTO_VIEW_BOUNDS)],
        initial_view_state=pdk.ViewState(
            latitude=center[1], longitude=center[0], zoom=zoom,
            min_zoom=TORONTO_BASE_ZOOM, max_zoom=17,
        ),
        tooltip={"text": "{road}\nCrash type: {crash_type}"}, map_style="light",
    )
    st.pydeck_chart(deck, width="stretch", height=560)
    roads = road_data.groupby("road").agg(**{"Recorded crashes": ("road", "size"), "Most common type": ("crash_type", lambda x: x.mode().iloc[0] if not x.mode().empty else "")}).sort_values("Recorded crashes", ascending=False).head(25).reset_index().rename(columns={"road": "Road / intersection"})
    st.subheader("Roads with the most records")
    st.dataframe(roads, width="stretch", hide_index=True)
    st.caption("These historical counts are not adjusted for traffic volume, so they are not a crash chance per journey.")

with generator_tab:
    st.subheader("Create a map or data view")
    st.write("Add a CSV or Excel file. Coordinates and street names are optional. The generator creates a geographic heatmap when coordinates are available and otherwise summarizes the columns you provide.")
    uploaded = st.file_uploader("Choose a data file", type=["csv", "xlsx"], key="generated_map_upload")
    if uploaded is not None:
        try:
            frame = read_crash_file(uploaded, uploaded.name)
            if looks_like_data_dictionary(frame, uploaded.name):
                st.warning("This file is a data dictionary: it describes the dataset's fields but does not contain crash records or coordinates, so it cannot produce a crash map.")
                st.caption("Upload the actual crash records CSV (the file named h9gi-nx95.csv), not MVCollisionsDataDictionary_20190813_ERD.csv.")
                st.link_button("Open the NYC crash records download page", "https://data.cityofnewyork.us/Public-Safety/Motor-Vehicle-Collisions-Crashes/h9gi-nx95/data")
            elif frame.empty or len(frame.columns) == 0:
                st.warning("This file has no data rows to visualize.")
            else:
                st.caption(f"{len(frame):,} rows · {len(frame.columns):,} columns")
                points, coordinate_info = coordinate_records(frame)
                if points is not None and not points.empty:
                    st.markdown("**Geographic heatmap** · plotted from the latitude and longitude values in your file.")
                    if coordinate_info["valid"] < len(frame):
                        st.caption(f"Showing {coordinate_info['valid']:,} rows with valid coordinates; {len(frame) - coordinate_info['valid']:,} rows have missing or invalid coordinates.")
                    heat = pdk.Layer("HeatmapLayer", data=points, get_position="[longitude, latitude]", get_weight=1, radius_pixels=42, intensity=1.15, threshold=0.035)
                    point_layer = pdk.Layer("ScatterplotLayer", data=points, get_position="[longitude, latitude]", get_radius=30, get_fill_color=[26, 75, 160, 150], pickable=True)
                    center = [float(points["longitude"].median()), float(points["latitude"].median())]
                    deck = pdk.Deck(layers=[heat, point_layer], initial_view_state=pdk.ViewState(latitude=center[1], longitude=center[0], zoom=10), tooltip={"text": "{label}"}, map_style="light")
                    st.pydeck_chart(deck, width="stretch", height=540)
                else:
                    st.markdown("**Data pattern view** · this file has no usable coordinates, so the chart summarizes its values without assigning invented map locations.")
                    categories = categorical_columns(frame)
                    numeric = numeric_columns(frame)
                    if categories:
                        group_column = st.selectbox("Group records by", categories, key="generated_group_column")
                        measures = ["Record count"] + numeric
                        measure = st.selectbox("Measure", measures, key="generated_pattern_measure")
                        working = frame.loc[frame[group_column].notna()].copy()
                        if measure == "Record count":
                            grouped = working.groupby(group_column).size().sort_values(ascending=False).head(30)
                            value_name = "Records"
                        else:
                            working[measure] = pd.to_numeric(working[measure], errors="coerce")
                            grouped = working.groupby(group_column)[measure].sum(min_count=1).dropna().sort_values(ascending=False).head(30)
                            value_name = f"Total {measure}"
                        if not grouped.empty:
                            labels = [str(value)[:60] for value in grouped.index]
                            height = max(3.2, min(9, 0.32 * len(grouped) + 1.5))
                            fig, ax = plt.subplots(figsize=(10, height))
                            ax.barh(labels[::-1], grouped.to_numpy()[::-1], color="#d95f4b")
                            ax.set_xlabel(value_name)
                            ax.set_ylabel(str(group_column)[:60])
                            ax.grid(axis="x", alpha=0.22)
                            fig.tight_layout()
                            st.pyplot(fig, clear_figure=True)
                            plt.close(fig)
                            table = grouped.rename(value_name).rename_axis("Category").reset_index()
                            table["Category"] = table["Category"].astype(str)
                            st.dataframe(table, width="stretch", hide_index=True)
                        else:
                            st.info("There are no populated values to summarize in that column.")
                    elif numeric:
                        number_column = st.selectbox("Numeric column", numeric, key="generated_numeric_column")
                        values = pd.to_numeric(frame[number_column], errors="coerce").dropna()
                        if not values.empty:
                            bins = pd.cut(values, bins=min(20, max(1, values.nunique()))).value_counts(sort=False)
                            labels = [str(interval) for interval in bins.index]
                            fig, ax = plt.subplots(figsize=(10, 4.5))
                            ax.bar(range(len(bins)), bins.to_numpy(), color="#d95f4b")
                            ax.set_xticks(range(len(bins)), labels, rotation=45, ha="right")
                            ax.set_xlabel(str(number_column)[:60])
                            ax.set_ylabel("Records")
                            ax.grid(axis="y", alpha=0.22)
                            fig.tight_layout()
                            st.pyplot(fig, clear_figure=True)
                            plt.close(fig)
                        else:
                            st.info("That numeric column has no usable values.")
                    else:
                        st.info("The file has rows, but no populated values that can be grouped into a chart.")
                with st.expander("Preview uploaded rows"):
                    st.dataframe(frame.head(100), width="stretch", hide_index=True)
        except Exception as exc:
            st.error(f"This file could not be loaded or visualized: {exc}")

with st.expander("Sources and notes"):
    st.markdown("""
Toronto data comes from the [City of Toronto Open Data Portal](https://open.toronto.ca/dataset/motor-vehicle-collisions-involving-killed-or-seriously-injured-persons/).

Maps summarize historical reports in their source coverage. They do not forecast individual crashes. Uploaded data is plotted geographically only when usable coordinates are present.
""")
