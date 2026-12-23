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
import fetch_data
import fetch_exposure
import metrics
import onepager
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

    cached_facts = load_json(os.path.join(DATA, "sif360_cache.json"), {}).get("facts", {})

    def holdings_for(slug, fd):
        """Latest monthly portfolio: names tidied, sorted by weight, shorts kept with negative weights."""
        h = fd.get("holdings") or (cached_facts.get(slug) or {}).get("holdings")
        if not h:
            return None
        def tidy(n):
            if n.isupper() and len(n) > 5:
                keep = lambda w: len(w) <= 3 and w not in ("AND", "OF", "THE", "LTD", "CO") or not re.search("[AEIOU]", w)
                n = " ".join(w if keep(w) else w.title() for w in n.split())
                n = re.sub(r"\bLimited$|\bLtd\.?$|\bLTD\.?$", "Ltd.", n).replace(" Of ", " of ").replace(" And ", " and ").replace(" The ", " the ")
            return n
        lbl = lambda n: re.sub(r"\bReits\s*Inv\s*Its\b|\bReits\b|\bInvits\b", lambda m: {"reits": "REITs"}.get(m.group(0).lower(), "REITs / InvITs" if "inv" in m.group(0).lower() and "reit" in m.group(0).lower() else "InvITs"), n)
        rows = sorted(([tidy(r[0]), r[1], r[2], r[3]] for r in h.get("rows") or []), key=lambda r: -r[3])
        return {"asof": h.get("asof") or "", "top5": h.get("top5"), "top10": h.get("top10"),
                "sectors": [[lbl(x[0]), x[1]] for x in h.get("sectors") or [] if x[1]][:12], "mix": [[lbl(x[0]), x[1]] for x in h.get("mix") or []],
                "rows": rows, "n": len(rows), "shorts": sum(1 for r in rows if r[3] < 0)}

    def strategy_for(slug, navs):
        p = profiles.get(slug)
        if not p:
            return None
        p = dict(p)
        auto = disclosed.get(slug)
        if auto and auto.get("asof", "") >= (p.get("net") or {}).get("asof", ""):
            p["net"] = {"v": round(auto["v"]), "asof": auto["asof"], "src": auto.get("src", "")}
        b, n, last = fetch_exposure.beta(navs, index_hist)
        if b is not None:
            p["beta"] = {"v": round(b * 100), "days": n, "asof": last}
        return p
    facts = load_json(os.path.join(HERE, "data", "fund_facts.json"), {})
    funds = []
    for fd in raw["funds"]:
        info = dict(fd["info"])
        for k, v in facts.get(fd["slug"], {}).items():   # offer-document facts fill blanks only
            if not info.get(k):
                info[k] = v
        name = f"{info.get('SIFName', '').strip()} {info.get('Category', '').strip()}".strip()
        ter = fd.get("ter") or ter_by_name.get(norm(name))
        snap = fd.get("snapshot", {})
        # launch = first published NAV date (the site's own allotment/inception fields are sometimes the NFO date)
        inception = fd["navs"][0]["date"] if fd["navs"] else info.get("inceptionDate")
        m = metrics.compute(fd["navs"], inception)
        slug = fd["slug"]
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
            "aum_cr": fd.get("aum_cr"), "aum_date": fd.get("aum_date") or "",
            "ter_reg": pct((ter or {}).get("regular", {}).get("ter")),
            "ter_dir": pct((ter or {}).get("direct", {}).get("ter")),
            "min_inv": info.get("MinInvestment", ""), "exit_load": info.get("ExitLoad", ""),
            "subscription": info.get("Subscription", ""), "redemption": info.get("Redemption", ""),
            "risk_band": info.get("RiskBand", ""), "benchmark": info.get("Benchmark", "") or snap.get("Benchmark", ""),
            "managers": (info.get("FundManagers") or snap.get("Fund managers", "")).replace(" | ", ", "),
            "objective": info.get("Objective", ""), "portfolio": (info.get("Portfolio") or "").replace(" | ", "\n"),
            "return_profile": info.get("ReturnProfile", ""),
            "invest_link": info.get("investLink", ""),
            "factsheet": ((info.get("FactSheet") or {}).get("driveDownloadUrl", "")),
            "url": f"https://www.sif360.com/sifs/{slug}" if fd.get("on_sif360", True) else "",
            "amfi_code": fd.get("amfi_code", ""), "nav_source": fd.get("nav_source", "sif360.com"),
            "is_new": is_new, "status": "NEW" if is_new else "", "first_seen": first_seen,
            "allocation": allocation.allocation_for(slug, info.get("Category", ""), info.get("Portfolio"), curated),
            "strategy": strategy_for(slug, fd["navs"]),
            "holdings": holdings_for(slug, fd),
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
            out.append({**n, "category": allocation.category_from_name(n["name"]),
                        "first_seen": state["nfos"][key]["first_seen"]})
        out.sort(key=lambda n: cat_idx(n["category"]))
        return out

    live = track_nfos(raw.get("live_nfos", []), "live")
    upcoming = track_nfos(raw.get("upcoming_nfos", []), "upcoming")

    # ------------------------------------------------------------- filings
    launched_names = {norm(f["name"]) for f in funds}
    live_names = {norm(n["name"]) for n in live}
    for fl in raw.get("filings", []):
        key = fl["key"]
        if key not in state["filings"]:
            state["filings"][key] = {**fl, "first_seen": today}
            if not first_run:
                event("Filed with SEBI", f"{fl['name']} ({fl['amc']}) filed {fl['filed_on']}")
    filings = []
    for fl in sorted(state["filings"].values(), key=lambda x: x.get("filed_on", ""), reverse=True):
        nm = norm(fl["name"])
        status = ("Launched" if nm in launched_names else "NFO open" if nm in live_names else "Awaiting NFO")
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
        "funds": funds, "categories": categories, "live_nfos": live, "upcoming_nfos": upcoming,
        "filings": filings, "benchmarks": bms, "ter_rows": ter_rows, "months": months, "events": events,
        "asof": asof, "asof_label": datetime.strptime(asof, "%Y-%m-%d").strftime("%d %b %Y"),
        "generated": datetime.now().strftime("%d %b %Y %H:%M"), "errors": raw.get("errors", []),
        "why": profiles.get("_categories", {}), "videos": publish_videos(),
    }
    log(f"Videos: {len(ctx['videos'])} on the site")

    # strategy-wise split of each portfolio (long / hedged / fixed income / ...)
    net_hist = load_json(os.path.join(DATA, "net_exposure.json"), {}).get("history", {})
    for f in funds:
        h = f.get("holdings")
        if not h:
            continue
        try:
            month = datetime.strptime(h["asof"].replace("Sept", "Sep"), "%d %b %Y").strftime("%Y-%m")
        except ValueError:
            month = ""
        net = next((v for d, v in (net_hist.get(f["slug"]) or {}).items() if month and d.startswith(month)), None)
        h["split"] = strategy_split.split(h, net)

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
