"""Strategic asset allocation per fund.

Curated entries live in data/strategy_allocation.json. A fund without an entry falls back to SEBI's category limits.
The range each fund house sets for its own fund is in data/amc_ranges.json and is always shown first.
"""
import json
import os
import re
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
CURATED = os.path.join(HERE, "data", "strategy_allocation.json")
RANGES = os.path.join(HERE, "data", "amc_ranges.json")

# sites that belong to a fund house, AMFI or SEBI; any other site in a source list is shown as a third-party tracker
OFFICIAL = ("amfiindia.com", "sebi.gov.in", "edelweissmf.com", "adityabirlacapital.com", "unionmf.com", "bandhanmutual.com", "arudhasif.com", "itiamc.com", "360.one",
            "alphagrepmf.ai", "hdfcfund.com", "kotakmf.com", "icicipruamc.com", "sbimf.com", "mahindramanulife.com", "miraeassetmf.co.in", "jioblackrockamc.com", "qsif.com",
            "quantmutual.com", "hsbc.co.in", "franklintempletonindia.com", "sundarammutual.com", "invescomutualfund.com", "tatamutualfund.com", "wealthcompanyamc.in", "utimf.com",
            "axismf.com", "nuvamamutualfund.com", "eminencesif.ai", "miraeassetetf.co.in")

SEBI_LIMITS = {
    "Equity Long-Short Fund": [["Equity & related", 80, 100], ["Unhedged shorts", 0, 25],
                               ["Debt & money market", 0, 20], ["InvITs", 0, 20]],
    "Equity Ex-Top 100 Long-Short Fund": [["Ex-Top 100 equity", 65, 100], ["Other equity, debt", 0, 35],
                                          ["Unhedged shorts", 0, 25]],
    "Sector Rotation Long-Short Fund": [["Equity in up to 4 sectors", 80, 100], ["Debt & money market", 0, 20],
                                        ["InvITs", 0, 20], ["Unhedged shorts", 0, 25]],
    "Hybrid Long-Short Fund": [["Equity & related", 25, 75], ["Debt & money market", 25, 75],
                               ["Unhedged shorts", 0, 25], ["InvITs", 0, 20]],
    "Active Asset Allocator Long-Short Fund": [["Equity & related", 0, 100], ["Debt & money market", 0, 100],
                                               ["Commodity derivatives", 0, 30], ["Unhedged shorts", 0, 25]],
}


def load_curated():
    try:
        with open(CURATED, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in d.items() if not k.startswith("_")}


def load_ranges():
    """The range each AMC sets for its own fund (offer document and NFO presentation), by slug."""
    try:
        with open(RANGES, encoding="utf-8") as f:
            return json.load(f).get("funds", {})
    except (OSError, ValueError):
        return {}


def with_amc_range(a, amc):
    """Attach the AMC's own range. The latest actual level is shown on it only while both are for the same date."""
    if not amc:
        return a
    amc = dict(amc)
    if amc.get("plan_now_asof") != a.get("asof"):
        amc.pop("plan_now", None)
    return {**a, "amc": amc}


def limits_text(amc, sep="\n"):
    """'Debt and cash 25–75%' lines for the Excel sheet and the one-pager."""
    rows = [f"{n} {lo}–{hi}%" for n, lo, hi in (amc or {}).get("limits", [])]
    if rows and amc.get("short"):
        rows.append(f"of which unhedged shorts up to {amc['short']}%")
    return sep.join(rows)


def plan_text(amc, sep=", "):
    return sep.join(f"{n} {lo}%" if lo == hi else f"{n} {lo}–{hi}%" for n, lo, hi in (amc or {}).get("plan", []))


def market_text(amc):
    """'Rising market: Collars 40–70%, Arbitrage 5–30%; Sideways: …'"""
    m = (amc or {}).get("market")
    return "; ".join(f"{c}: " + ", ".join(f"{r[0]} {r[i + 1]}" for r in m["rows"]) for i, c in enumerate(m["cols"])) if m else ""


def is_official(url):
    host = (urlparse(url).hostname or "").lower()
    return any(host == d or host.endswith("." + d) for d in OFFICIAL) or "/x-web-s3.360.one/" in url   # 360 ONE's own file store


def allocation_for(slug, category, curated):
    if slug in curated:
        a = dict(curated[slug])
        a.setdefault("tools", [])
        a.setdefault("src", [])
        # a first portfolio known only from other trackers is never shown as the fund house's own
        a["third"] = a.get("basis") == "first" and "third-party" in (a.get("read") or "").lower()
        a["curated"] = True
        return a
    return {"basis": "category", "approach": "", "sleeves": SEBI_LIMITS.get(category, []), "tools": [], "third": False,
            "src": ["SEBI circular on SIF category limits"], "curated": False}


def sources(a, holdings, sheets):
    """{"own": [[label, link]], "third": [link, ...], "text": [...]}: the fund house's documents first, then any third-party trackers, never mixed."""
    own, third, text = [], [], []
    if holdings and holdings.get("src"):
        own.append([f"Month-end portfolio, {holdings['asof']}", holdings.get("url") or (sheets[0][1] if sheets else "")])
    for s in a.get("src", []):
        if not re.match(r"https?://", s):
            text.append(s)
        elif is_official(s):
            if s not in [u for _, u in own]:
                name = re.sub(r"[-_]+", " ", os.path.splitext(os.path.basename(urlparse(s).path.rstrip("/")))[0].replace("%20", " ")).strip()
                own.append(["Offer document on AMFI" if "amfiindia.com" in s else name[:1].upper() + name[1:60] if len(name) > 3 and not name.isdigit() else urlparse(s).hostname, s])
        else:
            third.append(s)
    if (a.get("basis") == "plan" and a.get("amc")) or (holdings and (a.get("read") or "").startswith("First portfolio")):   # nothing shown for these funds comes from other sites
        third = []
    return {"own": own, "third": third, "text": text}


# where a fund's ranges come from (see _readme in data/strategy_allocation.json)
BASIS_LABEL = {"kept": "Held so far", "first": "First portfolio", "plan": "New: plan only", "strategy": "AMC strategy split", "category": "SEBI category limits"}


def basis_label(a):
    return "Third-party figures" if a.get("third") else BASIS_LABEL.get(a.get("basis"), "")


def category_from_name(name):
    n = (name or "").lower().replace("-", " ")
    if "ex top 100" in n or "ex top100" in n:
        return "Equity Ex-Top 100 Long-Short Fund"
    if "sector rotation" in n:
        return "Sector Rotation Long-Short Fund"
    if "hybrid" in n:
        return "Hybrid Long-Short Fund"
    if "asset allocator" in n:
        return "Active Asset Allocator Long-Short Fund"
    if "equity" in n:
        return "Equity Long-Short Fund"
    return "Other"
