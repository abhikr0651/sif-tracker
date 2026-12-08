# SIF Daily Tracker

A daily tracker of every live Specialised Investment Fund (SIF) in India, built for circulation to RMs.
Data comes from sif360.com, which sources its NAVs from AMFI.

## What you get (in `output/`)

| File | What it is |
|---|---|
| `index.html` | Self-contained dashboard. Works offline and as an email attachment, with a **Download Excel** button built in |
| `SIF_Tracker_latest.xlsx` | Formatted workbook, always the newest |
| `SIF_Tracker_YYYY-MM-DD.xlsx` | Dated copy for circulation (the last 60 days are kept) |

**Workbook sheets:** Summary (KPIs, category averages as live formulas, benchmarks, top 5, what's new) ·
Performance (1D/1W/1M/3M/6M/1Y/since launch, CAGR, category rank, volatility, max drawdown, AUM, TER) ·
Monthly Returns heatmap · Live NFOs · Upcoming NFOs · SEBI Filings pipeline · Fund Details · TER · Notes.

## How new funds get picked up automatically

On each run the tracker:
- reads the full **Launched SIFs** list, so any newly launched fund is added with its full NAV history
- compares the list against `data/state.json` and logs **New SIF launched / NFO opened / NFO announced / Filed with SEBI** events
- flags funds as **NEW** (yellow in Excel, badge in HTML) for 14 days after they appear, or 30 days after launch
- keeps its own history of SEBI filings (the site only shows the latest month) and marks each one Awaiting NFO, NFO open or Launched

## Run it

```bash
./run_daily.sh                 # fetch + build (about 1 minute)
.venv/bin/python build.py --offline   # rebuild from the last fetch, no network
```

## Schedule it

**On this Mac** (runs daily at 08:30; AMFI publishes NAVs late the previous evening):
```bash
./install_schedule.sh          # or ./install_schedule.sh 9 0 for 09:00
./install_schedule.sh --remove
```
Logs are written to `logs/`.

**Hosted (optional):** push this folder to a GitHub repository and enable Pages (Source: GitHub Actions).
`.github/workflows/daily.yml` then builds every day at 08:30 IST and publishes the dashboard at a fixed URL you can share with RMs.

## Notes
- Figures are for the Regular plan, Growth option. Returns under 1 year are absolute; since-launch is measured from the issue price (₹10, or ₹1,000).
- If sif360.com changes its page layout, the build stops with an error and leaves the previous outputs in place. Check `logs/` and the warnings at the bottom of the Notes sheet.
- For internal use only. Not investment advice.
