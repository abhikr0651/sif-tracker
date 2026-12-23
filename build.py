#!/usr/bin/env python3
"""
SIF Tracker – daily build.

  python build.py            fetch fresh data and build the site into ./output
  python build.py --offline  rebuild from the last saved snapshot (no network)
  python build.py --no-pdf   skip the one-page PDFs (quicker while editing the page)

Then run  python prepublish.py  : it checks the finished site and exits with an error if it should not be published.
Site name, address and contact link come from site_config.json.
"""
import json
import os
import re
import shutil
import sys
from datetime import date, datetime, timedelta

import allocation
import config
import fetch_aum
import fetch_data
import fetch_exposure
import fetch_official
import fetch_portfolios
import metrics
import onepager
import pages
import stock_names
import strategy_split
from excel_report import write_workbook
from html_report import write_html

HERE = config.HERE
DATA = os.path.join(HERE, "data")
OUT = os.path.join(HERE, "output")
STATE = os.path.join(DATA, "state.json")
SNAP = os.path.join(DATA, "latest_raw.json")
NEW_WINDOW_DAYS = 14
LAUNCH_NEW_DAYS = 30
STALE_WORKDAYS = 5      # a NAV further behind the newest one than this is flagged and left out of averages
MONTH_NEEDS = ((12, .5), (20, .25))   # until this day of the month, the new month-end becomes the reference only once this share of portfolios is out

CATEGORY_ORDER = ["Equity Long-Short Fund", "Equity Ex-Top 100 Long-Short Fund", "Sector Rotation Long-Short Fund",
                  "Hybrid Long-Short Fund", "Active Asset Allocator Long-Short Fund"]
RETURN_KEYS = ("r1d", "r1w", "r1m", "r3m", "r6m", "r1y", "si_abs")
TAX_SHORT = {"equity": "Equity tax", "nonequity12": "Slab, then 12.5% after 12 months", "nonequity24": "Slab, then 12.5% after 24 months",
             "depends": "Depends on its equity share"}


def log(*a):
    print(datetime.now().strftime("%H:%M:%S"), *a, flush=True)


def load_json(p, default):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(p, obj):
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def norm(s):
    return "".join(ch for ch in (s or "").lower() if ch.isalnum()).replace("longshort", "ls")


def to_date(s):
    try:
        return date.fromisoformat((s or "")[:10])
    except ValueError:
        return None


def workdays(a, b):
    """Monday-to-Friday days after a, up to and including b."""
    return sum((a + timedelta(days=i)).weekday() < 5 for i in range(1, (b - a).days + 1))


def neat(s):
    """Stray punctuation out of index and manager names: 'NIFTY 500 TRI.', 'A| B', 'C ,'. Titles (Mr, Ms) are dropped."""
    s = re.sub(r"\s*\|\s*", " | ", re.sub(r"\s+", " ", s or "")).strip()
    s = re.sub(r"\s+,", ",", s)
    s = re.sub(r"\b(Mr|Ms|Mrs|Dr)\b\.?\s*", "", s)
    return re.sub(r"(?<=[a-zI])\.(?=$| \|)", "", s)


def objective_text(s):
    """The aim as AMFI records it, without the standard 'no assurance' sentence and headings that follow it."""
    s = re.split(r"\s*(?:There (?:is|can be) no (?:assurance|guarantee)|However,? there|The (?:investment )?strategy does not (?:guarantee|assure)|Asset Allocation|Disclaimer\s*:)", s or "")[0].strip()
    s = s.replace("riskefficiently", "risk efficiently")   # typing slip in AMFI's record
    return s if not s or s.endswith(".") else s + "."


def publish_videos():
    """Copy videos/ into output/ (only files that changed) and return the list for the page (data/videos.json).
    Entries with "hide": true, or without a file, are left out and removed from output/."""
    src, dst = os.path.join(HERE, "videos"), os.path.join(OUT, "videos")
    os.makedirs(os.path.join(dst, "posters"), exist_ok=True)
    out, keep = [], set()
    for v in load_json(os.path.join(DATA, "videos.json"), {}).get("videos", []):
        if v.get("hide") or not os.path.exists(os.path.join(src, f"{v.get('id')}.mp4")):
            continue
        out.append(v)
        for rel in (f"{v['id']}.mp4", os.path.join("posters", f"{v['id']}.jpg")):
            a, b = os.path.join(src, rel), os.path.join(dst, rel)
            if not os.path.exists(a):
                continue
            keep.add(rel)
            if not os.path.exists(b) or os.path.getsize(a) != os.path.getsize(b) or os.path.getmtime(a) > os.path.getmtime(b):
                shutil.copyfile(a, b)
    for folder in ("", "posters"):
        for n in os.listdir(os.path.join(dst, folder)):
            rel = os.path.join(folder, n)
            if n != "posters" and rel not in keep:
                os.remove(os.path.join(dst, rel))
    return out


def facts_for(slug, facts, verified, official):
    """One set of facts per fund. Order: data/verified_facts.json, then data/fund_facts.json, then AMFI's summary document for blanks."""
    info = {k: v for k, v in (official["facts"].get(slug) or {}).items() if k in ("ExitLoad", "RiskBand", "FundManagers", "Benchmark") and v}
    rec = next((r for r in official["schemes"].values() if r["slug"] == slug), None) or {}
    info["Objective"] = objective_text(rec.get("objective"))
    info["doc"] = rec.get("doc", "")
    base = facts.get(slug) or {}
    info.update({k: v for k, v in base.items() if v})
    ok = verified.get(slug) or {}
    info.update({k: ok[k] for k in ("ExitLoad", "Redemption", "RiskBand", "FundManagers") if ok.get(k)})
    info["facts_src"], info["facts_checked"] = ok.get("src") or base.get("src") or ("AMFI scheme summary" if info.get("Benchmark") else ""), ok.get("checked") or base.get("checked") or ""
    info["facts_src"] = re.sub(r"Offer document (S-\d+)", r"Offer document on AMFI (\1)", info["facts_src"])
    if "(" in info.get("ExitLoad", "") and "confirm with the AMC" in info["ExitLoad"]:  # keep the rule itself short; the caveat is shown as a note
        m = re.match(r"(.*?)\s*\((.*confirm with the AMC.*)\)\s*$", info["ExitLoad"])
        info["ExitLoad"], info["load_note"] = (m.group(1), m.group(2)) if m else (info["ExitLoad"], "")
    # expense ratios: AMFI's daily total, the same definition for every fund (base expense ratio + brokerage + transaction costs + statutory
    # levies). Some factsheets print a narrower figure, so a figure checked by hand is used only when AMFI has none.
    t = official["ter"].get(slug) or {}
    info["ter"] = {"reg": t.get("reg"), "dir": t.get("dir"), "date": t.get("date", ""), "src": "AMFI daily disclosure" if t else ""}
    if t:
        info["facts_src"] = re.sub(r"; TER: [^;]*", "", info["facts_src"])
    elif ok.get("TERRegular"):
        info["ter"] = {"reg": ok["TERRegular"], "dir": ok.get("TERDirect"), "date": ok.get("TERDate") or "", "src": "Fund house factsheet"}
    return info


def portfolio_status(f, month_end):
    """One label for the state of a fund's month-end portfolio, used in every view.
    own = read from the fund house's file; third = only third-party trackers have it; new = first portfolio not due yet; none = nothing found."""
    h, a = f["holdings"], f["allocation"]
    if h:
        return {"k": "own", "label": f"Fund house portfolio, {h['asof']}", "text": ""}
    if a.get("third"):
        return {"k": "third", "label": f"Third-party figures, {a['asof']}",
                "text": f"No portfolio was found on the fund house's own site. The split shown comes from third-party trackers, dated {a['asof']}, and could not be checked against the fund house."}
    if (f["inception"] or "9") > month_end:
        return {"k": "new", "label": "No portfolio yet", "text": "This fund's first NAV came after the last month-end, so it has no month-end portfolio yet."}
    return {"k": "none", "label": "No portfolio found", "text": "No month-end portfolio has been found for this fund yet."}


def averages(rows):
    """{period: [average, number of funds]}; funds with an old NAV are left out."""
    out = {}
    for k in RETURN_KEYS:
        v = [f[k] for f in rows if f[k] is not None and not f["stale"]]
        out[k] = [sum(v) / len(v), len(v)] if v else [None, 0]
    return out


def build(offline=False):
    os.makedirs(DATA, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)
    today = date.today().isoformat()
    state = load_json(STATE, {})
    first_run = not state
    for k, d in (("baseline_date", today), ("funds", {}), ("nfos", {}), ("filings", {}), ("events", [])):
        state.setdefault(k, d)

    if offline:
        raw = load_json(SNAP, None)
        if not raw or "official" not in raw:
            sys.exit("No saved snapshot – run without --offline first.")
    else:
        raw = fetch_data.fetch_everything(log)
        # compare with the funds seen lately, not every fund ever seen, so merged or closed funds do not count against a good day
        lately = (date.today() - timedelta(days=30)).isoformat()
        known = sum(v.get("last_seen", today) >= lately for v in state["funds"].values())
        if len(raw["funds"]) < 5 or len(raw["funds"]) < 0.8 * known:
            sys.exit(f"Only {len(raw['funds'])} funds read against {known} known: a source problem. Keeping the previous site.")
        save_json(SNAP, raw)
    official, errors = raw["official"], list(raw.get("errors", []))

    def event(typ, detail):
        state["events"].append({"date": today, "type": typ, "detail": detail})

    # ------------------------------------------------- hand-kept facts, exposure, month-end data
    curated, amc_ranges = allocation.load_curated(), allocation.load_ranges()
    profiles = load_json(os.path.join(DATA, "strategy_profiles.json"), {})
    facts, verified = load_json(os.path.join(DATA, "fund_facts.json"), {}), load_json(os.path.join(DATA, "verified_facts.json"), {})
    tax = load_json(os.path.join(DATA, "taxation.json"), {})
    brands = facts.get("_brands", {})
    disclosed = load_json(fetch_exposure.STORE, {}).get("funds", {})
    index_hist = load_json(fetch_exposure.INDEX_STORE, {}) if config.SHOW_INDEX else {}
    amfi_rep, ports = load_json(fetch_aum.AMFI_STORE, {}), fetch_portfolios.load()["funds"]
    if not offline:
        log("Equity exposure")
        try:
            disclosed = fetch_exposure.refresh_disclosed(log)
        except Exception as e:  # never let this block the daily build
            errors.append(f"iSIF net equity not refreshed ({str(e)[:70]})")
        if config.SHOW_INDEX:
            index_hist = fetch_exposure.refresh_index(log)
        log("Month-end AUM and portfolios")
        try:
            amfi_rep = fetch_aum.refresh_amfi(log)
        except Exception as e:
            errors.append(f"AMFI monthly report not refreshed ({str(e)[:70]})")
        try:
            ports = fetch_portfolios.refresh(log)
        except Exception as e:
            errors.append(f"Fund house portfolios not refreshed ({str(e)[:70]})")
    aum_store = load_json(fetch_aum.FUND_STORE, {})

    # the month-end everything is compared with: early in a month the previous one, until most fund houses have published
    ends = [d.isoformat() for d in fetch_exposure._month_ends(date.today(), 2)]
    published = sum(p["asof"] >= ends[0] for p in ports.values())
    need = next((share for day, share in MONTH_NEEDS if date.today().day < day), 0)
    month_end = ends[1] if published < need * max(len(ports), 1) else ends[0]

    names = stock_names.standard([stock_names.split_option(r[0])[0] for p in ports.values() for r in p["rows"] if r[4] in ("equity", "future", "option")])

    def tidy(n, stock):
        if not stock:
            return stock_names.tidy(n)
        base, suffix = stock_names.split_option(n)
        return names.get(stock_names.key(base), stock_names.tidy(base)) + suffix

    def holdings_for(slug):
        """Latest month-end portfolio read from the fund house's own file (data/portfolios.json)."""
        own = ports.get(slug)
        if not own:
            return None
        rows = {}
        for r in own["rows"]:  # one line per holding; many option strikes on a stock become one
            k = (tidy(r[0], r[4] in ("equity", "future", "option")), r[1], r[2] if r[4] != "option" else "", r[4], *r[5:])
            rows[k] = rows.get(k, 0) + r[3]
        rec = {**own, "rows": [[k[0], k[1], k[2], round(v, 2), *k[3:]] for k, v in rows.items() if abs(v) >= 0.005]}
        secs = own.get("sectors") or []
        eq = [r for r in rec["rows"] if r[4] == "equity"]
        if not secs and not own.get("partial") and eq and all(r[2] for r in eq):
            t = {}
            for r in eq:
                t[r[2]] = t.get(r[2], 0) + r[3]
            secs = [[k, round(v, 2)] for k, v in sorted(t.items(), key=lambda x: -x[1])]
        # concentration counts securities only: no cash, TREPS, derivatives or "other" lines
        sec_rows = sorted((r[3] for r in rec["rows"] if r[4] in ("equity", "fixed", "reit", "commodity") and "not itemised" not in r[0]), reverse=True)
        split = strategy_split.from_record(rec)
        return {"asof": fetch_aum.nice(own["asof"]), "asof_iso": own["asof"], "top5": round(sum(sec_rows[:5]), 2), "top10": round(sum(sec_rows[:10]), 2),
                "sectors": secs[:12], "mcap": own.get("mcap") or [], "partial": own.get("partial") or "", "src": own.get("src", ""), "url": own.get("url", ""),
                "rows": sorted((r[:4] for r in rec["rows"]), key=lambda r: ("not itemised" in r[0], -r[3])), "n": len(sec_rows),
                "shorts": len(((split or {}).get("groups") or {}).get("short", [])), "split": split}

    def strategy_for(slug, navs, alloc):
        p = profiles.get(slug)
        if not p:
            return None
        p = dict(p)
        auto, own = disclosed.get(slug), ports.get(slug) or {}
        if auto and auto.get("asof", "") >= (p.get("net") or {}).get("asof", ""):
            p["net"] = {"v": round(auto["v"]), "asof": auto["asof"], "src": auto.get("src", "")}
        if own.get("net") is not None and own["asof"] >= (p.get("net") or {}).get("asof", ""):
            p["net"] = {"v": round(own["net"]), "asof": own["asof"], "src": own.get("src", "")}
        if config.SHOW_INDEX:
            b, n, last = fetch_exposure.beta(navs, index_hist.get("NIFTY 500") or {})
            if b is not None:
                p["beta"] = {"v": round(b * 100), "days": n, "asof": last}
        # one figure per fund in every view: the Allocation tab's, unless a fund house has since published a later one
        ne, day = (alloc or {}).get("net_equity"), fetch_aum.iso((alloc or {}).get("asof"))
        if ne is not None and day and day >= (p.get("net") or {}).get("asof", ""):
            note = alloc.get("open_note") or ""
            tag = "month average" if note.startswith("Monthly averages") else "third-party" if note.startswith("From third-party") else ""
            p["net"] = {"v": ne, "asof": day, "tag": tag}
        return p

    # ---------------------------------------------------------------- funds
    newest = max((fd["navs"][-1]["date"] for fd in raw["funds"] if fd["navs"]), default=today)
    funds = []
    for fd in raw["funds"]:
        slug, info = fd["slug"], facts_for(fd["slug"], facts, verified, official)
        brand = info.get("SIFName") or fd["brand"]
        amc = info.get("AMC") or brands.get(brand, "")
        category = info.get("Category") or fd["category"]
        name = f"{brand} {category}".strip()
        inception = fd["navs"][0]["date"] if fd["navs"] else None   # the first published NAV; units are allotted a few days earlier
        m = metrics.compute(fd["navs"], inception)
        aum, aum_date, aum_src = fetch_aum.choose(slug, fd.get("avg_aum"), fd.get("avg_aum_period"), aum_store)
        if slug not in state["funds"]:
            state["funds"][slug] = {"first_seen": today, "name": name}
            if not first_run:
                event("First NAV published", f"{name} ({amc}) added to the tracker")
        state["funds"][slug]["last_seen"] = today
        first_seen, inc, nav_d = state["funds"][slug]["first_seen"], to_date(inception), to_date(m["nav_date"])
        recent = not first_run and first_seen > state["baseline_date"] and (date.today() - to_date(first_seen)).days <= NEW_WINDOW_DAYS
        is_new = bool((inc and nav_d and (nav_d - inc).days <= LAUNCH_NEW_DAYS) or recent)
        stale = bool(nav_d and workdays(nav_d, to_date(newest)) > STALE_WORKDAYS)
        t = tax.get(slug) or {}
        reg = tax.get("_regimes", {}).get(t.get("regime"))
        ter = info["ter"]
        a = allocation.with_amc_range(allocation.allocation_for(slug, category, curated), amc_ranges.get(slug))
        # one value per fund in every view: exit days and load from the fund facts, tax from data/taxation.json
        a.update({"exit": info.get("Redemption", ""), "exit_load": info.get("ExitLoad", ""), "tax": TAX_SHORT.get(t.get("regime"), reg["label"] if reg else "")})
        f = {
            "slug": slug, "name": name, "brand": brand, "amc": amc, "category": category, "structure": fd["structure"],
            "inception": inception, "inception_dt": inc, "nav_date_dt": nav_d, **m, "stale": stale,
            "aum_cr": aum, "aum_date": aum_date, "aum_src": aum_src or ("AMFI quarterly average" if aum else ""),
            "ter_reg": ter["reg"] / 100 if ter["reg"] else None, "ter_dir": ter["dir"] / 100 if ter["dir"] else None, "ter_date": ter["date"], "ter_src": ter["src"],
            "min_inv": info.get("MinInvestment", ""), "exit_load": info.get("ExitLoad", ""), "load_note": info.get("load_note", ""),
            "subscription": info.get("Subscription", ""), "redemption": info.get("Redemption", ""), "risk_band": info.get("RiskBand", ""),
            "benchmark": neat(info.get("Benchmark", "")), "managers": neat(info.get("FundManagers", "")).replace(" | ", ", "), "objective": info["Objective"],
            "facts_src": info["facts_src"], "facts_checked": info["facts_checked"], "amfi_doc": info["doc"],
            "portfolio": allocation.limits_text(amc_ranges.get(slug)), "amfi_code": fd.get("amfi_code", ""),
            "is_new": is_new, "status": "NEW" if is_new else "", "first_seen": first_seen, "allocation": a,
            "strategy": strategy_for(slug, fd["navs"], a), "holdings": holdings_for(slug), "monthly": metrics.monthly_returns(fd["navs"]), "navs": fd["navs"],
            "tax": {**reg, "regime": t["regime"], "basis": t.get("basis", ""), "common": tax.get("_common", "")} if reg else None,
            "page": f"funds/{slug}.html",
        }
        f["port"] = portfolio_status(f, month_end)
        funds.append(f)
        if stale:
            errors.append(f"{name}: last NAV on AMFI is {fetch_aum.nice(m['nav_date'])}, so it is left out of averages")

    cat_idx = lambda c: CATEGORY_ORDER.index(c) if c in CATEGORY_ORDER else 99
    funds.sort(key=lambda f: (cat_idx(f["category"]), f["category"], f["brand"].lower()))   # by name; never ranked by return
    cats = sorted({f["category"] for f in funds}, key=lambda c: (cat_idx(c), c))
    avg = {c: averages([f for f in funds if f["category"] == c]) for c in cats}

    # --------------------------------------------------------------- NFOs (AMFI) and filings (SEBI)
    slugs = {f["slug"] for f in funds}
    amc_of = lambda n, sif="": next((v for b, v in sorted(brands.items(), key=lambda x: -len(x[0])) if norm(n).startswith(norm(b))), sif)
    nfo = fetch_official.nfos(official, slugs)
    old_seen = {norm(v.get("name", "")) for v in state["nfos"].values()}
    for kind, items in nfo.items():
        for n in items:
            n["amc"] = amc_of(n["name"], n["sif"])
            n["category"] = n["category"] if n["category"] in CATEGORY_ORDER else allocation.category_from_name(n["name"])
            key = f"{n['id']}:{kind}"
            if key not in state["nfos"]:
                state["nfos"][key] = {"first_seen": today, "name": n["name"]}
                if not first_run and kind != "closed" and not (kind == "live" and norm(n["name"]) in old_seen):
                    event("NFO opened" if kind == "live" else "NFO announced", f"{n['name']} ({n['amc']}), {n['open_date']} to {n['close_date']}")
            state["nfos"][key].update({"last_seen": today, "open_date": n["open_date"], "close_date": n["close_date"]})
        items.sort(key=lambda n: (cat_idx(n["category"]), n["open_date"]))

    for u, fl in official["filings"].items():   # SEBI's own list; filings noted before it was read directly stay, marked as such
        k = next((k for k, v in state["filings"].items() if norm(v["name"]) == norm(fl["name"]) and abs((to_date(v["filed_on"]) - to_date(fl["filed_on"])).days) < 60), u)
        if k not in state["filings"]:
            state["filings"][k] = {"name": fl["name"], "amc": amc_of(fl["name"]), "filed_on": fl["filed_on"], "first_seen": today}
            if not first_run:
                event("Filed with SEBI", f"{fl['name']} ({amc_of(fl['name'])}), filed {fl['filed_on']}")
        state["filings"][k].update({"url": u, "filed_on": fl["filed_on"]})
    where = {norm(n["name"]): lab for kind, lab in (("closed", "NFO closed"), ("upcoming", "NFO announced"), ("live", "NFO open")) for n in nfo[kind]}
    launched = {norm(f["name"]) for f in funds} | {norm(r["name"]) for r in official["schemes"].values() if r["slug"] in slugs}
    filings = []
    for fl in sorted(state["filings"].values(), key=lambda x: x.get("filed_on", ""), reverse=True):
        nm = norm(fl["name"])
        filings.append({"name": fetch_official.neat_name(fl["name"]), "amc": amc_of(fl["name"], fl.get("amc", "")), "filed_on": fl["filed_on"], "url": fl.get("url", ""),
                        "category": allocation.category_from_name(fl["name"]), "status": "Launched" if nm in launched else where.get(nm, "Awaiting NFO")})
    filings.sort(key=lambda x: cat_idx(x["category"]))  # stable: newest first within each category

    state["events"] = [e for e in state["events"] if e["date"] >= (date.today() - timedelta(days=90)).isoformat()]
    events = sorted([e for e in state["events"] if e["date"] >= (date.today() - timedelta(days=30)).isoformat()], key=lambda e: e["date"], reverse=True)
    save_json(STATE, state)

    # ------------------------------------------------------------ index levels, months, dates
    nav_dates = [f["nav_date"] for f in funds if f["nav_date"]]
    asof = max(nav_dates) if nav_dates else today
    bms = fetch_exposure.index_returns(index_hist, asof) if config.SHOW_INDEX else []
    if config.SHOW_INDEX and not bms:
        errors.append("No index closes are on file")
    elif bms and bms[0]["date"] < asof:
        errors.append(f"Index closes run to {fetch_aum.nice(bms[0]['date'])}, fund NAVs to {fetch_aum.nice(asof)}")
    months = [{"key": k, "label": datetime.strptime(k, "%Y-%m").strftime("%b-%y")} for k in sorted({k for f in funds for k in f["monthly"]})[-12:]]

    ctx = {
        "funds": funds, "categories": [{"name": c} for c in cats], "averages": avg, "live_nfos": nfo["live"], "upcoming_nfos": nfo["upcoming"], "closed_nfos": nfo["closed"],
        "filings": filings, "benchmarks": bms, "months": months, "events": events, "checked": official["checked"],
        "asof": asof, "asof_label": fetch_aum.nice(asof), "generated": datetime.now().strftime("%d %b %Y %H:%M"), "today": today, "errors": errors,
        "why": profiles.get("_categories", {}), "videos": publish_videos(), "show_index": config.SHOW_INDEX, "month_end": month_end,
        "tax_checked": tax.get("_checked", ""),
    }
    log(f"Videos: {len(ctx['videos'])} on the site")

    # how current the month-end data is, and whether the funds add up to AMFI's industry total
    due = [f for f in funds if (f["inception"] or "9") <= month_end]
    on_date = lambda d: fetch_aum.iso(d)[:7] >= month_end[:7]
    ctx["amfi"] = {k: amfi_rep.get(k) for k in ("asof", "total", "n", "categories", "inflow")} if amfi_rep.get("total") else None
    ctx["fresh"] = {"month_end": month_end, "due": len(due), "aum": sum(on_date(f["aum_date"]) for f in due),
                    "ports": sum(on_date((f["holdings"] or {}).get("asof")) for f in due),
                    "late": [f["name"] for f in due if not on_date(f["aum_date"]) or not on_date((f["holdings"] or {}).get("asof"))]}
    log(f"Month-end {month_end}: portfolios {ctx['fresh']['ports']} of {len(due)}, AUM {ctx['fresh']['aum']} of {len(due)}")
    warn = fetch_aum.compare(funds, amfi_rep)
    if warn:
        log("WARNING", warn)

    # the AMC's own factsheet links (data/factsheets.json); for AMCs whose factsheet is read automatically, the newest month wins
    sheets = load_json(os.path.join(DATA, "factsheets.json"), {})
    for f in funds:
        s, rec = sheets.get(f["slug"]) or {}, ports.get(f["slug"], {})
        links = [list(x) for x in s.get("links", [])]
        if links and f["slug"].split("-")[0] in ("isif", "qsif", "diviniti") and rec.get("url", "").endswith(".pdf"):
            links[0] = [f"Factsheet, {date.fromisoformat(rec['asof']):%B %Y}", rec["url"]]
        f["amc_docs"] = {"links": links, "note": s.get("note", "")}
        f["factsheet"] = links[0][1] if links else ""
        f["allocation"]["sources"] = allocation.sources(f["allocation"], f["holdings"], links)
        if not links:
            log("WARNING", f"no fund house factsheet link for {f['slug']}")

    if "--no-pdf" not in sys.argv:
        log("One-pagers")
        pdfs = onepager.write_all(funds, ctx, OUT, tax, log)
        for f in funds:
            f["onepager"] = pdfs.get(f["slug"], "")
    else:   # keep the PDFs already there
        for f in funds:
            p = f"onepagers/{onepager.filename(f)}"
            f["onepager"] = p if os.path.exists(os.path.join(OUT, p)) else ""

    xlsx_dated, xlsx_latest = os.path.join(OUT, f"SIF_Tracker_{today}.xlsx"), os.path.join(OUT, "SIF_Tracker_latest.xlsx")
    write_workbook(xlsx_dated, ctx)
    shutil.copyfile(xlsx_dated, xlsx_latest)
    write_html(os.path.join(OUT, "index.html"), ctx)
    pages.write_all(ctx, OUT, log)
    log(f"Done: {len(funds)} SIFs, {len(nfo['live'])} open NFOs, {len(nfo['upcoming'])} announced, {len(filings)} filings. NAVs to {asof}.")
    for e in errors:
        log("NOTE:", e)


if __name__ == "__main__":
    build(offline="--offline" in sys.argv)
