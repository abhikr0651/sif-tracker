"""Equity exposure for the Strategy tab.

Two measures, both refreshed automatically:

1. Disclosed net equity (monthly). Read from AMC factsheets whose link can be predicted each month.
   Today that is ICICI Prudential's iSIF factsheet: for each fund, net equity = gross equity shares
   + the derivative column on the "Equity Shares" line. Results are kept in data/net_exposure.json;
   a month is only downloaded once, and a failed download keeps the last good figures.

2. Estimated equity exposure (daily) for every fund: the beta of the fund's daily NAV returns to the
   Nifty 500 over the last ~3 months (63 trading days). A fund that moves 0.6% for every 1% move in
   the index behaves like ~60% net equity. Nifty 500 closes come from Yahoo Finance and are cached in
   data/index_history.json so an outage does not break the build.
"""
import io
import json
import os
import re
import urllib.request
from datetime import date, datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
STORE = os.path.join(HERE, "data", "net_exposure.json")
INDEX_STORE = os.path.join(HERE, "data", "index_history.json")
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
BETA_DAYS = 63

ISIF_URL = "https://www.icicipruamc.com/blob/downloads/Files/sif%20factsheets/iSIF%20Factsheet%20{month}%20{year}.pdf"
ISIF_FUNDS = [  # (header text in the factsheet, slug) in factsheet order
    ("iSIF Equity Long-Short Fund", "isif-equity-long-short-fund"),
    ("iSIF Equity Ex-Top 100 Long-Short Fund", "isif-equity-ex-top-100-long-short-fund"),
    ("iSIF Hybrid Long-Short Fund", "isif-hybrid-long-short-fund"),
    ("iSIF Active Asset Allocator Long-Short Fund", "isif-active-asset-allocator-long-short-fund"),
]


def _get(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _load(path, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def _save(path, obj):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False)


def _month_ends(today, n=3):
    """The last n completed months, newest first, as date objects (month-end)."""
    out, d = [], today.replace(day=1) - timedelta(days=1)
    for _ in range(n):
        out.append(d)
        d = d.replace(day=1) - timedelta(days=1)
    return out


# ------------------------------------------------------------------ disclosed (factsheets)
def parse_isif(text):
    """Return {slug: net_equity_pct} from the text of an iSIF monthly factsheet."""
    t = re.sub(r"[ \t]+", " ", text)
    out = {}
    for m in re.finditer(r"Equity Shares\s+(-?\d+(?:\.\d+)?)%\s+(-?\d+(?:\.\d+)?)%", t):
        before = t[:m.start()]
        # the fund this table belongs to = the fund heading that appears last before it
        owner = max(ISIF_FUNDS, key=lambda h: before.rfind(h[0]))
        if before.rfind(owner[0]) < 0 or owner[1] in out:
            continue
        net = float(m.group(1)) + float(m.group(2))
        if -30 <= net <= 110:
            out[owner[1]] = round(net, 1)
    return out


def _pdf_text(blob):
    from pypdf import PdfReader
    r = PdfReader(io.BytesIO(blob))
    return "\n".join((p.extract_text() or "") for p in r.pages)


def refresh_disclosed(log=print, today=None):
    """Download any factsheet month not yet stored. Returns the store {slug: {v, asof, src}}."""
    today = today or date.today()
    store = _load(STORE, {"funds": {}, "checked": {}})
    funds, checked = store.setdefault("funds", {}), store.setdefault("checked", {})
    for me in _month_ends(today):
        key = me.strftime("%Y-%m")
        have = [s for _, s in ISIF_FUNDS if funds.get(s, {}).get("asof", "") >= me.isoformat()]
        if len(have) == len(ISIF_FUNDS):
            break  # newest month already stored
        # avoid hammering: try a missing month at most once a day
        if checked.get("isif:" + key) == today.isoformat():
            continue
        checked["isif:" + key] = today.isoformat()
        url = ISIF_URL.format(month=me.strftime("%B"), year=me.year)
        try:
            blob = _get(url)
            if not blob.startswith(b"%PDF"):
                raise ValueError("not a PDF")
            nets = parse_isif(_pdf_text(blob))
        except Exception as e:  # not published yet, or layout change
            log(f"  iSIF factsheet {key}: not available ({str(e)[:60]})")
            continue
        for slug, v in nets.items():
            store.setdefault("history", {}).setdefault(slug, {})[me.isoformat()] = v
            if funds.get(slug, {}).get("asof", "") < me.isoformat():
                funds[slug] = {"v": v, "asof": me.isoformat(), "src": f"iSIF factsheet, {me.strftime('%B %Y')}"}
        log(f"  iSIF factsheet {key}: net equity for {len(nets)} funds")
        if nets:
            break
    _save(STORE, store)
    return funds


# ------------------------------------------------------------------ estimated (beta from NAVs)
def _yahoo(symbol):
    """Yahoo chart API, trying both hosts with backoff (it rate-limits shared CI addresses)."""
    import time
    err = None
    for attempt, host in enumerate(["query1", "query2"]):
        if attempt:
            time.sleep(10 * attempt)
        try:
            return json.loads(_get(f"https://{host}.finance.yahoo.com/v8/finance/chart/{symbol}?range=1y&interval=1d", 30))
        except Exception as e:
            err = e
    raise err


def refresh_index(log=print):
    """Nifty 500 daily closes {YYYY-MM-DD: close}, merged into the cached copy."""
    hist = _load(INDEX_STORE, {})
    try:
        raw = _yahoo("%5ECRSLDX")
        res = raw["chart"]["result"][0]
        ts, closes = res["timestamp"], res["indicators"]["quote"][0]["close"]
        added = 0
        for t, c in zip(ts, closes):
            if c is None:
                continue
            d = (datetime.utcfromtimestamp(t) + timedelta(hours=5, minutes=30)).date().isoformat()
            if hist.get(d) != round(c, 2):
                hist[d] = round(c, 2)
                added += 1
        _save(INDEX_STORE, dict(sorted(hist.items())))
        log(f"  Nifty 500 history: {len(hist)} days ({added} new/updated)")
    except Exception as e:
        log(f"  Nifty 500 history: Yahoo failed ({str(e)[:40]}), trying NSE daily files")
    # NSE's daily index-close file fills any recent gap (Yahoo rate-limits CI servers).
    filled = 0
    today = date.today()
    for back in range(0, 15):
        d = today - timedelta(days=back)
        if d.weekday() >= 5 or d.isoformat() in hist:
            continue
        try:
            txt = _get(f"https://nsearchives.nseindia.com/content/indices/ind_close_all_{d.strftime('%d%m%Y')}.csv", 20).decode("utf-8", "ignore")
        except Exception:
            continue  # holiday, not published yet, or blocked
        for line in txt.splitlines():
            parts = line.split(",")
            if parts and parts[0].strip().lower() == "nifty 500" and len(parts) > 5:
                try:
                    hist[d.isoformat()] = round(float(parts[5]), 2)
                    filled += 1
                except ValueError:
                    pass
    if filled:
        _save(INDEX_STORE, dict(sorted(hist.items())))
    log(f"  Nifty 500 history: {len(hist)} days, latest {max(hist) if hist else '-'} ({filled} from NSE)")
    return hist


def beta(navs, index, days=BETA_DAYS):
    """Beta of daily fund returns to daily index returns over the last `days` common dates.
    Returns (beta, n_days, last_date) or (None, n, None) when there is too little history."""
    nav = {x["date"]: x["nav"] for x in navs if x.get("nav")}
    common = sorted(d for d in nav if d in index)
    pairs = []
    for a, b in zip(common, common[1:]):
        fr = nav[b] / nav[a] - 1
        ir = index[b] / index[a] - 1
        pairs.append((fr, ir))
    pairs = pairs[-days:]
    if len(pairs) < 30:
        return None, len(pairs), None
    n = len(pairs)
    mf = sum(p[0] for p in pairs) / n
    mi = sum(p[1] for p in pairs) / n
    cov = sum((f - mf) * (i - mi) for f, i in pairs) / n
    var = sum((i - mi) ** 2 for _, i in pairs) / n
    if var <= 0:
        return None, n, None
    return cov / var, n, common[-1]
