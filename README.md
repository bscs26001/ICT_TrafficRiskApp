# Road safety maps

The app has two tabs: a street heatmap built from the Toronto collision records included with the project, and a map generator for CSV or Excel files.

## Run it on Windows

In PowerShell, open this folder and run:

```powershell
py -3.15 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
streamlit run app.py
```

Use `py --list` if you need to see which Python versions are installed. Python 3.12 can be used instead by changing the first command to `py -3.12 -m venv .venv`.

## Street heatmap

The included Toronto killed-or-seriously-injured collision records contain road names and coordinates. Search a road or intersection, choose a crash type and years, and inspect recorded locations. Counts are historical reports and are not adjusted for traffic volume, so they are not a crash chance per journey.

## Map generator

The map generator accepts CSV and Excel files, including CSVs saved with common Windows encodings. With latitude and longitude it draws a geographic heatmap; a road or street column is optional. Without usable coordinates, it creates a category or numeric pattern chart. That fallback is non-geographic: the app does not invent crash locations from unrelated columns or model predictions.

## Data source

Toronto KSI records: [City of Toronto Open Data Portal](https://open.toronto.ca/dataset/motor-vehicle-collisions-involving-killed-or-seriously-injured-persons/), Open Government Licence – Toronto.

## Mobile use

This is a responsive web app. Host it online, then open its HTTPS address in a phone browser. It is not an Android APK or iOS App Store application.
