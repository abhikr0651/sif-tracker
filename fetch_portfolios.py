"""Month-end portfolios read from the AMCs' own files, kept in data/portfolios.json.

Rules: the newest valid month wins, an older one never replaces it, and a file that fails the checks in
portfolio_parsers.check() is ignored (the last good portfolio stays, with its date).

Automatic (looked up once a day while the last month-end is missing): iSIF, qsif, Diviniti (address follows a pattern)
and Dyna (link read from the AMC's download page).
By hand, for AMCs whose monthly address cannot be predicted: download the factsheet or portfolio workbook and run
    python fetch_portfolios.py import FILE [FILE ...] [--url https://where-it-came-from]
"""
import os
import re
import sys
from datetime import date

import fetch_aum
import portfolio_parsers as pp
from fetch_exposure import HERE, ISIF_URL, _get, _load, _month_ends, _save

STORE = os.path.join(HERE, "data", "portfolios.json")
QSIF_URL = "https://www.qsif.com/Admin/Factsheet/qsif_Factsheet-{month}_{year}.pdf"   # named after the month it is issued
ITI_URL = "https://sif.itiamc.com/Files/ITI%20DIVINITI%20SIF%20Factsheet%20-%20{mon}%20{year}.pdf"
DYNA_PAGE = "https://www.360.one/dyna-sif/download"
KEEP = ("asof", "rows", "sectors", "mcap", "buckets", "basis", "note", "partial", "net", "eq_status", "optioned")


def _dyna(me):
    page = _get(DYNA_PAGE).decode("utf-8", "replace")
    urls = re.findall(r'https://x-docket\.360\.one/[^"\\ ]*Portfolio_' + me.strftime("%b") + r'[a-z]*_' + me.strftime("%y") + r'[^"\\ ]*\.xlsx', page)
    if not urls:
        raise ValueError("no link on the download page yet")
    return urls[0]


def _next(me):
    return date(me.year + me.month // 12, me.month % 12 + 1, 1)


AUTO = [  # name, slugs it must supply, address for a month-end, parser, source label
    ("isif", ["isif-equity", "isif-equity-ex-top-100", "isif-hybrid", "isif-active-asset-allocator"],
     lambda me: ISIF_URL.format(month=me.strftime("%B"), year=me.year), pp.isif, "iSIF factsheet"),
    ("qsif", ["qsif-equity", "qsif-equity-ex-top-100", "qsif-hybrid", "qsif-active-asset-allocator", "qsif-sector-rotation"],
     lambda me: QSIF_URL.format(month=_next(me).strftime("%B"), year=_next(me).year), pp.qsif, "qsif factsheet"),
    ("diviniti", ["diviniti-equity"], lambda me: ITI_URL.format(mon=me.strftime("%b"), year=me.year), pp.diviniti, "Diviniti SIF factsheet"),
    ("dyna", ["dyna-equity", "dyna-equity-ex-top-100", "dyna-active-asset-allocator"], _dyna, pp.workbook, "DynaSIF monthly portfolio"),
]


def merge(store, found, label, url, log=print, force=False):
    """Store every record that passes the checks and is newer than what is there. Returns the slugs stored."""
    done, aums = [], _load(fetch_aum.FUND_STORE, {})
    for slug, rec in found.items():
        bad = pp.check(rec)
        if bad:
            log(f"  {slug}: rejected, {'; '.join(bad[:3])}")
            continue
        src = f"{label}, {date.fromisoformat(rec['asof']):%B %Y}"
        fetch_aum.put(slug, rec.get("aum"), rec["asof"], src, aums)
        old = store["funds"].get(slug, {}).get("asof", "")
        if rec["asof"] < old or (rec["asof"] == old and not force):
            continue
        store["funds"][slug] = {**{k: rec[k] for k in KEEP if rec.get(k) not in (None, [], {})}, "src": src, "url": url}
        done.append(slug)
    _save(fetch_aum.FUND_STORE, aums)
    return done


def load():
    s = _load(STORE, {})
    s.setdefault("funds", {})
    s.setdefault("checked", {})
    return s


def refresh(log=print, today=None):
    today = today or date.today()
    store = load()
    me = _month_ends(today, 1)[0]
    for name, slugs, address, parser, label in AUTO:
        want = [s + "-long-short-fund" for s in slugs]
        if all(store["funds"].get(s, {}).get("asof", "") >= me.isoformat() for s in want):
            continue
        if store["checked"].get(name) == today.isoformat():
            continue
        store["checked"][name] = today.isoformat()
        try:
            url = address(me)
            blob = _get(url)
            if not blob.startswith((b"%PDF", b"PK")):
                raise ValueError("not a PDF or workbook")
            got = merge(store, {k: v for k, v in parser(blob).items() if v.get("asof") == me.isoformat()}, label, url, log)
            log(f"  {label} {me:%b %Y}: {len(got)} of {len(want)} portfolios")
        except Exception as e:  # not published yet, or a layout change: the stored portfolio stays
            log(f"  {label} {me:%b %Y}: not available ({str(e)[:70]})")
    _save(STORE, store)
    return store["funds"]


def recognise(blob, name=""):
    """(parser, label) for a file, from its contents."""
    if blob.startswith(b"PK"):
        return pp.workbook, "AMC monthly portfolio"
    t = "\n".join(pp.pdf_pages(blob)[:12])
    low = re.sub(r"\s+", " ", t.lower())
    tests = [("altiva hybrid long", pp.altiva_hybrid), ("altiva equity ex", pp.altiva_ext), ("altiva equity long", pp.altiva_equity), ("apex ", pp.apex),
             ("arthaya", pp.arthaya), ("arudha", pp.arudha), ("infinity", pp.infinity), ("magnum", pp.magnum), ("prism", pp.prism),
             ("sapphire", pp.sapphire), ("wsif", pp.wsif), ("isif", pp.isif), ("qsif", pp.qsif), ("redhex", pp.redhex), ("diviniti", pp.diviniti)]
    byname = next((fn for k, fn in pp.FACTSHEETS if os.path.basename(name).lower().startswith(k)), None)
    hit = max(((low.count(k), -i) for i, (k, _) in enumerate(tests)), default=(0, 0))
    if not byname and not hit[0]:
        raise ValueError("not a factsheet this tracker can read")
    return byname or tests[-hit[1]][1], "AMC factsheet"


def main(argv):
    files, url, force = [], "", "--force" in argv
    it = iter(a for a in argv[1:] if a != "--force")
    for a in it:
        if a == "--url":
            url = next(it, "")
        else:
            files.append(a)
    store = load()
    for f in files:
        with open(f, "rb") as fh:
            blob = fh.read()
        try:
            parser, label = recognise(blob, f)
            found = parser(blob)
        except Exception as e:
            print(f"{os.path.basename(f)}: could not be read ({e})")
            continue
        print(f"{os.path.basename(f)}: stored {merge(store, found, label, url, print, force) or 'nothing new'}")
    _save(STORE, store)


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "import":
        main(sys.argv[1:])
    else:
        print(__doc__)
