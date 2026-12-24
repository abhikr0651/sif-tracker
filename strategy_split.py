"""Strategy-wise view of a SIF portfolio.

Splits each fund into the same buckets so funds can be compared:
long (unhedged) equity, hedged equity / arbitrage, fixed income, cash, REITs & InvITs,
unhedged shorts and other strategies. Also groups the individual holdings into those buckets.

Portfolios come from the fund house's own file (data/portfolios.json), where every row already carries its kind.
Source order, best first: the fund house's own strategy split, its hedged or unhedged mark on each share, and otherwise
a split worked out from the holdings by matching each future sold to the share it hedges.
"""
import re

from stock_names import key as stock_key, split_option

BUCKETS = [  # key, label, colour
    ("long", "Long equity (unhedged)", "#17494D"),
    ("hedged", "Hedged equity / arbitrage", "#4F9A96"),
    ("opt", "Equity with options against it", "#2F6FB0"),
    ("equity", "Equity, hedge split not disclosed", "#A3C7C4"),
    ("fixed", "Fixed income", "#C2762F"),
    ("cash", "Cash & equivalents", "#E8D2B0"),
    ("reit", "REITs & InvITs", "#5E6266"),
    ("other", "Other strategies", "#A184C6"),
    ("short", "Unhedged shorts", "#B3261E"),
    ("unsplit", "Not broken down by AMC", "#E2DED6"),
]
LABEL = {k: l for k, l, _ in BUCKETS}
COLOUR = {k: c for k, _, c in BUCKETS}

R_OPT = re.compile(r"\b(call|put|option|options|futures?|fut)\b", re.I)
R_INDEX = re.compile(r"futures total|nifty\b|\bsensex\b|bank ?nifty|index", re.I)


def _norm(n):
    """The company behind a holding or a futures leg, so a short can be matched to the stock it hedges."""
    n = re.sub(r"\d{1,2}/\d{1,2}/\d{2,4}|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[ -]?\d{2,4}\b", " ", n, flags=re.I)
    return stock_key(R_OPT.sub(" ", n))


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
        sold_how, covered = rec.get("sold"), 0.0   # calls sold give up part of a rise and do not protect, so those shares are not "hedged"
        if sold_how:
            covered, matched, opt_rows, hedged_rows = matched, 0.0, hedged_rows + opt_rows, []
            opt += covered
        b = {"long": gross - matched - short_index - opt + bought + max(index, 0), "opt": opt, "hedged": matched + short_index, "short": -sum(naked.values()),
             "fixed": add(groups["fixed"]), "cash": add(groups["cash"]), "reit": add(groups["reit"]),
             "other": metal + sum(r[3] for r in rows if r[4] == "option") + (0 if metal_hedged else metal_fut)}
        basis = "Worked out from holdings"
        if matched or index or bought or naked or opt:
            bits = [f"futures sold on shares the fund holds cover {matched:.1f}%"] if matched else []
            if covered:
                bits.append(f"{sold_how} sold on them cover {covered:.1f}%" + (f" (the fund house gives one figure per share for both{rec.get('sold_note', '')})" if sold_how != "calls" else "")
                            + "; calls earn income but do not protect against a fall, so these are shown as shares with options against them")
            if short_index:
                bits.append(f"index futures sold cover {short_index:.1f}%")
            if opt - covered > 0.05:
                bits.append(f"another {opt - covered:.1f}% is in shares with options on the same stock (collars, covered calls or synthetic arbitrage), so it is not counted as unhedged")
            if bought or index > 0:
                bits.append(f"{'futures bought and other positions that add exposure' if sold_how else 'futures bought'} ({bought + max(index, 0):.1f}%) are added to long equity")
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
