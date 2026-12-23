#!/usr/bin/env python3
"""Checks the finished site in ./output before it is published.

    python prepublish.py            exit code 1 and a list of reasons if the site must not go live
    python prepublish.py --accept   run once by hand after checking that a flagged drop (fewer funds, less AUM) is real

It never edits the site. Warnings are printed but do not block. A good run saves its counts in data/last_good.json,
which the next run compares with.
"""
import json
import os
import re
import sys
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
from urllib.parse import unquote

import config
import fetch_official

HERE = config.HERE
OUT = os.path.join(HERE, "output")
GOOD = os.path.join(HERE, "data", "last_good.json")
VERIFIED_MAX_DAYS = 75
MAX_NAV_WORKDAYS = 7      # no newer NAV than this for any fund means the daily feed has stopped
# never on the site: colours of an earlier design, tracker names, unfinished text
BANNED = [r"2E3192", r"CF9C51", r"sif360(?!\.com/)", r"__[A-Z_]{3,}__", r"\bundefined\b", r">\s*NaN", r"\bNone\b(?=<)", r"\[YOUR ", r"\bTODO\b"]
MIN_SIZE = {"index.html": 200_000, "SIF_Tracker_latest.xlsx": 60_000, "assets/share.png": 10_000, "assets/icon-180.png": 500, "assets/fonts/jost.woff2": 10_000,
            "assets/site.css": 1_000, "assets/favicon.svg": 100, "robots.txt": 40, "sitemap.xml": 2_000, "404.html": 1_000}
PAGES = ["about.html", "sources.html", "glossary.html", "disclaimer.html", "terms.html", "privacy.html", "contact.html", "copyright.html", "funds/index.html"]


class Links(HTMLParser):
    """href and src values, plus everything the page would load by itself."""

    def __init__(self):
        super().__init__()
        self.links, self.loads, self.ids = [], [], set()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            self.ids.add(a["id"])
        if tag == "a" and a.get("href"):
            self.links.append(a["href"])
        if a.get("src") and tag in ("script", "img", "video", "iframe", "source", "audio"):
            self.loads.append(a["src"])
        if tag == "link" and a.get("href") and a.get("rel") not in ("canonical",):
            self.loads.append(a["href"])


def read(rel):
    with open(os.path.join(OUT, rel), encoding="utf-8") as fh:
        return fh.read()


def page_data(html):
    """The JSON behind the dashboard (const D=...)."""
    i = html.index("const D=") + 8
    return json.JSONDecoder().raw_decode(html[i:].replace("<\\/", "</"))[0]


def check(accept=False):
    bad, warn = [], []
    must = lambda ok, msg: None if ok else bad.append(msg)
    for rel, size in {**MIN_SIZE, **{p: 1_500 for p in PAGES}}.items():
        p = os.path.join(OUT, rel)
        must(os.path.exists(p) and os.path.getsize(p) >= size, f"{rel} is missing or too small")
    if bad:
        return bad, warn, {}

    index = read("index.html")
    try:
        D = page_data(index)
    except ValueError as ex:
        return [f"the data in index.html cannot be read: {ex}"], warn, {}
    F = D["funds"]
    slugs = {f["slug"] for f in F}

    # ---- counts against the last good run
    now = {"date": date.today().isoformat(), "funds": len(F), "aum": round(sum(f["aum_cr"] or 0 for f in F)), "ter": sum(f["ter_reg"] is not None for f in F),
           "holdings": sum(bool(f["holdings"]) for f in F), "filings": len(D["filings"]), "schemes": 0, "asof": D["asof_iso"]}
    try:
        with open(os.path.join(HERE, "data", "official.json"), encoding="utf-8") as fh:
            store = json.load(fh)
        now["schemes"] = len(store.get("schemes", {}))
    except (OSError, ValueError):
        store = {}
        bad.append("data/official.json cannot be read")
    try:
        with open(GOOD, encoding="utf-8") as fh:
            last = json.load(fh)
    except (OSError, ValueError):
        last = {}
    drop = []
    for k, share in (("funds", .93), ("aum", .8), ("ter", .8), ("holdings", .85), ("filings", .7), ("schemes", .9)):
        if last.get(k) and now[k] < share * last[k]:
            drop.append(f"{k} fell from {last[k]} to {now[k]} since {last['date']}")
    if last.get("asof", "") > now["asof"]:
        drop.append(f"the latest NAV date went back from {last['asof']} to {now['asof']}")
    behind = workdays(now["asof"], now["date"])
    if behind > MAX_NAV_WORKDAYS:
        drop.append(f"the latest NAVs are from {now['asof']}, {behind} working days ago: AMFI's file is not being read")
    elif behind > 3:
        warn.append(f"the latest NAVs are {behind} working days old")
    (warn if accept else bad).extend(drop)
    must(len(F) >= 5, "fewer than 5 funds")

    # ---- figures that cannot be right
    for f in F:
        n = f["slug"]
        must(f["nav"] and f["nav"] > 0, f"{n}: NAV is {f['nav']}")
        for k, lim in (("r1d", .15), ("r1w", .25), ("r1m", .4)):
            must(f[k] is None or abs(f[k]) <= lim, f"{n}: {k} is {f[k]}")
        for k in ("ter_reg", "ter_dir"):
            must(f[k] is None or .0005 < f[k] < .06, f"{n}: {k} is {f[k]}")
        must(not (f["ter_reg"] and f["ter_dir"]) or f["ter_reg"] >= f["ter_dir"], f"{n}: Direct plan costs more than Regular")
        must(f["nav_date"] <= now["date"], f"{n}: NAV date {f['nav_date']} is in the future")
        if f["stale"]:
            warn.append(f"{f['name']}: NAV is old ({f['nav_date']})")
        a = f["allocation"]
        for lab, lo, hi in (a.get("sleeves") or []) + ((a.get("amc") or {}).get("limits") or []):
            must(-100 <= lo <= hi <= 250, f"{n}: range {lab} {lo} to {hi}")
        # one value per fund in every view
        must(a.get("exit_load", "") == f["exit_load"] and a.get("exit", "") == f["redemption"], f"{n}: exit terms differ between views")
        must(bool(f["holdings"]) == (f["port"]["k"] == "own"), f"{n}: portfolio status does not match its holdings")
        must(bool(a.get("third")) == (f["port"]["k"] == "third") or bool(f["holdings"]), f"{n}: third-party figures are not labelled")
        if a.get("asof") and f["holdings"] and fetch_official_iso(a["asof"]) < f["holdings"]["asof_iso"]:
            warn.append(f"{f['name']}: allocation ranges are dated {a['asof']} but the portfolio is {f['holdings']['asof']}. Update data/strategy_allocation.json")
        for u in [f["amfi_doc"]] + [x[1] for x in f["amc_docs"]["links"]]:
            must(not u or re.match(r"https?://", u), f"{n}: bad link {u[:60]}")
        page = read(f["page"]) if os.path.exists(os.path.join(OUT, f["page"])) else ""
        must(page, f"{f['page']} is missing")
        for label, v in (("exit load", f["exit_load"]), ("exit days", f["redemption"]), ("tax", (f["tax"] or {}).get("label"))):
            must(not v or not page or esc(v) in page, f"{n}: {label} on its own page differs from the dashboard")
        if f["onepager"]:
            pages = pdf_pages(os.path.join(OUT, f["onepager"]))
            must(pages == 1, f"{f['onepager']}: {pages} pages instead of 1")
            text = re.sub(r"[\s,]+", "", pdf_text(os.path.join(OUT, f["onepager"])))
            must(not text or f"{f['nav']:.4f}" in text, f"{f['onepager']}: NAV {f['nav']} is not in the PDF, so it was made from other data")
        else:
            warn.append(f"{f['name']}: no one-page PDF")
    must(sum(bool(f["onepager"]) for f in F) >= .9 * len(F), "more than a tenth of the one-page PDFs are missing")

    # ---- index returns, recalculated from NSE's saved closes
    if D["show_index"]:
        must(len(D["benchmarks"]) == 3, f"{len(D['benchmarks'])} indices instead of 3")
        with open(os.path.join(HERE, "data", "index_history.json"), encoding="utf-8") as fh:
            hist = json.load(fh)
        for b in D["benchmarks"]:
            must(b["date"] <= D["asof_iso"], f"{b['label']} runs to {b['date']}, after the funds ({D['asof_iso']})")
            h = next((v for k, v in hist.items() if k.lower() == b["label"].lower()), None)
            days = sorted(d for d in h or {} if d <= b["date"])
            if len(days) > 1:
                must(abs(h[days[-1]] / h[days[-2]] - 1 - b["r1d"]) < 1e-6, f"{b['label']}: 1D return does not match NSE's closes")
            if workdays(b["date"], D["asof_iso"]) > 3:
                warn.append(f"{b['label']} is {workdays(b['date'], D['asof_iso'])} working days behind the funds")
    else:
        must("Est. equity exposure" not in read("sources.html") and not any((f["strategy"] or {}).get("beta") for f in F), "index data is switched off but still on the site")

    # ---- text, links and requests on every page
    files = [os.path.relpath(os.path.join(d, n), OUT) for d, _, ns in os.walk(OUT) for n in ns if n.endswith(".html")]
    for rel in files:
        t = read(rel)
        for pat in BANNED:
            m = re.search(pat, t)
            if m:
                bad.append(f"{rel}: contains {t[max(0, m.start() - 30):m.end() + 20]!r}")
        if rel != "404.html":
            must('rel="canonical"' in t and 'name="description"' in t, f"{rel}: no canonical address or description")
        must("Not investment advice" in t, f"{rel}: no disclaimer line")
        p = Links()
        p.feed(re.sub(r"<script>.*?</script>", "", t, flags=re.S))
        for u in p.loads:
            local = u[len(config.SITE_URL):] if u.startswith(config.SITE_URL) else u
            must(not re.match(r"(https?:)?//", local), f"{rel}: loads {u[:80]} from another site")
            if not re.match(r"(https?:|data:)", local):
                target(rel, local, bad)
        for u in p.links:
            if u.startswith(config.SITE_URL):
                u = "/" + u[len(config.SITE_URL):]
            if not re.match(r"(https?:|mailto:)", u):
                target(rel, u, bad)
    for u in re.findall(r"<loc>(.*?)</loc>", read("sitemap.xml")):
        must(u.startswith(config.SITE_URL), f"sitemap.xml: {u} is not on this site")
        target("sitemap.xml", "/" + u[len(config.SITE_URL):], bad)
    must(not re.search(r"googletagmanager|google-analytics|fonts\.g(oogleapis|static)|cdn\.|document\.cookie|localStorage", index), "index.html: tracking or third-party code")

    # ---- facts checked by hand: warn when old, or when AMFI's document has changed since
    with open(os.path.join(HERE, "data", "verified_facts.json"), encoding="utf-8") as fh:
        V = {k: v for k, v in json.load(fh).items() if k in slugs}
    limit = (date.today() - timedelta(days=VERIFIED_MAX_DAYS)).isoformat()
    old = sorted(k for k, v in V.items() if v.get("checked", "9") < limit)
    if old:
        warn.append(f"{len(old)} verified facts were checked more than {VERIFIED_MAX_DAYS} days ago: {', '.join(old[:6])}{' and more' if len(old) > 6 else ''}")
    warn.extend(f"no checked exit load or exit days for {s}" for s in sorted(slugs - set(V)))
    for slug, now_, was in fetch_official.changed_facts(store):
        if slug in slugs:
            warn.append(f"{slug}: AMFI's summary changed since it was first read ({', '.join(f'{k}: {was.get(k)!r} to {now_.get(k)!r}' for k in now_ if now_.get(k) != was.get(k))[:200]}). Check data/verified_facts.json")
    return bad, warn, now


def esc(s):
    import html
    return html.escape(str(s))


def fetch_official_iso(s):
    try:
        return datetime.strptime(s, "%d %b %Y").date().isoformat()
    except ValueError:
        return "9"


def workdays(a, b):
    a, b = date.fromisoformat(a), date.fromisoformat(b)
    return sum((a + timedelta(days=i)).weekday() < 5 for i in range(1, (b - a).days + 1))


def pdf_pages(path):
    try:
        import logging
        logging.disable(logging.CRITICAL)
        from pypdf import PdfReader
        return len(PdfReader(path).pages)
    except Exception as ex:
        return f"unreadable ({str(ex)[:40]})"


def pdf_text(path):
    try:
        from pypdf import PdfReader
        return PdfReader(path).pages[0].extract_text()
    except Exception:
        return ""


def target(page, u, bad):
    """The file behind an internal link exists."""
    u = unquote(u.split("#")[0].split("?")[0])
    base = "/" + config.SITE_URL.split("/", 3)[3]
    if base != "/" and u.startswith(base):
        u = "/" + u[len(base):]
    if not u or u in ("./", "/"):
        return
    p = os.path.normpath(os.path.join(OUT, u.lstrip("/")) if u.startswith("/") else os.path.join(OUT, os.path.dirname(page), u))
    if os.path.isdir(p) or u.endswith("/"):
        p = os.path.join(p, "index.html")
    if not os.path.exists(p):
        bad.append(f"{page}: broken link to {u}")


if __name__ == "__main__":
    accept = "--accept" in sys.argv
    problems, warnings, counts = check(accept)
    gh = bool(os.environ.get("GITHUB_ACTIONS"))   # shows the lines at the top of the run's page on GitHub
    for w in warnings:
        print(("::warning::" if gh else "WARNING: ") + w)
    for b in problems[:60]:
        print(("::error::" if gh else "BLOCKED: ") + b)
    if problems:
        print(f"\nNot published: {len(problems)} problem(s). The live site keeps its last good version.")
        sys.exit(1)
    with open(GOOD, "w", encoding="utf-8") as fh:
        json.dump(counts, fh, indent=1)
    print(f"\nReady to publish: {counts['funds']} funds, NAVs to {counts['asof']}, {len(warnings)} warning(s).")
