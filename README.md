# 2026 Augusta Masters Fantasy Golf Tracker

An automated ETL pipeline and interactive Streamlit dashboard for tracking a live 8-manager fantasy golf draft during the 2026 Masters Tournament. The system ingests live scoring from both ESPN and the official Masters JSON feed, applies custom league cut penalties and baseline persistence rules, logs hole-by-hole progression to Google Sheets, and renders mobile-friendly tournament visualizations.

---

## Architecture & Pipeline Overview

The project consists of three core Python modules orchestrated via GitHub Actions and backed by Google Sheets (`Augusta_Masters_2026`):

1. **Live Standings Scraper (`masters.py`)**
   - Scrapes live player scores and hole status (`Thru`, `F`, `CUT`, `Pre`) from the ESPN golf leaderboard using `requests` and `BeautifulSoup4`.
   - Applies league scoring rules, including **+8 strokes per weekend round** (+8 on Saturday / Round 3, +16 total on Sunday / Round 4) for golfers who miss the cut (`CUT`).
   - Maintains fallback baseline persistence from prior-day tabs (`Thursday`, `Friday`, `Saturday`) and writes automated end-of-day (EOD) snapshots after 9:00 PM EST.
2. **Hole-by-Hole Trend Tracker (`trend_updater.py`)**
   - Queries the official 2026 Masters JSON feed (`https://www.masters.com/en_US/scores/feeds/2026/scores.json`) to extract hole-by-hole stroke arrays and round statuses (`roundStatus`).
   - Computes cumulative team to-par scores at each completed tournament hole (`1–72`), advancing a team's logged progress only up to the minimum hole completed across all active roster members (`min(thru_values)`), while treating cut players as finished (`18`) once active teammates tee off.
   - Deduplicates and appends new `(Hole, Manager, Score, Round)` records to the `TrendData` worksheet.
3. **Interactive Dashboard (`masters_dashboard.py`)**
   - Built with **Streamlit** and **Altair**, auto-refreshing every 60 seconds (`st_autorefresh`) with cached Google Sheets reads (`ttl=60`).
   - Displays current leader KPIs, color-coded official standings (Augusta Red for under par, Masters Green for even/over par), a horizontal score distribution chart, an interactive 72-hole tournament progression line chart with round dividers and mobile touch-zoom support, EOD snapshot charts, and expandable per-manager roster breakdowns.

---

## Repository Structure

    ├── .github/workflows/
    │   └── update.yml          # GitHub Actions workflow (Python 3.13, cron/manual trigger)
    ├── masters.py              # ESPN leaderboard scraper, cut penalty logic & EOD snapshots
    ├── trend_updater.py        # Official Masters JSON parser & hole-by-hole trend logger
    ├── masters_dashboard.py    # Streamlit + Altair live dashboard
    └── requirements.txt        # Python dependencies

---

## Google Sheets Schema (`Augusta_Masters_2026`)

The pipeline reads and writes across five worksheets inside a Google Sheet titled **`Augusta_Masters_2026`**:

| Worksheet | Purpose | Columns |
| :--- | :--- | :--- |
| **Sheet 1 (Active)** | Live standings & timestamp | Row 1: `Last Updated: MM/DD/YYYY HH:MM PM EST`<br>Row 2+: `Rank`, `Name`, `Total Score`, `Roster Breakdown` |
| **`TrendData`** | Hole-by-hole progression log | `Hole`, `Manager`, `Score`, `Round` |
| **`Thursday` / `Friday` / `Saturday`** | End-of-day frozen snapshots (9:00 PM EST) | `Rank`, `Name`, `Total Score`, `Roster Breakdown` |

---

## Setup & Local Execution

### 1. Google Cloud & Sheets Configuration
1. Create a Google Cloud Project, enable the **Google Sheets API** and **Google Drive API**, and generate a **Service Account JSON key**.
2. Create a Google Sheet named **`Augusta_Masters_2026`** with tabs for `TrendData` (with headers `Hole`, `Manager`, `Score`, `Round`), `Thursday`, `Friday`, and `Saturday`.
3. Share the Google Sheet with your service account's `client_email` with **Editor** permissions.

### 2. Installation

    git clone https://github.com/Benjamin-McKenzie/augusta-masters-2026.git
    cd augusta-masters-2026
    pip install -r requirements.txt

### 3. Environment Variables
Export the entire service account JSON credential string as `GCP_CREDS`:

    export GCP_CREDS='{"type": "service_account", "project_id": "...", ...}'

### 4. Running the Pipeline & Dashboard

    # Update live standings and EOD snapshots
    python masters.py

    # Log hole-by-hole progression to TrendData
    python trend_updater.py

    # Launch the Streamlit dashboard locally
    streamlit run masters_dashboard.py

---

## Automated Scheduling (GitHub Actions)

`.github/workflows/update.yml` runs on `ubuntu-latest` with **Python 3.13**, executing `masters.py` and `trend_updater.py` sequentially.
- **Secret Required:** Add `GCP_CREDS` under **Settings → Secrets and variables → Actions**.
- **Triggers:** Configured for `workflow_dispatch` (manual runs) and scheduled `cron` execution (`*/5 * * * *` during live tournament play).
