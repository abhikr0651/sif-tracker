"""Writes the formatted SIF Tracker workbook."""
from datetime import datetime

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.formatting.rule import ColorScaleRule, CellIsRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from allocation import BASIS_LABEL, limits_text, market_text

FONT = "Arial"
# Brand palette: Blue 2E3192, Gold CF9C51 (+ tints)
NAVY = "2E3192"
GOLD = "CF9C51"
GOLD20 = "F3E0C5"
LIGHT = "E6E8F3"
BAND = "F7F7FB"
GREEN = "1E7B34"
RED = "C0392B"
thin = Side(style="thin", color="D1D3D4")
BORDER = Border(left=thin, right=thin, top=thin, bottom=thin)

PCT = '+0.00%;-0.00%;0.00%'
PCT_PLAIN = '0.00%'

F_TITLE = Font(name=FONT, size=16, bold=True, color=NAVY)
F_SUB = Font(name=FONT, size=9, italic=True, color="595959")
F_HDR = Font(name=FONT, size=10, bold=True, color="FFFFFF")
F_BODY = Font(name=FONT, size=10)
F_BOLD = Font(name=FONT, size=10, bold=True)
F_SEC = Font(name=FONT, size=12, bold=True, color=NAVY)
F_LINK = Font(name=FONT, size=10, color="0563C1", underline="single")
FILL_HDR = PatternFill("solid", fgColor=NAVY)
FILL_BAND = PatternFill("solid", fgColor=BAND)
FILL_LIGHT = PatternFill("solid", fgColor=LIGHT)
FILL_NEW = PatternFill("solid", fgColor=GOLD20)
FILL_GRP = PatternFill("solid", fgColor=GOLD20)
F_GRP = Font(name=FONT, size=10, bold=True, color=NAVY)


def _d(iso):
    return datetime.strptime(iso, "%Y-%m-%d").strftime("%d %b %Y")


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
            start_type="percentile", start_value=5, start_color="F8CBAD",
            mid_type="num", mid_value=0, mid_color="FFFFFF",
            end_type="percentile", end_value=95, end_color="A9D08E"))
        ws.conditional_formatting.add(rng, CellIsRule(operator="lessThan", formula=["0"], font=Font(name=FONT, color=RED)))
        ws.conditional_formatting.add(rng, CellIsRule(operator="greaterThan", formula=["0"], font=Font(name=FONT, color=GREEN)))


PERF_COLS = [
    ("Fund (SIF)", "name", None),
    ("AMC", "amc", None),
    ("Category", "category", None),
    ("Structure", "structure", None),
    ("Launched", "inception_dt", "dd-mmm-yy"),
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
    ("AUM As Of", "aum_date", None),
    ("TER Regular", "ter_reg", PCT_PLAIN),
    ("TER Direct", "ter_dir", PCT_PLAIN),
    ("Min Investment", "min_inv", None),
    ("Exit Load", "exit_load", None),
    ("Risk Band", "risk_band", None),
    ("Status", "status", None),
]
RETURN_KEYS = ["r1d", "r1w", "r1m", "r3m", "r6m", "r1y", "si_abs", "si_cagr", "max_dd"]


def write_workbook(path, ctx):
    funds = ctx["funds"]
    asof = ctx["asof_label"]
    src = f"NAVs: AMFI · Regular plan – Growth · Data as of {asof} · Generated {ctx['generated']}"
    wb = Workbook()

    # -------------------------------------------------------------- Performance
    ws = wb.active
    ws.title = "Performance"
    _title(ws, "SIF Performance Tracker", src + " · Gold = new fund · Sorted by category")
    widths = [44, 30, 30, 12, 11, 8, 8, 8, 8, 8, 8, 11, 11, 10, 10, 10, 12, 9, 9, 26, 26, 9, 10]
    first, last = _table(ws, 4, PERF_COLS, funds, widths, [f["is_new"] for f in funds])
    letters = {k: get_column_letter(j) for j, (_, k, _) in enumerate(PERF_COLS, 1)}
    _returns_formatting(ws, [letters[k] for k in RETURN_KEYS], first, last)
    ws.cell(row=3, column=1, value="Returns < 1Y are absolute. Since-launch measured from issue price (₹10 / ₹1,000). "
            "Blank = fund not old enough for that period.").font = F_SUB
    ws.freeze_panes = "B5"
    perf_rng = lambda k: f"Performance!${letters[k]}${first}:${letters[k]}${last}"

    # ------------------------------------------------------------------ Summary
    sm = wb.create_sheet("Summary", 0)
    _title(sm, "SIF Daily Tracker – Summary", src)
    for col, w in zip("ABCDEFGHI", [38, 12, 14, 11, 11, 11, 11, 13, 44]):
        sm.column_dimensions[col].width = w

    am, fr = ctx.get("amfi"), ctx.get("fresh") or {}
    fresh = f", {fr['aum']} of {fr['due']} at {_d(fr['month_end'])}" if fr else ""
    kpis = [
        ("Live SIF strategies", f"=COUNTA({perf_rng('name')})", "0"),
        ("AMCs with a live SIF", f"=SUMPRODUCT(1/COUNTIF({perf_rng('amc')},{perf_rng('amc')}))", "0"),
        *([(f"Industry AUM (₹ Cr, AMFI, {_d(am['asof'])}, {am['n']} strategies)", am["total"], "#,##0")] if am else []),
        (f"Sum of the funds' own AUM (₹ Cr){fresh}", f"=SUM({perf_rng('aum_cr')})", "#,##0"),
        ("NFOs open now", len(ctx["live_nfos"]), "0"),
        ("Upcoming NFOs announced", len(ctx["upcoming_nfos"]), "0"),
        ("New funds (launched in last 30 days)", f'=COUNTIF({perf_rng("status")},"NEW")', "0"),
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

    # Category summary (formulas over Performance sheet)
    r0 = 7 + len(kpis)
    sm.cell(row=r0 - 1, column=1, value="Category snapshot (averages of funds with data for the period)").font = F_SEC
    hdr = ["Category", "# Funds", f"AUM (₹ Cr){', AMFI ' + _d(am['asof']) if am else ''}", "Avg 1W", "Avg 1M", "Avg 3M", "Avg 6M", "Avg Since Launch"]
    for j, h in enumerate(hdr, 1):
        c = sm.cell(row=r0, column=j, value=h)
        c.font, c.fill, c.border = F_HDR, FILL_HDR, BORDER
        c.alignment = Alignment(horizontal="center", wrap_text=True, vertical="center")
    sm.row_dimensions[r0].height = 30
    cats = ctx["categories"]
    for i, cat in enumerate(cats):
        r = r0 + 1 + i
        crit = f"$A{r}"
        vals = [cat["name"],
                f"=COUNTIF({perf_rng('category')},{crit})",
                am["categories"][cat["name"]]["aum"] if am and cat["name"] in am["categories"] else f"=SUMIF({perf_rng('category')},{crit},{perf_rng('aum_cr')})"]
        for k in ("r1w", "r1m", "r3m", "r6m", "si_abs"):
            vals.append(f'=IFERROR(AVERAGEIFS({perf_rng(k)},{perf_rng("category")},{crit}),"-")')
        fmts = [None, "0", "#,##0", PCT, PCT, PCT, PCT, PCT]
        for j, (v, fm) in enumerate(zip(vals, fmts), 1):
            c = sm.cell(row=r, column=j, value=v)
            c.font, c.border = F_BODY, BORDER
            if fm:
                c.number_format = fm
                c.alignment = Alignment(horizontal="right")
            if i % 2:
                c.fill = FILL_BAND
    rl = r0 + len(cats)
    r = rl + 1
    for j, v in enumerate(["All SIFs", f"=SUM(B{r0+1}:B{rl})", f"=SUM(C{r0+1}:C{rl})"] +
                          [f'=IFERROR(AVERAGE({perf_rng(k)}),"-")' for k in ("r1w", "r1m", "r3m", "r6m", "si_abs")], 1):
        c = sm.cell(row=r, column=j, value=v)
        c.font, c.border, c.fill = F_BOLD, BORDER, FILL_LIGHT
        if 2 <= j <= 8:
            c.number_format = ["0", "#,##0"][j - 2] if j <= 3 else PCT
            c.alignment = Alignment(horizontal="right")
    _returns_formatting(sm, list("DEFGH"), r0 + 1, rl)

    # Benchmarks
    r = rl + 4
    sm.cell(row=r - 1, column=1, value="Benchmark indices").font = F_SEC
    bh = ["Index", "As of", "1D", "1W", "1M", "3M", "6M"]
    for j, h in enumerate(bh, 1):
        c = sm.cell(row=r, column=j, value=h)
        c.font, c.fill, c.border = F_HDR, FILL_HDR, BORDER
        c.alignment = Alignment(horizontal="center")
    for i, b in enumerate(ctx["benchmarks"]):
        rr = r + 1 + i
        vals = [b["label"], b["date"], b["r1d"], b["r1w"], b["r1m"], b["r3m"], b["r6m"]]
        for j, v in enumerate(vals, 1):
            c = sm.cell(row=rr, column=j, value=v)
            c.font, c.border = F_BODY, BORDER
            if j >= 3:
                c.number_format = PCT
    r = r + len(ctx["benchmarks"]) + 2

    # What's new
    r += 1
    sm.cell(row=r, column=1, value="What's new (last 30 days)").font = F_SEC
    hdrs = [("Detail", 1), ("Date", 2), ("Type", 3)]
    for h, col in hdrs:
        c = sm.cell(row=r + 1, column=col, value=h)
        c.font, c.fill, c.border = F_HDR, FILL_HDR, BORDER
    if not ctx["events"]:
        sm.cell(row=r + 2, column=1, value="No changes recorded yet – this list fills as new funds, NFOs and filings appear.").font = F_SUB
    for i, e in enumerate(ctx["events"]):
        rr = r + 2 + i
        for col, v in ((1, e["detail"]), (2, e["date"]), (3, e["type"])):
            c = sm.cell(row=rr, column=col, value=v)
            c.font, c.border = F_BODY, BORDER

    # ---------------------------------------------------------- Monthly returns
    mr = wb.create_sheet("Monthly Returns")
    months = ctx["months"]
    _title(mr, "Calendar-month returns", "Month-end NAV to month-end NAV (first month from issue price). Current month is month-to-date. " + src)
    cols = [("Fund (SIF)", "name", None), ("Category", "category", None)] + [(m["label"], m["key"], PCT) for m in months]
    rows = [dict(name=f["name"], category=f["category"], **{m["key"]: f["monthly"].get(m["key"]) for m in months}) for f in funds]
    first_m, last_m = _table(mr, 4, cols, rows, [44, 30] + [9] * len(months))
    _returns_formatting(mr, [get_column_letter(3 + i) for i in range(len(months))], first_m, last_m)
    mr.freeze_panes = "C5"

    # --------------------------------------------------------------- Live NFOs
    nf = wb.create_sheet("Live NFOs")
    _title(nf, "NFOs open for subscription", f"Checked {ctx['generated']}")
    cols = [("Fund", "name", None), ("Category", "category", None), ("AMC", "amc", None), ("Opens", "open_date", None),
            ("Closes", "close_date", None), ("Time left", "days_left", None), ("First seen by tracker", "first_seen", None)]
    _table(nf, 4, cols, ctx["live_nfos"], [46, 34, 32, 18, 18, 11, 18])
    if not ctx["live_nfos"]:
        nf["A5"] = "No NFO open today."

    up = wb.create_sheet("Upcoming NFOs")
    _title(up, "Upcoming SIF NFOs (announced)", f"Checked {ctx['generated']}")
    _table(up, 4, cols, ctx["upcoming_nfos"], [46, 34, 32, 18, 18, 11, 18])
    if not ctx["upcoming_nfos"]:
        up["A5"] = None
        up.cell(row=3, column=1, value="No upcoming NFOs announced at present. See 'SEBI Filings' for the pipeline.").font = F_SUB

    # ---------------------------------------------------------------- Filings
    cl = wb.create_sheet("Closed NFOs")
    _title(cl, "NFO closed, not yet launched", "Seen open by this tracker; no NAV on AMFI so far. A blank closing date means the date was not recorded.")
    _table(cl, 4, [("Fund", "name", None), ("Category", "category", None), ("AMC", "amc", None), ("NFO closed", "close_date", None),
                   ("Last seen open", "last_seen", None)], ctx.get("closed_nfos", []), [46, 34, 32, 20, 16])

    fl = wb.create_sheet("SEBI Filings")
    _title(fl, "SIF strategies filed with SEBI (pipeline)",
           "Filing precedes the NFO. History accumulates from the first run of this tracker.")
    cols = [("Strategy", "name", None), ("Category", "category", None), ("AMC", "amc", None),
            ("Filed on", "filed_on", None), ("Status", "status", None)]
    _table(fl, 4, cols, ctx["filings"], [46, 34, 34, 14, 22])

    # ------------------------------------------------------------ Fund details
    fd = wb.create_sheet("Fund Details")
    _title(fd, "Fund facts", src)
    cols = [("Fund (SIF)", "name", None), ("AMC", "amc", None), ("Category", "category", None),
            ("Structure", "structure", None), ("Subscription", "subscription", None), ("Redemption", "redemption", None),
            ("Min Investment", "min_inv", None), ("Exit Load", "exit_load", None), ("Risk Band", "risk_band", None),
            ("Benchmark", "benchmark", None), ("Fund Managers", "managers", None),
            ("Objective", "objective", None), ("Indicative Portfolio Limits", "portfolio", None),
            ("Return Profile", "return_profile", None), ("AMC Factsheet / Document", "factsheet", None)]
    wrap = ("objective", "portfolio", "managers", "redemption", "exit_load", "min_inv", "benchmark")
    first_d, last_d = _table(fd, 4, cols, funds, [40, 28, 28, 12, 14, 26, 24, 22, 9, 30, 34, 60, 60, 14, 40], wrap_cols=wrap)
    for i in range(len(funds)):
        fd.cell(row=first_d + i, column=1).alignment = Alignment(vertical="top")
        c, docs = fd.cell(row=first_d + i, column=len(cols)), (funds[i].get("amc_docs") or {}).get("links") or []
        if docs:
            c.value, c.hyperlink = docs[0]
            c.font = Font(name=c.font.name, size=c.font.size, color="2E3192", underline="single")
    fd.freeze_panes = "B5"

    # -------------------------------------------------------------------- TER
    tr = wb.create_sheet("TER")
    _title(tr, "Total Expense Ratio – Regular vs Direct", "AMC disclosures")
    cols = [("Scheme", "schemeName", None), ("Type", "schemeType", None), ("Category", "category", None),
            ("TER Regular", "reg", PCT_PLAIN), ("TER Direct", "dir", PCT_PLAIN), ("Spread", "spread", PCT_PLAIN),
            ("Effective", "date", None)]
    first_t, last_t = _table(tr, 4, cols, ctx["ter_rows"], [46, 14, 52, 12, 12, 10, 12])

    # ------------------------------------------------------------- Allocation
    al = wb.create_sheet("Allocation", 2)
    _title(al, "Strategic asset allocation",
           "% of the fund. AMC limit = what the offer document allows, counting derivatives. AMC plan = the split in the AMC's own NFO presentation or factsheet; it can change with the market. "
           "Held = lowest and highest level in past month-end portfolios (see Read from): history, not a limit. Now = latest portfolio. "
           "Open to the market = net equity. Check the latest ISID before client use.")
    rows = []
    for f in funds:
        a = f.get("allocation") or {}
        amc, now = a.get("amc") or {}, a.get("now") or {}
        lines = [("AMC limit", x, None, "Offer document (ISID)") for x in amc.get("limits", [])]
        if amc.get("short"):
            lines.append(("AMC limit", ["of which unhedged shorts", 0, amc["short"]], None, "Offer document (ISID)"))
        lines += [("AMC plan", x, (amc.get("plan_now") or {}).get(x[0]), amc.get("plan_src", "")) for x in amc.get("plan", [])]
        if not (amc and a.get("basis") == "plan"):
            held = "Held, first portfolio" if a.get("basis") == "first" else "Held" if a.get("basis") == "kept" else BASIS_LABEL.get(a.get("basis"), "")
            lines += [(held, x, now.get(x[0]), a.get("read", "")) for x in a.get("sleeves", [])]
        srcs = [x for x in [amc.get("doc"), amc.get("plan_url")] if x] + [x for x in a.get("src", []) if "sif360" not in x.lower() and x != amc.get("plan_url")]
        approach = " ".join(x for x in [a.get("approach", ""), amc.get("note", ""), f"Plan by market: {market_text(amc)}." if amc.get("market") else ""] if x)
        for i, (basis, (lab, lo, hi), cur, read) in enumerate(lines):
            rows.append({"name": f["name"], "category": f["category"], "basis": basis,
                         "sleeve": lab, "lo": lo / 100, "hi": hi / 100, "now": cur / 100 if cur is not None else None,
                         "net": a["net_equity"] / 100 if i == 0 and a.get("net_equity") is not None else None, "read": read,
                         "approach": approach if i == 0 else "",
                         "tools": ", ".join(a.get("tools", [])) if i == 0 else "",
                         "src": "\n".join(srcs) if i == 0 else "", "_first": i == 0})
    cols = [("Fund (SIF)", "name", None), ("Category", "category", None), ("What this is", "basis", None),
            ("Sleeve / asset class", "sleeve", None), ("Min", "lo", "0.0%;-0.0%;0%"), ("Max", "hi", "0.0%"), ("Now", "now", "0.0%;-0.0%;0%"),
            ("Open to the market", "net", "0.0%;-0.0%;0%"), ("Read from", "read", None),
            ("Approach", "approach", None), ("Strategies used", "tools", None), ("Source", "src", None)]
    first_a, _ = _table(al, 4, cols, rows, [42, 30, 18, 46, 8, 8, 8, 11, 24, 60, 40, 50],
                        wrap_cols=("approach", "tools", "src", "sleeve", "read"))
    for i, r in enumerate(rows):
        rr = first_a + i
        for j in range(1, len(cols) + 1):
            c = al.cell(row=rr, column=j)
            c.fill = PatternFill(fill_type=None)
            c.alignment = Alignment(wrap_text=j in (4, 9, 10, 11, 12), vertical="top", horizontal="right" if j in (5, 6, 7, 8) else None)
            if r["_first"]:
                c.border = Border(left=thin, right=thin, bottom=thin, top=Side(style="medium", color=NAVY))
        if r["_first"]:
            al.cell(row=rr, column=1).font = F_BOLD
    al.freeze_panes = "B5"

    # ------------------------------------------------------------- Strategy
    st = wb.create_sheet("Strategy", 3)
    _title(st, "Strategy and differentiators",
           "How each SIF invests, from AMC presentations, factsheets and scheme documents. "
           "Disclosed net equity = equity after derivative hedges from the latest factsheet. Est. equity exposure = beta of daily NAV to the Nifty 500 over the last 3 months, recalculated daily.")
    rows = []
    why = ctx.get("why", {})
    seen = set()
    corder = [c["name"] for c in ctx["categories"]]
    for f in sorted(funds, key=lambda x: (corder.index(x["category"]) if x["category"] in corder else 99, -(x.get("r3m") or -9))):
        p = f.get("strategy") or {}
        net = p.get("net")
        cat = f["category"]
        rows.append({"name": f["name"], "category": cat, "style": p.get("style", ""),
                     "net": (net["v"] / 100) if net else None, "net_asof": net["asof"] if net else "", "beta": (p["beta"]["v"] / 100) if p.get("beta") else None,
                     "r3m": f.get("r3m"), "r6m": f.get("r6m"), "vol": f.get("vol"),
                     "engine": p.get("engine", ""), "exposure": p.get("exposure", ""), "shorts": p.get("shorts", ""),
                     "selection": p.get("selection", ""), "edge": p.get("edge", ""), "watch": p.get("watch", ""),
                     "src": "\n".join(p.get("src", [])), "tax": ((f.get("tax") or {}).get("label", "") + ": STCG " + (f.get("tax") or {}).get("stcg", "") + "; LTCG " + (f.get("tax") or {}).get("ltcg", "") + ". Basis: " + (f.get("tax") or {}).get("basis", "")) if f.get("tax") else "",
                     "why": "\n".join("• " + w for w in why.get(cat, [])) if cat not in seen else ""})
        seen.add(cat)
    cols = [("Fund (SIF)", "name", None), ("Category", "category", None), ("Style", "style", None),
            ("Disclosed net equity", "net", "0%"), ("As of", "net_asof", None), ("Est. equity exposure (beta to Nifty 500, 3M)", "beta", "0%"), ("3M", "r3m", "0.00%"), ("6M", "r6m", "0.00%"),
            ("Volatility", "vol", "0.0%"), ("Return engine", "engine", None), ("Net exposure", "exposure", None),
            ("Shorts & hedges", "shorts", None), ("Stock selection", "selection", None),
            ("What sets it apart", "edge", None), ("How it behaves", "watch", None), ("Taxation", "tax", None), ("Source", "src", None),
            ("Why returns differ in this category", "why", None)]
    wrap = ("tax", "style", "engine", "exposure", "shorts", "selection", "edge", "watch", "src", "why", "category")
    first_s, last_s = _table(st, 4, cols, rows, [40, 22, 18, 10, 11, 12, 9, 9, 9, 40, 44, 40, 40, 40, 40, 44, 32, 70], wrap_cols=wrap)
    for rr in range(first_s, last_s + 1):
        for j in range(1, len(cols) + 1):
            c = st.cell(row=rr, column=j)
            c.alignment = Alignment(wrap_text=True, vertical="top", horizontal="right" if j in (4, 6, 7, 8, 9) else None)
        st.cell(row=rr, column=1).font = F_BOLD
    st.freeze_panes = "B5"

    # ------------------------------------------------------------- Holdings
    hs = wb.create_sheet("Holdings", 4)
    _title(hs, "Portfolio holdings",
           "Latest month-end portfolio disclosed by each AMC. Some AMCs disclose only their top 10 holdings. "
           "Negative weights are short positions. Use the filters to look up a stock across funds.")
    hrows = []
    for f in sorted(funds, key=lambda x: (corder.index(x["category"]) if x["category"] in corder else 99, x["brand"])):
        h = f.get("holdings")
        if not h:
            hrows.append({"name": f["name"], "category": f["category"], "asof": "", "hold": "No month-end portfolio found yet"})
            continue
        bucket = {}
        GL = {"long": "Long equity (unhedged)", "hedged": "Hedged equity / arbitrage", "opt": "Equity with options against it", "equity": "Equity (AMC does not say which are hedged)",
              "other": "Gold and silver", "short": "Unhedged short", "fixed": "Fixed income", "cash": "Cash & equivalents", "reit": "REITs & InvITs", "deriv": "Options & futures"}
        for k, rs in ((h.get("split") or {}).get("groups") or {}).items():
            for r in rs:
                bucket.setdefault((r[0], r[1]), []).append(k)
        def label(r):
            ks = set(bucket.get((r[0], r[1]), []))
            return "Part hedged, part unhedged" if "hedged" in ks and ks & {"long", "opt"} else GL.get(next(iter(ks), ""), "")
        for r in h["rows"]:
            hrows.append({"name": f["name"], "category": f["category"], "asof": h["asof"], "hold": r[0], "cls": r[1],
                          "sec": r[2], "w": r[3] / 100, "pos": "" if r[1] == "Cash" else "Short" if r[3] < 0 else "Long", "bucket": label(r), "list": h.get("partial") or "Full list"})
        if not h["rows"]:
            for n, v in (h.get("mix") or h.get("sectors") or []):
                hrows.append({"name": f["name"], "category": f["category"], "asof": h["asof"], "hold": f"{n} (asset mix; holdings not disclosed)", "w": v / 100})
    hcols = [("Fund (SIF)", "name", None), ("Category", "category", None), ("Portfolio as on", "asof", None),
             ("Holding", "hold", None), ("Asset class", "cls", None), ("Sector / rating", "sec", None),
             ("Weight", "w", "0.00%"), ("Long / short", "pos", None), ("Strategy bucket", "bucket", None), ("What the AMC lists", "list", None)]
    _table(hs, 4, hcols, hrows, [40, 26, 14, 44, 12, 34, 10, 11, 34, 26])
    hs.freeze_panes = "B5"

    # ------------------------------------------------------------- Strategy split
    sp = wb.create_sheet("Strategy Split", 4)
    _title(sp, "Strategy-wise portfolio split",
           "% of net assets from the latest monthly portfolio. Basis: 'AMC strategy split' = as reported by the AMC; "
           "'Gross and net equity' or 'AMC gross and net equity' = gross equity less disclosed net equity; 'Worked out from holdings' = short futures matched to the stocks they hedge; "
           "'Asset classes only' = the AMC does not disclose how much equity is hedged.")
    keys = [("long", "Long equity (unhedged)"), ("hedged", "Hedged equity / arbitrage"), ("opt", "Equity with options against it"), ("equity", "Equity, hedge split not disclosed"),
            ("fixed", "Fixed income"), ("cash", "Cash & equivalents"), ("reit", "REITs & InvITs"), ("other", "Other strategies"),
            ("short", "Unhedged shorts"), ("unsplit", "Not broken down by AMC")]
    srows = []
    for f in sorted(funds, key=lambda x: (corder.index(x["category"]) if x["category"] in corder else 99, x["brand"])):
        h = f.get("holdings") or {}
        s = h.get("split")
        row = {"name": f["name"], "category": f["category"], "asof": h.get("asof", ""),
               "basis": s["basis"] if s else (f"AMC lists only its {h.get('partial') or 'main holdings'}" if h else "No month-end portfolio found yet")}
        for k, _ in keys:
            b = next((x for x in (s or {}).get("buckets", []) if x[0] == k), None)
            row[k] = b[2] / 100 if b else None
        srows.append(row)
    scols = [("Fund (SIF)", "name", None), ("Category", "category", None), ("Portfolio as on", "asof", None)] + \
            [(l, k, "0.0%") for k, l in keys] + [("Basis", "basis", None)]
    _table(sp, 4, scols, srows, [40, 26, 14] + [13] * len(keys) + [30])
    sp.freeze_panes = "B5"

    for s in wb.worksheets:
        s.sheet_properties.tabColor = NAVY if s.title in ("Summary", "Performance", "Allocation", "Strategy", "Strategy Split", "Holdings") else GOLD
        s.page_setup.orientation = "landscape"
        s.page_setup.fitToWidth = 1
        s.page_setup.fitToHeight = 0
        s.sheet_properties.pageSetUpPr.fitToPage = True
    from openpyxl.workbook.properties import CalcProperties
    wb.calculation = CalcProperties(fullCalcOnLoad=True)
    wb.save(path)
