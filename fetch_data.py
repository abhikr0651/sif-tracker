"""
Collects SIF data. AMFI is the primary source; sif360.com only adds what AMFI does not publish.

AMFI (official, see fetch_amfi.py), fetched in full every day:
  fund list, category, open-ended / interval, full NAV history (so all returns), quarterly average AUM

sif360.com (secondary), with every result saved to data/sif360_cache.json so a sif360 outage
or layout change never stops the build; the last good copy is used instead:
  /sifs/<slug>                -> fund facts (objective, managers, exit load, min. investment,
                                 allocation limits) and month-end AUM and portfolio; refreshed weekly per
                                 fund, daily while a fund lacks the last month-end
  /sifTracker/liveNfo         -> NFOs open now                       (daily)
  /sifTracker/upcomingNfo     -> announced upcoming NFOs             (daily)
  /sifTracker/sifFilings      -> strategies filed with SEBI          (daily)
  /api/sif-ter                -> TER for every SIF                   (daily)
  /api/benchmark-performance  -> BSE 500 / NIFTY 50 / MidSmallcap 400 (daily)
"""
import html as htmlmod
import json
import os
import re
import time
import urllib.request
from datetime import date, datetime
from html.parser import HTMLParser

import fetch_amfi
import fetch_aum
import fetch_exposure
import fetch_portfolios

BASE = "https://www.sif360.com"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
DELAY = 0.6  # polite delay between requests (seconds)


def fetch(path, retries=3):
    url = path if path.startswith("http") else BASE + path
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-IN,en"})
            with urllib.request.urlopen(req, timeout=40) as r:
                body = r.read().decode("utf-8", "replace")
            time.sleep(DELAY)
            return body
        except Exception as e:  # network hiccup / 5xx
            last = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"Failed to fetch {url}: {last}")


def fetch_json(path):
    return json.loads(fetch(path))


# ---------------------------------------------------------------- RSC helpers
def rsc_rows(html):
    """Decode Next.js flight payload embedded in the page into {row_id: raw_text}."""
    parts = re.findall(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)</script>', html, re.S)
    data = "".join(json.loads('"' + p + '"') for p in parts).encode("utf-8")
    # Rows are "<hexid>:<payload>\n", except text rows "<hexid>:T<hexlen>,<bytes>" which have
    # a byte length and no trailing newline.
    rows, i, n = {}, 0, len(data)
    while i < n:
        c = data.index(b":", i) if b":" in data[i:i + 12] else -1
        if c < 0:
            nl = data.find(b"\n", i)
            i = n if nl < 0 else nl + 1
            continue
        rid = data[i:c].decode("ascii", "replace").strip()
        if data[c + 1:c + 2] == b"T":
            comma = data.index(b",", c)
            length = int(data[c + 2:comma], 16)
            rows[rid] = data[comma + 1:comma + 1 + length].decode("utf-8", "replace")
            i = comma + 1 + length
        else:
            nl = data.find(b"\n", c)
            nl = n if nl < 0 else nl
            rows[rid] = data[c + 1:nl].decode("utf-8", "replace")
            i = nl + 1
    return rows


def iter_props(obj):
    """Yield the props dict of every React element ["$", type, key, props]."""
    stack = [obj]
    while stack:
        o = stack.pop()
        if isinstance(o, list):
            if len(o) == 4 and o[0] == "$" and isinstance(o[3], dict):
                yield o[3]
            stack.extend(o)
        elif isinstance(o, dict):
            stack.extend(o.values())


class _TextLines(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg"}

    def __init__(self):
        super().__init__()
        self.lines, self._skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip += 1

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip:
            s = " ".join(data.split())
            if s:
                self.lines.append(s)


def text_lines(html):
    m = re.search(r"<main[^>]*>(.*)</main>", html, re.S)
    p = _TextLines()
    p.feed(m.group(1) if m else html)
    return p.lines


# ------------------------------------------------------------------ fund list
def launched_slugs():
    html = fetch("/sifTracker/launchedSif")
    slugs = []
    for s in re.findall(r'href="/sifs/([a-z0-9\-]+)"', html):
        if s not in slugs and s not in ("aum-breakdown",):
            slugs.append(s)
    return slugs


def _pct(s):
    m = re.match(r"^([−\-+]?)\s*([\d,]*\.?\d+)\s*%$", (s or "").strip())
    return None if not m else (-1 if m.group(1) in "−-" and m.group(1) else 1) * float(m.group(2).replace(",", ""))


def _pairs(lines, i, stop):
    """Read (label, pct) pairs from lines[i:] until a line in stop."""
    out = []
    while i + 1 < len(lines) and lines[i] not in stop:
        v = _pct(lines[i + 1])
        if v is None:
            break
        out.append([lines[i], v])
        i += 2
    return out


def parse_holdings(html):
    """The 'Allocation and holdings' block of a sif360 fund page: portfolio date, concentration,
    sector split or asset mix, and the holdings table. None if the page has no portfolio."""
    lines = text_lines(html)
    if "Allocation and holdings" not in lines:
        return None
    a = lines.index("Allocation and holdings")
    sec = lines[a:a + 400]
    end = sec.index("Risk") if "Risk" in sec else len(sec)
    sec = sec[:end]
    after = lambda k: sec[sec.index(k) + 1] if k in sec and sec.index(k) + 1 < len(sec) else None
    out = {"asof": after("Portfolio as on"), "top5": _pct(after("Top 5 holdings") or ""),
           "top10": _pct(after("Top 10 concentration") or ""), "sectors": [], "mix": [], "rows": []}
    stop = {"All holdings", "Top portfolio holdings", "Centre shows the net total, with negative (short) positions subtracted. Slice size reflects the absolute size of each position."}
    if "Sector allocation" in sec:
        i = sec.index("Sector allocation") + 1
        if i + 1 < len(sec) and sec[i + 1] == "Total":
            i += 2
        out["sectors"] = _pairs(sec, i, stop)
    if "Asset Mix" in sec:
        out["mix"] = _pairs(sec, sec.index("Asset Mix") + 1, stop)
    i = html.find("% Weight</th>")
    if i >= 0:
        body = html[i:html.find("</tbody>", i)]
        clean = lambda x: " ".join(htmlmod.unescape(re.sub(r"<[^>]+>", " ", x)).split())
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", body, re.S):
            tds = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
            if len(tds) < 4:
                continue
            w = _pct(clean(tds[-1]))
            if w is None:
                continue
            sector = clean(tds[2])
            out["rows"].append([clean(re.split(r"<div", tds[0])[0]), clean(tds[1]), "" if sector == "-" else sector, w])
    if not (out["rows"] or out["sectors"] or out["mix"]):
        return None
    return out


REF = re.compile(r"^\$[0-9a-f]{1,4}$")


def fund_detail(slug):
    html = fetch(f"/sifs/{slug}")
    rows = rsc_rows(html)
    info, navs, ter = None, [], []
    for raw in rows.values():
        if '"sifId"' not in raw:
            continue
        try:
            obj = json.loads(raw)
        except Exception:
            continue
        for p in iter_props(obj):
            d = p.get("data")
            if isinstance(d, dict) and "sifId" in d:
                info = d
                navs = p.get("initialNavHistory") or []
                ter = p.get("initialTer") or []
                break
        if info:
            break
    if not info:
        raise RuntimeError(f"Could not parse fund page {slug}")

    # long texts are stored once and referred to as "$38"; put the text back, or leave the field empty
    for k, v in info.items():
        if isinstance(v, str) and REF.match(v):
            info[k] = rows.get(v[1:], "").strip()

    # "At a glance" snapshot: <dt>Label</dt><dd>Value</dd>
    snap = {}
    for dt, dd in re.findall(r"<dt[^>]*>(.*?)</dt>\s*<dd[^>]*>(.*?)</dd>", html, re.S):
        k = htmlmod.unescape(re.sub(r"<[^>]+>", " ", dt)).strip()
        v = " ".join(htmlmod.unescape(re.sub(r"<[^>]+>", " ", dd)).split())
        if k and k not in snap:
            snap[k] = v
    aum, aum_date = None, None
    m = re.search(r"Assets under management are ₹([\d,\.]+)\s*Cr as of ([^.<]+?)\.", html)
    if m:
        aum = float(m.group(1).replace(",", ""))
        aum_date = m.group(2).strip()

    navs = sorted(({"date": n["date"], "nav": float(n["nav"])} for n in navs if n.get("nav") is not None),
                  key=lambda n: n["date"])
    return {"slug": slug, "info": info, "navs": navs, "ter": ter[0] if ter else None,
            "snapshot": snap, "aum_cr": aum, "aum_date": aum_date, "holdings": parse_holdings(html)}


# ---------------------------------------------------------------- NFO pages
DATE_RE = re.compile(r"^(January|February|March|April|May|June|July|August|September|October|"
                     r"November|December) \d{1,2}, \d{4}$")


def _parse_nfo_cards(lines, status_tokens):
    """Cards render as: STATUS, 'Nd left', Name, AMC, open date, close date, 'Learn More'."""
    out = []
    for i, ln in enumerate(lines):
        if ln == "Learn More" and i >= 4:
            window = lines[max(0, i - 8):i]
            dates = [x for x in window if DATE_RE.match(x)]
            non = [x for x in window if not DATE_RE.match(x)]
            # last two non-date lines before dates are name and AMC
            try:
                first_date_idx = max(j for j, x in enumerate(window) if DATE_RE.match(x)) - len(dates) + 1
            except ValueError:
                first_date_idx = len(window)
            head = window[:first_date_idx]
            if len(head) < 2:
                continue
            name, amc = head[-2], head[-1]
            status = next((x for x in head if x.upper() in status_tokens), "")
            days = next((x for x in head if re.match(r"^\d+d (left|to go)$", x)), "")
            out.append({"name": name, "amc": amc, "status": status,
                        "days_left": days,
                        "open_date": dates[0] if len(dates) > 0 else "",
                        "close_date": dates[1] if len(dates) > 1 else ""})
    return out


def live_nfos():
    return _parse_nfo_cards(text_lines(fetch("/sifTracker/liveNfo")), {"LIVE", "OPEN"})


def upcoming_nfos():
    html = fetch("/sifTracker/upcomingNfo")
    lines = text_lines(html)
    cards = _parse_nfo_cards(lines, {"UPCOMING", "COMING SOON", "SOON"})
    # Fallback: JSON-LD item list if the card layout changes
    if not cards:
        for s in re.findall(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', html, re.S):
            try:
                d = json.loads(s)
            except Exception:
                continue
            items = (d.get("mainEntity") or {}).get("itemListElement") or d.get("itemListElement") or []
            for it in items:
                item = it.get("item", it)
                if item.get("name"):
                    cards.append({"name": item["name"], "amc": "", "status": "Upcoming",
                                  "days_left": "", "open_date": "", "close_date": "",
                                  "description": item.get("description", "")})
    return cards


def sebi_filings():
    html = fetch("/sifTracker/sifFilings")
    out = []
    for s in re.findall(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', html, re.S):
        try:
            d = json.loads(s)
        except Exception:
            continue
        items = (d.get("mainEntity") or {}).get("itemListElement") or []
        for it in items:
            item = it.get("item", {})
            desc = item.get("description", "")
            m = re.match(r"(.+?) SIF strategy by (.+?), filed with SEBI on (\d{4}-\d{2}-\d{2})", desc)
            out.append({"name": item.get("name", ""),
                        "category": m.group(1) if m else "",
                        "amc": m.group(2) if m else "",
                        "filed_on": m.group(3) if m else "",
                        "key": it.get("url", "").split("#")[-1] or item.get("name", "")})
    return out


def all_ter():
    try:
        return fetch_json("/api/sif-ter").get("funds", [])
    except Exception:
        return []


def benchmarks():
    try:
        return fetch_json("/api/benchmark-performance").get("benchmarks", [])
    except Exception:
        return []


FACTS_MAX_AGE_DAYS = 7      # once a fund shows the latest month-end; until then it is looked up daily
CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "sif360_cache.json")
# AMC names for SIF brands that sif360 does not list yet (sif360 supplies the rest)
AMC_FALLBACK = {"H-SIF": "HDFC Mutual Fund", "Numa SIF": "Nuvama Mutual Fund"}


def _load_cache():
    try:
        with open(CACHE, encoding="utf-8") as f:
            c = json.load(f)
    except (OSError, ValueError):
        c = {}
    c.setdefault("facts", {})
    c.setdefault("feeds", {})
    for v in c["facts"].values():  # copies saved before references were resolved: blank them and fetch again
        for k, x in (v.get("info") or {}).items():
            if isinstance(x, str) and REF.match(x):
                v["info"][k] = ""
                v["fetched"] = ""
    return c


def _save_cache(c):
    tmp = CACHE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(c, f, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, CACHE)


def _age_days(iso):
    try:
        return (date.today() - date.fromisoformat(iso)).days
    except (TypeError, ValueError):
        return 10 ** 6


def _brand_of(amfi_name):
    m = re.match(r"^(.*?)\s+(Equity|Hybrid|Sector|Active)\b", amfi_name)
    return (m.group(1) if m else amfi_name.split()[0]).strip()


def _sif360_full(log):
    """Old path: everything from sif360. Used only if AMFI cannot be read at all."""
    slugs = launched_slugs()
    funds, errors = [], []
    for s in slugs:
        try:
            funds.append(fund_detail(s))
        except Exception as e:
            errors.append(f"{s}: {e}")
    return funds, errors


def fetch_everything(log=print):
    errors = []
    cache = _load_cache()
    today = date.today().isoformat()

    # 1. AMFI: fund list + NAVs (authoritative)
    try:
        amfi, errs = fetch_amfi.fetch_all(log)
        errors += errs
    except Exception as e:
        amfi = []
        errors.append(f"AMFI unavailable ({e}); fell back to sif360 for NAVs")
        log("AMFI FAILED:", e)

    if not amfi:
        log("Falling back to sif360 for the fund list and NAVs ...")
        funds, errs = _sif360_full(log)
        errors += errs
        for f in funds:
            f["nav_source"] = "sif360.com"
    else:
        # 2. sif360 fund facts, refreshed weekly per fund, cached
        log("sif360: refreshing fund facts (weekly) ...")
        month_end = fetch_exposure._month_ends(date.today(), 1)[0].isoformat()
        ports, aums = fetch_portfolios.load()["funds"], fetch_exposure._load(fetch_aum.FUND_STORE, {})

        def behind(a, c):
            """True while a fund old enough to have one still lacks the last month-end's portfolio or AUM."""
            s = a["slug"]
            if not a["navs"] or a["navs"][0]["date"] > month_end:
                return False
            port = max(ports.get(s, {}).get("asof", ""), fetch_aum.iso((c.get("holdings") or {}).get("asof")))
            aum = max(aums.get(s, {}).get("asof", ""), fetch_aum.iso(c.get("aum_date")))
            return min(port, aum) < month_end[:8]
        for a in amfi:
            c = cache["facts"].get(a["slug"])
            if c and _age_days(c.get("fetched")) < (1 if behind(a, c) else FACTS_MAX_AGE_DAYS):
                continue
            if not c and _age_days(cache.get("missing", {}).get(a["slug"])) < 1:
                continue
            try:
                d = fund_detail(a["slug"])
                d.pop("navs", None)
                d["fetched"] = today
                cache["facts"][a["slug"]] = d
                cache.get("missing", {}).pop(a["slug"], None)
                log(f"  facts updated: {a['slug']}")
            except Exception as e:
                cache.setdefault("missing", {})[a["slug"]] = today
                if c:
                    errors.append(f"sif360 facts for {a['slug']} not refreshed ({e}); using copy from {c.get('fetched')}")
                else:
                    log(f"  no sif360 page for {a['slug']} yet; using AMFI data only")

        amc_by_brand = {(v.get("info") or {}).get("SIFName", ""): (v.get("info") or {}).get("AMC", "")
                        for v in cache["facts"].values()}
        funds = []
        for a in amfi:
            c = cache["facts"].get(a["slug"]) or {}
            info = dict(c.get("info") or {})
            brand = info.get("SIFName") or _brand_of(a["amfi_name"])
            info["SIFName"] = brand
            info["Category"] = a["category"] or info.get("Category", "")   # AMFI is authoritative
            info.setdefault("AMC", amc_by_brand.get(brand) or AMC_FALLBACK.get(brand) or a["brand_line"])
            # AUM: a month-end figure always beats AMFI's quarterly average, which only fills a blank
            aum, aum_date = c.get("aum_cr"), c.get("aum_date") or ""
            if a.get("amfi_aum_cr") and aum is None:
                aum, aum_date = a["amfi_aum_cr"], f"avg {a['amfi_aum_period']} (AMFI)"
            funds.append({"slug": a["slug"], "info": info, "navs": a["navs"], "ter": c.get("ter"),
                          "snapshot": c.get("snapshot") or {}, "aum_cr": aum, "aum_date": aum_date,
                          "holdings": c.get("holdings"),
                          "structure": a["structure"], "amfi_code": a["sd_id"], "nav_source": "AMFI",
                          "on_sif360": bool(c)})

    # 3. small sif360 feeds, each falling back to the last saved copy
    log("sif360: NFOs, filings, TER, benchmarks ...")
    feeds = {}
    for key, fn in (("live_nfos", live_nfos), ("upcoming_nfos", upcoming_nfos), ("filings", sebi_filings),
                    ("ter", all_ter), ("benchmarks", benchmarks)):
        try:
            feeds[key] = fn()
            cache["feeds"][key] = {"data": feeds[key], "fetched": today}
        except Exception as e:
            saved = cache["feeds"].get(key) or {}
            feeds[key] = saved.get("data", [])
            errors.append(f"sif360 {key} unavailable ({e}); using copy from {saved.get('fetched', 'never')}")
            log(f"  {key} FAILED, using saved copy: {e}")
    _save_cache(cache)
    return {"funds": funds, **feeds, "errors": errors}
