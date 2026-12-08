"""Writes the formatted SIF Tracker workbook."""
from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.formatting.rule import ColorScaleRule, CellIsRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

FONT = "Arial"
NAVY = "1F3864"
LIGHT = "EAF0F8"
BAND = "F7F9FC"
GREEN = "1E7B34"
RED = "C0392B"
thin = Side(style="thin", color="D5DCE6")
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
FILL_NEW = PatternFill("solid", fgColor="FFF2CC")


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
    ("Launch (1st NAV)", "inception_dt", "dd-mmm-yy"),
    ("NAV (₹)", "nav", "#,##0.0000"),
    ("NAV Date", "nav_date_dt", "dd-mmm-yy"),
    ("1D", "r1d", PCT),
    ("1W", "r1w", PCT),
    ("1M", "r1m", PCT),
    ("3M", "r3m", PCT),
    ("6M", "r6m", PCT),
    ("1Y", "r1y", PCT),
    ("Since Launch (Abs)", "si_abs", PCT),
    ("Since Launch (CAGR)", "si_cagr", PCT),
    ("Rank in Category (1M)", "cat_rank_1m", "0"),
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
    src = f"Source: sif360.com (AMFI NAVs, Regular plan – Growth) · NAV as of {asof} · Generated {ctx['generated']}"
    wb = Workbook()

    # -------------------------------------------------------------- Performance
    ws = wb.active
    ws.title = "Performance"
    _title(ws, "SIF Performance Tracker", src + " · Yellow = new fund")
    widths = [44, 30, 30, 12, 11, 11, 11, 8, 8, 8, 8, 8, 8, 11, 11, 10, 10, 10, 10, 12, 9, 9, 26, 26, 9, 10]
    first, last = _table(ws, 4, PERF_COLS, funds, widths, [f["is_new"] for f in funds])
    for i, f in enumerate(funds):
        c = ws.cell(row=first + i, column=1)
        if f.get("url"):
            c.hyperlink = f["url"]
            c.font = Font(name=FONT, size=10, color="0563C1")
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

    kpis = [
        ("Live SIF strategies", f"=COUNTA({perf_rng('name')})", "0"),
        ("AMCs with a live SIF", f"=SUMPRODUCT(1/COUNTIF({perf_rng('amc')},{perf_rng('amc')}))", "0"),
        ("Total AUM (₹ Cr, latest reported)", f"=SUM({perf_rng('aum_cr')})", "#,##0"),
        ("NFOs open now", f"=COUNTA('Live NFOs'!$A$5:$A$200)", "0"),
        ("Upcoming NFOs announced", f"=COUNTA('Upcoming NFOs'!$A$5:$A$200)", "0"),
        ("New funds added (last 14 days)", f'=COUNTIF({perf_rng("status")},"NEW")', "0"),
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
    r0 = 13
    sm.cell(row=r0 - 1, column=1, value="Category snapshot (averages of funds with data for the period)").font = F_SEC
    hdr = ["Category", "# Funds", "AUM (₹ Cr)", "Avg 1W", "Avg 1M", "Avg 3M", "Avg 6M", "Avg Since Launch", "Best fund (3M, else 1M)"]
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
                f"=SUMIF({perf_rng('category')},{crit},{perf_rng('aum_cr')})"]
        for k in ("r1w", "r1m", "r3m", "r6m", "si_abs"):
            vals.append(f'=IFERROR(AVERAGEIFS({perf_rng(k)},{perf_rng("category")},{crit}),"-")')
        vals.append(cat["best"])
        fmts = [None, "0", "#,##0", PCT, PCT, PCT, PCT, PCT, None]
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
                          [f'=IFERROR(AVERAGE({perf_rng(k)}),"-")' for k in ("r1w", "r1m", "r3m", "r6m", "si_abs")] + [""], 1):
        c = sm.cell(row=r, column=j, value=v)
        c.font, c.border, c.fill = F_BOLD, BORDER, FILL_LIGHT
        if 2 <= j <= 8:
            c.number_format = ["0", "#,##0"][j - 2] if j <= 3 else PCT
            c.alignment = Alignment(horizontal="right")
    _returns_formatting(sm, list("DEFGH"), r0 + 1, rl)

    # Benchmarks
    r = rl + 4
    sm.cell(row=r - 1, column=1, value="Benchmark indices").font = F_SEC
    bh = ["Index", "Level", "As of", "1D", "1W", "1M", "3M", "6M"]
    for j, h in enumerate(bh, 1):
        c = sm.cell(row=r, column=j, value=h)
        c.font, c.fill, c.border = F_HDR, FILL_HDR, BORDER
        c.alignment = Alignment(horizontal="center")
    for i, b in enumerate(ctx["benchmarks"]):
        rr = r + 1 + i
        vals = [b["label"], b["level"], b["date"], b["r1d"], b["r1w"], b["r1m"], b["r3m"], b["r6m"]]
        for j, v in enumerate(vals, 1):
            c = sm.cell(row=rr, column=j, value=v)
            c.font, c.border = F_BODY, BORDER
            if j == 2:
                c.number_format = "#,##0.00"
            if j >= 4:
                c.number_format = PCT
    r = r + len(ctx["benchmarks"]) + 3

    # Top performers
    def top_block(r, title, key, items):
        sm.cell(row=r, column=1, value=title).font = F_SEC
        hdrs = ["Fund", "Return", "Category"]
        for j, h in enumerate(hdrs, 1):
            c = sm.cell(row=r + 1, column=j if j < 3 else 9, value=h)
            c.font, c.fill, c.border = F_HDR, FILL_HDR, BORDER
        for i, f in enumerate(items):
            rr = r + 2 + i
            for col, v, fm in ((1, f["name"], None), (2, f[key], PCT), (9, f["category"], None)):
                c = sm.cell(row=rr, column=col, value=v)
                c.font, c.border = F_BODY, BORDER
                if fm:
                    c.number_format = fm
        return r + 3 + len(items)

    r = top_block(r, "Top 5 – 1 Month", "r1m", ctx["top_1m"])
    r = top_block(r + 1, "Top 5 – 3 Months", "r3m", ctx["top_3m"])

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
    _title(nf, "NFOs open for subscription", f"Source: sif360.com · checked {ctx['generated']}")
    cols = [("Fund", "name", None), ("AMC", "amc", None), ("Opens", "open_date", None),
            ("Closes", "close_date", None), ("Time left", "days_left", None), ("First seen by tracker", "first_seen", None)]
    _table(nf, 4, cols, ctx["live_nfos"], [46, 32, 18, 18, 11, 18])
    if not ctx["live_nfos"]:
        nf["A5"] = "No NFO open today."

    up = wb.create_sheet("Upcoming NFOs")
    _title(up, "Upcoming SIF NFOs (announced)", f"Source: sif360.com · checked {ctx['generated']}")
    _table(up, 4, cols, ctx["upcoming_nfos"], [46, 32, 18, 18, 11, 18])
    if not ctx["upcoming_nfos"]:
        up["A5"] = None
        up.cell(row=3, column=1, value="No upcoming NFOs announced at present. See 'SEBI Filings' for the pipeline.").font = F_SUB

    # ---------------------------------------------------------------- Filings
    fl = wb.create_sheet("SEBI Filings")
    _title(fl, "SIF strategies filed with SEBI (pipeline)",
           "Filing precedes the NFO. History accumulates from the first run of this tracker. Source: sif360.com / SEBI")
    cols = [("Strategy", "name", None), ("AMC", "amc", None), ("Category", "category", None),
            ("Filed on", "filed_on", None), ("Status", "status", None)]
    _table(fl, 4, cols, ctx["filings"], [46, 34, 32, 14, 22])

    # ------------------------------------------------------------ Fund details
    fd = wb.create_sheet("Fund Details")
    _title(fd, "Fund facts", src)
    cols = [("Fund (SIF)", "name", None), ("AMC", "amc", None), ("Category", "category", None),
            ("Structure", "structure", None), ("Subscription", "subscription", None), ("Redemption", "redemption", None),
            ("Min Investment", "min_inv", None), ("Exit Load", "exit_load", None), ("Risk Band", "risk_band", None),
            ("Benchmark", "benchmark", None), ("Fund Managers", "managers", None),
            ("Objective", "objective", None), ("Indicative Portfolio Limits", "portfolio", None),
            ("Return Profile", "return_profile", None), ("Fund page", "url", None)]
    wrap = ("objective", "portfolio", "managers", "redemption", "exit_load", "min_inv", "benchmark")
    first_d, last_d = _table(fd, 4, cols, funds, [40, 28, 28, 12, 14, 26, 24, 22, 9, 30, 34, 60, 60, 14, 40], wrap_cols=wrap)
    for i in range(len(funds)):
        fd.cell(row=first_d + i, column=1).alignment = Alignment(vertical="top")
    fd.freeze_panes = "B5"

    # -------------------------------------------------------------------- TER
    tr = wb.create_sheet("TER")
    _title(tr, "Total Expense Ratio – Regular vs Direct", "Source: sif360.com (/api/sif-ter, AMC disclosures)")
    cols = [("Scheme", "schemeName", None), ("Type", "schemeType", None), ("Category", "category", None),
            ("TER Regular", "reg", PCT_PLAIN), ("TER Direct", "dir", PCT_PLAIN), ("Spread", "spread", PCT_PLAIN),
            ("Effective", "date", None)]
    first_t, last_t = _table(tr, 4, cols, ctx["ter_rows"], [46, 14, 52, 12, 12, 10, 12])

    # ------------------------------------------------------------------ Notes
    nt = wb.create_sheet("Notes")
    _title(nt, "Methodology & disclaimer", "")
    notes = [
        "Data: NAVs, fund facts, TER and AUM are collected daily from sif360.com, which sources NAVs from AMFI. NAVs are for the Regular plan, Growth option.",
        "Returns under one year are absolute (point-to-point). 'Since Launch (Abs)' is measured from the issue price (₹10, or ₹1,000 for funds issued at that price).",
        "'Since Launch (CAGR)' is shown only for funds older than one year.",
        "Volatility = standard deviation of daily NAV returns × √252. Max drawdown = largest peak-to-trough fall in NAV since launch.",
        "Rank in Category (1M) ranks funds within the same SIF strategy category by 1-month return (1 = best).",
        "AUM is the latest monthly figure reported by the AMC; the 'AUM As Of' column gives its date.",
        "'NEW' marks funds that appeared on the launched list in the last 14 days or launched within the last 30 days.",
        "SIF minimum investment is ₹10 lakh per investor across strategies of an AMC (accredited investors excepted), per SEBI's SIF framework.",
        "For internal use by Relationship Managers only. Not investment advice. Past performance may or may not be sustained in future. Verify figures with the AMC before client communication.",
    ]
    nt.column_dimensions["A"].width = 130
    for i, n in enumerate(notes):
        c = nt.cell(row=4 + i, column=1, value=f"{i+1}. {n}")
        c.font, c.alignment = F_BODY, Alignment(wrap_text=True, vertical="top")
    if ctx.get("errors"):
        nt.cell(row=15, column=1, value="Fetch warnings this run: " + "; ".join(ctx["errors"])).font = Font(name=FONT, color=RED, size=9)

    for s in wb.worksheets:
        s.sheet_properties.tabColor = NAVY if s.title in ("Summary", "Performance") else "8EA9DB"
        s.page_setup.orientation = "landscape"
        s.page_setup.fitToWidth = 1
        s.page_setup.fitToHeight = 0
        s.sheet_properties.pageSetUpPr.fitToPage = True
    from openpyxl.workbook.properties import CalcProperties
    wb.calculation = CalcProperties(fullCalcOnLoad=True)
    wb.save(path)
