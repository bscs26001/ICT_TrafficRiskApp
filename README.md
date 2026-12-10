# Road safety heatmap

A mobile-friendly crash history explorer. The default screen automatically loads the included, geolocated Toronto killed-or-seriously-injured (KSI) dataset and displays an interactive heatmap, crash-type filters, a year filter, and roads/intersections with the most recorded crashes. No data upload is needed to see the map.

The project also includes Pakistan Rescue 1122 records. They provide valuable Rawalpindi injury and cause patterns, but have no road names or coordinates. The app displays those Pakistan summaries separately and never pretends that Toronto locations are in Pakistan. A Pakistan road heatmap requires a Pakistan crash file with verified road/intersection names and coordinates.

## First run (Windows PowerShell)

Open PowerShell in the project folder:

```powershell
py -3.15 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
streamlit run app.py
```

The heatmap appears automatically using `data/Motor Vehicle Collisions with KSI Data - 4326.csv`. If desired, import Pakistan's source rows once to activate its summaries:

```powershell
python -m src.ingest --file data/RTA.csv
```

Then reload the app. If `py -3.15` is not available, use `py --list` to check installed versions, then create the environment with the supported Python version you installed, for example `py -3.12 -m venv .venv`. macOS/Linux users can create the environment with `python3 -m venv .venv` and activate it with `source .venv/bin/activate`.

## Heatmap and road totals

The default map is Toronto, Canada, and only includes killed-or-seriously-injured collisions. It groups rows sharing a collision ID so that multiple injured people in one collision are not counted as separate crashes. Brighter/warmer map areas show clusters of recorded collision locations. Choose a crash type and year range to explore patterns. The table ranks named roads/intersections by the number of crashes in the selected data.

An optional sidebar upload can replace the displayed map for that session with another CSV or XLSX that has latitude, longitude, a road/location name, and crash type. Common Toronto field names are supported. The included Toronto dataset works out of the box; users do not need to supply it themselves.

The default dataset is from the [City of Toronto Open Data Portal](https://open.toronto.ca/dataset/motor-vehicle-collisions-involving-killed-or-seriously-injured-persons/) and is published under the Open Government Licence – Toronto. Preserve attribution and check the portal's current licence terms if redistributing the data.

## How to interpret the results

The map describes recorded historical crashes. It does not calculate crash probability for each trip or prove a road is dangerous. Counts are not adjusted for traffic volume, road length, reporting coverage, or differences between datasets. Compare only datasets with compatible locations, time periods, and definitions.

The supplied Pakistan `RTA.csv` has repeated `EcNumber` values across dates/years and lacks road names/coordinates. Its totals are shown as source rows, not unique crashes. Do not add guessed locations to it. Existing synthetic demo records in an older SQLite database are not used in the heatmap or Pakistan source summaries.

## Mobile and hosting

This is a responsive Streamlit web app, not a native Android APK or iOS App Store app. Deploy it to a web host, then open its HTTPS address on a phone. Android users may be able to add that page to their home screen. The included data CSV must be committed with the project so the hosted app can load it automatically. A native store app would require a separate mobile client.
