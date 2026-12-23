"""Official feeds other than NAVs, kept in data/official.json.

  schemes  AMFI's strategy list (sif-nfo API, one record per scheme id S-1, S-2 ...): NFO dates, category, objective, exit load
           and offer document. Gives the open, announced and closed NFOs. New ids are looked for every day.
  facts    AMFI's Scheme Summary Document for each fund: benchmark, managers, risk band, exit load. Read weekly.
  ter      AMFI's daily expense ratio disclosure: the latest figure for each fund, with its date.
  filings  SEBI's own list of draft offer documents filed by mutual funds; only the SIF strategies are kept.

Rules: a feed that fails, or that no longer looks like itself, raises an error; the last good copy stays, with the date it
was last checked, and the error is shown in the build log and on the page. An empty answer is accepted only when the source
says so (AMFI answers an unused id with an empty list), never because nothing could be parsed.
"""
import html
import json
import os
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta

import fetch_amfi
from config import HERE

STORE = os.path.join(HERE, "data", "official.json")
API = "https://www.amfiindia.com/api"
DOC = "https://portal.amfiindia.com/spages/{id}.pdf"
SUMMARY = "https://portal.amfiindia.com/spages/SSD_{id}.xml"
SEBI = "https://www.sebi.gov.in/sebiweb/home/HomeAction.do?doListing=yes&sid=3&ssid=39&smid=37"
FACT_DAYS = 7
SIF_TITLE = re.compile(r"long[\s\-–—]*short|\bSIF\b|sector rotation", re.I)


def load():
    try:
        with open(STORE, encoding="utf-8") as f:
            s = json.load(f)
    except (OSError, ValueError):
        s = {}
    for k in ("schemes", "facts", "ter", "filings", "checked", "first_seen"):
        s.setdefault(k, {})
    return s


def save(s):
    tmp = STORE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, STORE)


def _age(iso):
    try:
        return (date.today() - date.fromisoformat(iso)).days
    except (TypeError, ValueError):
        return 10 ** 6


def _clean(s):
    return re.sub(r"\s+", " ", html.unescape(str(s or ""))).strip()


def neat_name(n):
    """AMFI prints a few names in capitals or with stray spaces: 'CLASSIF HYBRID LONG-SHORT FUND' -> 'Classif Hybrid Long-Short Fund'."""
    n = _clean(n)
    if n.isupper():
        n = n.title()
    n = re.sub(r"\s*-\s*", "-", re.sub(r"Ex-\s*Top", "Ex-Top", n))
    return re.sub(r"Long[ -]Short", "Long-Short", n, flags=re.I)


# ------------------------------------------------------------------ AMFI: strategies and NFO dates
def scheme(sid):
    """One strategy record, or None when AMFI says the id is not in use. Raises if the answer is not recognised."""
    d = json.loads(fetch_amfi._get(f"{API}/sif-nfo?Scheme_Id={sid}"))
    groups = d.get("NewFundOffer")
    if groups is None:
        raise ValueError("AMFI's NFO answer has changed")
    if not groups:
        return None
    i = groups[0]["items"][0]
    day = lambda k: (i.get(k) or "")[:10]
    return {"name": neat_name(i["Investment_Strategy"]), "sif": _clean(i.get("MutualFund")), "category": _clean(i.get("Category")).split(" - ", 1)[-1],
            "type": _clean(i.get("Type")), "open": day("New_Fund_Launch_Date"), "close": day("New_Fund_Offer_Closure_Date"),
            "objective": _clean(i.get("Objective_of_Investment_Strategy")), "load": _clean(i.get("Indicate_Load_Separately")),
            "min": _clean(i.get("Minimum_Subscription_Amount")), "doc": i.get("infoDocumentUrl") or DOC.format(id=sid),
            "slug": fetch_amfi.slugify(neat_name(i["Investment_Strategy"])), "fetched": date.today().isoformat()}


def refresh_schemes(s, launched, log=print):
    """Re-read every strategy that has not launched yet, then look for new ids after the highest one known."""
    num = lambda k: int(k.split("-")[1])
    todo = [k for k, v in s["schemes"].items() if v["slug"] not in launched and v.get("fetched") != date.today().isoformat() and _age(v.get("close")) < 120]
    for sid in sorted(todo, key=num):
        rec = scheme(sid)
        if rec:
            s["schemes"][sid] = rec
    top, empty, n = max([num(k) for k in s["schemes"]] or [0]), 0, 0
    while empty < 3 and n < 60:
        n += 1
        rec = scheme(f"S-{top + n}")
        if rec:
            s["schemes"][f"S-{top + n}"] = rec
            empty = 0
            log(f"  new on AMFI: {rec['name']}, NFO {rec['open']} to {rec['close']}")
        else:
            empty += 1


# ------------------------------------------------------------------ AMFI: scheme summary documents
FIELDS = {"FundManagers": r"^fund manager name", "Benchmark": r"^benchmark \(?tier 1", "RiskBand": r"^riskometer \(?as on date", "ExitLoad": r"^exit load",
          "Objective": r"objective of the scheme"}
LABELS = re.compile(r"^(benchmark|fund manager|riskometer|custodian|auditor|annual expense|registrar|rta code|potential risk|category as per|description, obj|stated asset|"
                    r"option names|fund type|face value|nfo |allotment date|reopen|maturity|listing|exit load|minimum |isins?$)", re.I)


def parse_summary(text):
    """{field: text} from a summary document. AMCs file it in several XML layouts: one tag per field, name and value pairs,
    or a spreadsheet or page saved as XML. In the last two a value is what follows its label, up to the next field's number."""
    if "<!DOCTYPE" in text or "<!doctype" in text or "<!ENTITY" in text or not re.search(r"Fund[_ ]Name", text):
        raise ValueError("not a scheme summary document")
    root = ET.fromstring(text.lstrip("\ufeff").strip().encode("utf-8"))
    leaves = [(re.sub(r"^\{.*\}", "", el.tag), _clean(el.text)) for el in root.iter() if not len(el) or _clean(el.text)]
    pairs = [(tag.replace("_", " "), v) for tag, v in leaves if v]
    words = [v for _, v in leaves if v]
    label = lambda w: bool(LABELS.search(w)) and len(w) < 90
    for i, w in enumerate(words):
        if label(w):
            val = []
            for x in words[i + 1:i + 9]:
                if re.fullmatch(r"\d{1,2}(\.0)?", x) or label(x):
                    break
                val.append(x)
            pairs.append((w, " ".join(val)))
    out = {}
    for k, pat in FIELDS.items():
        v = next((v for n, v in pairs if re.search(pat, n.strip(), re.I) and v), "")
        if v:
            out[k] = v
    if out.get("RiskBand"):
        m = re.search(r"([1-5])\s*$", out["RiskBand"])
        out["RiskBand"] = f"Level {m.group(1)}" if m else ""
    if out.get("FundManagers"):
        names = re.split(r"\s*(?:;|,|\||\band\b|&)\s*", out["FundManagers"])
        bare = lambda n: re.sub(r"^(Mr|Ms|Mrs|Dr)\b\.?\s*", "", re.sub(r"^.*?\bFM\s*-?\s*\d\s*[-:]*\s*", "", n)).strip(" .")
        out["FundManagers"] = " | ".join(x for x in map(bare, names) if 3 < len(x) < 40 and not re.search(r"\d", x))
    return {k: v for k, v in out.items() if v}


def refresh_facts(s, launched, log=print):
    """Weekly per fund. The first value seen is kept as well, so the pre-publish check can say when AMFI's document has changed."""
    failed = 0
    for sid, rec in s["schemes"].items():
        slug = rec["slug"]
        old = s["facts"].get(slug, {})
        if slug not in launched or _age(old.get("fetched")) < FACT_DAYS or _age(old.get("tried")) < 1:
            continue
        try:
            f = parse_summary(fetch_amfi._get(SUMMARY.format(id=sid), retries=1))
            s["facts"][slug] = {**f, "fetched": date.today().isoformat(), "src": SUMMARY.format(id=sid)}
            s["first_seen"].setdefault(slug, {"on": date.today().isoformat(), **{k: f[k] for k in ("ExitLoad", "RiskBand", "FundManagers", "Benchmark") if f.get(k)}})
        except Exception:  # some AMCs file no XML summary; the offer document facts in data/fund_facts.json cover them
            s["facts"][slug] = {**old, "tried": date.today().isoformat()}
            failed += 1
    log(f"  AMFI summary documents: {sum(1 for v in s['facts'].values() if v.get('fetched'))} funds on file, {failed} without a readable one")


# ------------------------------------------------------------------ AMFI: expense ratios
def refresh_ter(s, log=print):
    """Latest total expense ratio per strategy from AMFI's daily disclosure, this month's and, early in a month, last month's."""
    today = date.today()
    months = [today.replace(day=1)]
    if today.day <= 5 or not s["ter"]:
        months.insert(0, (months[0] - timedelta(days=1)).replace(day=1))
    got = {}
    for m in months:
        page, pages = 1, 1
        while page <= min(pages, 25):
            d = json.loads(fetch_amfi._get(f"{API}/sif-populate-te-rdata-revised?SIF_Id=All&Month={m:%m-%Y}&strCat=-1&strType=-1&page={page}&pageSize=100"))
            rows, meta = d.get("data"), d.get("meta") or {}
            if rows is None:
                raise ValueError("AMFI's expense ratio answer has changed")
            pages = int(meta.get("pageCount") or 1)
            for r in rows:
                try:
                    reg, dr, day = float(r["R_TER"]), float(r["D_TER"]), r["TER_Date"][:10]
                except (TypeError, ValueError, KeyError):
                    continue
                slug = fetch_amfi.slugify(neat_name(r["Scheme_Name"]))
                if 0 <= dr <= 10 and 0 < reg <= 10 and day >= got.get(slug, {}).get("date", ""):
                    got[slug] = {"name": neat_name(r["Scheme_Name"]), "type": _clean(r.get("SchemeType_Desc")), "category": _clean(r.get("SchemeCat_Desc")),
                                 "reg": reg, "dir": dr, "date": day}
            page += 1
    if not got or (not s["ter"] and len(got) < 5):
        raise ValueError("AMFI returned no expense ratios")
    s["ter"].update({k: v for k, v in got.items() if v["date"] >= s["ter"].get(k, {}).get("date", "")})
    log(f"  AMFI expense ratios: {len(got)} funds, latest {max(v['date'] for v in got.values())}")


# ------------------------------------------------------------------ SEBI: draft offer documents
def parse_sebi(page):
    """[(date, title, link)] from SEBI's filings list. Raises when the list cannot be found in the page."""
    total = re.search(r"(\d+) to (\d+) of (\d+) records", page)
    rows = re.findall(r"<td>\s*([A-Z][a-z]{2} \d{1,2}, \d{4})\s*</td>.*?href=[\"'](https://www\.sebi\.gov\.in/filings/[^\"']+)[\"'][^>]*>\s*([^<]+)", page, re.S)
    if not rows or not total:
        raise ValueError("SEBI's filings page has changed or was refused")
    return [(datetime.strptime(d, "%b %d, %Y").date().isoformat(), _clean(t), u) for d, u, t in rows]


def refresh_filings(s, log=print):
    rows = parse_sebi(fetch_amfi._get(SEBI))
    new = 0
    for d, title, url in rows:
        if SIF_TITLE.search(title) and url not in s["filings"]:
            s["filings"][url] = {"name": neat_name(title), "filed_on": d, "url": url}
            new += 1
    log(f"  SEBI filings: {len(rows)} recent mutual fund filings read, {new} new SIF strategies")


def refresh(launched, log=print):
    """Runs every feed on its own. Returns (store, errors); a feed that fails leaves its last good copy in place."""
    s, errors = load(), []
    for key, label, fn in (("nfo", "AMFI NFO list", lambda: refresh_schemes(s, launched, log)), ("facts", "AMFI summary documents", lambda: refresh_facts(s, launched, log)),
                           ("ter", "AMFI expense ratios", lambda: refresh_ter(s, log)), ("filings", "SEBI filings", lambda: refresh_filings(s, log))):
        if s["checked"].get(key) == date.today().isoformat():
            continue
        try:
            fn()
            s["checked"][key] = date.today().isoformat()
        except Exception as e:
            errors.append(f"{label} not refreshed ({str(e)[:90]}); showing the copy of {s['checked'].get(key, 'an earlier day')}")
            log(f"  {label} FAILED, last good copy kept: {str(e)[:90]}")
        save(s)
    return s, errors


def changed_facts(s):
    """[(slug, now, first)] where AMFI's summary document no longer says what it said when it was first read."""
    out = []
    for slug, first in s.get("first_seen", {}).items():
        now = s.get("facts", {}).get(slug, {})
        diff = {k: now[k] for k in ("ExitLoad", "RiskBand", "FundManagers", "Benchmark") if now.get(k) and now[k] != first.get(k, now[k])}
        if diff:
            out.append((slug, diff, {k: first.get(k) for k in diff}))
    return out


def nfos(s, launched, today=None):
    """{'live': [...], 'upcoming': [...], 'closed': [...]} from AMFI's dates. Launched strategies are left out."""
    today = (today or date.today()).isoformat()
    out = {"live": [], "upcoming": [], "closed": []}
    for sid, r in s["schemes"].items():
        if r["slug"] in launched or not r.get("open"):
            continue
        close = r.get("close") or ""
        kind = "upcoming" if r["open"] > today else "live" if not close or close >= today else "closed"
        if kind == "closed" and _age(close) > 90:
            continue
        out[kind].append({"id": sid, "name": r["name"], "sif": r["sif"], "category": r["category"], "open_date": r["open"], "close_date": close, "doc": r["doc"]})
    for v in out.values():
        v.sort(key=lambda x: (x["open_date"], x["name"]))
    return out
