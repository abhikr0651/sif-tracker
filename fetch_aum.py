"""AUM, always at a month-end and always with its date.

1. Industry and category totals: AMFI's "SIF Monthly Report" (one PDF a month). The month and every figure are
   read from the PDF itself, the categories must add up to the printed total, and the last good copy stays in
   data/amfi_monthly.json, so a failed download never blanks or changes the headline.
2. Each fund: data/aum_store.json holds the latest month-end figure from the AMC's own document.
   A newer month-end replaces it; an older one never does.
"""
import io
import os
import re
from datetime import date, datetime

from fetch_exposure import HERE, _get, _load, _month_ends, _save

AMFI_STORE = os.path.join(HERE, "data", "amfi_monthly.json")
FUND_STORE = os.path.join(HERE, "data", "aum_store.json")
AMFI_URL = "https://portal.amfiindia.com/spages/sif_am{mon}{year}repo.pdf"
CATS = ["Equity Long-Short Fund", "Equity Ex-Top 100 Long-Short Fund", "Sector Rotation Long-Short Fund", "Debt Long-Short Fund",
        "Sectoral Debt Long-Short Fund", "Active Asset Allocator Long-Short Fund", "Hybrid Long-Short Fund"]


def parse_amfi(text):
    """Table columns: schemes, folios, mobilised, redeemed, net inflow, net AUM at month-end, average AUM, segregated x2."""
    m = re.search(r"Net Assets Under\s+Management as on\s+([A-Z][a-z]+) (\d{1,2}),\s+(20\d\d)", text)
    asof = datetime.strptime(" ".join(m.groups()), "%B %d %Y").date()
    num = lambda x: 0.0 if x == "-" else float(x.replace(",", ""))

    def line(label):
        g = re.search(r"^\s*(?:[ivx]+\s+)?" + label + r"\s+((?:(?:-?[\d,]+(?:\.\d+)?|-)\s+){7})", text, re.M | re.I)
        return [num(x) for x in g.group(1).split()] if g else None
    total = line("Grand Total")
    cats = {}
    for c in CATS:
        v = line(re.escape(c))
        if v and v[0]:
            cats[c] = {"n": int(v[0]), "aum": v[5], "inflow": v[4]}
    if not total or not 25 < asof.day:
        raise ValueError("report layout not recognised")
    if abs(sum(c["aum"] for c in cats.values()) - total[5]) > 0.05 or sum(c["n"] for c in cats.values()) != int(total[0]):
        raise ValueError("categories do not add up to the total")
    return {"asof": asof.isoformat(), "total": total[5], "n": int(total[0]), "folios": int(total[1]), "inflow": total[4], "average": total[6],
            "categories": cats}


def refresh_amfi(log=print, today=None):
    today = today or date.today()
    store = _load(AMFI_STORE, {})
    for me in _month_ends(today):
        if store.get("asof", "") >= me.isoformat():
            break
        url = AMFI_URL.format(mon=me.strftime("%b").lower(), year=me.year)
        try:
            blob = _get(url)
            if not blob.startswith(b"%PDF"):
                raise ValueError("not a PDF")
            from pypdf import PdfReader
            rep = parse_amfi("\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(blob)).pages))
            if rep["asof"] != me.isoformat():
                raise ValueError(f"report is dated {rep['asof']}")
        except Exception as e:  # not out yet, or a layout change: keep the last good copy
            log(f"  AMFI monthly report {me:%b %Y}: not available ({str(e)[:70]})")
            continue
        rep["src"] = url
        rep["history"] = {**store.get("history", {}), rep["asof"]: rep["total"]}
        _save(AMFI_STORE, rep)
        log(f"  AMFI monthly report {me:%b %Y}: ₹{rep['total']:,.0f} Cr, {rep['n']} strategies")
        return rep
    return store


def put(slug, value, asof, src, store=None):
    """Keep a fund's month-end AUM (Rs crore) if it is newer than the stored one. Returns True when stored."""
    own = store is None
    store = _load(FUND_STORE, {}) if own else store
    if not value or not 0.5 < value < 200000 or asof <= store.get(slug, {}).get("asof", ""):
        return False
    store[slug] = {"v": round(value, 2), "asof": asof, "src": src}
    if own:
        _save(FUND_STORE, store)
    return True


def iso(label):
    """'31 Oct 2026' -> '2026-10-31'; anything that is not one date (an average, a quarter) -> ''."""
    try:
        return datetime.strptime(str(label).replace("Sept", "Sep").strip(), "%d %b %Y").date().isoformat()
    except ValueError:
        return ""


def nice(isodate):
    return date.fromisoformat(isodate).strftime("%d %b %Y") if isodate else ""


def choose(slug, feed_v, feed_label, store):
    """(value, date label, source) for a fund: the newest month-end wins; a quarterly average is only used when nothing else exists."""
    s, d = store.get(slug), iso(feed_label)
    if s and s["asof"] >= d:
        return s["v"], nice(s["asof"]), s["src"]
    return feed_v, (nice(d) if d else feed_label or ""), ""


def compare(funds, amfi):
    """Warning text when the funds dated the same month do not add up to AMFI's total (over 1% apart), else None."""
    if not amfi.get("total"):
        return None
    month = amfi["asof"][:7]
    same = [f for f in funds if f.get("aum_cr") and iso(f.get("aum_date"))[:7] == month]
    s = sum(f["aum_cr"] for f in same)
    if abs(s / amfi["total"] - 1) <= 0.01:
        return None
    rest = [f["name"] for f in funds if f not in same and (f.get("inception") or "") <= amfi["asof"]]
    return (f"AUM check: {len(same)} funds dated {nice(amfi['asof'])} add to ₹{s:,.0f} Cr against AMFI's ₹{amfi['total']:,.0f} Cr "
            f"({amfi['n']} strategies). No figure for that month: {', '.join(rest) or 'none'}")
