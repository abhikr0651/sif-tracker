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
import shutil
import sys
from datetime import date, datetime, timedelta

import fetch_data
import metrics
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
    funds = []
    for fd in raw["funds"]:
        info = fd["info"]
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
            "structure": structure_of(info, ter),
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
            "url": f"https://www.sif360.com/sifs/{slug}",
            "is_new": is_new, "status": "NEW" if is_new else "", "first_seen": first_seen,
            "monthly": metrics.monthly_returns(fd["navs"]),
            "navs": fd["navs"],
        }
        funds.append(f)

    # rank in category by 1M
    for cat in {f["category"] for f in funds}:
        grp = sorted([f for f in funds if f["category"] == cat and f["r1m"] is not None], key=lambda x: -x["r1m"])
        for i, f in enumerate(grp, 1):
            f["cat_rank_1m"] = i
    cat_idx = lambda c: CATEGORY_ORDER.index(c) if c in CATEGORY_ORDER else 99
    funds.sort(key=lambda f: (cat_idx(f["category"]), f["category"],
                              -(f["r3m"] if f["r3m"] is not None else (f["r1m"] if f["r1m"] is not None else -9))))

    categories = []
    for cat in sorted({f["category"] for f in funds}, key=lambda c: (cat_idx(c), c)):
        grp = [f for f in funds if f["category"] == cat]
        k = "r3m" if any(f["r3m"] is not None for f in grp) else "r1m"
        best = max((f for f in grp if f[k] is not None), key=lambda f: f[k], default=None)
        categories.append({"name": cat, "best": f"{best['name']} ({best[k]*100:+.2f}% {k[1:].upper()})" if best else "-"})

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
            out.append({**n, "first_seen": state["nfos"][key]["first_seen"]})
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
        filings.append({**fl, "status": status})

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
    ranked = lambda k: sorted([f for f in funds if f[k] is not None], key=lambda f: -f[k])[:5]
    ctx = {
        "funds": funds, "categories": categories, "live_nfos": live, "upcoming_nfos": upcoming,
        "filings": filings, "benchmarks": bms, "ter_rows": ter_rows, "months": months, "events": events,
        "top_1m": ranked("r1m"), "top_3m": ranked("r3m"),
        "asof": asof, "asof_label": datetime.strptime(asof, "%Y-%m-%d").strftime("%d %b %Y"),
        "generated": datetime.now().strftime("%d %b %Y %H:%M"), "errors": raw.get("errors", []),
    }

    xlsx_dated = os.path.join(OUT, f"SIF_Tracker_{today}.xlsx")
    xlsx_latest = os.path.join(OUT, "SIF_Tracker_latest.xlsx")
    write_workbook(xlsx_dated, ctx)
    shutil.copyfile(xlsx_dated, xlsx_latest)
    write_html(os.path.join(OUT, "index.html"), ctx, xlsx_dated)
    log(f"Done: {len(funds)} SIFs, {len(live)} live NFOs, {len(upcoming)} upcoming, {len(filings)} filings. NAV as of {asof}.")
    log("Outputs:", xlsx_dated, os.path.join(OUT, "index.html"))
    if raw.get("errors"):
        log("WARNINGS:", raw["errors"])


if __name__ == "__main__":
    build(offline="--offline" in sys.argv)
