"""Read an AMC's own monthly factsheet (PDF) or portfolio workbook (xlsx) into one common shape.

Every parser returns {slug: rec}. rec =
  asof     "YYYY-MM-DD" month-end printed in the document
  rows     [[name, class, sector or rating, % of net assets, kind], ...]
           kind: equity | future | option | fixed | cash | reit | commodity
  buckets  optional {long, hedged, equity, fixed, cash, reit, other, short}: only when the AMC states the split
  basis / note   where the split comes from
  sectors, mcap  optional [[label, %], ...]
  aum      month-end AUM in Rs crore, if printed
  partial  "top 10 holdings" when that is all the document lists
Nothing is estimated here: a figure that cannot be read is left out, and check() rejects a bad read.
"""
import io
import re
import unicodedata
from datetime import date, datetime

INDUSTRIES = """Aerospace & Defense|Agricultural Food & other Products|Agricultural, Commercial & Construction Vehicles|
Auto Components|Automobiles|Banks|Beverages|Capital Markets|Cement & Cement Products|Chemicals & Petrochemicals|
Cigarettes & Tobacco Products|Commercial Services & Supplies|Construction|Consumable Fuels|Consumer Durables|Diversified|
Diversified FMCG|Diversified Metals|Electrical Equipment|Engineering Services|Entertainment|Ferrous Metals|Fertilizers & Agrochemicals|
Finance|Financial Technology (Fintech)|Food Products|Gas|Healthcare Equipment & Supplies|Healthcare Services|Household Products|
Industrial Manufacturing|Industrial Products|Insurance|IT - Hardware|IT - Services|IT - Software|Leisure Services|Media|
Metals & Minerals Trading|Minerals & Mining|Non - Ferrous Metals|Oil|Other Construction Materials|Other Consumer Services|
Other Utilities|Paper, Forest & Jute Products|Personal Products|Petroleum Products|Pharmaceuticals & Biotechnology|Power|
Printing & Publication|Realty|Retailing|Telecom - Equipment & Accessories|Telecom - Services|Textiles & Apparels|
Transport Infrastructure|Transport Services|Index"""
INDUSTRIES = [x.strip() for x in INDUSTRIES.replace("\n", "").split("|")]
_sq = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
IND_SQ = {_sq(x): x for x in INDUSTRIES}
NUM = r"-?\d+(?:\.\d+)?"
RATING = r"(?:CRISIL|ICRA|CARE|IND|FITCH|BWR|ACUITE)[ -]*[A-Z]+[0-9]?[+-]?(?:\(SO\)|\(CE\))?|SOVEREIGN|Sovereign|SOV"
CYR = str.maketrans("АВЕКМНОРСТХаеорсухмтвнк", "ABEKMHOPCTXaeopcyxmtbhk")
R_REIT = re.compile(r"\breit\b|\binvit\b|infra(structure)? (investment )?trust|highways? (infra )?trust|realty trust|real estate trust|"
                    r"select trust|capital infra|telecom infrastructure trust|\binvit fund|office parks", re.I)


def clean(s):
    """Plain letters (ligatures, look-alike Cyrillic), single spaces, no footnote marks."""
    s = unicodedata.normalize("NFKC", str(s)).translate(CYR).replace("’", "'").replace("''", "'")
    s = re.sub(r"[•*^`$@#]+|\u200b", " ", s)
    return re.sub(r"\s+", " ", s).strip(" -")


def pdf_pages(blob):
    import logging
    from pypdf import PdfReader
    logging.getLogger("pypdf").setLevel(logging.CRITICAL)
    return [unicodedata.normalize("NFKC", p.extract_text() or "") for p in PdfReader(io.BytesIO(blob)).pages]


def month_end(text):
    """The month-end a document is dated: the newest 'as on <date>' that falls on day 28-31."""
    best = None
    for m in re.finditer(r"as (?:on|at)[\s:-]*([^\n]{6,28})", text, re.I):
        s = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", m.group(1).replace(",", " ").replace(".", "/"))
        for rx, fmts in ((r"(\d{1,2})[ -]*([A-Za-z]{3,9})[ -]*(20\d\d|\d\d)\b", "dmy"), (r"([A-Za-z]{3,9}) ?(\d{1,2}) +(20\d\d)", "mdy"),
                         (r"(\d{1,2})[/-](\d{1,2})[/-](20\d\d|\d\d)\b", "num")):
            g = re.match(r"\s*" + rx, s)
            if not g:
                continue
            a, b, y = g.groups()
            d, mo = (b, a) if fmts == "mdy" else (a, b)
            try:
                mo = int(mo) if fmts == "num" else datetime.strptime(mo[:3], "%b").month
                v = date(int(y) + (2000 if len(y) == 2 else 0), mo, int(d))
            except ValueError:
                continue
            if v.day >= 28 and v <= date.today() and (best is None or v > best):
                best = v
            break
    return best.isoformat() if best else None


def split_industry(s):
    """'ACC Ltd Cement & Cement Products' -> ('ACC Ltd', 'Cement & Cement Products')."""
    w = s.split()
    for i in range(1, len(w)):
        k = _sq(" ".join(w[i:]))
        if k in IND_SQ:
            return " ".join(w[:i]), IND_SQ[k]
    return s, ""


def _f(x):
    return float(str(x).replace(",", ""))


def row(name, cls, sector, w, kind):
    if kind in ("equity", "fixed") and R_REIT.search(name) and not re.search(r"\d\.\d+ ?%|infrastructure developers", name, re.I):
        cls, kind = "REIT / InvIT", "reit"
    return [clean(name), cls, clean(sector or ""), round(w, 4), kind]


def crore(rx, text):
    m = re.search(rx + r"[^0-9]{0,30}?([\d,]+(?:\.\d+)?)", text, re.I | re.S)
    return _f(m.group(1)) if m else None


# ------------------------------------------------------------------ PDFs
def _isif_blocks(pages, funds):
    cur, out = None, {s: [] for _, s in funds}
    for t in pages:
        if "Portfolio Holding Details" not in t and not re.search(r"Total Net Assets\s+100", t) and cur is None:
            continue
        hits = [(t.count(h), s) for h, s in funds if h in t]
        if not hits or not re.search(r"\d%", t):
            continue
        if "Total Net Assets" in t or "Portfolio Holding Details" in t or "Equity Shares" in t:
            slug = max(hits)[1]
            out[slug].append(t)
            cur = slug
    return out


def isif(blob):
    from fetch_exposure import ISIF_FUNDS
    pages = pdf_pages(blob)
    out = {}
    asof = month_end("\n".join(pages))
    for slug, ts in _isif_blocks(pages, ISIF_FUNDS).items():
        rows, section, sectors, eq = [], None, [], None
        pend, debt, lump = "", None, None   # lump: a kind of debt printed as one total; its items may or may not follow

        def settle():
            nonlocal lump
            if lump and lump[1] > 0 and len(rows) == lump[2]:
                rows.append(row(f"{lump[0]} (total, not itemised)", "Debt", "", lump[1], "fixed"))
            lump = None
        for ln in "\n".join(ts).split("\n"):
            # table rows start with a space or a bullet; summary boxes on the page do not
            m = re.match(r"^(•\s*|\s+)(.*?)(\s+)(-?\d+\.\d+)%(?:\s+(-?\d+\.\d+)%)?\s*$", ln)
            if not m:
                pend = ln if section == "commodity" and re.search(r"Commodity", ln) else ""
                continue
            name = clean((pend + " " if pend else "") + m.group(2))
            pend = ""
            # a figure after three spaces sits in the derivatives column
            a, b = _f(m.group(4)), m.group(5)
            cash, der = (a, _f(b) if b else 0.0) if b is not None or len(m.group(3)) < 3 else (0.0, a)
            if not name:
                continue
            k = _sq(name)
            if name == "Equity Shares":
                eq, section = cash, "equity"
                continue
            if k in IND_SQ:
                section, sector = "equity", IND_SQ[k]
                sectors.append([sector, cash])
                continue
            if name == "Total Net Assets":
                settle()
                section = "end"
                continue
            if section in (None, "end"):
                continue
            head = {"options": "option", "gold": "commodity", "silver": "commodity", "exchangetradedcommodityderivatives": "commodity",
                    "debtholdings": "fixed", "treasurybills": "fixed", "governmentsecurities": "fixed", "corporatesecurities": "fixed",
                    "shortterm": "fixed", "longterm": "fixed", "governmentsecuritieslongterm": "fixed", "governmentsecuritiesshortterm": "fixed",
                    "passthroughcertificates": "fixed", "unitsofinfrastructureinvestmenttrustsinvits": "reit",
                    "unitsofrealestateinvestmenttrustsreits": "reit", "cpsandcds": "fixed", "commercialpapers": "fixed",
                    "certificateofdeposits": "fixed", "certificatesofdeposit": "fixed", "mutualfundunits": "cash", "unitsofmutualfunds": "cash"}.get(k)
            if head:
                settle()
                if k == "debtholdings":
                    debt = cash
                elif k in ("treasurybills", "cpsandcds", "commercialpapers", "certificateofdeposits", "certificatesofdeposit", "passthroughcertificates"):
                    lump = (name, cash, len(rows))
                section, sector = head, ""
                continue
            if re.match(r"(Short Term Debt and net|Cash, Call|Net Current Assets|TREPS)", name):
                settle()
                rows.append(row(name, "Cash", "", cash, "cash"))
                continue
            if k in ("certificateofdepositcds", "commercialpapercps", "certificatesofdepositcds"):
                continue
            if section == "equity":
                if cash:
                    rows.append(row(name, "Equity", sector, cash, "equity"))
                if der:
                    rows.append(row(name, "Derivative", sector, der, "future"))
            elif section == "option":
                rows.append(row(name, "Derivative", "Index option", der or cash, "option"))
            elif section == "commodity":
                rows.append(row(re.sub(r"\s*Gold Commodity Industry|\s+Commodity(?= |$)", " ", name), "Commodity", "", cash or der,
                                "commodity"))
            elif section == "reit":
                rows.append(row(name, "REIT / InvIT", "", cash, "reit"))
            elif section == "cash":
                rows.append(row(name, "Cash", "", cash, "cash"))
            else:
                r = re.search(r"\s(" + RATING + r")$", name)
                rows.append(row(name[:r.start()] if r else name, "Debt", r.group(1) if r else "", cash, "fixed"))
        t = "\n".join(ts)
        rec = {"asof": asof, "rows": rows, "sectors": sorted(sectors, key=lambda x: -x[1]), "aum": crore(r"Closing AUM as on [^:]*:", t),
               "expect_equity": eq}
        # the derivatives column adds calls, puts and futures on a share into one figure; the chart's legend says which of them were sold
        if re.search(r"Stock Options \(Call", t):
            rec["sold"] = "calls and futures" if re.search(r"Stock Futures \(Short", t) else "calls"
        if debt is not None:   # the document's debt total includes its cash line
            rec["expect_fixed"] = debt - sum(r[3] for r in rows if r[4] == "cash" and not r[0].startswith("Net Current"))
        if rows:
            out[slug] = rec
    return out


QSIF = [("qsif Equity Ex Top 100 Long-Short Fund", "qsif-equity-ex-top-100"), ("qsif Active Asset Allocator Long-Short Fund", "qsif-active-asset-allocator"),
        ("qsif Equity Long Short Fund", "qsif-equity"), ("qsif Hybrid Long-Short Fund", "qsif-hybrid"),
        ("qsif Sector Rotation Long-Short Fund", "qsif-sector-rotation")]


def qsif(blob):
    out = {}
    pages = pdf_pages(blob)
    for t in pages:
        if "TOP 10 UNHEDGED POSITIONS" not in t:
            continue
        slug = next((s for h, s in QSIF if h in t[:400]), None)
        rows = []
        for ln in t.split("TOP 10 UNHEDGED POSITIONS")[1].split("DAILY LONG-SHORT")[0].split("\n"):
            m = re.match(r"^(.+?)\s+(-?\d+\.\d+)\s*$", ln.strip())
            if not m:
                continue
            n, w = m.group(1), _f(m.group(2))
            g = re.match(r"(.+?) (Equity|Debt|ETCD|Invit|Reit|Commodity)(?: (\S+))?$", n)
            n, cls, rt = (g.group(1), g.group(2), g.group(3) or "") if g else (n, "Equity", "")
            kind = {"Equity": "equity", "Debt": "fixed", "ETCD": "commodity", "Commodity": "commodity"}.get(cls, "reit")
            rows.append(row(n, {"ETCD": "Commodity", "Invit": "REIT / InvIT", "Reit": "REIT / InvIT"}.get(cls, cls), rt, w, kind))
        if slug and len(rows) == 10:
            out[slug + "-long-short-fund"] = {"asof": month_end(t), "rows": rows, "aum": crore(r"FUND SIZE\s*", t),
                                              "partial": "top 10 unhedged positions"}
    return out


def diviniti(blob):
    t = "\n".join(pdf_pages(blob))
    part = t.split("Top 10 Portfolio")[1].split("NAV as on")[0]
    rows = []
    for m in re.finditer(r"^\s*(.+?) (\d+\.\d+)\s*$", part, re.M):
        debt = re.search(r"T-?bill|\d%", m.group(1), re.I)
        rows.append(row(m.group(1), "Debt" if debt else "Equity", "SOV" if debt else "", _f(m.group(2)), "fixed" if debt else "equity"))
    g = lambda rx: _f(re.search(rx + r"\s+(-?\d+\.\d+)", t).group(1))
    net, debt, cash = g(r"Net Equity Allocation %"), g(r"Debt & Others Allocation %"), g(r"TREPS, Cash & Cash Equivalent %")
    arb = re.search(r"Arbitrage%\s+(\d+\.\d+)", t)
    b = {"long": net, "fixed": debt, "cash": cash}
    if arb:
        b["hedged"] = _f(arb.group(1))
    return {"diviniti-equity-long-short-fund": {
        "asof": month_end(t), "rows": rows, "aum": g(r"Month End AUM \(Rs in Crs\)"), "partial": "top 10 holdings", "buckets": b, "net": net,
        "basis": "AMC strategy split", "note": "Net equity, debt and cash as reported by the AMC in its factsheet.",
        "mcap": [["Large cap", g("Large Cap %")], ["Mid cap", g("Mid Cap %")], ["Small cap", g("Small Cap %")]]}}


def redhex(blob):
    t0 = "\n".join(pdf_pages(blob))
    # the PDF breaks lines inside words; real spaces are kept, so joining lines restores the names
    t = t0.split("Portfolio Holding Details as on")[1].replace("\n", "")
    t = t.replace("Loansoriginated", "Loans originated").replace("byEarly", "by Early").replace("hypothecatedloans", "hypothecated loans")
    rows, sectors = [], {}
    e0 = re.search(r"EQUITY (\d+\.\d+)% (\d+\.\d+)% (\d+\.\d+)%", t)
    body = t[e0.end():]
    heads = [("Corporate Bonds / Debentures", "fixed"), ("Securitised Debt Amort", "fixed"), ("Government Securities", "fixed"),
             ("Mutual Fund Units", "cash"), ("InVITs", "reit"), ("REITs", "reit"), ("Cash Equivalent", "cash"), ("Total Net Assets", "end")]
    eq = body.split(heads[0][0])[0]
    for m in re.finditer(r"(.+?) (\d+\.\d+)% (\d+\.\d+)% (\d+\.\d+)%", eq):
        n, ind = split_industry(clean(m.group(1)))
        w = _f(m.group(2))
        if w:
            rows.append(row(n, "Equity", ind, w, "equity"))
            sectors[ind] = sectors.get(ind, 0) + w
    pos = [(body.find(h + " "), h, k) for h, k in heads]
    pos = sorted(p for p in pos if p[0] >= 0)
    for (a, h, k), nxt in zip(pos, pos[1:]):
        seg = body[a + len(h):nxt[0]]
        seg = re.sub(r"^\s*\d+\.\d+%", "", seg)
        for m in re.finditer(r"(.+?):? (-?\d+\.\d+)%", seg):
            n = clean(m.group(1))
            r = re.search(r"\s(" + RATING + r")$", n)
            cls = {"fixed": "Debt", "cash": "Cash", "reit": "REIT / InvIT"}[k]
            rows.append([n[:r.start()] if r else n, cls, r.group(1) if r else "", _f(m.group(2)), k])
    return {"redhex-hybrid-long-short-fund": {
        "asof": month_end(t0), "rows": rows, "aum": crore(r"AUM\s*\(as on [\d.\s]+\)\s*₹", t0),
        "sectors": sorted(([k, round(v, 2)] for k, v in sectors.items() if k), key=lambda x: -x[1]), "expect_equity": _f(e0.group(1)),
        "eq_status": {"hedged": _f(e0.group(2)), "long": _f(e0.group(3))}, "basis": "AMC strategy split",
        "note": "The AMC marks each equity holding as hedged or unhedged in its factsheet."}}


def _altiva_table(t):
    """Two-column 'Name  Weight' tables with section headings that carry the section total."""
    rows, kind = [], None
    pend = ""
    for ln in t.split("\n"):
        s = clean(ln)
        if s.startswith("Portfolio constituents") or s.startswith("Note -"):
            continue
        h = re.match(r"(EQUITY & EQUITY RELATED|INDEX/STOCK OPTIONS|INDEX/STOCK FUTURES|InvITs|REITs|FIXED INCOME)\b:? ?(-?\d+\.\d+)?", s)
        if h:
            kind = {"E": "equity", "F": "fixed", "R": "reit"}.get(s[0]) or ("reit" if s.startswith("InvIT") else
                                                                          "option" if "OPTIONS" in h.group(1) else "future")
            continue
        m = re.match(r"^(.+?) (-?\d+\.\d+)%$", s)
        if not m:
            pend = s if s and not re.search(r"Name Weight|Note|\d$", s) and len(s) < 60 else ""
            continue
        yield (pend + " " + m.group(1)).strip() if m.group(1) in ("Ltd.", "Limited") else m.group(1), _f(m.group(2)), kind
        pend = ""


def altiva_hybrid(blob):
    p = pdf_pages(blob)
    t = "\n".join(p)
    sect = {k: _f(re.search(re.escape(k) + r": (-?\d+\.\d+)%", t).group(1)) for k in
            ("EQUITY & EQUITY RELATED", "INDEX/STOCK OPTIONS", "INDEX/STOCK FUTURES", "FIXED INCOME", "InvITs", "REITs")}
    pages = [x for x in p if re.search(r"INDEX/STOCK (OPTIONS|FUTURES)|EQUITY & EQUITY RELATED:", x)]
    raw = []
    for pg in pages:
        pg = pg.split("Fixed Income allocation graph")[0]
        raw += list(_altiva_table(pg))
    # the text of the tables is not in reading order, so rows are placed by what they are and the section totals must agree
    rows, eq, opt, fut = [], [], [], []
    pi = [i for i, x in enumerate(p) if x in pages]
    for i in pi:
        x = p[i].split("Fixed Income allocation graph")[0]
        part = "eq" if "EQUITY & EQUITY RELATED:" in x else "opt" if "INDEX/STOCK OPTIONS" in x else "fut"
        for n, w, _ in _altiva_table(x):
            if re.search(r"\((SOV|A{1,3}[+-]?|A1\+?)\)$", n):
                r = re.search(r" \(([^)]*)\)$", n)
                rows.append([clean(n[:r.start()]), "Debt", r.group(1), w, "fixed"])
            elif R_REIT.search(n):
                rows.append(row(n, "REIT / InvIT", "", w, "reit"))
            elif part == "fut":
                fut.append(row(n, "Derivative", "", w, "future"))
            elif part == "opt" and w < 0:
                opt.append(row(n, "Derivative", "", w, "option"))
            elif part == "opt":
                # positive rows here are the tail of the equity table; the AMC lists options with positive value separately (none printed)
                eq.append(row(n, "Equity", "", w, "equity"))
            else:
                eq.append(row(n, "Equity", "", w, "equity"))
    # three-column options page: the small block of positive option values is told apart by the section total
    gap = round(sum(r[3] for r in eq) - sect["EQUITY & EQUITY RELATED"], 2)
    st = t.split("Strategy Allocation (%)")[1].split("TOTAL")[0]
    g = lambda k: _f(re.search(re.escape(k) + r"[*^]? (\d+(?:\.\d+)?)%", st).group(1))
    return {"altiva-hybrid-long-short-fund": {
        "asof": month_end(t), "rows": eq + fut + opt + rows, "aum": crore(r"AUM Month End: Rs\.", t), "gap": gap,
        "expect_equity": sect["EQUITY & EQUITY RELATED"], "expect_fixed": sect["FIXED INCOME"],
        "buckets": {"hedged": g("Cash Future Arbitrage & Covered Call"), "fixed": g("Fixed Income"), "long": g("Special Situation"),
                    "other": g("Other Derivative Strategies"), "reit": g("REITs/InvITs"), "cash": g("Others")},
        "basis": "AMC strategy split", "note": "Strategy allocation as reported by the AMC (whole numbers). Unhedged equity here is its "
        "special-situations book; the AMC does not mark which listed shares belong to which strategy."}}


def altiva_equity(blob):
    p = pdf_pages(blob)
    t = "\n".join(p)
    rows = []
    for x in p:
        if "EQUITY & EQUITY RELATED:" in x:
            rows += [row(n, "Equity", "", w, "equity") for n, w, _ in _altiva_table(x)]
        elif "INDEX/STOCK FUTURES" in x:
            a, b = x.split("INDEX/STOCK OPTIONS")
            rows += [row(n, "Derivative", "Index" if "NIFTY" in n else "", w, "future") for n, w, _ in _altiva_table(a)]
            rows += [row(n, "Derivative", "", w, "option") for n, w, _ in _altiva_table(b) if w and re.search("[A-Za-z]", n)]
    g = lambda k: _f(re.search(re.escape(k) + r"\*? (-?\d+(?:\.\d+)?)%", t).group(1))
    caps = re.search(r"(\d+)%\s+(\d+)%\s+(\d+)%\s+Largecap Midcap Smallcap", t)
    return {"altiva-equity-long-short-fund": {
        "asof": month_end(t), "rows": rows, "aum": crore(r"AUM Month End: Rs\.", t) or crore(r"Month End[^\n]*?Rs\.", t),
        "expect_equity": g("EQUITY & EQUITY RELATED:"),
        "buckets": {"long": g("Net Equity"), "other": g("Derivatives & Other Strategy"), "cash": g("Cash and Others")},
        "net": g("Net Equity"), "basis": "AMC strategy split", "note": "As reported by the AMC. Net equity includes long futures.",
        "mcap": [[k, _f(v)] for k, v in zip(("Large cap", "Mid cap", "Small cap"), caps.groups())] if caps else []}}


def altiva_ext(blob):
    p = pdf_pages(blob)
    t = "\n".join(p)
    x = next(x for x in p if "Stock/Sector" in x)
    x = x[x.index("Stock/Sector"):]
    rows, sectors, sec, caps = [], [], "", {}
    for ln in x.split("\n"):
        s = clean(ln)
        m = re.match(r"^(.+?)\s?(Large|Mid|Small) Cap (\d+\.\d+)$", s)
        h = re.match(r"^([A-Z][A-Za-z,& ]+) (\d+\.\d+)$", s)
        if m:
            rows.append(row(m.group(1), "Equity", sec, _f(m.group(3)), "equity"))
            caps[m.group(2)] = caps.get(m.group(2), 0) + _f(m.group(3))
        elif h and h.group(1) == "TREPS":
            rows.append(["TREPS and net current assets", "Cash", "", _f(h.group(2)), "cash"])
        elif h:
            sec = h.group(1)
            sectors.append([sec, _f(h.group(2))])
    eq = sum(r[3] for r in rows if r[4] == "equity")
    return {"altiva-equity-ex-top-100-long-short-fund": {
        "asof": month_end(t), "rows": rows, "sectors": sorted(sectors, key=lambda s: -s[1]), "aum": crore(r"Month End[^\n]{0,20}Rs\.?", t),
        "expect_equity": round(sum(s[1] for s in sectors), 2), "buckets": {"long": round(eq, 2), "cash": rows[-1][3]},
        "basis": "Worked out from holdings", "note": "The full portfolio lists no futures, options or shorts, so all equity is unhedged.",
        "mcap": [[k + " cap", round(caps.get(k, 0), 2)] for k in ("Large", "Mid", "Small")]}}


def apex(blob):
    p = pdf_pages(blob)
    out = {}
    pr = lambda x: [(clean(a), _f(b)) for a, b in re.findall(r"^(.+?) (-?\d+\.\d+)%\s*$", x.replace("Development \n(", "Development ("), re.M)]
    start = {"apex-hybrid-long-short-fund": 0}
    for i, x in enumerate(p):
        if re.search(r"Name Equity Long-Short Fund", x):
            start["apex-equity-long-short-fund"] = i
        if re.search(r"Name Equity Ex-Top 100", x):
            start["apex-equity-ex-top-100-long-short-fund"] = i
    order = sorted(start.items(), key=lambda s: s[1])
    for (slug, a), b in zip(order, [s[1] for s in order[1:]] + [a_ for a_ in [next((i for i, x in enumerate(p) if "Performance Of Other" in x), len(p))]]):
        pages = p[a:b]
        t = "\n".join(pages)
        port = [x for x in pages if re.search(r"Portfolio as on ?November|Portfolio as on ?[A-Z]", x) and "Issuer Name" in x]
        rows = []
        for n, w in pr(port[0]):
            rows.append(["Aditya Birla Sun Life Mutual Fund", "Cash", "", w, "cash"] if "Mutual Fund" in n else row(n, "Equity", "", w, "equity"))
        for x in port[1:]:
            for n, w in pr(x):
                if n in ("Regular", "Direct") or n.startswith("FIXED INCOME:"):  # expense ratios, section summary
                    continue
                if n.startswith("TREPS") or "Mutual Fund" in n:
                    rows.append([n, "Cash", "", w, "cash"])
                elif re.search(r"\((A[A1+-]*|SOV)\)$", n):
                    r = re.search(r" \(([^)]*)\)$", n)
                    rows.append([n[:r.start()], "Debt", r.group(1), w, "fixed"])
                elif R_REIT.search(n):
                    rows.append(row(n, "REIT / InvIT", "", w, "reit"))
                elif w:
                    rows.append(row(n, "Derivative", "", w, "option" if n == "Index Options" else "future"))
        rec = {"asof": month_end(t), "rows": rows, "aum": crore(r"Month End AUM", t)}
        s = lambda k: round(sum(r[3] for r in rows if r[4] == k), 2)
        if "hybrid" in slug:
            g = lambda k: _f(re.search(re.escape(k) + r"[ #*]*(\d+\.\d+)", t).group(1))
            gross, net = g("Equity & Equity related instruments"), g("Net Equity Exposure")
            rec.update(expect_equity=gross, buckets={"long": net, "hedged": round(gross - net, 2), "fixed": g("Fixed Income Instruments"),
                       "reit": round(g("\nREITs") + g("Units of InvITs"), 2), "cash": round(g("Units of Mutual Funds") + g("Cash & Current Assets"), 2)},
                       net=net, basis="AMC gross and net equity", note=f"Equity holdings {gross:.1f}% less the AMC's net equity exposure {net:.1f}% = hedged equity. "
                       "Treasury bills and TREPS are counted as cash, as in the factsheet.")
        else:
            up = round(sum(r[3] for r in rows if r[4] == "future" and r[3] > 0), 2)
            dn = round(sum(r[3] for r in rows if r[4] == "future" and r[3] < 0), 2)
            net = re.search(r"NET EQUITY EXPOSURE\s*:\s*~?(\d+)", t)
            rec["buckets"] = {"long": round(s("equity") + up, 2), "short": dn, "other": s("option"), "fixed": s("fixed"), "cash": s("cash")}
            rec["basis"] = "Worked out from holdings"
            rec["note"] = f"Shares held {s('equity'):.1f}% plus long futures {up:.1f}%" + (f"; futures sold {-dn:.1f}% on stocks the fund does not hold" if dn else "") \
                + (f". The AMC states net equity of about {net.group(1)}%." if net else ".")
            if net:
                rec["net"] = _f(net.group(1))
        out[slug] = rec
    return out


def arthaya(blob):
    t = "\n".join(pdf_pages(blob))
    part = t.split("Top 10 Holdings % of Net Assets")[1].split("Additional Information")[0]
    rows = []
    for n, w in re.findall(r"^(.+?) (\d+\.\d+)%\s*$", part, re.M):
        d = "T-BILL" in n
        rows.append(row(n, "Debt" if d else "Equity", "SOV" if d else "", _f(w), "fixed" if d else "equity"))
    g = lambda k: _f(re.search(re.escape(k) + r" (-?\d+\.\d+)%", t).group(1))
    un, he, fu = g("Unhedged Equity (Non Arbitrage)"), g("Hedged Equity (Arbitrage)"), g("Stock Futures (Long)")
    opt = g("Index Options") + g("Stock Options")
    return {"arthaya-equity-long-short-fund": {
        "asof": month_end(t), "rows": rows[:10], "partial": "top 10 holdings", "aum": crore(r"\nAUM as on [^:]*:", t),
        "buckets": {"long": round(un + fu, 2), "hedged": he, "unsplit": round(100 - un - he, 2)},
        "basis": "AMC strategy split", "note": f"As reported by the AMC: unhedged shares {un:.1f}% plus long stock futures {fu:.1f}%, which sit on top of the 100%. "
        f"The rest is treasury bills, cash, futures margin and options ({opt:.1f}%)."}}


def arudha(blob):
    out = {}
    for x in pdf_pages(blob):
        slug = next((s for h, s in (("Arudha Hybrid Long-Short Fund", "arudha-hybrid-long-short-fund"), ("Arudha Equity Long-Short Fund", "arudha-equity-long-short-fund"))
                     if h in x[:300]), None)
        if not slug or "TOP HOLDINGS" not in x or "Grand Total" not in x:
            continue
        rows, sectors, kind, pend, tot = [], [], "equity", "", {}
        body = x[x.index("Company/Instrument"):x.index("Grand Total")]
        for ln in body.split("\n")[1:]:
            s = clean(ln.replace("(`)", ""))
            if s.startswith("Company/Instrument"):
                continue
            h = {"Equity Futures": "future", "Corporate Bond": "fixed", "Certificate of Deposite": "fixed", "Certificate of Deposit": "fixed",
                 "Treasury Bill": "fixed", "Bonds": "fixed", "Commercial Paper": "fixed", "Government Bond": "fixed"}.get(s)
            if h:
                kind, pend = h, ""
                continue
            m = re.match(r"^(.*?)\s?(-?\d+\.\d+)%$", s)
            if not m or not re.search(r"\d+\.\d+%\s*$", ln):
                pend = (pend + " " + s).strip()
                continue
            n, w = (pend + " " + m.group(1)).strip(), _f(m.group(2))
            pend = ""
            if re.search(r"\btotal$", n, re.I):
                tot[n.lower()] = w
                if n == "Others Equity Total":
                    rows.append(["Other equity holdings (not itemised by the AMC)", "Other equity", "", w, "equity"])
            elif n.startswith("Net Cash"):
                rows.append([n, "Cash", "", w, "cash"])
            elif kind == "equity":
                a, ind = split_industry(n)
                rows.append(row(a, "Equity", ind, w, "equity"))
            elif kind == "future":
                n = re.sub(r"\bL (?=TD?\b)", "L", n)
                opt = n.startswith("CALL ") or n.startswith("PUT ")
                d = re.search(r"\s*(\d\d)/(\d\d)/(20\d\d)( \d+)?", n)
                n2 = (n[:d.start()] + (" (option)" if opt else "")) if d else n
                rows.append(row(n2, "Derivative", f"{d.group(1)}/{d.group(2)}/{d.group(3)}" if d else "", w, "option" if opt else "future"))
            else:
                r = re.search(r"\s((?:IND )?A{1,3}[+-]?|(?:IND )?A1\+|SOV)$", n)
                nm = n[:r.start()] if r else n
                if re.match(r"\(\d+MTBILL", nm):
                    nm = "Muthoot Finance Ltd floating-rate bond (3M T-bill + 3.15%) - 04/09/2029" if "MUTHFIN" in nm else nm
                rows.append([clean(nm), "Debt", r.group(1) if r else "", w, "fixed"])
        for ln in x.split("Company/Instrument")[0].split("\n") + x.split("Grand Total")[1].split("\n"):
            m = re.match(r"^(.+?) (\d+\.\d+)%$", clean(ln))
            if m and _sq(m.group(1)) in IND_SQ:
                sectors.append([IND_SQ[_sq(m.group(1))], _f(m.group(2))])
        eq, fut = tot["equity total"], tot["equity futures total"]
        s = lambda k: round(sum(r[3] for r in rows if r[4] == k), 2)
        gross = round(eq - s("reit"), 2)
        hedged = min(gross, max(-fut, 0))
        b = {"long": round(gross - hedged, 2), "hedged": round(hedged, 2), "fixed": s("fixed"), "cash": s("cash"), "reit": s("reit")}
        out[slug] = {"asof": month_end(x) or None, "rows": rows, "sectors": sorted(sectors, key=lambda v: -v[1]), "aum": crore(r"Month end AUM:", x),
                     "buckets": b, "basis": "Worked out from holdings", "expect_equity": eq, "expect_grand": 100,
                     "note": f"Equity {gross:.1f}% against net equity futures sold {-fut:.1f}% (AMC totals). Futures positions sit on top of the "
                     "portfolio, so they are not part of its 100%."}
    return out


def infinity(blob):
    p = pdf_pages(blob)
    t = "\n".join(p)
    al = t.split("Portfolio Allocation")[1]
    g = lambda k: _f(re.search(re.escape(k) + r"[^\n]*? (\d+\.\d+)%\s*$", al, re.M).group(1))
    rows = []
    two = lambda seg: re.findall(r"^(.+?) (-?\d+\.\d+)% (-?\d+\.\d+)%\s*$", seg, re.M)
    arb = t.split("Stocks Name Futures %Cash %")[1].split("Total ")[0]
    for n, c, f in two(arb):
        rows += [row(n, "Equity", "Arbitrage", _f(c), "equity") + ["hedged"], row(n, "Derivative", "Arbitrage", _f(f), "future")]
    cc = t[t.index("Covered Call (Equity & Equity related instruments): "):].split("\nTotal ")[0]
    for n, c, o in two(cc):
        rows.append(row(n, "Equity", "Covered call", _f(c), "equity") + ["hedged"])
        if _f(o):
            rows.append(row(n, "Derivative", "Covered call", _f(o), "option"))
    one = lambda head: re.findall(r"^(.+?) (-?\d+\.\d+)%\s*$", t[t.index(head) + len(head):].split("\nTotal ")[0], re.M)
    for n, w in one("DIRECTIONAL EQUITY* :"):
        if _f(w):
            rows.append(row(n, "Equity", "Directional", _f(w), "equity") + ["long"])
    for n, w in one("REIT /InvITS :"):
        rows.append(row(n, "REIT / InvIT", "", _f(w), "reit"))
    for n, w in one("DEBT INSTRUMENTS:"):
        rows.append([clean(n), "Debt", "", _f(w), "fixed"])
    for n, w in one("OTHERS:"):
        if re.match("Triparty|Net Current", n):
            rows.append([clean(n).replace("Liabilites", "Liabilities"), "Cash", "", _f(w), "cash"])
    return {"infinity-hybrid-long-short-fund": {
        "asof": month_end(t), "rows": rows, "aum": crore(r"\bAUM -", t),
        "buckets": {"hedged": round(g("Arbitrage") + g("Covered Call"), 2), "fixed": g("Debt Instruments"), "long": g("Directional Equity"),
                    "reit": g("REIT /InvITS"), "other": g("Relative Value Trades"), "cash": g("Others")},
        "basis": "AMC strategy split", "note": "Strategy allocation as reported by the AMC. Hedged equity = arbitrage plus covered calls; "
        "a covered call only partly protects against a fall. The AMC lists debt by type, not by issuer."}}


def magnum(blob):
    p = pdf_pages(blob)
    t = "\n".join(p)
    out = {}
    aums = [_f(x) for x in re.findall(r"\bAUM as on [\d/]+: ` ([\d,.]+) Cr", t)][::1]
    tops = [x for x in p if "Top 10 Holdings" in x]
    snap = next((x for x in p if "Composition by Assets" in x), "")
    for x in tops:
        ext = "EX-TOP 100" in x
        part = x.split("Top 10 Holdings")[1]
        rows = []
        for n, w in re.findall(r"^\s*([A-Z0-9].+?)\s+(\d+\.\d+)\s*$", part, re.M)[:10]:
            # names alone do not tell a bond from a share, except issuers with no listed shares
            d = re.search(r"\d+\.\d+ ?%|T-?BILL|DAY|government of india|small industries dev|national bank for agri", n, re.I)
            rows.append(row(n, "Debt" if d else "Equity", "", _f(w), "fixed" if d else "equity"))
        sec = x.split("Allocation of Net Asset by Sectors")[1].split("\n")[1:] if "Allocation of Net Asset by Sectors" in x else []
        nums = [_f(s) for s in sec if re.match(r"^\s*\d+\.\d+\s*$", s)]
        names = [clean(s) for s in sec if re.match(r"^\s*[A-Z][A-Za-z,.&\s]+$", s)][:len(nums)]
        rec = {"asof": month_end(x) or month_end(t), "rows": rows, "partial": "top 10 holdings",
               "sectors": sorted(([a, b] for a, b in zip(names, nums)), key=lambda v: (v[0] == "Others", -v[1])) if len(names) == len(nums) else [],
               "aum": aums[0 if not ext else 1] if len(aums) == 2 else None, "basis": "Asset classes only",
               "note": "The AMC does not disclose how much of its equity is hedged."}
        if ext:
            g = lambda k: _f(re.search(k + r"\s+(-?\d+\.\d+)", x).group(1))
            L, M, S = g("Large Cap"), g("Mid Cap"), g("Small Cap")
            rec["mcap"] = [["Large cap", L], ["Mid cap", M], ["Small cap", S]]
            cash = _f(re.search(r"Derivative Margin And\s+Others\s+(-?\d+\.\d+)", x).group(1))
            rec["buckets"] = {"equity": round(L + M + S, 2), "other": round(g("Exchange Traded Funds") + g("\nDerivatives"), 2), "cash": cash}
            rec["note"] += f" 'Other' is exchange-traded funds {g('Exchange Traded Funds'):.1f}% and derivatives {g(chr(10) + 'Derivatives'):.1f}%."
        else:
            m = re.search(r"Composition by Ratings[^\n]*\n(.*?)\n(\d+\.\d+)\n(\d+\.\d+)\n(\d+\.\d+)\n(\d+\.\d+)\n(\d+\.\d+)\n", snap, re.S)
            v = [_f(q) for q in m.groups()[1:]] if m else []
            if len(v) == 5 and abs(sum(v) - 100) < 0.06:  # equity, corporate debt, gilts, money market, other: printed in that order
                rec["buckets"] = {"equity": v[0], "fixed": round(v[1] + v[2] + v[3], 2), "cash": v[4]}
        out["magnum-equity-ex-top-100-long-short-fund" if ext else "magnum-hybrid-long-short-fund"] = rec
    return out


def prism(blob):
    p = pdf_pages(blob)
    t = "\n".join(p)
    rows, kind, cls = [], None, ""
    started = False
    for ln in "\n".join(x for x in p if "PORTFOLIO HOLDING" in x or "Grand Total" in x or "Stock Future" in x).split("\n"):
        s = clean(re.sub(r"\*+", " ", ln))
        h = {"equityshares": "equity", "realestateinvestmenttrust": "reit", "indexoptions": "option", "stockoptions": "option", "nonconvertibledebentures": "fixed",
             "certificateofdeposit": "fixed", "commercialpaper": "fixed", "treasurybill": "fixed", "infrastructureinvestmenttrust": "reit",
             "stockfuture": "future", "indexfuture": "future", "governmentsecurities": "fixed", "statedevelopmentloans": "fixed"}.get(_sq(s))
        if h:
            kind = h
            continue
        m = re.match(r"^(.+?) (-?\d+\.\d+)$", s)
        if not m or not kind:
            continue
        n, w = m.group(1), _f(m.group(2))
        if re.match(r"(Sub )?Total|Grand Total", n):
            continue
        if re.match(r"TREPS|Margin on|Net Receiv", n):
            rows.append([n, "Cash", "", w, "cash"])
            continue
        if not w:
            continue
        a, ind = split_industry(n)
        if kind == "fixed":
            r = re.search(r"\s(" + RATING + r")$", n)
            rows.append([clean(n[:r.start()] if r else n), "Debt", r.group(1) if r else "", w, "fixed"])
        elif kind in ("future", "option"):
            rows.append(row(re.sub(r" Fut \d.*$", "", a), "Derivative", ind, w, kind))
        else:
            rows.append(row(a, "Equity" if kind == "equity" else "REIT / InvIT", ind, w, kind))
    s = lambda k: round(sum(r[3] for r in rows if r[4] == k), 2)
    c, mg = (re.search(rx, t.replace("\n", " ").replace("Por tfolio", "Portfolio")) for rx in (r"(\d+\.\d+)% to Collar", r"(\d+\.\d+)% to Merger Arbitrage"))
    rec = {"asof": month_end(t), "rows": rows, "aum": crore(r"Month - End AUM\s*₹", t), "expect_grand": 100}
    if c and mg:
        hed = min(_f(c.group(1)) + _f(mg.group(1)), s("equity"))
        rec.update(buckets={"hedged": round(hed, 2), "long": round(s("equity") - hed, 2), "other": s("option"), "fixed": s("fixed"), "cash": s("cash"), "reit": s("reit")},
                   basis="AMC strategy split", eq_status={"hedged": s("equity")},
                   note=f"The AMC reports {c.group(1)}% in collars (shares protected with options) and {mg.group(1)}% in merger arbitrage; both are shown as hedged equity.")
    return {"prism-hybrid-long-short-fund": rec}


def sapphire(blob):
    p = pdf_pages(blob)
    t = "\n".join(p)
    rows, sectors = [], {}
    SEC = ["Financial Services", "Automobile And Auto Components", "Healthcare", "Oil, Gas & Consumable Fuels", "Capital Goods", "Fast Moving Consumer Goods",
           "Information Technology", "Consumer Services", "Construction Materials", "Construction", "Telecommunication", "Power", "Chemicals", "Consumer Durables",
           "Services", "Metals & Mining", "Realty", "Media, Entertainment & Publication", "Textiles", "Diversified", "Forest Materials", "Utilities"]
    for m in re.finditer(r"^(.+?) ([\d,]+) (" + "|".join(map(re.escape, SEC)) + r") ([\d,]+\.\d+) (\d+\.\d+)\s*$", t, re.M):
        w = _f(m.group(5))
        rows.append(row(m.group(1), "Equity", m.group(3), w, "equity"))
        sectors[m.group(3)] = sectors.get(m.group(3), 0) + w
    cash = _f(re.search(r"Call,cash and other current asset [\d,.]+ (-?\d+\.\d+)", t).group(1))
    tot = _f(re.search(r"Total Equity Holdings\s+[\d,.]+ (\d+\.\d+)", t).group(1))
    rows.append(["Call, cash and other current assets", "Cash", "", cash, "cash"])
    unh = "Equity- Unhedged" in t
    return {"sapphire-equity-long-short-fund": {
        "asof": month_end(t), "rows": rows, "aum": round(_f(re.search(r"Total Asset ([\d,.]+) 100", t).group(1)) / 100, 2),
        "sectors": sorted(([k, round(v, 2)] for k, v in sectors.items()), key=lambda v: -v[1]), "expect_equity": tot,
        "buckets": {"long" if unh else "equity": tot, "cash": cash}, "basis": "AMC strategy split" if unh else "Asset classes only",
        "note": "The AMC reports all of its equity as unhedged." if unh else "The AMC does not disclose how much of its equity is hedged."}}


def wsif(blob):
    out = {}
    for x in pdf_pages(blob):
        if "Equity Shares (Top 10)" not in x:
            continue
        slug = "wsif-equity-ex-top-100-long-short-fund" if "Ex-Top 100" in x else "wsif-equity-long-short-fund"
        part = x[x.index("Equity Shares (Top 10)"):]
        rows, pend, kind, sectors = [], "", "equity", []
        for ln in part.split("\n")[1:]:
            s = clean(ln)
            if re.match(r"(Sector Holdings|Holdings % of NAV|Data as on|AUM Details|Fund Features|NAV$|\d$)", s):
                kind, pend = ("sector" if s.startswith("Sector") else None), ""
                continue
            h = re.match(r"(Futures|Options) (-?\d+\.\d+)%$", s)
            if h:
                kind, pend = {"F": "future", "O": "option"}[s[0]], ""
                continue
            if "Treps/" in s:
                kind, pend = "cash", ""
                continue
            m = re.match(r"^(.+?) (-?\d+\.\d+)%$", s)
            if not m:
                pend = s if kind in ("equity", "option", "future") else ""
                continue
            n, w = (pend + " " + m.group(1)).strip(), _f(m.group(2))
            pend = ""
            if kind == "cash":
                rows.append(["TREPS, cash and net current assets", "Cash", "", w, "cash"])
                kind = None
            elif kind == "sector":
                sectors.append([n, w])
            elif kind:
                rows.append(row(n, "Equity" if kind == "equity" else "Derivative", "", w, kind))
        eq = round(sum(v for _, v in sectors), 2)
        cash = next((r[3] for r in rows if r[4] == "cash"), None)
        rec = {"asof": month_end(x), "rows": rows, "sectors": sectors, "aum": crore(r"Month end AUM\(Cr\) ₹", x), "partial": "top 10 shares and its main futures and options"}
        if cash is not None and 90 <= eq + cash <= 105:
            rec.update(buckets={"equity": eq, "cash": cash, "other": round(sum(r[3] for r in rows if r[4] in ("future", "option")), 2)}, basis="Asset classes only",
                       note="Equity is the sum of the AMC's sector table. 'Other' is the net futures and options it lists. The AMC does not say how much of the equity is hedged.")
        out[slug] = rec
    return out


# ------------------------------------------------------------------ workbooks (Tata Titanium, 360 ONE Dyna, Invesco Summit)
BOOK_SLUGS = [(r"titanium active asset", "titanium-active-asset-allocator"), (r"titanium equity", "titanium-equity"), (r"titanium hybrid", "titanium-hybrid"),
              (r"dynasif equity ex", "dyna-equity-ex-top-100"), (r"dynasif active asset", "dyna-active-asset-allocator"), (r"dynasif equity", "dyna-equity"),
              (r"summit active asset", "summit-active-asset-allocator"), (r"summit equity", "summit-equity"),
              (r"platinum hybrid", "platinum-hybrid"), (r"select equity ex", "select-equity-ex-top-100")]


def workbook(blob):
    import openpyxl
    out = {}
    wb = openpyxl.load_workbook(io.BytesIO(blob), data_only=True)
    for ws in wb:
        grid = [list(r) for r in ws.iter_rows(values_only=True)]
        head = "\n".join(" ".join(str(c) for c in r if c is not None) for r in grid[:14])
        slug = next((s for rx, s in BOOK_SLUGS if re.search(rx, re.sub(r"\s*-\s*", " ", head), re.I)), None)
        hi = next((i for i, r in enumerate(grid) if any(re.match(r"name of the instrument", str(c or ""), re.I) for c in r)), None)
        if not slug or hi is None:
            continue
        low = [str(c or "").strip().lower() for c in grid[hi]]
        cn = next(i for i, c in enumerate(low) if c.startswith("name of the instrument"))
        cw = next(i for i, c in enumerate(low) if re.search(r"% (to|of) n", c))
        cs = next((i for i, c in enumerate(low) if "industry" in c), None)
        scale = 100 if "rounded" in low[cw] else 1
        tot = next((r[cw] for r in grid[hi + 1:] if cw < len(r) and re.match(r"(net assets|grand total)$", clean(r[cn] or "").lower())), None)
        if isinstance(tot, (int, float)) and 0.98 < tot < 1.02:  # weights written as fractions of 1
            scale = 100
        rows, kind, net, sectors, comm_fut = [], "equity", None, {}, False
        optioned = set()  # every stock with an option line, even one that rounds to 0.00%
        for r in grid[hi + 1:]:
            nm = r[cn] if cn < len(r) else None
            w = r[cw] if cw < len(r) else None
            s = clean(nm) if nm not in (None, "") else ""
            if not s:
                continue
            lo = s.lower()
            isn = isinstance(w, (int, float)) and not isinstance(w, bool)
            if re.match(r"(net assets|grand total)$", lo):
                mv = r[cw - 1]
                net = mv if isinstance(mv, (int, float)) else None
                break
            if re.match(r"(sub ?total|total|portfolio total)\b|.*\btotal$", lo):
                continue
            if re.match(r"(cash and other )?net (current|receiv)|cash and other net", lo) and isn:
                rows.append([s, "Cash", "", w * scale, "cash"])
                continue
            o = re.match(r"(.+?)\s+(?:January|February|March|April|May|June|July|August|September|October|November|December) 20\d\d Options?$", s)
            if o:
                optioned.add(o.group(1))
            if not isn:
                for rx, k in ((r"commodit|gold|silver", "commodity"), (r"equity &", "equity"), (r"\(a\) index|index ?/ ?stock future|\(a\)index|^\(?f\) derivative", "future"),
                              (r"index ?/ ?stock option", "option"), (r"invit|reit", "reit"), (r"mutual fund", "cash"), (r"treps|repo|margin", "cash"),
                              (r"debt instr|government sec|debenture|money market|commercial paper|treasury|certificate|securitised|bonds", "fixed")):
                    if re.search(rx, lo):
                        kind = k
                        comm_fut = k == "commodity" and "deriv" in lo or k == "commodity" and "future" in lo
                        break
                continue
            w = w * scale
            col = clean(r[cs]) if cs is not None and cs < len(r) and r[cs] else ""
            col = "" if col in ("NA", "Long", "Short", "Call", "Put", "Index Future", "Stock Future") else col
            isin = next((str(c) for c in r if isinstance(c, str) and re.match(r"IN[EF0-9][A-Z0-9]{9}$", c.strip())), "")
            fund = isin.startswith("INF") or re.search(r"\bfund\b", lo) and kind != "reit"
            if re.match(r"(i\) )?(repo|treps|triparty repo|reverse repo|margin)", lo) or (fund and not R_REIT.search(s)):
                gold = re.search(r"gold|silver", lo)
                rows.append([re.sub(r"^I\) ", "", s).title() if lo.startswith("i)") else s, "Commodity" if gold else "Cash", "", w, "commodity" if gold else "cash"])
                continue
            if abs(w) < 0.005:
                continue
            k = kind
            if re.search(r"\b(future|fut)\b", lo) and kind != "commodity":
                k = "future"
            elif re.search(r"\b(call|put|option)\b", lo) and not isin:
                k = "option"
            elif re.match(r"futcom_|gold|silver", lo):
                k = "commodity"
            if k == "future" or k == "option":
                s = re.sub(r"\s+\d+(\.\d+)? (Call|Put)\b", r" (\2)", s)
                s = re.sub(r"\s+(January|February|March|April|May|June|July|August|September|October|November|December) 20\d\d( Future| Option)?s?$", "", s)
                cp = next((str(c).strip() for c in r if str(c).strip() in ("Call", "Put")), None)
                if cp:
                    s += f" ({cp})"
            if k == "commodity":
                s = re.sub(r"^FUTCOM_([A-Z]+)_(\S+)", lambda m: f"{m.group(1).title()} futures {m.group(2)}", s)
                if "futures" in s or w < 0 or comm_fut:
                    k, col = "future", "Commodity"
                    s = s if "futures" in s else s + " futures"
            cls = {"equity": "Equity", "future": "Derivative", "option": "Derivative", "fixed": "Debt", "reit": "REIT / InvIT", "commodity": "Commodity", "cash": "Cash"}[k]
            if k == "fixed":
                s = re.sub(r"\s+\(\d\d/\d\d/\d{4}\)$", lambda m: m.group(0), s)
            x = row(s, cls, col, w, k)
            rows.append(x)
            if x[4] == "equity" and col:
                sectors[col] = sectors.get(col, 0) + w
        if not any(x[4] == "future" for x in rows):  # futures and options listed only in the disclosure tables under the total
            wc = un = None
            for r in grid[hi + 1:]:
                cells = [clean(c or "") for c in r]
                if "Underlying" in cells:
                    wc = next((i for i, c in enumerate(cells) if c.lower().startswith("% to net")), None)
                    un = cells.index("Underlying")
                    continue
                side = next((c.lower() for c in cells if c.lower() in ("long", "short", "call", "put")), None)
                if side in ("call", "put") and wc is None and un is not None and cells[un]:
                    optioned.add(cells[un])
                elif side in ("long", "short") and wc is not None and isinstance(r[wc], (int, float)):
                    rows.append(row(cells[un], "Derivative", "", r[wc] * scale, "future"))
        merged = []
        seen = {}
        for r in rows:  # many option strikes on one stock become one line
            key = (r[0], r[4])
            if r[4] in ("option", "future") and key in seen:
                seen[key][3] += r[3]
            else:
                r = list(r)
                seen[key] = r
                merged.append(r)
        merged = [r[:3] + [round(r[3], 2)] + r[4:] for r in merged if abs(r[3]) >= 0.005]
        out[slug + "-long-short-fund"] = {"asof": month_end(head) or month_end("\n".join(" ".join(str(c) for c in r if c is not None) for r in grid)), "rows": merged, "aum": round(net / 100, 2) if net else None, "expect_grand": 100, "optioned": sorted(optioned),
                                          "sectors": sorted(([a, round(b, 2)] for a, b in sectors.items()), key=lambda v: -v[1])}
    return out


# ------------------------------------------------------------------ acceptance test
def check(rec):
    """List of problems; an empty list means the record can be stored."""
    bad, rows = [], rec.get("rows") or []
    if not rec.get("asof"):
        bad.append("no month-end date found")
    if len(rows) < 8:
        bad.append(f"only {len(rows)} rows")
    seen = set()
    for r in rows:
        if re.search(r"\btotal$", r[0], re.I) and "not itemised" not in r[0]:
            bad.append(f"subtotal line: {r[0]}")
        if not r[0] or re.search(r"[\u0400-\u04FF]", r[0]):
            bad.append(f"unreadable name: {r[0]!r}")
        k = (r[0].lower(), r[2], r[3], r[4])
        if k in seen and r[4] in ("equity", "reit"):
            bad.append(f"listed twice: {r[0]}")
        seen.add(k)
        if abs(r[3]) > 45:
            bad.append(f"weight {r[3]} for {r[0]}")
    s = lambda *ks: sum(r[3] for r in rows if r[4] in ks)
    if "expect_equity" in rec and rec["expect_equity"] is not None:
        got = s("equity") + (sum(r[3] for r in rows if r[4] == "reit") if rec.get("basis") == "Worked out from holdings" else 0)
        if abs(got - rec["expect_equity"]) > 0.6:
            bad.append(f"equity rows add to {got:.2f}, document says {rec['expect_equity']:.2f}")
    if "expect_fixed" in rec and abs(s("fixed") - rec["expect_fixed"]) > 0.6:
        bad.append(f"fixed-income rows add to {s('fixed'):.2f}, document says {rec['expect_fixed']:.2f}")
    if rec.get("expect_grand"):
        n = s("equity", "fixed", "cash", "reit", "commodity")
        o = s("option")
        if min(abs(n - 100), abs(n + o - 100), abs(n + o + s("future") - 100)) > 1.0:
            bad.append(f"portfolio adds to {n:.2f} (with options {n + o:.2f}), not 100")
    if not (rec.get("partial") or rec.get("buckets") or rec.get("eq_status")):   # a full list that stops short means a line was not read
        n = s("equity", "fixed", "cash", "reit", "commodity")
        if max(n, n + s("future", "option")) < 97:
            bad.append(f"the full list adds to only {n:.2f}")
    top = sorted((r[3] for r in rows if r[4] in ("equity", "fixed", "reit", "commodity") and "not itemised" not in r[0]), reverse=True)[:10]
    if sum(top) > 100:
        bad.append(f"top 10 add to {sum(top):.1f}%")
    return bad


# document -> parser, by a phrase that only that AMC's file contains
FACTSHEETS = [("altiva-hybrid", altiva_hybrid), ("altiva-equity-ex", altiva_ext), ("altiva-equity-long", altiva_equity), ("apex", apex), ("arthaya", arthaya),
              ("arudha", arudha), ("infinity", infinity), ("magnum", magnum), ("prism", prism), ("sapphire", sapphire), ("wsif", wsif), ("isif", isif),
              ("qsif", qsif), ("redhex", redhex), ("diviniti", diviniti)]
