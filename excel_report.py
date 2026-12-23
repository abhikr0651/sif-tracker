"""Writes the formatted SIF Tracker workbook."""
from datetime import datetime

from openpyxl import Workbook
from openpyxl.formatting.rule import ColorScaleRule, CellIsRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

import config
import strategy_split
from allocation import basis_label, market_text

FONT = "Arial"
# House palette (config.py), with tints
TEAL = config.TEAL.lstrip("#")
COPPER20 = "F8E9DC"
LIGHT = "E6EFEE"
BAND = "F7F9F8"
GREEN = "1B7444"
RED = "B5352A"
thin = Side(style="thin", color="D9D5CC")
BORDER = Border(left=thin, right=thin, top=thin, bottom=thin)

PCT = '+0.00%;-0.00%;0.00%'
PCT_PLAIN = '0.00%'
DATE = "d mmm yyyy"

F_TITLE = Font(name=FONT, size=16, bold=True, color=TEAL)
F_SUB = Font(name=FONT, size=9, italic=True, color="595959")
F_HDR = Font(name=FONT, size=10, bold=True, color="FFFFFF")
F_BODY = Font(name=FONT, size=10)
F_BOLD = Font(name=FONT, size=10, bold=True)
F_SEC = Font(name=FONT, size=12, bold=True, color=TEAL)
F_LINK = Font(name=FONT, size=10, color="0563C1", underline="single")
FILL_HDR = PatternFill("solid", fgColor=TEAL)
FILL_BAND = PatternFill("solid", fgColor=BAND)
FILL_LIGHT = PatternFill("solid", fgColor=LIGHT)
FILL_NEW = PatternFill("solid", fgColor=COPPER20)


def _date(iso):
    """A real Excel date from '2026-12-22' or '30 Nov 2026'; anything else stays text."""
    for fmt in ("%Y-%m-%d", "%d %b %Y"):
        try:
            return datetime.strptime(str(iso or "")[:11].strip(), fmt)
        except ValueError:
            pass
    return iso or None


def _d(iso):
    d = _date(iso)
    return f"{d.day} {d:%b %Y}" if isinstance(d, datetime) else str(d or "")


def _title(ws, title, subtitle):
    ws["A1"] = title
    ws["A1"].font = F_TITLE
    ws["A2"] = subtitle
    ws["A2"].font = F_SUB
    ws.sheet_view.showGridLines = False


def _table(ws, top, cols, rows, widths=None, new_flags=None, wrap_cols=()):
    """cols: list of (header, key, number_format or None). Returns (first_data_row, last_data_row)."""
    for j, (h, _, _) in enumerate(cols, 1):
        c = ws.cell(row=top, column=j, value=h)
        c.font, c.fill, c.border = F_HDR, FILL_HDR, BORDER
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[top].height = 32
    for i, r in enumerate(rows):
        rr = top + 1 + i
        band = FILL_BAND if i % 2 else None
        for j, (h, key, fmt) in enumerate(cols, 1):
            v = r.get(key) if isinstance(r, dict) else r[j - 1]
            v = _date(v) if fmt == DATE else None if v == "" else v
            c = ws.cell(row=rr, column=j, value=v)
            c.font, c.border = F_BODY, BORDER
            if fmt:
                c.number_format = fmt
            if band:
                c.fill = band
            if key in wrap_cols:
                c.alignment = Alignment(wrap_text=True, vertical="top")
            elif fmt:
                c.alignment = Alignment(horizontal="right")
        if new_flags and new_flags[i]:
            ws.cell(row=rr, column=1).fill = FILL_NEW
    if widths:
        for j, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(j)].width = w
    last = top + len(rows)
    if rows:
        ws.auto_filter.ref = f"A{top}:{get_column_letter(len(cols))}{last}"
    ws.freeze_panes = ws.cell(row=top + 1, column=1)
    return top + 1, last


def _returns_formatting(ws, col_letters, first, last):
    for L in col_letters:
        rng = f"{L}{first}:{L}{last}"
        ws.conditional_formatting.add(rng, ColorScaleRule(
            start_type="percentile", start_value=5, start_color="F6CFB4",
            mid_type="num", mid_value=0, mid_color="FFFFFF",
            end_type="percentile", end_value=95, end_color="A6CBC7"))
        ws.conditional_formatting.add(rng, CellIsRule(operator="lessThan", formula=["0"], font=Font(name=FONT, color=RED)))
        ws.conditional_formatting.add(rng, CellIsRule(operator="greaterThan", formula=["0"], font=Font(name=FONT, color=GREEN)))


PERF_COLS = [
    ("Fund (SIF)", "name", None),
    ("AMC", "amc", None),
    ("Category", "category", None),
    ("Structure", "structure", None),
    ("First NAV", "inception", DATE),
    ("NAV (₹)", "nav", "#,##0.0000"),
    ("NAV Date", "nav_date", DATE),
    ("1D", "r1d", PCT),
    ("1W", "r1w", PCT),
    ("1M", "r1m", PCT),
    ("3M", "r3m", PCT),
    ("6M", "r6m", PCT),
    ("1Y", "r1y", PCT),
    ("Since Launch (Abs)", "si_abs", PCT),
    ("Since Launch (CAGR)", "si_cagr", PCT),
    ("Volatility (Ann.)", "vol", PCT_PLAIN),
    ("Max Drawdown", "max_dd", PCT),
    ("AUM (₹ Cr)", "aum_cr", "#,##0"),
    ("AUM As Of", "aum_date", DATE),
    ("TER Regular", "ter_reg", PCT_PLAIN),
    ("TER Direct", "ter_dir", PCT_PLAIN),
    ("TER Date", "ter_date", DATE),
    ("Min Investment", "min_inv", None),
    ("Exit Load", "exit_load", None),
    ("Risk Band", "risk_band", None),
    ("Status", "status", None),
]
RETURN_KEYS = ["r1d", "r1w", "r1m", "r3m", "r6m", "r1y", "si_abs", "si_cagr", "max_dd"]


def write_workbook(path, ctx):
    funds = ctx["funds"]
    asof = ctx["asof_label"]
    src = f"NAVs: AMFI · Regular plan, Growth option · Data as of {asof} · Generated {ctx['generated']} IST"
    wb = Workbook()

    # -------------------------------------------------------------- Performance
    ws = wb.active
    ws.title = "Performance"
    _title(ws, "SIF Performance Tracker", src + " · Shaded = new fund · In name order within each category; the order is not a rating")
    widths = [46, 36, 34, 12, 13, 12, 13, 9, 9, 9, 9, 9, 9, 11, 11, 10, 10, 10, 13, 9, 9, 13, 18, 46, 10, 16]
    first, last = _table(ws, 4, PERF_COLS, funds, widths, [f["is_new"] for f in funds])
    letters = {k: get_column_letter(j) for j, (_, k, _) in enumerate(PERF_COLS, 1)}
    _returns_formatting(ws, [letters[k] for k in RETURN_KEYS], first, last)
    ws.cell(row=3, column=1, value="Returns are not annualised, except CAGR. Since launch is measured from the issue price (₹10 / ₹1,000). "
            "Blank = fund not old enough for that period. Past performance does not show future results.").font = F_SUB
    ws.freeze_panes = "B5"

    # ------------------------------------------------------------------ Summary
    sm = wb.create_sheet("Summary", 0)
    _title(sm, f"{config.SITE_NAME}: summary", src)
    sm["A3"] = f"For information and learning only. Not investment advice. See the About sheet. {config.SITE_URL}"
    sm["A3"].font = F_SUB
    for col, w in zip("ABCDEFGH", [62, 14, 16, 12, 12, 12, 12, 14]):
        sm.column_dimensions[col].width = w

    am, fr = ctx.get("amfi"), ctx.get("fresh") or {}
    fresh = f", {fr['aum']} of {fr['due']} at {_d(fr['month_end'])}" if fr else ""
    own_aum = [f["aum_cr"] for f in funds if f["aum_cr"]]
    kpis = [
        ("Live SIF strategies", len(funds), "0"),
        ("Fund houses with a live SIF", len({f["amc"] for f in funds}), "0"),
        *([(f"Industry AUM (₹ Cr, AMFI, {_d(am['asof'])}, {am['n']} strategies)", am["total"], "#,##0")] if am else []),
        (f"Sum of the funds' own AUM (₹ Cr){fresh}", sum(own_aum), "#,##0"),
        ("NFOs open now", len(ctx["live_nfos"]), "0"),
        ("NFOs announced", len(ctx["upcoming_nfos"]), "0"),
        ("New funds (first NAV in the last 30 days)", sum(f["is_new"] for f in funds), "0"),
    ]
    sm["A4"] = "Key numbers"
    sm["A4"].font = F_SEC
    for i, (lbl, fml, fmt) in enumerate(kpis):
        r = 5 + i
        a, b = sm.cell(row=r, column=1, value=lbl), sm.cell(row=r, column=2, value=fml)
        a.font, b.font = F_BODY, F_BOLD
        a.fill = b.fill = FILL_LIGHT
        a.border = b.border = BORDER
        b.number_format = fmt
        b.alignment = Alignment(horizontal="right")

    # Category summary: plain values, so previews and other spreadsheet apps show them too
    r0 = 7 + len(kpis)
    sm.cell(row=r0 - 1, column=1, value="Category snapshot (averages of the funds that have a return for the period)").font = F_SEC
    hdr = ["Category", "Funds", f"AUM (₹ Cr){', AMFI ' + _d(am['asof']) if am else ''}", "Avg 1W", "Avg 1M", "Avg 3M", "Avg 6M", "Avg since launch"]
    for j, h in enumerate(hdr, 1):
        c = sm.cell(row=r0, column=j, value=h)
        c.font, c.fill, c.border = F_HDR, FILL_HDR, BORDER
        c.alignment = Alignment(horizontal="center", wrap_text=True, vertical="center")
    sm.row_dimensions[r0].height = 30
    keys = ("r1w", "r1m", "r3m", "r6m", "si_abs")
    rows = []
    for cat in (c["name"] for c in ctx["categories"]):
        g = [f for f in funds if f["category"] == cat]
        aum = am["categories"][cat]["aum"] if am and cat in am["categories"] else sum(f["aum_cr"] or 0 for f in g)
        rows.append([cat, len(g), aum] + [ctx["averages"][cat][k][0] for k in keys])
    mean = lambda v: sum(v) / len(v) if v else None
    rows.append(["All SIFs", len(funds), sum(r[2] for r in rows)] + [mean([f[k] for f in funds if f[k] is not None and not f["stale"]]) for k in keys])
    for i, vals in enumerate(rows):
        for j, (v, fm) in enumerate(zip(vals, [None, "0", "#,##0", PCT, PCT, PCT, PCT, PCT]), 1):
            c = sm.cell(row=r0 + 1 + i, column=j, value=v)
            c.font, c.border = F_BOLD if i == len(rows) - 1 else F_BODY, BORDER
            if fm:
                c.number_format = fm
                c.alignment = Alignment(horizontal="right")
            if i == len(rows) - 1:
                c.fill = FILL_LIGHT
            elif i % 2:
                c.fill = FILL_BAND
    r = r0 + len(rows)
    _returns_formatting(sm, list("DEFGH"), r0 + 1, r - 1)

    # Market indices
    if ctx["benchmarks"]:
        r += 3
        sm.cell(row=r - 1, column=1, value="Market indices (NSE closing values; price indices, dividends not included)").font = F_SEC
        for j, h in enumerate(["Index", "As of", "1D", "1W", "1M", "3M", "6M"], 1):
            c = sm.cell(row=r, column=j, value=h)
            c.font, c.fill, c.border = F_HDR, FILL_HDR, BORDER
            c.alignment = Alignment(horizontal="center")
        for b in ctx["benchmarks"]:
            r += 1
            for j, (v, fm) in enumerate([(b["label"], None), (_date(b["date"]), DATE)] + [(b[k], PCT) for k in ("r1d", "r1w", "r1m", "r3m", "r6m")], 1):
                c = sm.cell(row=r, column=j, value=v)
                c.font, c.border = F_BODY, BORDER
                if fm:
                    c.number_format = fm
    r += 1

    # What's new
    r += 1
    sm.cell(row=r, column=1, value="What's new (last 30 days)").font = F_SEC
    hdrs = [("Detail", 1), ("Date", 2), ("Type", 3)]
    for h, col in hdrs:
        c = sm.cell(row=r + 1, column=col, value=h)
        c.font, c.fill, c.border = F_HDR, FILL_HDR, BORDER
    if not ctx["events"]:
        sm.cell(row=r + 2, column=1, value="No changes recorded yet. This list fills as new funds, NFOs and filings appear.").font = F_SUB
    for i, e in enumerate(ctx["events"]):
        rr = r + 2 + i
        for col, v in ((1, e["detail"]), (2, _date(e["date"])), (3, e["type"])):
            c = sm.cell(row=rr, column=col, value=v)
            c.font, c.border = F_BODY, BORDER
            c.alignment = Alignment(wrap_text=col == 1, vertical="top")
            if col == 2:
                c.number_format = DATE

    # ---------------------------------------------------------- Monthly returns
    mr = wb.create_sheet("Monthly Returns")
    months = ctx["months"]
    _title(mr, "Calendar-month returns", "Month-end NAV to month-end NAV (first month from the issue price). The current month is month to date. " + src)
    cols = [("Fund (SIF)", "name", None), ("Category", "category", None)] + [(m["label"], m["key"], PCT) for m in months]
    rows = [dict(name=f["name"], category=f["category"], **{m["key"]: f["monthly"].get(m["key"]) for m in months}) for f in funds]
    first_m, last_m = _table(mr, 4, cols, rows, [44, 30] + [9] * len(months))
    _returns_formatting(mr, [get_column_letter(3 + i) for i in range(len(months))], first_m, last_m)
    mr.freeze_panes = "C5"

    # ------------------------------------------------------- NFOs and filings
    checked = ctx.get("checked") or {}
    cols = [("Fund", "name", None), ("Category", "category", None), ("AMC", "amc", None), ("Opens", "open_date", DATE), ("Closes", "close_date", DATE), ("Offer document", "doc", None)]
    for sheet, title, rows, note in (
            ("Live NFOs", "NFOs open for subscription", ctx["live_nfos"], "No NFO is open today."),
            ("Upcoming NFOs", "NFOs announced, not yet open", ctx["upcoming_nfos"], "No NFO dates have been published on AMFI. See 'SEBI Filings' for the pipeline."),
            ("Closed NFOs", "NFO closed, no NAV yet", ctx["closed_nfos"], "None.")):
        ws2 = wb.create_sheet(sheet)
        _title(ws2, title, f"Source: AMFI's list of SIF strategies, last checked {_d(checked.get('nfo'))}")
        first_n, _ = _table(ws2, 4, cols, rows, [50, 34, 34, 14, 14, 60])
        if not rows:
            ws2.cell(row=first_n, column=1, value=note).font = F_SUB
        for i, n in enumerate(rows):
            if n.get("doc"):
                c = ws2.cell(row=first_n + i, column=6)
                c.value, c.hyperlink, c.font = "Offer document on AMFI", n["doc"], F_LINK

    fl = wb.create_sheet("SEBI Filings")
    old = any(not x["url"] for x in ctx["filings"])
    _title(fl, "SIF strategies filed with SEBI", f"A draft is filed before an NFO; a filing does not mean the fund will launch. Source: SEBI's list of filings, last checked {_d(checked.get('filings'))}."
           + (" Filings marked 'Third-party note' were noted from a third-party tracker before 21 Dec 2026." if old else ""))
    rows = [{**x, "source": "SEBI page" if x["url"] else "Third-party note"} for x in ctx["filings"]]
    first_f, _ = _table(fl, 4, [("Strategy", "name", None), ("Category", "category", None), ("AMC", "amc", None), ("Filed on", "filed_on", DATE), ("Status", "status", None), ("Source", "source", None)],
                        rows, [50, 34, 34, 14, 18, 20])
    for i, x in enumerate(rows):
        if x["url"]:
            c = fl.cell(row=first_f + i, column=6)
            c.hyperlink, c.font = x["url"], F_LINK

    # ------------------------------------------------------------ Fund details
    fd = wb.create_sheet("Fund Details")
    _title(fd, "Fund facts", src)
    cols = [("Fund (SIF)", "name", None), ("AMC", "amc", None), ("Category", "category", None),
            ("Structure", "structure", None), ("Subscription", "subscription", None), ("Redemption", "redemption", None),
            ("Min Investment", "min_inv", None), ("Exit Load", "exit_load", None), ("Risk Band", "risk_band", None),
            ("Benchmark", "benchmark", None), ("Fund Managers", "managers", None),
            ("Objective", "objective", None), ("Limits in the offer document", "portfolio", None),
            ("Facts From", "facts_src", None), ("Checked On", "facts_checked", DATE), ("AMC Factsheet / Document", "factsheet", None)]
    wrap = ("objective", "portfolio", "managers", "redemption", "exit_load", "min_inv", "benchmark", "subscription", "facts_src")
    first_d, last_d = _table(fd, 4, cols, funds, [46, 34, 34, 12, 18, 30, 24, 40, 16, 34, 40, 60, 46, 30, 13, 40], wrap_cols=wrap)
    for i in range(len(funds)):
        fd.cell(row=first_d + i, column=1).alignment = Alignment(vertical="top")
        c, docs = fd.cell(row=first_d + i, column=len(cols)), (funds[i].get("amc_docs") or {}).get("links") or []
        if docs:
            c.value, c.hyperlink = docs[0]
            c.font = F_LINK
    fd.freeze_panes = "B5"

    # -------------------------------------------------------------------- TER
    tr = wb.create_sheet("TER")
    _title(tr, "Total expense ratio: Regular and Direct plans", "Yearly cost as a share of assets, already taken out of the NAV. The source and date are shown for each fund.")
    rows = [{**f, "spread": f["ter_reg"] - f["ter_dir"] if f["ter_reg"] and f["ter_dir"] else None} for f in funds]
    _table(tr, 4, [("Fund (SIF)", "name", None), ("AMC", "amc", None), ("Category", "category", None), ("TER Regular", "ter_reg", PCT_PLAIN), ("TER Direct", "ter_dir", PCT_PLAIN),
                   ("Difference", "spread", PCT_PLAIN), ("Date", "ter_date", DATE), ("Source", "ter_src", None)], rows, [46, 34, 34, 12, 12, 12, 14, 26])

    # ------------------------------------------------------------- Allocation
    al = wb.create_sheet("Allocation", 2)
    _title(al, "Strategic asset allocation",
           "% of the fund. Fund house limit = what the offer document allows, counting derivatives. Fund house plan = the split in its own presentation or factsheet; it can change with the market. "
           "Held = lowest and highest level in past month-end portfolios (see Read from): history, not a limit. Now = latest portfolio. "
           "Open to the market = net equity. Third-party figures could not be checked against the fund house.")
    rows = []
    for f in funds:
        a = f.get("allocation") or {}
        amc, now = a.get("amc") or {}, a.get("now") or {}
        lines = [("Fund house limit", x, None, "Offer document (ISID)") for x in amc.get("limits", [])]
        if amc.get("short"):
            lines.append(("Fund house limit", ["of which unhedged shorts", 0, amc["short"]], None, "Offer document (ISID)"))
        lines += [("Fund house plan", x, (amc.get("plan_now") or {}).get(x[0]), amc.get("plan_src", "")) for x in amc.get("plan", [])]
        if not (amc and a.get("basis") == "plan"):
            held = basis_label(a) if a.get("third") else "Held, first portfolio" if a.get("basis") == "first" else "Held" if a.get("basis") == "kept" else basis_label(a)
            lines += [(held, x, now.get(x[0]), a.get("read", "")) for x in a.get("sleeves", [])]
        s = a["sources"]
        srcs = [x for x in [amc.get("doc"), amc.get("plan_url")] if x]
        srcs += [u or n for n, u in s["own"] if u not in srcs] + s["text"]
        third = ("Third-party trackers" + ("" if a.get("third") else ", earlier months") + ":\n" + "\n".join(s["third"])) if s["third"] else ""
        approach = " ".join(x for x in [a.get("approach", ""), amc.get("note", ""), a.get("open_note", ""), f"Plan by market: {market_text(amc)}." if amc.get("market") else ""] if x)
        for i, (basis, (lab, lo, hi), cur, read) in enumerate(lines):
            rows.append({"name": f["name"], "category": f["category"], "basis": basis,
                         "sleeve": lab, "lo": lo / 100, "hi": hi / 100, "now": cur / 100 if cur is not None else None,
                         "net": a["net_equity"] / 100 if i == 0 and a.get("net_equity") is not None else None, "read": read,
                         "approach": approach if i == 0 else "",
                         "tools": ", ".join(a.get("tools", [])) if i == 0 else "",
                         "src": "\n".join(srcs) if i == 0 else "", "third": third if i == 0 else "", "_first": i == 0})
    cols = [("Fund (SIF)", "name", None), ("Category", "category", None), ("What this is", "basis", None),
            ("Sleeve / asset class", "sleeve", None), ("Min", "lo", "0.0%;-0.0%;0%"), ("Max", "hi", "0.0%"), ("Now", "now", "0.0%;-0.0%;0%"),
            ("Open to the market", "net", "0.0%;-0.0%;0%"), ("Read from", "read", None),
            ("Approach", "approach", None), ("Strategies used", "tools", None), ("Fund house, AMFI and SEBI sources", "src", None), ("Third-party sources", "third", None)]
    first_a, _ = _table(al, 4, cols, rows, [46, 34, 20, 46, 8, 8, 8, 11, 26, 60, 40, 60, 60],
                        wrap_cols=("approach", "tools", "src", "third", "sleeve", "read"))
    for i, r in enumerate(rows):
        rr = first_a + i
        for j in range(1, len(cols) + 1):
            c = al.cell(row=rr, column=j)
            c.fill = PatternFill(fill_type=None)
            c.alignment = Alignment(wrap_text=j in (4, 9, 10, 11, 12, 13), vertical="top", horizontal="right" if j in (5, 6, 7, 8) else None)
            if r["_first"]:
                c.border = Border(left=thin, right=thin, bottom=thin, top=Side(style="medium", color=TEAL))
        if r["_first"]:
            al.cell(row=rr, column=1).font = F_BOLD
    al.freeze_panes = "B5"

    # ------------------------------------------------------------- Strategy
    st = wb.create_sheet("Strategy", 3)
    _title(st, "Strategy and differentiators",
           "How each SIF invests, summarised from fund house presentations, factsheets and scheme documents. Net equity = shares after hedges and shorts, from the latest portfolio or factsheet."
           + (" Est. equity exposure = beta of daily NAV to the NIFTY 500 over the last 3 months: an estimate." if ctx["show_index"] else ""))
    rows = []
    why = ctx.get("why", {})
    seen = set()
    for f in funds:
        p = f.get("strategy") or {}
        net = p.get("net")
        cat = f["category"]
        rows.append({"name": f["name"], "category": cat, "style": p.get("style", ""),
                     "net": (net["v"] / 100) if net else None, "net_asof": net["asof"] if net else None, "beta": (p["beta"]["v"] / 100) if p.get("beta") else None,
                     "r3m": f.get("r3m"), "r6m": f.get("r6m"), "vol": f.get("vol"),
                     "engine": p.get("engine", ""), "exposure": p.get("exposure", ""), "shorts": p.get("shorts", ""),
                     "selection": p.get("selection", ""), "edge": p.get("edge", ""), "watch": p.get("watch", ""),
                     "src": "\n".join(p.get("src", [])), "tax": ((f.get("tax") or {}).get("label", "") + ". Short-term: " + (f.get("tax") or {}).get("stcg", "") + ". Long-term: " + (f.get("tax") or {}).get("ltcg", "") + ". Basis: " + (f.get("tax") or {}).get("basis", "")) if f.get("tax") else "",
                     "why": "\n".join("• " + w for w in why.get(cat, [])) if cat not in seen else ""})
        seen.add(cat)
    cols = [("Fund (SIF)", "name", None), ("Category", "category", None), ("Style", "style", None),
            ("Net equity", "net", "0.0%"), ("As of", "net_asof", DATE), ("Est. equity exposure (beta to NIFTY 500, 3M)", "beta", "0%"), ("3M", "r3m", "0.00%"), ("6M", "r6m", "0.00%"),
            ("Volatility", "vol", "0.0%"), ("Where returns come from", "engine", None), ("Net exposure", "exposure", None),
            ("Shorts and hedges", "shorts", None), ("Stock selection", "selection", None),
            ("What sets it apart", "edge", None), ("How it behaves", "watch", None), ("Tax", "tax", None), ("Based on", "src", None),
            ("Why returns differ in this category", "why", None)]
    widths = [46, 24, 18, 10, 13, 12, 9, 9, 9, 40, 44, 40, 40, 40, 40, 44, 32, 70]
    if not ctx["show_index"]:
        i = [c[1] for c in cols].index("beta")
        cols.pop(i), widths.pop(i)
    num_cols = {j for j, c in enumerate(cols, 1) if c[2]}
    wrap = ("tax", "style", "engine", "exposure", "shorts", "selection", "edge", "watch", "src", "why", "category")
    first_s, last_s = _table(st, 4, cols, rows, widths, wrap_cols=wrap)
    for rr in range(first_s, last_s + 1):
        for j in range(1, len(cols) + 1):
            c = st.cell(row=rr, column=j)
            c.alignment = Alignment(wrap_text=True, vertical="top", horizontal="right" if j in num_cols else None)
        st.cell(row=rr, column=1).font = F_BOLD
    st.freeze_panes = "B5"

    # ------------------------------------------------------------- Holdings
    hs = wb.create_sheet("Holdings", 4)
    _title(hs, "Portfolio holdings",
           "Latest month-end portfolio from each fund house's own file. Some list only their top 10 holdings. "
           "Negative weights are short positions. Use the filters to look up a stock across funds.")
    hrows = []
    for f in funds:
        h = f.get("holdings")
        if not h:
            hrows.append({"name": f["name"], "category": f["category"], "asof": None, "hold": f"{f['port']['label']}. {f['port']['text']}"})
            continue
        bucket = {}
        GL = {"long": "Long equity (unhedged)", "hedged": "Hedged equity and arbitrage", "opt": "Equity with options against it", "equity": "Equity (fund house does not say which are hedged)",
              "other": "Gold and silver", "short": "Unhedged short", "fixed": "Fixed income", "cash": "Cash and equivalents", "reit": "REITs and InvITs", "deriv": "Options and futures"}
        for k, rs in ((h.get("split") or {}).get("groups") or {}).items():
            for r in rs:
                bucket.setdefault((r[0], r[1]), []).append(k)
        def label(r):
            ks = set(bucket.get((r[0], r[1]), []))
            return "Part hedged, part unhedged" if "hedged" in ks and ks & {"long", "opt"} else GL.get(next(iter(ks), ""), "")
        for r in h["rows"]:
            hrows.append({"name": f["name"], "category": f["category"], "asof": h["asof"], "hold": r[0], "cls": r[1],
                          "sec": r[2], "w": r[3] / 100, "pos": "" if r[1] == "Cash" else "Short" if r[3] < 0 else "Long", "bucket": label(r), "list": h.get("partial") or "Full list", "src": h["src"]})
    hcols = [("Fund (SIF)", "name", None), ("Category", "category", None), ("Portfolio on", "asof", DATE),
             ("Holding", "hold", None), ("Asset class", "cls", None), ("Sector / rating", "sec", None),
             ("Weight", "w", "0.00%"), ("Long / short", "pos", None), ("Strategy bucket", "bucket", None), ("What the fund house lists", "list", None), ("Source", "src", None)]
    _table(hs, 4, hcols, hrows, [46, 34, 14, 48, 12, 36, 10, 11, 36, 26, 40])
    hs.freeze_panes = "B5"

    # ------------------------------------------------------------- Strategy split
    sp = wb.create_sheet("Strategy Split", 4)
    _title(sp, "Strategy-wise portfolio split",
           "% of net assets from the latest month-end portfolio. Basis: 'AMC strategy split' = as reported by the fund house; "
           "'Gross and net equity' = gross equity less net equity; 'Worked out from holdings' = futures sold matched to the shares they hedge; "
           "'Asset classes only' = the fund house does not say how much equity is hedged.")
    keys = [(k, l) for k, l, _ in strategy_split.BUCKETS]
    srows = []
    for f in funds:
        h = f.get("holdings") or {}
        s = h.get("split")
        row = {"name": f["name"], "category": f["category"], "asof": h.get("asof"),
               "basis": s["basis"] if s else (f"The fund house lists only its {h.get('partial') or 'main holdings'}" if h else f["port"]["label"])}
        for k, _ in keys:
            b = next((x for x in (s or {}).get("buckets", []) if x[0] == k), None)
            row[k] = b[2] / 100 if b else None
        srows.append(row)
    scols = [("Fund (SIF)", "name", None), ("Category", "category", None), ("Portfolio on", "asof", DATE)] + \
            [(l, k, "0.0%") for k, l in keys] + [("Basis", "basis", None)]
    _table(sp, 4, scols, srows, [46, 34, 14] + [13] * len(keys) + [44])
    sp.freeze_panes = "B5"

    # ------------------------------------------------------- About and sources
    ab = wb.create_sheet("About")
    _title(ab, "About this workbook", src)
    ab.column_dimensions["A"].width, ab.column_dimensions["B"].width = 30, 120
    index = [("Index values", "NSE's daily closing file. Price indices, dividends not included.")] if ctx["show_index"] else []
    est = [("Est. equity exposure", "A statistical estimate (beta) from daily NAVs and the NIFTY 500 over 63 trading days. Not published by the fund house.")] if ctx["show_index"] else []
    lines = [
        ("Not advice", "For information and learning only. Nothing here is investment, legal or tax advice, a research report or a recommendation to buy or sell anything."),
        ("Who runs it", "An independent personal project. It is not run under any SEBI registration and is not endorsed by any fund house, AMFI or SEBI."),
        ("Risk", "Investments in SIFs are subject to market risks and you can lose money. Read the fund's latest Investment Strategy Information Document first. Past performance does not show future results."),
        ("Order of lists", "Funds are in name order within each category. The order is not a rating."),
        ("NAVs and returns", "AMFI's daily SIF NAV file and history, Regular plan, Growth option. Returns are calculated for this workbook."),
        ("Expense ratios", "AMFI's daily expense ratio disclosure, unless the TER sheet names another source. The date is beside each figure."),
        ("Portfolios and AUM", "Fund houses' own month-end files. Industry and category AUM: AMFI's monthly report."),
        ("Limits, plans, exit terms", "Scheme documents filed with AMFI, and fund house presentations, factsheets and notices."),
        ("Third-party figures", "Used only where marked 'Third-party'. They could not be checked against the fund house."),
        *index, *est,
        ("Tax", "General information, not advice" + (f". Last reviewed {_d(ctx['tax_checked'])}." if ctx["tax_checked"] else ".")),
        ("More", f"{config.SITE_URL}sources.html"),
        ("Report an error", config.CONTACT_URL),
    ]
    for i, (k, v) in enumerate(lines + [("Note from the last update", x) for x in ctx["errors"]], 4):
        a, b = ab.cell(row=i, column=1, value=k), ab.cell(row=i, column=2, value=v)
        a.font, b.font = F_BOLD, F_BODY
        a.alignment = b.alignment = Alignment(wrap_text=True, vertical="top")
        if v.startswith("http"):
            b.hyperlink, b.font = v, F_LINK

    for s in wb.worksheets:
        s.sheet_properties.tabColor = TEAL if s.title in ("Summary", "Performance", "Allocation", "Strategy", "Strategy Split", "Holdings") else config.COPPER.lstrip("#")
        s.page_setup.orientation = "landscape"
        s.page_setup.fitToWidth = 1
        s.page_setup.fitToHeight = 0
        s.sheet_properties.pageSetUpPr.fitToPage = True
    wb.properties.title, wb.properties.creator = config.SITE_NAME, config.SITE_NAME
    wb.save(path)
