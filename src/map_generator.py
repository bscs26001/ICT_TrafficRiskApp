"""Best-effort visualizations for user supplied tables without inventing geography."""
import re

import pandas as pd


LAT_ALIASES = ("latitude", "lat", "y", "wgs84latcoord")
LON_ALIASES = ("longitude", "lon", "lng", "x", "wgs84loncoord")
LABEL_ALIASES = (
    "road", "roadname", "street", "streetname", "onstreetname", "location",
    "address", "district", "city", "town", "municipality", "county", "province",
    "state", "region", "country", "borough", "neighbourhood", "locality",
)
DISTRICT_ALIASES = ("district", "districtname", "adm2", "admin2", "tehsil")


def normalize_name(value):
    return re.sub(r"[^a-z0-9]", "", str(value).casefold())


def find_column(columns, aliases):
    lookup = {normalize_name(column): column for column in columns}
    return next((lookup[a] for a in aliases if a in lookup), None)


def coordinate_records(frame):
    """Return valid coordinate rows and column information; labels are optional."""
    lat_col = find_column(frame.columns, LAT_ALIASES)
    lon_col = find_column(frame.columns, LON_ALIASES)
    if not lat_col or not lon_col:
        return None, {"latitude": lat_col, "longitude": lon_col, "valid": 0}
    out = pd.DataFrame(index=frame.index)
    out["latitude"] = pd.to_numeric(frame[lat_col], errors="coerce")
    out["longitude"] = pd.to_numeric(frame[lon_col], errors="coerce")
    valid = out["latitude"].between(-90, 90) & out["longitude"].between(-180, 180)
    out = out.loc[valid].copy()
    label_col = find_column(frame.columns, LABEL_ALIASES)
    if label_col:
        out["label"] = frame.loc[out.index, label_col].fillna("Location not named").astype(str).str.strip()
    else:
        out["label"] = [f"Record {i + 1}" for i in range(len(out))]
    return out.reset_index(drop=True), {"latitude": lat_col, "longitude": lon_col, "label": label_col, "valid": len(out)}


def matching_district_column(frame, boundaries):
    """Find a column whose values match the bundled Punjab district polygons."""
    names = {
        normalize_name(feature.get("properties", {}).get("shapeName", ""))
        for feature in boundaries.get("features", [])
    }
    names.discard("")
    best = (None, 0, None)
    for column in frame.columns:
        values = frame[column].dropna().astype(str).str.strip()
        if not len(values):
            continue
        keys = values.map(normalize_name)
        matched = keys.isin(names)
        count = int(matched.sum())
        if count > best[1]:
            best = (column, count, matched)
    if best[1] == 0:
        return None, 0, None
    return best


def categorical_columns(frame, max_unique=200):
    result = []
    for column in frame.columns:
        if not pd.api.types.is_numeric_dtype(frame[column]) and frame[column].nunique(dropna=True) <= max_unique:
            result.append(column)
    return result


def numeric_columns(frame):
    return [column for column in frame.columns if pd.api.types.is_numeric_dtype(frame[column])]


def looks_like_data_dictionary(frame, filename=""):
    """Detect schema/metadata exports that describe a dataset but contain no events."""
    name = str(filename).casefold()
    if any(marker in name for marker in ("dictionary", "metadata", "schema")):
        return True
    sample = " ".join(
        str(value).casefold()
        for value in frame.head(20).fillna("").to_numpy().ravel()
    )
    markers = (
        "data dictionary for relational datasets",
        "a relational database is a set of data tables",
        "primary keys and foreign keys",
        "mv-collisions - crash",
        "detailed description",
    )
    return sum(marker in sample for marker in markers) >= 2
