#!/usr/bin/env python3
"""
SIF Tracker – daily build.

  python build.py            fetch fresh data from sif360.com and build outputs
  python build.py --offline  rebuild outputs from the last saved snapshot (no network)

Outputs (in ./output):
  SIF_Tracker_<YYYY-MM-DD>.xlsx   dated copy for circulation
  SIF_Tracker_latest.xlsx         always the newest
  index.html                      self-contained dashboard (Excel download built in)
"""
import json
import os
import re
import shutil
import sys
from datetime import date, datetime, timedelta

import allocation
import fetch_aum
import fetch_data
import fetch_exposure
import fetch_portfolios
import metrics
import onepager
import stock_names
import strategy_split
from excel_report import write_workbook
from html_report import write_html

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
OUT = os.path.join(HERE, "output")
STATE = os.path.join(DATA, "state.json")
SNAP = os.path.join(DATA, "latest_raw.json")
NEW_WINDOW_DAYS = 14
LAUNCH_NEW_DAYS = 30

CATEGORY_ORDER = ["Equity Long-Short Fund", "Equity Ex-Top 100 Long-Short Fund", "Sector Rotation Long-Short Fund",
                  "Hybrid Long-Short Fund", "Active Asset Allocator Long-Short Fund"]


def log(*a):
    print(datetime.now().strftime("%H:%M:%S"), *a, flush=True)


def load_json(p, default):
    try:
        with open(p) as f:
            return json.load(f)
    except Exception:
        return default


def save_json(p, obj):
    tmp = p + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def norm(s):
    return "".join(ch for ch in (s or "").lower() if ch.isalnum()).replace("longshort", "ls")


def pct(x):
    return None if x is None else round(float(x) / 100.0, 6)


def to_date(s):
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%d %b %Y", "%d %B %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(s[:10] if fmt == "%Y-%m-%d" else s.replace("Sept", "Sep"), fmt).date()
        except ValueError:
            continue
    return None


AMC_NAMES = {"Kotak Mutual Fund": "Kotak Mahindra Mutual Fund", "360 ONE Asset": "360 ONE Mutual Fund"}


def neat(s):
    """Stray punctuation out of index and manager names: 'NIFTY 500 TRI.', 'A| B', 'C ,'."""
    s = re.sub(r"\s*\|\s*", " | ", re.sub(r"\s+", " ", s or "")).strip()
    s = re.sub(r"\s+,", ",", s)
    s = re.sub(r"\bBSE(?=\d)", "BSE ", s)
    return re.sub(r"(?<=[a-zI])\.(?=$| \|)", "", s)


def nfo_state(name, amc, seen, state, launched, live, today):
    """Where an NFO the tracker has already seen open stands now: 'NFO open', 'NFO closed' or 'Launched'.
    Dates come from the NFO listing itself (kept in state.json, or in the 'NFO opened' event it logged); none are guessed."""
    nm = norm(name)
    if nm in launched:
        return "Launched", ""
    close = seen.get("close_date", "")
    if not close:
        for e in state["events"]:
            m = re.search(r"– ([A-Z][a-z]+ \d{1,2}, \d{4})", e["detail"]) if e["type"] == "NFO opened" and e["detail"].startswith(seen["name"]) else None
            close = m.group(1) if m else close
    d = to_date(close)
    if nm in live or (d and d >= today):
        return "NFO open", close
    return "NFO closed", close


def structure_of(info, ter):
    st = (ter or {}).get("schemeType", "")
    if st:
        return "Interval" if "interval" in st.lower() else "Open-ended"
    t = (info.get("Type") or "").lower()
    return "Interval" if "interval" in t else ("Open-ended" if "open" in t else "")


def publish_videos():
    """Copy videos/ into output/ and return the list for the page (data/videos.json). Entries with "hide": true, or without a file, are left out."""
    src, dst = os.path.join(HERE, "videos"), os.path.join(OUT, "videos")
    shutil.rmtree(dst, ignore_errors=True)
    os.makedirs(os.path.join(dst, "posters"), exist_ok=True)
    out = []
    for v in load_json(os.path.join(DATA, "videos.json"), {}).get("videos", []):
        film, poster = f"{v.get('id')}.mp4", os.path.join("posters", f"{v.get('id')}.jpg")
        if v.get("hide") or not os.path.exists(os.path.join(src, film)):
            continue
        shutil.copyfile(os.path.join(src, film), os.path.join(dst, film))
        if os.path.exists(os.path.join(src, poster)):
            shutil.copyfile(os.path.join(src, poster), os.path.join(dst, poster))
        out.append(v)
    return out


def build(offline=False):
    os.makedirs(DATA, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)
    today = date.today().isoformat()

    if offline:
        raw = load_json(SNAP, None)
        if not raw:
            sys.exit("No saved snapshot – run without --offline first.")
    else:
        raw = fetch_data.fetch_everything(log)
        if len(raw["funds"]) < 5:
            sys.exit("Fetched too few funds – site layout may have changed. Keeping previous outputs.")
        known = len(load_json(STATE, {}).get("funds", {}))
        if known and len(raw["funds"]) < 0.8 * known:
            sys.exit(f"Only {len(raw['funds'])} funds fetched vs {known} known - source problem. Keeping previous outputs.")
        save_json(SNAP, raw)

    state = load_json(STATE, {})
    first_run = not state
    state.setdefault("baseline_date", today)
    state.setdefault("funds", {})
    state.setdefault("nfos", {})
    state.setdefault("filings", {})
    state.setdefault("events", [])

    def event(typ, detail):
        state["events"].append({"date": today, "type": typ, "detail": detail})

    # ---------------------------------------------------------------- funds
    ter_by_name = {norm(t["schemeName"]): t for t in raw.get("ter", [])}
    curated = allocation.load_curated()
    amc_ranges = allocation.load_ranges()
    try:
        with open(os.path.join(HERE, "data", "strategy_profiles.json"), encoding="utf-8") as fh:
            profiles = json.load(fh)
    except (OSError, ValueError):
        profiles = {}
    if offline:
        disclosed = load_json(fetch_exposure.STORE, {}).get("funds", {})
        index_hist = load_json(fetch_exposure.INDEX_STORE, {})
    else:
        log("Equity exposure")
        try:
            disclosed = fetch_exposure.refresh_disclosed(log)
        except Exception as e:  # never let this block the daily build
            log(f"  disclosed net equity skipped: {e}")
            disclosed = load_json(fetch_exposure.STORE, {}).get("funds", {})
        index_hist = fetch_exposure.refresh_index(log)

    if offline:
        amfi_rep = load_json(fetch_aum.AMFI_STORE, {})
        ports = fetch_portfolios.load()["funds"]
    else:
        log("Month-end AUM and portfolios")
        try:
            amfi_rep = fetch_aum.refresh_amfi(log)
        except Exception as e:
            log(f"  AMFI monthly report skipped: {e}")
            amfi_rep = load_json(fetch_aum.AMFI_STORE, {})
        try:
            ports = fetch_portfolios.refresh(log)
        except Exception as e:
            log(f"  AMC portfolios skipped: {e}")
            ports = fetch_portfolios.load()["funds"]
    aum_store = load_json(fetch_aum.FUND_STORE, {})
    last_month_end = fetch_exposure._month_ends(date.today(), 1)[0].isoformat()

    cached_facts = load_json(os.path.join(DATA, "sif360_cache.json"), {}).get("facts", {})
    feed_ports = {fd["slug"]: fd.get("holdings") or (cached_facts.get(fd["slug"]) or {}).get("holdings") for fd in raw["funds"]}
    names = stock_names.standard([stock_names.split_option(r[0])[0] for p in ports.values() for r in p["rows"] if r[4] in ("equity", "future", "option")]
                                 + [r[0] for h in feed_ports.values() if h for r in h.get("rows") or [] if r[1] == "Equity"])

    def tidy(n, stock):
        if not stock:
            return stock_names.tidy(n)
        base, suffix = stock_names.split_option(n)
        return names.get(stock_names.key(base), stock_names.tidy(base)) + suffix

    def holdings_for(slug):
        """Latest month-end portfolio: the newer of the AMC's own file (data/portfolios.json) and the daily feed."""
        h, own = feed_ports.get(slug), ports.get(slug)
        if own and own["asof"] >= fetch_aum.iso((h or {}).get("asof")):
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
            return {"asof": fetch_aum.nice(own["asof"]), "top5": round(sum(sec_rows[:5]), 2), "top10": round(sum(sec_rows[:10]), 2),
                    "sectors": secs[:12], "mix": [], "mcap": own.get("mcap") or [], "partial": own.get("partial") or "", "src": own.get("src", ""),
                    "rows": sorted((r[:4] for r in rec["rows"]), key=lambda r: ("not itemised" in r[0], -r[3])), "n": len(sec_rows),
                    "shorts": len(((split or {}).get("groups") or {}).get("short", [])), "split": split}
        if not h:
            return None
        lbl = lambda n: re.sub(r"\bReits\s*Inv\s*Its\b|\bReits\b|\bInvits\b", lambda m: {"reits": "REITs"}.get(m.group(0).lower(), "REITs / InvITs" if "inv" in m.group(0).lower() and "reit" in m.group(0).lower() else "InvITs"), n)
        d = fetch_aum.iso(h.get("asof"))
        rows = sorted(([tidy(r[0], r[1] == "Equity"), r[1], r[2], r[3]] for r in h.get("rows") or [] if not re.search(r"\btotal\s*$", r[0], re.I)),
                      key=lambda r: -r[3])
        out = {"asof": fetch_aum.nice(d) or h.get("asof") or "", "top5": h.get("top5"), "top10": h.get("top10"), "mcap": [],
               "sectors": [[lbl(x[0]), x[1]] for x in h.get("sectors") or [] if x[1]][:12], "mix": [[lbl(x[0]), x[1]] for x in h.get("mix") or [] if x[1]],
               "partial": "top 10 holdings" if 0 < len(rows) <= 12 else "", "src": "", "rows": rows, "n": len(rows), "shorts": sum(1 for r in rows if r[3] < 0)}
        net = next((v for k, v in (net_hist.get(slug) or {}).items() if d and k.startswith(d[:7])), None)
        out["split"] = strategy_split.split({**out, "rows": h.get("rows") or []}, net)
        return out

    net_hist = load_json(fetch_exposure.STORE, {}).get("history", {})

    def strategy_for(slug, navs):
        p = profiles.get(slug)
        if not p:
            return None
        p = dict(p)
        auto = disclosed.get(slug)
        if auto and auto.get("asof", "") >= (p.get("net") or {}).get("asof", ""):
            p["net"] = {"v": round(auto["v"]), "asof": auto["asof"], "src": auto.get("src", "")}
        own = ports.get(slug) or {}
        if own.get("net") is not None and own["asof"] >= (p.get("net") or {}).get("asof", ""):
            p["net"] = {"v": round(own["net"]), "asof": own["asof"], "src": own.get("src", "")}
        b, n, last = fetch_exposure.beta(navs, index_hist)
        if b is not None:
            p["beta"] = {"v": round(b * 100), "days": n, "asof": last}
        return p
    facts = load_json(os.path.join(HERE, "data", "fund_facts.json"), {})
    verified = load_json(os.path.join(HERE, "data", "verified_facts.json"), {})
    funds = []
    for fd in raw["funds"]:
        info = dict(fd["info"])
        for k, v in facts.get(fd["slug"], {}).items():   # offer-document facts fill blanks only
            if not info.get(k):
                info[k] = v
        ok = verified.get(fd["slug"], {})                 # checked against the fund house's own document: overrides the feed
        info.update({k: ok[k] for k in ("ExitLoad", "Redemption", "RiskBand", "FundManagers") if ok.get(k)})
        name = f"{info.get('SIFName', '').strip()} {info.get('Category', '').strip()}".strip()
        ter = fd.get("ter") or ter_by_name.get(norm(name))
        snap = fd.get("snapshot", {})
        # launch = first published NAV date (the site's own allotment/inception fields are sometimes the NFO date)
        inception = fd["navs"][0]["date"] if fd["navs"] else info.get("inceptionDate")
        m = metrics.compute(fd["navs"], inception)
        slug = fd["slug"]
        aum, aum_date, aum_src = fetch_aum.choose(slug, fd.get("aum_cr"), fd.get("aum_date"), aum_store)
        info["AMC"] = AMC_NAMES.get(info.get("AMC", ""), info.get("AMC", ""))
        if slug not in state["funds"]:
            state["funds"][slug] = {"first_seen": today, "name": name}
            if not first_run:
                event("New SIF launched", f"{name} ({info.get('AMC', '')}) added to tracker")
        first_seen = state["funds"][slug]["first_seen"]
        inc = to_date(inception)
        nav_d = to_date(m["nav_date"])
        recent_launch = inc and nav_d and (nav_d - inc).days <= LAUNCH_NEW_DAYS
        recent_seen = (not first_run and first_seen > state["baseline_date"]
                       and (date.today() - to_date(first_seen)).days <= NEW_WINDOW_DAYS)
        is_new = bool(recent_launch or recent_seen)
        f = {
            "slug": slug, "name": name, "brand": info.get("SIFName", ""), "amc": info.get("AMC", ""),
            "category": info.get("Category", ""), "asset_class": info.get("fundScheme", ""),
            "structure": fd.get("structure") or structure_of(info, ter),
            "inception": inception, "inception_dt": inc,
            "nav_date_dt": nav_d,
            **m,
            "aum_cr": aum, "aum_date": aum_date, "aum_src": aum_src,
            "ter_reg": ok["TERRegular"] / 100 if ok.get("TERRegular") else pct((ter or {}).get("regular", {}).get("ter")),
            "ter_dir": ok["TERDirect"] / 100 if ok.get("TERDirect") else pct((ter or {}).get("direct", {}).get("ter")),
            "min_inv": info.get("MinInvestment", ""), "exit_load": info.get("ExitLoad", ""),
            "subscription": info.get("Subscription", ""), "redemption": info.get("Redemption", ""),
            "risk_band": info.get("RiskBand", ""), "benchmark": neat(info.get("Benchmark", "") or snap.get("Benchmark", "")),
            "managers": neat(info.get("FundManagers") or snap.get("Fund managers", "")).replace(" | ", ", "),
            "objective": info.get("Objective", ""), "portfolio": allocation.limits_text(amc_ranges.get(slug)) or (info.get("Portfolio") or "").replace(" | ", "\n"),
            "return_profile": info.get("ReturnProfile", ""),
            "invest_link": info.get("investLink", ""),
            "factsheet": ((info.get("FactSheet") or {}).get("driveDownloadUrl", "")),
            "url": f"https://www.sif360.com/sifs/{slug}" if fd.get("on_sif360", True) else "",
            "amfi_code": fd.get("amfi_code", ""), "nav_source": fd.get("nav_source", "sif360.com"),
            "is_new": is_new, "status": "NEW" if is_new else "", "first_seen": first_seen,
            "allocation": allocation.with_amc_range(allocation.allocation_for(slug, info.get("Category", ""), info.get("Portfolio"), curated), amc_ranges.get(slug)),
            "strategy": strategy_for(slug, fd["navs"]),
            "holdings": holdings_for(slug),
            "monthly": metrics.monthly_returns(fd["navs"]),
            "navs": fd["navs"],
        }
        funds.append(f)

    cat_idx = lambda c: CATEGORY_ORDER.index(c) if c in CATEGORY_ORDER else 99
    funds.sort(key=lambda f: (cat_idx(f["category"]), f["category"],
                              -(f["r3m"] if f["r3m"] is not None else (f["r1m"] if f["r1m"] is not None else -9))))

    categories = []
    for cat in sorted({f["category"] for f in funds}, key=lambda c: (cat_idx(c), c)):
        categories.append({"name": cat})

    # --------------------------------------------------------------- NFOs
    def track_nfos(items, kind):
        out = []
        for n in items:
            key = kind + ":" + norm(n["name"])
            if key not in state["nfos"]:
                state["nfos"][key] = {"first_seen": today, "name": n["name"]}
                if not first_run:
                    event("NFO opened" if kind == "live" else "NFO announced",
                          f"{n['name']} ({n['amc']}) {n.get('open_date', '')} – {n.get('close_date', '')}".strip())
            state["nfos"][key]["last_seen"] = today
            for k in ("amc", "open_date", "close_date"):
                if n.get(k):
                    state["nfos"][key][k] = n[k]
            out.append({**n, "category": allocation.category_from_name(n["name"]),
                        "first_seen": state["nfos"][key]["first_seen"]})
        out.sort(key=lambda n: cat_idx(n["category"]))
        return out

    live = track_nfos(raw.get("live_nfos", []), "live")
    upcoming = track_nfos(raw.get("upcoming_nfos", []), "upcoming")

    # ------------------------------------------------------------- filings
    launched_names = {norm(f["name"]) for f in funds}
    live_names = {norm(n["name"]) for n in live}
    amc_of = {f["brand"]: f["amc"] for f in funds}
    seen = {}   # NFOs the tracker has seen open: where they stand today
    for k, v in state["nfos"].items():
        if k.startswith("live:") and v["name"]:
            brand = next((b for b in amc_of if v["name"].startswith(b)), "")
            amc = v.get("amc") or amc_of.get(brand) or next((x["amc"] for x in state["filings"].values() if norm(x["name"]) == norm(v["name"])), "")
            st, close = nfo_state(v["name"], amc, v, state, launched_names, live_names, date.today())
            seen[norm(v["name"])] = {"name": v["name"], "amc": AMC_NAMES.get(amc, amc), "category": allocation.category_from_name(v["name"]), "status": st,
                                     "close_date": close, "last_seen": v.get("last_seen", "")}
    closed = sorted((x for x in seen.values() if x["status"] == "NFO closed" and (date.today() - to_date(x["last_seen"])).days <= 90),
                    key=lambda x: cat_idx(x["category"]))
    for fl in raw.get("filings", []):
        key = fl["key"]
        if key not in state["filings"]:
            state["filings"][key] = {**fl, "first_seen": today}
            if not first_run:
                event("Filed with SEBI", f"{fl['name']} ({fl['amc']}) filed {fl['filed_on']}")
    filings = []
    for fl in sorted(state["filings"].values(), key=lambda x: x.get("filed_on", ""), reverse=True):
        nm = norm(fl["name"])
        status = ("Launched" if nm in launched_names else "NFO open" if nm in live_names else seen[nm]["status"] if nm in seen else "Awaiting NFO")
        cat = fl.get("category") or ""
        cat = cat + " Fund" if cat and not cat.endswith("Fund") else cat
        filings.append({**fl, "category": cat if cat in CATEGORY_ORDER else allocation.category_from_name(fl["name"]),
                        "status": status})
    filings.sort(key=lambda x: cat_idx(x["category"]))  # stable: newest first within each category

    # keep 90 days of events
    cutoff = (date.today() - timedelta(days=90)).isoformat()
    state["events"] = [e for e in state["events"] if e["date"] >= cutoff]
    save_json(STATE, state)
    events = sorted([e for e in state["events"] if e["date"] >= (date.today() - timedelta(days=30)).isoformat()],
                    key=lambda e: e["date"], reverse=True)

    # ------------------------------------------------------------ benchmarks
    bms = []
    for b in raw.get("benchmarks", []):
        mt = b.get("metrics", {})
        try:
            lvl = float(mt.get("latestNav"))
        except (TypeError, ValueError):
            lvl = None
        bms.append({"label": b.get("label"), "level": lvl, "date": mt.get("latestDate"),
                    **{k: pct(mt.get(k)) for k in ("r1d", "r1w", "r1m", "r3m", "r6m")}})

    ter_rows = [{"schemeName": t["schemeName"], "schemeType": t.get("schemeType", ""),
                 "category": t.get("category", ""), "reg": pct(t["regular"]["ter"]), "dir": pct(t["direct"]["ter"]),
                 "spread": pct(t.get("spread")), "date": (t.get("terDate") or "")[:10]}
                for t in raw.get("ter", [])]
    ter_rows.sort(key=lambda t: t["schemeName"])

    # months: last 12 calendar months that have any data
    all_months = sorted({k for f in funds for k in f["monthly"]})[-12:]
    months = [{"key": k, "label": datetime.strptime(k, "%Y-%m").strftime("%b-%y")} for k in all_months]

    nav_dates = [f["nav_date"] for f in funds if f["nav_date"]]
    asof = max(nav_dates) if nav_dates else today
    ctx = {
        "funds": funds, "categories": categories, "live_nfos": live, "upcoming_nfos": upcoming, "closed_nfos": closed,
        "filings": filings, "benchmarks": bms, "ter_rows": ter_rows, "months": months, "events": events,
        "asof": asof, "asof_label": datetime.strptime(asof, "%Y-%m-%d").strftime("%d %b %Y"),
        "generated": datetime.now().strftime("%d %b %Y %H:%M"), "errors": raw.get("errors", []),
        "why": profiles.get("_categories", {}), "videos": publish_videos(),
    }
    log(f"Videos: {len(ctx['videos'])} on the site")

    # how current the month-end data is, and whether the funds add up to AMFI's industry total
    due = [f for f in funds if (f["inception"] or "9") <= last_month_end]
    on_date = lambda d: fetch_aum.iso(d)[:7] == last_month_end[:7]
    ctx["amfi"] = {k: amfi_rep.get(k) for k in ("asof", "total", "n", "categories", "inflow")} if amfi_rep.get("total") else None
    ctx["fresh"] = {"month_end": last_month_end, "due": len(due), "aum": sum(on_date(f["aum_date"]) for f in due),
                    "ports": sum(on_date((f["holdings"] or {}).get("asof")) for f in due),
                    "late": [f["name"] for f in due if not on_date(f["aum_date"]) or not on_date((f["holdings"] or {}).get("asof"))]}
    log(f"Month-end {last_month_end}: portfolios {ctx['fresh']['ports']} of {len(due)}, AUM {ctx['fresh']['aum']} of {len(due)}")
    warn = fetch_aum.compare(funds, amfi_rep)
    if warn:
        log("WARNING", warn)

    # the AMC's own factsheet links (data/factsheets.json); for AMCs whose factsheet is read automatically, the newest month wins
    sheets, stored = load_json(os.path.join(DATA, "factsheets.json"), {}), load_json(os.path.join(DATA, "portfolios.json"), {}).get("funds", {})
    for f in funds:
        s = sheets.get(f["slug"]) or {}
        links, rec = [list(x) for x in s.get("links", [])], stored.get(f["slug"], {})
        if links and f["slug"].split("-")[0] in ("isif", "qsif", "diviniti") and rec.get("url", "").endswith(".pdf"):
            links[0] = [f"Factsheet, {date.fromisoformat(rec['asof']):%B %Y}", rec["url"]]
        f["amc_docs"] = {"links": links, "note": s.get("note", "")}
        f["factsheet"] = links[0][1] if links else ""
        if not links:
            log("WARNING", f"no AMC factsheet link for {f['slug']}")

    # taxation (data/taxation.json) and the one-page PDF per fund
    tax = load_json(os.path.join(DATA, "taxation.json"), {})
    for f in funds:
        t = tax.get(f["slug"]) or {}
        reg = tax.get("_regimes", {}).get(t.get("regime"))
        f["tax"] = {**reg, "regime": t["regime"], "basis": t.get("basis", ""), "common": tax.get("_common", "")} if reg else None
    if "--no-pdf" not in sys.argv:
        log("One-pagers")
        pdfs = onepager.write_all(funds, ctx, OUT, tax, log)
        for f in funds:
            f["onepager"] = pdfs.get(f["slug"], "")

    xlsx_dated = os.path.join(OUT, f"SIF_Tracker_{today}.xlsx")
    xlsx_latest = os.path.join(OUT, "SIF_Tracker_latest.xlsx")
    write_workbook(xlsx_dated, ctx)
    shutil.copyfile(xlsx_dated, xlsx_latest)
    write_html(os.path.join(OUT, "index.html"), ctx, xlsx_dated)
    log(f"Done: {len(funds)} SIFs, {len(live)} live NFOs, {len(upcoming)} upcoming, {len(filings)} filings. Data as of {asof}.")
    log("Outputs:", xlsx_dated, os.path.join(OUT, "index.html"))
    if raw.get("errors"):
        log("WARNINGS:", raw["errors"])


if __name__ == "__main__":
    build(offline="--offline" in sys.argv)
