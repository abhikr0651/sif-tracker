# SIF Daily Tracker

A personal project: a daily tracker of every live Specialised Investment Fund (SIF) in India. For information and learning
only. Not investment advice.

**Live site:** https://abhikr0651.github.io/sif-tracker/
**Latest Excel:** https://abhikr0651.github.io/sif-tracker/SIF_Tracker_latest.xlsx

## Where the data comes from

| Data | Source | How often |
|---|---|---|
| Fund list, category, open-ended/interval, NAV history, all returns | AMFI's NAV file and NAV-history API (`fetch_amfi.py`) | daily |
| Expense ratios, NFO dates, objective | AMFI's website API (`fetch_official.py`) | daily |
| SEBI filings | SEBI's list of mutual fund filings (`fetch_official.py`) | daily |
| Index levels | NSE's daily closing file (`fetch_exposure.py`): NIFTY 50, NIFTY 500, NIFTY MidSmallcap 400, price indices | daily |
| Industry and category AUM | AMFI's monthly report (`fetch_aum.py`) | monthly |
| Fund AUM and month-end portfolios | Fund houses' own files (`fetch_portfolios.py`, stored in `data/portfolios.json`) | monthly |
| Exit load, exit days, managers, risk band | `data/verified_facts.json`, checked against the documents; `data/fund_facts.json` for the rest | when documents change |
| What each fund allows and plans | `data/amc_ranges.json`, from offer documents and fund house presentations | by hand |
| What each fund has held | `data/strategy_allocation.json` | by hand, once a month |
| Tax notes | `data/taxation.json` | when reviewed |
| Videos | `videos/`, listed in `data/videos.json` | by hand |

Some earlier months in `data/strategy_allocation.json`, and the first portfolio of MSIF Equity and Eminence Hybrid, were read
from third-party trackers. The site, the PDFs and the workbook mark them as third-party. Replace them when the fund house's own document is found.

If a source is down or changes its layout, the last good copy stays, the page says how old it is, and the build goes on. A
feed that finds nothing never overwrites good data. If AMFI's NAV file itself cannot be read, the last saved NAVs are used.

## How it runs

GitHub Actions runs `.github/workflows/daily.yml` every day at **08:30 IST** (03:00 UTC), with a backup run at 12:00 IST. Each run:

1. builds the site into `output/` (`python build.py`)
2. checks it (`python prepublish.py`). If anything is wrong, nothing is published, the live site stays as it was, and an issue is opened
3. saves the day's data back to the repository
4. publishes `output/` to GitHub Pages

The check blocks, among other things: a sharp fall in the number of funds, AUM or expense ratios; a NAV of zero or below; index
returns that do not match NSE; two views that disagree on exit terms or tax; broken links; a PDF longer than one page; anything loaded
from another website. It only warns about facts checked more than 75 days ago or changed in AMFI's documents since.
If a big fall is real (for example, several funds merged), run the workflow by hand and tick the box to accept it.

## What gets published

| File | What it is |
|---|---|
| `index.html` | The dashboard |
| `funds/<fund>.html` | One plain page per fund, which search engines can read |
| `about.html`, `sources.html`, `glossary.html`, `disclaimer.html`, `terms.html`, `privacy.html`, `contact.html`, `copyright.html` | Information pages (text in `pages.py`) |
| `onepagers/<fund>.pdf` | One-page PDF per fund |
| `SIF_Tracker_latest.xlsx` | The workbook, always the newest. The same file is also there under the day's date |
| `videos/` | The videos and their pictures |
| `sitemap.xml`, `robots.txt`, `404.html`, `assets/`, `licences/` | For search engines, sharing and licence texts |

**Workbook sheets:** Summary, Performance, Allocation, Strategy, Strategy Split, Holdings, Monthly Returns, Live / Upcoming / Closed NFOs,
SEBI Filings, Fund Details, TER, About.

## Moving to your own domain

1. In `site_config.json`, change `site_url` (keep the slash at the end). Every page, PDF, workbook, share link and the sitemap follow.
2. In the repository's **Settings > Pages**, enter the domain and tick **Enforce HTTPS**. At the domain seller, add the DNS records GitHub shows.
3. If you leave GitHub Pages, also change `host_name` and `host_privacy_url`, because the Privacy page names the host.

Other settings in the same file: `site_name`, `contact_url`, and `show_index_data`. Set `show_index_data` to `false` to remove index levels,
index returns and "Est. equity exposure" everywhere. Do that before earning money from the site unless you have an index-data licence.

## Once a month, when fund houses publish

1. **Portfolios.** iSIF, Diviniti and Dyna are read automatically. For the others, download the factsheet or portfolio file from the fund house
   and run `.venv/bin/python fetch_portfolios.py import FILE --url "LINK"`. qsif is read by hand too: its files sit under a folder that its robots.txt asks automated visitors to leave alone.
2. **Allocation.** Update the fund's entry in `data/strategy_allocation.json`. `basis` says where the ranges come from: `kept` (lowest and highest level at past month-ends;
   `read` says which months), `first` (first portfolio), `plan` (new fund, no portfolio yet), `strategy` (the fund house's own split). `now` is the latest portfolio and `open_by_month` is net equity by month.
   The fund house's own range is always shown first; what a fund has held is history, not a limit.
3. **Facts.** Check `data/verified_facts.json` when the build warns that an entry is old or that AMFI's document has changed, and update `checked`.
4. **Corrections.** If you corrected something a reader could have relied on, add a line to `data/corrections.json`. It shows on the Contact and corrections page.

## Videos

One opening film, guides, nine on strategies, and one for each fund. Any video has its own link, for example
https://abhikr0651.github.io/sif-tracker/#v=altiva-hybrid-long-short-fund (the **Copy link** button in the player gives it).

- **Take one off the site:** in `data/videos.json`, add `"hide": true,` to its entry
- **Replace one:** upload a new file with the same name into `videos/` (and its picture into `videos/posters/`)
- **Add one for a new fund:** upload `videos/<fund slug>.mp4` and `videos/posters/<fund slug>.jpg`, then add an entry to `data/videos.json`

Keep each file under 25 MB. GitHub Pages has a soft limit of 100 GB of downloads a month and limits on commercial use, so plan other hosting for the videos before earning money from the site.

## New funds

A fund is added by itself on the day AMFI publishes its first NAV, with facts from AMFI. It is marked **New** for 30 days. Add its entries to the
files in `data/` for the strategy, allocation, tax and checked facts. `data/state.json` is the tracker's memory of known funds, NFOs and filings: do not delete it.

## Running it on a computer (optional)

```bash
./run_daily.sh                        # fetch, build into output/ and check (3 to 5 minutes)
.venv/bin/python build.py --offline   # rebuild from the last fetch, no network
.venv/bin/python build.py --offline --no-pdf   # the same without the PDFs, a few seconds
.venv/bin/python prepublish.py        # the check on its own
```

`install_schedule.sh` can set up a daily run on a Mac instead of GitHub (remove with `./install_schedule.sh --remove`). Don't use both at once: each keeps its own `data/state.json`.

- **Check today's run:** https://github.com/abhikr0651/sif-tracker/actions. A green tick means the site was updated.
- **Refresh outside the schedule:** on that page, open **SIF Tracker daily build**, then **Run workflow**.
