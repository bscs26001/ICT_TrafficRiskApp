# Road Accident & Type Risk Assessment

A first-semester BS CS project prototype for exploring Rawalpindi road incident patterns. It uses SQLite, Streamlit, Open-Meteo's free APIs, a transparent heuristic until a trained model is available, and a reproducible synthetic seed so the app runs without downloads.

## Quick start

Use Python 3.10 or newer. From this directory:

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m src.ingest --seed-demo
python verify_project.py
streamlit run app.py
```

The app also seeds its SQLite database automatically on first run. To import the Harvard Dataverse Rawalpindi file (DOI `10.7910/DVN/4VGTDR`), place a CSV or XLSX at `data/rawalpindi_rta.csv` or pass its path:

```bash
python -m src.ingest --file data/rawalpindi_rta.csv
```

Column names are inferred from common variants. Review the inferred fields and mappings for the supplied workbook before using results. Regional aggregates go into `data/regional_context.csv` and the separate `regional_context` table; never append these aggregate rows to incident training data. Proxy/test records carry `is_proxy=1` and must be excluded from Pakistani training and public outputs.

## Team split (4–5 students)

1. Data inspection, cleaning, and column mapping.
2. SQLite schema, ingestion, and data provenance.
3. Weather API, cache, and lighting derivation.
4. Exploratory analysis and model pipeline in the notebook.
5. Streamlit dashboard, README, and integration (can be shared by a four-person team).

## Data and interpretation

The demo seed is synthetic and not an official Rawalpindi statistic. The public Harvard Dataverse record dataset is the intended primary incident source; first verify its license, column meanings, coverage, and any data-use conditions. Crash records may undercount incidents, particularly less severe events. Lighting can be derived from sun position/time where it is not observed, and weather can be joined from Open-Meteo rather than recorded by police. Such fields are labeled with provenance in the database. Regional sample numbers are illustrative placeholders and must be replaced before presentation as facts. Associations in the dashboard are descriptive and do not establish causation or individual crash probability.

Open-Meteo requests need internet access; the app uses a cached value or an `unknown` fallback when offline. No API key is required. SQLite is local and the app does not transmit accident records to Open-Meteo.

## Notebook and model

Run `jupyter notebook notebooks/01_eda_and_train.ipynb`. It inspects non-proxy rows, plots basic crosstabs, trains a class-balanced Random Forest, and writes `artifacts/risk_model.joblib`. If no trained bundle exists, the dashboard uses `heuristic-v0.1`; this is an illustrative relative score, not a calibrated probability.

## Streamlit Community Cloud

Push this folder to a GitHub repository, select `app.py` as the app entry point, and set the Python version to a supported version matching `requirements.txt`. The sample app uses a local SQLite file, which is ephemeral on hosted restarts; use a persistent database service for long-lived data. Do not upload restricted raw records or secrets to a public repository.
