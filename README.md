# F1 Lap Intelligence — Big Data Analytics with PySpark

**Team:** Lina Mohamed (231005121) · Eman Sherif (231014120)

End-to-end PySpark analytics on **554,370 real Formula 1 laps (2018 – 2026)**: data-quality audit, cleaning and
outlier handling, 10 business questions, K-Means clustering (MLlib) and an interactive Streamlit dashboard.

**Supervised by:** Dr. Ahmed Said · Selected as **Best Project** in the Big Data course.

## Demo
![Dashboard overview](docs/dashboard_overview.jpg)

| 3D intro (Three.js) | Decision Advisor: recommendations for 5 roles |
|---|---|
| ![3D intro](docs/intro_3d.jpg) | ![Decision Advisor](docs/decision_advisor.jpg) |

Poster (A1): [docs/F1_Lap_Intelligence_Poster_A1.pdf](docs/F1_Lap_Intelligence_Poster_A1.pdf)

<img src="docs/poster.jpg" alt="Project poster" width="420">

## Dataset
| | |
|---|---|
| Source | [FastF1](https://docs.fastf1.dev) — open-source Python client for the official Formula 1 live-timing feed |
| Rows / columns | 554,370 laps × 24 columns (`data/raw/laps.csv`) |
| Time span | 2018 Australian GP → 2026 Abu Dhabi GP, all sessions (testing, practice, sprint, qualifying, race) |
| One row | one lap driven by one driver in one session |
| Datetime | `session_date` (from the event calendar) |
| Numerical | lap / sector times, speed traps, position, tyre age … |
| Categorical | driver, team, compound, session type, circuit, circuit type |
| Entity clustered | driver × Grand Prix weekend |

Reference tables in `data/reference/`:
* `event_calendar.csv` — season, event, round, date, Grand Prix, circuit, country, street/permanent.
* `driver_teams.csv` — driver → team per season, by round range (mid-season seat changes).

2023 – 2026 rows were compiled from the official calendars and entry lists; 2018 – 2022 rows come from the official
race calendars and race classifications published through the [Jolpica-Ergast F1 API](https://api.jolpi.ca/ergast/).
Drivers who only drove in practice are mapped to "Reserve / Rookie".
One FastF1 session label, `2020-emilia-romagna-practice` (Imola 2020 had a single practice session), was normalised
to `2020-emilia-romagna-practice-1` so that every session key follows the same pattern.

## Project files
| File | What it is |
|---|---|
| `notebook.ipynb` | the analysis: A dataset & EDA · B preprocessing · C 10 business questions · E insights · Bonus K-Means |
| `dashboard.py` | Streamlit dashboard (8 pages, filters in the sidebar) |
| `src/f1lab/pipeline.py` | the notebook's cleaning and feature steps as functions, used by the dashboard |
| `assets/` | dashboard intro (3D, Three.js — MIT licence), sound and animation layer |
| `outputs/` | clustering results saved by the notebook's Bonus section and shown on the dashboard's Driver DNA page |
| `report.pdf` | findings, dashboard screenshots and recommendations |
| `requirements.txt` | Python dependencies |

How they connect: the notebook and the dashboard both read `data/raw/laps.csv` + `data/reference/` and apply the
same cleaning steps. The notebook's K-Means results (`outputs/clusters.csv`, `cluster_profiles.csv`,
`cluster_k.csv`) are displayed by the dashboard. All aggregation is done in PySpark; only small aggregated results
are converted to pandas for plotting.

## How to run
Requirements: **Python 3.12** and **Java 17** (e.g. Temurin from adoptium.net).

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

**Notebook:** open `notebook.ipynb` in VS Code or Jupyter, select the `.venv` kernel and *Run All* (≈ 5 min).
Run it before opening the dashboard's Driver DNA page, which shows the clustering results it saves.

**Dashboard:** double-click `run_dashboard.bat` (Windows) — it sets Java and Python and opens
http://localhost:8501. Or: `.venv\Scripts\python -m streamlit run dashboard.py`.
The first start cleans the data with PySpark and caches it in `data/processed/` (≈ 2–3 min); later starts take ≈ 30 s.
Click **START ENGINE** for the intro (sound on), or open `http://localhost:8501/?intro=0` to skip it.

Windows note: Spark needs `winutils.exe` to write Parquet. Without it the notebook prints "Parquet write failed" and
carries on; the dashboard caches its data with pyarrow instead, so nothing else is needed.
