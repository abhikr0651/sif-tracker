"""Official SIF data from AMFI (amfiindia.com).

  SIF_NAVAll.txt            every SIF variant with its latest NAV, grouped by category and SIF brand
  /api/sif-nav-history      full NAV history for one variant (query_type=historical_period)
  /api/sif-average-aum-*    quarterly average AUM per variant (₹ lakh)

This is the primary source for the fund list, NAVs, returns, category and structure.
"""
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta

NAV_FILE = "https://portal.amfiindia.com/spages/SIF_NAVAll.txt"
API = "https://www.amfiindia.com/api"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
HISTORY_FROM = "2025-01-01"   # SIFs launched from Oct 2025; AMFI allows up to 5 years per call
DELAY = 1.0
STORE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "nav_history.json")
GAP_DAYS = 4          # refetch a fund's history if its saved NAVs are this far behind AMFI's file
FULL_REFRESH_DAYS = 7  # each fund's full history is re-read once a week (picks up AMFI corrections)

# AMFI brand spelling -> tracker slug spelling (the tracker's slugs started from sif360's)
SLUG_ALIASES = {"dynasif-": "dyna-"}


def _get(url, retries=3):
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=60) as r:
                body = r.read().decode("utf-8", "replace")
            time.sleep(DELAY)
            return body
        except urllib.error.HTTPError as e:
            last = e
            wait = 30 * (attempt + 1) if e.code == 429 else 3 * (attempt + 1)
            try:
                wait = max(wait, int(e.headers.get("Retry-After", 0)))
            except (TypeError, ValueError):
                pass
            time.sleep(min(wait, 120))
        except Exception as e:
            last = e
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"AMFI fetch failed {url}: {last}")


def _api(path, **params):
    return json.loads(_get(f"{API}/{path}?{urllib.parse.urlencode(params)}"))


def slugify(name):
    n = name.lower()
    n = re.sub(r"long\s*-\s*short|long short", "long-short", n)
    n = re.sub(r"ex\s*-\s*top", "ex-top", n)
    n = re.sub(r"[^a-z0-9]+", "-", n).strip("-")
    n = re.sub(r"-long-short-sif$", "-long-short-fund", n)
    for a, b in SLUG_ALIASES.items():
        if n.startswith(a):
            n = b + n[len(a):]
    return n


def _section(line):
    """'Interval Fund Schemes(Hybrid Investment Strategies - Hybrid Long-Short Fund)' -> (Interval, category)"""
    m = re.match(r"(.*?)\((.*)\)\s*$", line)
    kind, inner = (m.group(1), m.group(2)) if m else (line, "")
    cat = inner.split(" - ", 1)[-1].strip()
    structure = "Interval" if "interval" in kind.lower() else ("Open-ended" if "open" in kind.lower() else kind.strip())
    return structure, cat


def nav_file():
    """Parse SIF_NAVAll.txt -> {scheme name: {brand, category, structure, variants: [...]}}."""
    text = _get(NAV_FILE)
    schemes, sec, brand = {}, ("", ""), ""
    for ln in text.splitlines():
        ln = ln.strip()
        if not ln or ln.startswith("Scheme Code"):
            continue
        if ";" in ln:
            p = [x.strip() for x in ln.split(";")]
            if len(p) < 8:
                continue
            s = schemes.setdefault(p[3], {"name": p[3], "brand": brand, "structure": sec[0], "category": sec[1],
                                          "variants": []})
            s["variants"].append({"sd_id": p[0], "isin": p[1], "plan": p[4], "option": p[5], "nav": p[6], "date": p[7]})
        elif "Schemes(" in ln:
            sec = _section(ln)
        else:
            brand = ln
    if len(schemes) < 5:
        raise RuntimeError(f"AMFI SIF NAV file parsed only {len(schemes)} schemes; format may have changed")
    return schemes


def _is_regular_growth(text):
    t = text.lower()
    return "direct" not in t and "idcw" not in t and "dividend" not in t


def history(sd_id):
    d = _api("sif-nav-history", query_type="historical_period", from_date=HISTORY_FROM,
             to_date=date.today().isoformat(), sd_id=sd_id).get("data") or {}
    groups = d.get("nav_groups") or []
    if not groups:
        return "", []
    g = groups[0]
    navs = sorted({r["date"][:10]: float(r["nav"]) for r in g.get("historical_records", []) if r.get("nav")}.items())
    return g.get("nav_name", ""), [{"date": k, "nav": v} for k, v in navs]


def regular_growth_history(scheme):
    """Pick the Regular plan, Growth option variant and return (sd_id, nav_name, navs)."""
    cands = [v for v in scheme["variants"] if _is_regular_growth(v["plan"] + " " + v["option"])]
    labelled = [v for v in cands if v["plan"] or v["option"]]
    order = (labelled[:1] if len(labelled) == 1 else []) + cands
    for v in order:
        name, navs = history(v["sd_id"])
        if navs and _is_regular_growth(name or v["plan"] + v["option"]):
            return v["sd_id"], name, navs
    return None, "", []


def quarterly_aum():
    """{sd_id: aum_lakh} for the latest quarter AMFI has published, plus that quarter's label."""
    years = _api("sif-average-aum-schemewise", strType="Categorywise", SIF_Id=0).get("data") or []
    for fy in years:
        periods = (_api("sif-average-aum-schemewise", fyId=fy["id"], strType="Categorywise", SIF_Id=0)
                   .get("data") or {}).get("periods") or []
        for p in periods:
            d = _api("sif-average-aum-schemewise", fyId=fy["id"], periodId=p["id"], strType="Categorywise", SIF_Id=0)
            out = {}
            for g in d.get("data") or []:
                for s in g.get("schemes") or []:
                    if s.get("AMFI_Code") and s.get("AverageAumForTheMonth") is not None:
                        out[s["AMFI_Code"]] = float(s["AverageAumForTheMonth"])
            if out:
                return out, p["period"]
    return {}, ""


def _load_store():
    try:
        with open(STORE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save_store(store):
    tmp = STORE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(store, f, separators=(",", ":"), sort_keys=True)
    os.replace(tmp, STORE)


def _iso(d):
    return datetime.strptime(d, "%d-%b-%Y").date().isoformat()


def _refresh_day(slug):
    """Spread weekly full refreshes evenly: each fund gets its own weekday."""
    return int(hashlib.md5(slug.encode()).hexdigest(), 16) % FULL_REFRESH_DAYS == date.today().toordinal() % FULL_REFRESH_DAYS


def fetch_all(log=print):
    """One NAV-file download a day, plus full histories only for new funds, gaps and the weekly refresh."""
    log("AMFI: reading SIF NAV file ...")
    schemes = nav_file()
    log(f"  {len(schemes)} SIF schemes listed by AMFI")
    store = _load_store()
    try:
        aum, aum_period = quarterly_aum()
        log(f"  AMFI average AUM for {aum_period}: {len(aum)} variants")
    except Exception as e:
        aum, aum_period = {}, ""
        log(f"  AMFI AUM unavailable: {e}")
    funds, errors, calls = [], [], 0
    for s in schemes.values():
        slug = slugify(s["name"])
        rec = store.get(slug) or {}
        latest = {v["sd_id"]: v for v in s["variants"]}.get(rec.get("sd_id"))
        file_date = _iso(latest["date"]) if latest else None
        last_saved = rec["navs"][-1][0] if rec.get("navs") else None
        behind = (not last_saved or not file_date or
                  (date.fromisoformat(file_date) - date.fromisoformat(last_saved)).days > GAP_DAYS)
        if not rec or not latest or behind or _refresh_day(slug):
            try:
                sd_id, nav_name, navs = regular_growth_history(s)
                calls += 1
                if navs:
                    rec = {"sd_id": sd_id, "nav_name": nav_name, "navs": [[n["date"], n["nav"]] for n in navs]}
                    store[slug] = rec
                    latest = {v["sd_id"]: v for v in s["variants"]}.get(sd_id)
                    log(f"  history read: {slug} ({len(navs)} NAVs)")
            except Exception as e:
                errors.append(f"AMFI history for {s['name']} not refreshed ({e}); using saved NAVs")
                log(f"  history FAILED for {slug}: {e}")
        if not rec.get("navs"):
            errors.append(f"AMFI: no NAV history yet for {s['name']}")
            continue
        # add today's NAV from the file if the saved history doesn't have it yet
        if latest:
            d, nav = _iso(latest["date"]), float(latest["nav"])
            if d > rec["navs"][-1][0]:
                rec["navs"].append([d, nav])
        lakh = sum(aum.get(v["sd_id"], 0) for v in s["variants"])
        funds.append({"slug": slug, "amfi_name": s["name"], "brand_line": s["brand"], "category": s["category"],
                      "structure": s["structure"], "sd_id": rec["sd_id"], "nav_name": rec.get("nav_name", ""),
                      "navs": [{"date": d, "nav": v} for d, v in rec["navs"]],
                      "amfi_aum_cr": round(lakh / 100, 2) if lakh else None,
                      "amfi_aum_period": aum_period if lakh else ""})
    # funds AMFI dropped from today's file (e.g. merged/wound up) are simply not shown; their history stays saved
    _save_store(store)
    log(f"  AMFI: {len(funds)} funds, {calls} history calls today")
    return funds, errors
