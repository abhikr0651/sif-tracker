"""Strategic asset allocation per fund.

Curated entries live in data/strategy_allocation.json. Funds without an entry fall back to the
asset-allocation ranges in SIF360's portfolio field, and failing that to SEBI's category limits.
"""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
CURATED = os.path.join(HERE, "data", "strategy_allocation.json")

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

NUM = r"(\d{1,3}(?:\.\d+)?)"
RANGE = re.compile(NUM + r"\s*%?\s*[-–—]\s*" + NUM + r"\s*%")

SHORTEN = [
    (r"\(.*?\)", ""), (r"\*|#", ""), (r"\s+including reits", ""), (r"\s+", " "),
    (r"^(investments? in|investment in)\s+", ""), (r"^(of its assets )?to\s+", ""), (r"^and\s+", ""),
    (r"equity (and|&) equity[- ]related (instruments|securities)( instruments)?", "Equity & related"),
    (r"equity (and|&) related( instruments)?", "Equity & related"),
    (r"\s*(and|including) units of debt[- ]oriented mutual funds?.*$", ""),
    (r"debt (and|&) money market( instruments)?", "Debt & money market"),
    (r"^equity & related (securities )?of (companies )?ex(cluding)?[- ]*top 100.*$", "Ex-Top 100 equity"),
    (r"^equity & related of top 100 companies.*$", "Top 100 equity"),
    (r"^equity & related of maximum 4 sectors$", "Equity in up to 4 sectors"),
    (r"^other equity & related$", "Other equity"),
    (r"^debt, money market instruments.*$", "Debt, money market, InvITs & ETFs"),
    (r"invits", "InvITs"),
    (r"units (issued by|of) (infrastructure investment trusts|invits)", "InvITs"),
    (r"short exposure through unhedged derivative positions? in", "Unhedged shorts in"),
    (r"unhedged short derivatives exposure in", "Unhedged shorts in"),
    (r"^unhedged shorts in .*$", "Unhedged shorts"),
    (r"short via derivatives", "Unhedged shorts"),
    (r"of companies excluding the top 100 companies by market capitalization", "of ex-top 100 companies"),
    (r"of companies - top 100 companies by market capitalization", "of top 100 companies"),
    (r"\s+", " "),
]


def _label(s):
    s = s.strip(" ,.;:|-–").strip()
    for _ in range(2):
        for pat, rep in SHORTEN:
            s = re.sub(pat, rep, s, flags=re.I).strip(" ,.;:")
    s = s[:1].upper() + s[1:]
    return s if len(s) <= 70 else s[:67].rsplit(" ", 1)[0] + "…"


def parse_portfolio(text, category=""):
    """Parse 'Label, 25%-75% | Label, 0%-20%' style text into [[label, lo, hi], ...]."""
    out = []
    for seg in re.split(r"\|", text or ""):
        ms = list(RANGE.finditer(seg))
        if not ms:
            continue
        lead = seg[:ms[0].start()].strip(" ,")
        range_first = not lead or lead.lower() == "and" or re.search(r"allocates?\s*,?$", lead, re.I)
        for i, m in enumerate(ms):
            if range_first:
                end = ms[i + 1].start() if i + 1 < len(ms) else len(seg)
                lab = seg[m.end():end].split(",")[0]
            else:
                start = ms[i - 1].end() if i else 0
                lab = seg[start:m.start()]
            lab = _label(lab)
            lo, hi = float(m.group(1)), float(m.group(2))
            # SIF360 occasionally mis-keys a debt range in equity schemes (e.g. debt 80-100%); skip those
            equity_cat = category and "Hybrid" not in category and "Allocator" not in category
            if equity_cat and lab.lower().startswith("debt") and lo > 35:
                continue
            if lab and 0 <= lo <= hi <= 100:
                out.append([lab, int(lo) if lo.is_integer() else lo, int(hi) if hi.is_integer() else hi])
    return out


def load_curated():
    try:
        with open(CURATED, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in d.items() if not k.startswith("_")}


def allocation_for(slug, category, portfolio_text, curated):
    if slug in curated:
        a = dict(curated[slug])
        a.setdefault("tools", [])
        a.setdefault("src", [])
        a["curated"] = True
        return a
    sleeves = parse_portfolio(portfolio_text, category)
    if len(sleeves) >= 2:
        return {"basis": "scheme", "approach": "", "sleeves": sleeves, "tools": [],
                "src": ["Scheme information document"], "curated": False}
    return {"basis": "category", "approach": "", "sleeves": SEBI_LIMITS.get(category, []), "tools": [],
            "src": ["SEBI circular on SIF category limits"], "curated": False}


# where a fund's ranges come from (see _readme in data/strategy_allocation.json)
BASIS_LABEL = {"kept": "Range it has kept", "first": "First portfolio", "plan": "NFO plan", "strategy": "AMC strategy split",
               "scheme": "Scheme limits", "category": "SEBI category limits"}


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
