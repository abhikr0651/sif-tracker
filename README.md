# SIF Daily Tracker

A daily tracker of every live Specialised Investment Fund (SIF) in India, built for circulation to RMs.
Data comes from sif360.com, which sources its NAVs from AMFI.

**Live dashboard:** https://abhikr0651.github.io/sif-tracker/
**Latest Excel:** https://abhikr0651.github.io/sif-tracker/SIF_Tracker_latest.xlsx

## How it runs

GitHub Actions runs `.github/workflows/daily.yml` every day at **08:30 IST** (03:00 UTC), with a backup run at 12:00 IST in case GitHub skips the morning slot. AMFI publishes NAVs late the previous evening, so each morning's build carries the previous business day's NAVs. Each run:

1. fetches fresh data from sif360.com and builds the dashboard and workbook (`python build.py`)
2. commits `data/state.json`, the tracker's memory of known funds, NFOs and filings, back to the repository
3. publishes the `output/` folder to GitHub Pages at the link above

No computer needs to be on. The run uses GitHub's servers.

## What gets published

| File | What it is |
|---|---|
| `index.html` (the dashboard link) | Self-contained dashboard. Works offline and as an email attachment, with a **Download Excel** button built in |
| `SIF_Tracker_latest.xlsx` | Formatted workbook, always the newest |
| `SIF_Tracker_YYYY-MM-DD.xlsx` | The same workbook under that day's date, for circulation |

**Workbook sheets:** Summary (KPIs, category averages as live formulas, benchmarks, what's new) ·
Performance (1D/1W/1M/3M/6M/1Y/since launch, CAGR, volatility, max drawdown, AUM, TER) · Allocation ·
Monthly Returns heatmap · Live NFOs · Upcoming NFOs · SEBI Filings pipeline · Fund Details · TER · Disclaimer.
Every sheet and every dashboard page is grouped by SIF category.

## Strategic allocation

`data/strategy_allocation.json` holds each fund's strategy split (for example Prism: collars 30–35%, merger arbitrage 10–20%,
InvITs/REITs 0–20%), with sources. Each fund is labelled by basis:

- **AMC strategy split**: sleeves published by the AMC (or supplied by the internal team)
- **Scheme limits**: asset-class ranges from the scheme document. Funds not in the file get these automatically from SIF360's portfolio field
- **SEBI category limits**: used only when neither of the above is available

To add or correct a fund, edit its entry in that file on GitHub (pencil icon, then **Commit changes**). The next daily run picks it up.

## How new funds get picked up automatically

On each run the tracker:
- reads the full **Launched SIFs** list, so any newly launched fund is added with its full NAV history
- compares the list against `data/state.json` and logs **New SIF launched / NFO opened / NFO announced / Filed with SEBI** events
- flags funds as **NEW** (yellow in Excel, badge in HTML) for 14 days after they appear, or 30 days after launch
- keeps its own history of SEBI filings (the site only shows the latest month) and marks each one Awaiting NFO, NFO open or Launched

Don't delete `data/state.json`: without it the tracker loses its history and treats the next run as a fresh start.

## Day-to-day

- **Check today's run:** open https://github.com/abhikr0651/sif-tracker/actions. A green tick means the site was updated.
- **Refresh outside the schedule:** on that page, open **SIF Tracker daily build**, click **Run workflow**, then **Run workflow** again. The site updates in about two minutes.
- **Change the time:** edit the `cron` line in `.github/workflows/daily.yml`. Times are in UTC, so 03:00 UTC is 08:30 IST.
- **If a run fails:** GitHub emails the account owner, and the website keeps the previous day's data until the next successful run. The run's log on the Actions page shows the error. A failure usually means sif360.com changed its page layout and the fetcher in `fetch_data.py` needs updating.

## Running it on a computer (optional)

Not needed for the hosted setup, but useful for testing changes:

```bash
./run_daily.sh                        # fetch + build into output/ (about 1 minute)
.venv/bin/python build.py --offline   # rebuild from the last fetch, no network
```

`install_schedule.sh` can set up a daily run on a Mac instead of GitHub (`./install_schedule.sh`, remove with `./install_schedule.sh --remove`). Don't use both at once: each keeps its own `data/state.json`, so their "what's new" logs would drift apart.

## Notes
- Figures are for the Regular plan, Growth option. Returns under 1 year are absolute; since-launch is measured from the issue price (₹10, or ₹1,000).
- If sif360.com changes its page layout, the build stops with an error rather than publishing incomplete data. Warnings from partly failed fetches appear at the bottom of the workbook's Notes sheet.
- The dashboard link is public: anyone with the URL can open it.
- For internal use only. Not investment advice.
