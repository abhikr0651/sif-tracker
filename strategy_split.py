"""Strategy-wise view of a SIF portfolio.

Splits each fund into the same buckets so funds can be compared:
long (unhedged) equity, hedged equity / arbitrage, fixed income, cash, REITs & InvITs,
unhedged shorts and other strategies. Also groups the individual holdings into those buckets.

Source order, best first:
  1. the AMC's own strategy split in the factsheet asset mix (hedged/unhedged, arbitrage, collars ...)
  2. gross equity from the asset mix + disclosed net equity (iSIF factsheets)
  3. worked out from the holdings, when the AMC lists its futures/short legs
  4. asset classes only: equity shown as "equity, hedge split not disclosed"
"""
import re

BUCKETS = [  # key, label, colour
    ("long", "Long equity (unhedged)", "#2E3192"),
    ("hedged", "Hedged equity / arbitrage", "#727BB9"),
    ("equity", "Equity, hedge split not disclosed", "#A9AED6"),
    ("fixed", "Fixed income", "#CF9C51"),
    ("cash", "Cash & equivalents", "#E8D3B0"),
    ("reit", "REITs & InvITs", "#8A8C99"),
    ("other", "Other strategies", "#5FA38A"),
    ("short", "Unhedged shorts", "#B3261E"),
    ("unsplit", "Not broken down by AMC", "#DDDEE6"),
]
LABEL = {k: l for k, l, _ in BUCKETS}
COLOUR = {k: c for k, _, c in BUCKETS}

MIX_RULES = [  # applied in order to factsheet asset-mix labels
    ("skip", r"stock options|index options|stock futures|index futures"),
    ("long", r"unhedged|net equity"),
    ("hedged", r"hedged|arbitrage|covered call|collar"),
    ("reit", r"reit|invit|inv its|infrastructure investment|real estate investment"),
    ("cash", r"cash|repo|treps|net current|margin|units of mutual|money market fund"),
    ("fixed", r"fixed income|debt|ncd|debenture|treasury|government|sovereign|\baaa|\baa\b|money market|ptc|securitis|bond|liquid"),
    ("other", r"special situation|derivative|other strateg|etcd|exchange traded|^others$"),
    ("equity", r"equity"),
]
RATINGS = re.compile(r"^(aaa|aa\+?|aa-|a\+?|a1\+?|sov|sovereign|unrated|below aa)$", re.I)

R_OPT = re.compile(r"\b(call|put|option|options|futures?|fut)\b", re.I)
R_INDEX = re.compile(r"futures total|\bnifty\b|\bsensex\b|bank ?nifty|index", re.I)
R_REIT = re.compile(r"\breit|\binvit|investment trust|real estate investment|infrastructure investment", re.I)
R_CASH = re.compile(r"treps|tri-?party|\brepo\b|net current|cash|margin|liquid fund|money market fund|overnight|"
                    r"mutual fund|\bfund\b.*(growth|direct)", re.I)
R_DEBT = re.compile(r"t-?bill|treasury|\bgovt|government|g-?sec|\bsdl\b|ncd|debenture|bond|\d+(\.\d+)?%|"
                    r"commercial paper|certificate of deposit|\bcp\b|\bcd\b|ptc|securiti|reserve bank|pool of", re.I)


def _norm(n):
    n = R_OPT.sub(" ", n.lower())
    n = re.sub(r"\d{1,2}/\d{1,2}/\d{2,4}|\b\d+\b", " ", n)
    n = re.sub(r"[^a-z0-9 ]", " ", n)
    n = re.sub(r"\b(ltd|lt|limited|the|and|co|com|corporation|corp|inc|india)\b", " ", n)
    w = n.split()
    return " ".join(w[:1] + [x[:3] for x in w[1:2]])


def row_kind(r):
    name, cls, sector, w = r
    if R_REIT.search(name):
        return "reit"
    if R_CASH.search(name) or (cls == "Hybrid" and not R_DEBT.search(name)):
        return "cash"
    if cls == "Debt" or R_DEBT.search(name) or sector in ("SOV", "AAA", "AA+", "AA", "A1+"):
        return "fixed"
    if w < 0:
        return "short"
    if R_OPT.search(name) or re.search(r"\d{1,2}/\d{1,2}/\d{2,4}", name) or R_INDEX.search(name):
        return "deriv"
    return "equity"


def _from_mix(mix):
    out, labels = {}, []
    for label, v in mix:
        for key, rx in MIX_RULES:
            if re.search(rx, label, re.I):
                if key != "skip":
                    out[key] = out.get(key, 0) + v
                    labels.append((label, key))
                break
        else:
            out["other"] = out.get("other", 0) + v
    return out, labels


def split(h, net=None):
    """h: holdings dict from build (rows, mix, n). net: disclosed net equity % or None.
    Returns {"basis", "note", "buckets": [[key, label, pct, colour]], "groups": {kind: rows}}."""
    allrows = h.get("rows") or []
    tot = {r[0].lower(): r[3] for r in allrows if re.search(r"\btotal\s*$", r[0], re.I)}
    rows = [r for r in allrows if r[0].lower() not in tot]
    mix = [m for m in (h.get("mix") or []) if m[1] is not None]
    groups = {"long": [], "hedged": [], "short": [], "fixed": [], "cash": [], "reit": [], "deriv": []}

    # --- classify rows and pair shorts with the stocks they hedge
    longs = {}
    for r in rows:
        k = row_kind(r)
        if k == "equity":
            longs.setdefault(_norm(r[0]), []).append(r)
    hedged_w, short_w, index_hedge = 0.0, 0.0, 0.0
    hedged_keys = set()
    for r in rows:
        k = row_kind(r)
        if k == "short":
            if R_INDEX.search(r[0]) and not longs.get(_norm(r[0])):
                index_hedge += -r[3]
                groups["hedged"].append([r[0], "Index hedge", "", r[3]])
                continue
            key = _norm(r[0])
            lw = sum(x[3] for x in longs.get(key, []))
            if lw > 0:
                m = min(lw, -r[3])
                hedged_w += m
                hedged_keys.add(key)
                if -r[3] > m:
                    short_w += -r[3] - m
                    groups["short"].append([r[0], r[1], r[2], -(-r[3] - m)])
            else:
                short_w += -r[3]
                groups["short"].append(r)
        elif k in ("fixed", "cash", "reit", "deriv"):
            groups[k].append(r)
    for key, rs in longs.items():
        for r in rs:
            (groups["hedged"] if key in hedged_keys else groups["long"]).append(r)
    long_eq = sum(r[3] for rs in longs.values() for r in rs)
    full_list = len(rows) > 12

    b, basis, note = {}, "", ""
    mixb, _ = _from_mix(mix)
    if mix and all(RATINGS.match(l.strip()) for l, _ in mix):
        mixb = {}  # a rating breakdown of the debt book, not an asset mix
    has_strategy_mix = any(k in mixb for k in ("hedged", "long"))

    if has_strategy_mix:
        b = dict(mixb)
        if "hedged" not in b and full_list and long_eq - b.get("long", 0) > 0.5:
            b["hedged"] = long_eq - b["long"]
            note_extra = f" Hedged equity = equity holdings {long_eq:.1f}% less net equity {b['long']:.1f}%."
        else:
            note_extra = ""
        basis = "AMC strategy split"
        note = "As reported by the AMC in its factsheet." + note_extra
    elif net is not None and mixb.get("equity"):
        gross = mixb.pop("equity")
        b = dict(mixb)
        b["long"] = min(net, gross)
        b["hedged"] = max(gross - net, 0)
        basis = "Gross and net equity"
        note = f"Gross equity {gross:.1f}% less disclosed net equity {net:.1f}% = hedged equity."
    elif "equity futures total" in tot and "equity total" in tot:
        gross = tot["equity total"] + tot.get("others equity total", 0)
        fut = -tot["equity futures total"]
        hedged = min(gross, fut)
        b = {"long": gross - hedged, "hedged": hedged}
        if fut > gross:
            b["short"] = -(fut - gross)
        for k in ("fixed", "cash", "reit"):
            b[k] = sum(r[3] for r in groups[k])
        basis = "Worked out from holdings"
        note = f"Equity holdings {gross:.1f}% against equity futures sold {fut:.1f}% (AMC totals): the futures hedge the matching stocks."
        # every listed short is a hedge leg here
        groups["hedged"] += groups.pop("short", [])
        groups["short"] = []
    elif full_list and (hedged_w or index_hedge or short_w):
        idx = min(index_hedge, max(long_eq - hedged_w, 0))
        b = {"hedged": hedged_w + idx, "long": max(long_eq - hedged_w - idx, 0), "short": -short_w}
        for k in ("fixed", "cash", "reit"):
            b[k] = sum(r[3] for r in groups[k])
        if groups["deriv"]:
            b["other"] = sum(r[3] for r in groups["deriv"])
        basis = "Worked out from holdings"
        note = "Each short future is matched to the stock it hedges; index futures hedge the rest of the long book; shorts with no matching stock are unhedged shorts."
    elif mixb:
        b = dict(mixb)
        basis = "Asset classes only"
        note = "The AMC does not disclose how much of its equity is hedged."
    elif full_list:
        b = {"equity": long_eq + sum(r[3] for r in groups["deriv"])}
        for k in ("fixed", "cash", "reit"):
            b[k] = sum(r[3] for r in groups[k])
        basis = "Asset classes only"
        note = "The AMC does not disclose how much of its equity is hedged."
    else:
        return None

    # when equity is not split, equity rows belong to the undisclosed bucket
    if "long" not in b and "hedged" not in b:
        groups["equity"] = groups.pop("long") + groups.pop("hedged")
    elif basis != "Worked out from holdings":
        # factsheet split: list the equity holdings under the long book, hedges are not itemised
        groups["long"] = groups["long"] + groups.pop("hedged")

    total = sum(v for v in b.values() if v > 0)
    if total < 95 and total > 0 and basis != "Worked out from holdings":
        b["unsplit"] = 100 - total
    buckets = [[k, LABEL[k], round(b[k], 2), COLOUR[k]] for k, _, _ in BUCKETS if k in b and abs(b[k]) >= 0.05]
    for k in groups:
        groups[k] = sorted(groups[k], key=lambda r: -abs(r[3]))
    return {"basis": basis, "note": note, "buckets": buckets,
            "groups": {k: v for k, v in groups.items() if v}, "full": full_list}
