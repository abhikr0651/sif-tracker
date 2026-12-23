"""Equity exposure for the Strategy tab.

Two measures, both refreshed automatically:

1. Disclosed net equity (monthly). Read from AMC factsheets whose link can be predicted each month.
   Today that is ICICI Prudential's iSIF factsheet: for each fund, net equity = gross equity shares
   + the derivative column on the "Equity Shares" line. Results are kept in data/net_exposure.json;
   a month is only downloaded once, and a failed download keeps the last good figures.

2. Estimated equity exposure (daily) for every fund: the beta of the fund's daily NAV returns to the
   Nifty 500 over the last ~3 months (63 trading days). A fund that moves 0.6% for every 1% move in
   the index behaves like ~60% net equity.

Index closes come only from NSE's own daily closing file (one small CSV per trading day) and are kept in
data/index_history.json, so an outage does not break the build. site_config.json's show_index_data switches them off.
"""
import io
import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import date, timedelta

import metrics
from config import HERE, USER_AGENT as UA

STORE = os.path.join(HERE, "data", "net_exposure.json")
INDEX_STORE = os.path.join(HERE, "data", "index_history.json")
BETA_DAYS = 63
NSE_URL = "https://archives.nseindia.com/content/indices/ind_close_all_{d:%d%m%Y}.csv"
INDICES = {"NIFTY 50": "nifty 50", "NIFTY 500": "nifty 500", "NIFTY MidSmallcap 400": "nifty midsmallcap 400"}   # shown name: name in NSE's file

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
def parse_nse(text, day):
    """{shown name: close} from NSE's daily index file. The file must be the one for `day` and hold every index shown."""
    out = {}
    for line in text.splitlines()[1:]:
        p = [x.strip() for x in line.split(",")]
        if len(p) < 6:
            continue
        name = next((k for k, v in INDICES.items() if v == p[0].lower()), None)
        if name:
            if p[1] != f"{day:%d-%m-%Y}":
                raise ValueError(f"file is dated {p[1]}")
            out[name] = round(float(p[5]), 2)
    if len(out) != len(INDICES) or min(out.values()) <= 0:
        raise ValueError("index rows missing")
    return out


def refresh_index(log=print, today=None, days=20):
    """{index name: {date: close}} from NSE, topping up any of the last `days` days that is missing. "closed" lists market holidays."""
    today = today or date.today()
    hist = _load(INDEX_STORE, {})
    if "NIFTY 500" not in hist:   # an old file in another layout
        hist = {}
    closed, added, failed = set(hist.get("closed", [])), 0, ""
    for back in range(days, -1, -1):
        d = today - timedelta(days=back)
        k = d.isoformat()
        if d.weekday() >= 5 or k in closed or k in hist.get("NIFTY 500", {}):
            continue
        try:
            got = parse_nse(_get(NSE_URL.format(d=d), 20).decode("utf-8", "ignore"), d)
        except urllib.error.HTTPError as e:
            if e.code == 404 and back > 2:
                closed.add(k)   # no file two days later: the market was shut
            continue
        except Exception as e:  # not published yet, or NSE cannot be reached: the saved closes stay
            failed = str(e)[:60]
            continue
        for n, v in got.items():
            hist.setdefault(n, {})[k] = v
        added += 1
        time.sleep(0.8)
    hist = {**{n: dict(sorted(hist.get(n, {}).items())) for n in INDICES}, "closed": sorted(closed)}
    if hist["NIFTY 500"]:
        _save(INDEX_STORE, hist)
    log(f"  NSE index closes: {added} new day(s), latest {max(hist['NIFTY 500'], default='-')}" + (f"; last problem: {failed}" if failed else ""))
    return hist


def index_returns(hist, asof):
    """Index rows for the page, by the same rules as the funds and ending on the funds' NAV date (price indices, no dividends)."""
    out = []
    for n in INDICES:
        s = [{"date": d, "nav": v} for d, v in sorted((hist.get(n) or {}).items()) if d <= asof]
        if s:
            m = metrics.compute(s, None)
            out.append({"label": n, "level": m["nav"], "date": m["nav_date"], **{k: m[k] for k in ("r1d", "r1w", "r1m", "r3m", "r6m", "r1y")}})
    return out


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
