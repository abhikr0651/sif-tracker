"""
Fetches SIF (Specialised Investment Fund) data from sif360.com.

Sources (all public pages / endpoints the site itself uses):
  /sifTracker/launchedSif     -> master list of launched SIFs (new launches appear here)
  /sifs/<slug>                -> per-fund master data, full NAV history, TER, AUM snapshot
  /sifTracker/liveNfo         -> NFOs open now
  /sifTracker/upcomingNfo     -> announced upcoming NFOs
  /sifTracker/sifFilings      -> strategies filed with SEBI (latest month; history kept locally)
  /api/sif-ter                -> TER for every SIF
  /api/benchmark-performance  -> BSE 500 / NIFTY 50 / MidSmallcap 400 returns
"""
import html as htmlmod
import json
import re
import time
import urllib.request
from html.parser import HTMLParser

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
            "snapshot": snap, "aum_cr": aum, "aum_date": aum_date}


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


def fetch_everything(log=print):
    log("Fetching launched SIF list ...")
    slugs = launched_slugs()
    log(f"  {len(slugs)} launched SIFs found")
    funds, errors = [], []
    for i, s in enumerate(slugs, 1):
        try:
            funds.append(fund_detail(s))
            log(f"  [{i}/{len(slugs)}] {s}")
        except Exception as e:
            errors.append(f"{s}: {e}")
            log(f"  [{i}/{len(slugs)}] {s}  FAILED: {e}")
    log("Fetching NFOs, filings, TER, benchmarks ...")
    return {
        "funds": funds,
        "live_nfos": live_nfos(),
        "upcoming_nfos": upcoming_nfos(),
        "filings": sebi_filings(),
        "ter": all_ter(),
        "benchmarks": benchmarks(),
        "errors": errors,
    }
