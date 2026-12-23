"""Strategy-wise view of a SIF portfolio.

Splits each fund into the same buckets so funds can be compared:
long (unhedged) equity, hedged equity / arbitrage, fixed income, cash, REITs & InvITs,
unhedged shorts and other strategies. Also groups the individual holdings into those buckets.

Source order, best first:
  1. the AMC's own strategy split in the factsheet asset mix (hedged/unhedged, arbitrage, collars ...)
  2. gross equity from the asset mix + disclosed net equity (iSIF factsheets)
  3. worked out from the holdings, when the AMC lists its futures/short legs
  4. asset classes only: equity shown as "equity, hedge split not disclosed"

from_record() does the same for portfolios read straight from the AMC's file (data/portfolios.json), where every row
already carries its kind; split() handles the older feed, whose rows have to be classified by name.
"""
import re

from stock_names import key as stock_key, split_option

BUCKETS = [  # key, label, colour
    ("long", "Long equity (unhedged)", "#2E3192"),
    ("hedged", "Hedged equity / arbitrage", "#727BB9"),
    ("opt", "Equity with options against it", "#4F86B8"),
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
R_INDEX = re.compile(r"futures total|nifty\b|\bsensex\b|bank ?nifty|index", re.I)
R_REIT = re.compile(r"\breit|\binvit|investment trust|real estate (investment|trust)|infrastructure (investment|trust)|"
                    r"highways? (infra )?trust|highways infra|realty trust|infra trust|office parks", re.I)
R_CASH = re.compile(r"treps|tri-?party|\brepo\b|net current|cash|margin|liquid fund|money market fund|overnight|"
                    r"mutual fund|\bfund\b.*(growth|direct)", re.I)
R_DEBT = re.compile(r"t-?bill|treasury|\bgovt|government|g-?sec|\bsdl\b|ncd|debenture|bond|\d+(\.\d+)?%|"
                    r"commercial paper|certificate of deposit|\bcp\b|\bcd\b|ptc|securiti|reserve bank|pool of", re.I)


def _norm(n):
    """The company behind a holding or a futures leg, so a short can be matched to the stock it hedges."""
    n = re.sub(r"\d{1,2}/\d{1,2}/\d{2,4}|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[ -]?\d{2,4}\b", " ", n, flags=re.I)
    return stock_key(R_OPT.sub(" ", n))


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
        gross = tot["equity total"]  # already includes "others equity total"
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

    # when the AMC gives a split but does not say which shares are hedged, the shares go in a group that says so
    if basis != "Worked out from holdings":
        eq = groups.pop("long") + groups.pop("hedged")
        groups["long" if "long" in b and b.get("hedged", 0) < 0.05 else "equity"] = eq

    return _finish(b, basis, note, groups, full_list)


def _finish(b, basis, note, groups, full_list):
    total = sum(v for v in b.values() if v > 0)
    if total < 95 and total > 0 and basis != "Worked out from holdings" and "unsplit" not in b:
        b["unsplit"] = 100 - total
    buckets = [[k, LABEL[k], round(b[k], 2), COLOUR[k]] for k, _, _ in BUCKETS if k in b and abs(b[k]) >= 0.05]
    for k in groups:
        merged = {}
        for i, r in enumerate(groups[k]):  # one line per share: some AMCs list the same share under two strategies
            key = (r[0], r[3] < 0) if r[1] == "Equity" else i
            if key in merged:
                merged[key][3] = round(merged[key][3] + r[3], 2)
            else:
                merged[key] = list(r[:4])
        groups[k] = sorted(merged.values(), key=lambda r: ("not itemised" in r[0], -abs(r[3])))
    return {"basis": basis, "note": note, "buckets": buckets,
            "groups": {k: v for k, v in groups.items() if v}, "full": full_list}


def from_record(rec):
    """Split for a portfolio read from the AMC's own file. rows: [name, class, sector, weight, kind, optional tag]."""
    rows = rec["rows"]
    of = lambda *ks: [r for r in rows if r[4] in ks]
    add = lambda rs: sum(r[3] for r in rs)
    eq, fut = of("equity"), of("future", "option")
    groups = {"fixed": of("fixed"), "cash": of("cash"), "reit": of("reit"), "other": of("commodity"), "deriv": fut}
    full = not rec.get("partial")
    b = dict(rec.get("buckets") or {})
    basis, note = rec.get("basis", ""), rec.get("note", "")

    # stock by stock: how much of each share holding is covered by futures sold on the same stock
    sold, bought = {}, 0.0
    index = 0.0
    for r in rows:
        if r[4] != "future" or r[2] == "Commodity":
            continue
        if R_INDEX.search(r[0]):
            index += r[3]
        elif r[3] < 0:
            sold[_norm(r[0])] = sold.get(_norm(r[0]), 0) - r[3]
        else:
            bought += r[3]
    held = {}
    for r in eq:
        held[_norm(r[0])] = held.get(_norm(r[0]), 0) + r[3]
    long_rows, hedged_rows = [], []
    left = dict(sold)
    for r in sorted(eq, key=lambda r: -r[3]):
        k = _norm(r[0])
        m = min(r[3], left.get(k, 0))
        left[k] = left.get(k, 0) - m
        if m > 0.005:
            hedged_rows.append(r[:3] + [round(m, 2)])
        if r[3] - m > 0.005:
            long_rows.append(r[:3] + [round(r[3] - m, 2)])
    # shares with options on the same stock are covered calls or synthetic arbitrage, not plain long equity
    optioned = {_norm(split_option(r[0])[0]) for r in of("option")} | {_norm(n) for n in rec.get("optioned") or []}
    opt_rows = [r for r in long_rows if _norm(r[0]) in optioned]
    long_rows = [r for r in long_rows if _norm(r[0]) not in optioned]
    naked = {k: v for k, v in left.items() if v > 0.25}  # smaller gaps are price differences between a share and its future
    status = rec.get("eq_status") or {}
    tags = {r[5] for r in eq if len(r) > 5}

    if not b and full and status:  # the AMC marks each share as hedged or unhedged
        b = {"long": status.get("long", 0), "hedged": status.get("hedged", 0), "fixed": add(groups["fixed"]), "cash": add(groups["cash"]),
             "reit": add(groups["reit"])}
    elif not b and full:
        matched = add(hedged_rows)
        gross = add(eq)
        short_index = min(max(-index, 0), max(gross - matched, 0))
        metal, metal_fut = add(groups["other"]), sum(r[3] for r in rows if r[4] == "future" and r[2] == "Commodity")
        metal_hedged = metal > 0 > metal_fut  # gold or silver held against futures sold: show what is held, as for shares
        opt = min(add(opt_rows), max(gross - matched - short_index, 0))
        b = {"long": gross - matched - short_index - opt + bought + max(index, 0), "opt": opt, "hedged": matched + short_index, "short": -sum(naked.values()),
             "fixed": add(groups["fixed"]), "cash": add(groups["cash"]), "reit": add(groups["reit"]),
             "other": metal + sum(r[3] for r in rows if r[4] == "option") + (0 if metal_hedged else metal_fut)}
        basis = "Worked out from holdings"
        if matched or index or bought or naked or opt:
            bits = [f"futures sold on shares the fund holds cover {matched:.1f}%"] if matched else []
            if short_index:
                bits.append(f"index futures sold cover {short_index:.1f}%")
            if opt:
                bits.append(f"another {opt:.1f}% is in shares with options on the same stock (collars, covered calls or synthetic arbitrage), so it is not counted as unhedged")
            if bought or index > 0:
                bits.append(f"futures bought ({bought + max(index, 0):.1f}%) are added to long equity")
            if naked:
                bits.append(f"futures sold beyond that ({sum(naked.values()):.1f}%) are unhedged shorts")
            note = f"From the AMC's full list: shares held {gross:.1f}%; " + "; ".join(bits or ["no futures sold on them"]) + "."
        else:
            note = "The AMC's full list shows no equity futures, so all shares are counted as unhedged."
        if metal_hedged:
            note += f" 'Other strategies' is gold and silver held ({metal:.1f}%) plus options; gold and silver futures sold against it are {-metal_fut:.1f}%."
        elif groups["other"] or any(r[2] == "Commodity" for r in rows if r[4] == "future"):
            note += " 'Other strategies' is gold and silver net of futures sold, plus options."
        elif abs(b["other"]) >= 0.05:
            note += " 'Other strategies' is the net value of options."
    elif not b:
        return None

    if tags:
        groups["hedged"] = [r[:4] for r in eq if r[5:] == ["hedged"]]
        groups["long"] = [r[:4] for r in eq if r[5:] != ["hedged"]]
    elif status:
        groups["hedged" if status.get("hedged", 0) >= status.get("long", 0) else "long"] = eq
    elif basis == "Worked out from holdings":
        # the AMC may give only totals for futures; use the stock-by-stock match only when it explains the hedged figure
        if b.get("hedged", 0) < 0.05:
            groups["long"], groups["opt"] = long_rows, opt_rows
        elif not rec.get("buckets") or abs(add(hedged_rows) - b["hedged"]) <= max(3, 0.25 * b["hedged"]):
            groups["long"], groups["hedged"], groups["opt"] = long_rows, hedged_rows, opt_rows
        else:
            groups["equity"] = eq
        if naked and b.get("short"):
            legs = {_norm(r[0]): r for r in rows if r[4] == "future" and r[3] < 0}
            groups["short"] = [legs[k][:3] + [round(-v, 2)] for k, v in naked.items()]
            held_keys = set(held)
            groups["deriv"] = [r for r in fut if _norm(r[0]) not in naked or _norm(r[0]) in held_keys or r[4] == "option"]
    else:
        groups["long" if b.get("long", 0) > 0 and b.get("hedged", 0) < 0.05 and "equity" not in b else "equity"] = eq
    groups = {k: [r[:4] for r in v] for k, v in groups.items()}
    return _finish(b, basis, note, groups, full)
