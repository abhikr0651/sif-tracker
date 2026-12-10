"""One-page PDF fact sheet per SIF in the IIFL Capital house format.

Each fund gets an A4 HTML page (logo, serif title, gold/navy band, navy tables, short disclaimer),
which headless Chrome prints to output/onepagers/<slug>.pdf. If Chrome is not available the step is
skipped and the site simply hides the download button.
"""
import html
import os
import shutil
import subprocess
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "assets")
CHROME_PATHS = [
    os.environ.get("CHROME", ""),
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    shutil.which("google-chrome") or "", shutil.which("google-chrome-stable") or "",
    shutil.which("chromium") or "", shutil.which("chromium-browser") or "",
]

DISCLAIMER = (
    "Investments in Specialised Investment Funds (SIFs) are subject to market risks, including possible loss of capital; "
    "read all investment-strategy-related documents carefully. SIFs can take short positions through derivatives and may be "
    "more volatile than mutual funds; the minimum investment is ₹10 lakh per AMC (except accredited investors). "
    "This document is for information only and is not an offer, solicitation, or advice on investment, legal or tax matters. "
    "Past performance may or may not be sustained in future and is not a guarantee of future returns. Returns shown are for "
    "the Regular Plan – Growth option. Strategy descriptions are summarised from AMC presentations, factsheets and scheme "
    "documents and may change; refer to the latest Investment Strategy Information Document. Tax information is general and "
    "based on current law; kindly consult your tax advisor. IIFL Capital Services Limited and its group companies may earn "
    "distribution fees or other remuneration from the AMCs. Registration with SEBI and certification from NISM do not "
    "guarantee the performance of the intermediary or assure any returns to investors. This communication is for private "
    "circulation only and for the exclusive use of the intended recipient."
)
COMPANY = (
    "IIFL Capital Services Ltd., IIFL House, Sun Infotech Park, Road No. 16V, Plot No. B-23, MIDC, Thane Industrial Area, "
    "Wagle Estate, Thane – 400604. CIN: L99999MH1996PLC132983. Kindly refer to www.indiainfoline.com for detailed disclaimer "
    "and risk factors."
)
REGNS = [("Stock broker", "SEBI Regn: INZ000164132"), ("MF distributor", "ARN: 47791"),
         ("Portfolio manager", "SEBI Regn: INP000002213"), ("Investment adviser", "SEBI Regn: INA000000623"),
         ("Research analyst", "SEBI Regn: INH000000248")]

CSS = """
@font-face{font-family:Inter;src:url(__FONTS__/inter.woff2) format('woff2');font-weight:100 900}
@font-face{font-family:'Source Serif 4';src:url(__FONTS__/sourceserif4.woff2) format('woff2');font-weight:200 900}
@page{size:A4;margin:0}
*{box-sizing:border-box}
html,body{margin:0;padding:0}
body{font-family:Inter,Arial,sans-serif;color:#2B2D3C;font-size:8.3pt;line-height:1.4;-webkit-print-color-adjust:exact;print-color-adjust:exact}
.page{width:210mm;height:297mm;position:relative;overflow:hidden;padding:0 13mm 7mm;display:flex;flex-direction:column}
.main{flex:1;min-height:0;overflow:hidden}
.topbar{position:absolute;left:0;right:0;top:0;height:2.2mm;background:#2E3192;border-bottom:.8mm solid #CF9C51}
.hdr{display:flex;justify-content:space-between;align-items:center;padding-top:8mm}
.hdr img{height:11mm}
.eyebrow{font-size:6.6pt;letter-spacing:.32em;color:#6B6D7C;text-transform:uppercase}
.title{display:grid;grid-template-columns:1.15fr 1fr;gap:9mm;margin-top:4.5mm;align-items:start}
h1{font-family:'Source Serif 4',Georgia,serif;font-weight:400;color:#2E3192;font-size:22pt;line-height:1.08;margin:0}
.sub{font-family:'Source Serif 4',Georgia,serif;color:#B9863F;font-size:12pt;margin-top:2.5mm}
.lead h2{font-family:'Source Serif 4',Georgia,serif;font-weight:400;font-size:12.5pt;color:#1B1C2E;margin:0 0 2mm}
.lead p{margin:0;font-size:8.6pt;color:#3D3F50;line-height:1.5}
.lead .meta{margin-top:2.5mm;font-size:7.4pt;color:#6B6D7C}
.band{margin:4mm -13mm 0;height:9mm;display:block;width:210mm}
h3{font-family:'Source Serif 4',Georgia,serif;font-weight:400;color:#2E3192;font-size:14pt;margin:3.2mm 0 1.6mm}
.lbl{font-size:6.4pt;letter-spacing:.22em;text-transform:uppercase;color:#B9863F;font-weight:600;margin:0 0 1.2mm}
.snap{display:grid;grid-template-columns:repeat(5,1fr);gap:1.4mm}
.snap div{background:#F3F3F8;padding:1.5mm 2.2mm}
.snap b{display:block;font-size:6pt;letter-spacing:.14em;text-transform:uppercase;color:#7C7E8C;font-weight:600;margin-bottom:.6mm}
.snap span{font-size:7.8pt;color:#1B1C2E;line-height:1.3}
table{width:100%;border-collapse:collapse}
th{background:#2E3192;color:#fff;font-size:6.2pt;letter-spacing:.14em;text-transform:uppercase;font-weight:600;padding:1.8mm 2mm;text-align:right}
th:first-child{text-align:left}
td{padding:1.6mm 2mm;border-bottom:.25mm solid #DDDEE6;text-align:right;font-variant-numeric:tabular-nums}
td:first-child{text-align:left;color:#2E3192;font-weight:500}
tr.avg td{color:#55576A;font-weight:400}tr.avg td:first-child{color:#55576A}
.pos{color:#1D7A46}.neg{color:#B3261E}.na{color:#A0A2AE}
.cols{display:grid;grid-template-columns:1.32fr 1fr;gap:7mm}
dl{margin:0;display:grid;grid-template-columns:27mm 1fr}
dt{font-size:6.2pt;letter-spacing:.12em;text-transform:uppercase;color:#2E3192;font-weight:600;padding:1.5mm 2mm 1.5mm 0;border-top:.25mm solid #DDDEE6}
dd{margin:0;padding:1.5mm 0;border-top:.25mm solid #DDDEE6;font-size:7.9pt;color:#3D3F50;line-height:1.42}
.sty{display:inline-block;background:#F3E6D2;color:#7A5A33;font-size:6.6pt;letter-spacing:.06em;font-weight:600;padding:.6mm 2mm;margin-bottom:1.4mm}
.sl{display:grid;grid-template-columns:1fr 26mm 15mm;gap:2mm;align-items:center;font-size:7.4pt;padding:.9mm 0;border-bottom:.25mm solid #ECECF2}
.trk{height:2mm;background:#ECECF4;position:relative}.trk i{position:absolute;top:0;bottom:0;background:#2E3192}
.trk.scheme i{background:#727BB9}.trk.category i{background:#A9ABB8}
.rg{text-align:right;color:#55576A;font-variant-numeric:tabular-nums}
.expo{display:grid;grid-template-columns:1fr 1fr;gap:1.4mm;margin-top:2mm}
.expo div{background:#F3F3F8;padding:1.6mm 2.2mm}.expo b{display:block;font-family:'Source Serif 4',Georgia,serif;font-size:13pt;font-weight:400;color:#2E3192}
.expo small{font-size:6.3pt;color:#6B6D7C;line-height:1.3;display:block}
.spb{display:flex;height:3.2mm;background:#ECECF4;margin:.5mm 0 1.2mm}.spb i{display:block;height:100%}
.sl em{display:inline-block;width:2.2mm;height:2.2mm;margin-right:1.5mm;vertical-align:-.2mm}
.spn{font-size:6.2pt;color:#7C7E8C;margin-top:1mm;line-height:1.35}
.gh{font-size:6.6pt;font-weight:600;color:#2E3192;border-bottom:.35mm solid #B6BBDD;padding:.6mm 0;margin-bottom:.2mm}
.hcols{display:grid;grid-template-columns:1fr 1fr;gap:0 5mm}
.hr{display:flex;justify-content:space-between;gap:2mm;font-size:7.4pt;padding:.9mm 0;border-bottom:.25mm solid #ECECF2}
.hr span:first-child{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
h3 .asof{font-family:Inter,Arial,sans-serif;font-size:7pt;color:#7C7E8C;margin-left:2mm;letter-spacing:.02em}
.tax{background:#F5ECE0;border-left:1mm solid #CF9C51;padding:2.2mm 3mm;margin-top:2.6mm}
.tax .h{font-family:'Source Serif 4',Georgia,serif;font-size:11pt;color:#2E3192;margin-bottom:1mm}
.tax p{margin:.7mm 0;font-size:7.4pt;color:#3D3F50;line-height:1.4}.tax p b{color:#1B1C2E;font-weight:600}
.tax .n{font-size:6.4pt;color:#6B6D7C}
.foot{flex:none;padding-top:2mm}
.disc{border-top:.35mm solid #CF9C51;padding-top:1.6mm;font-size:5.75pt;line-height:1.42;color:#55576A;text-align:justify}
.disc b{color:#2E3192;font-family:'Source Serif 4',Georgia,serif;font-size:8pt;font-weight:400;display:block;margin-bottom:.6mm}
.risk{background:#2E3192;color:#fff;font-size:5.9pt;letter-spacing:.24em;text-transform:uppercase;padding:1.5mm 3mm;margin-top:1.6mm;font-weight:600}
.regn{display:grid;grid-template-columns:repeat(5,1fr);gap:1.2mm;margin-top:1.2mm}
.regn div{background:#F3F3F8;padding:1.1mm 1.8mm;font-size:6pt;color:#3D3F50}
.regn em{display:block;font-style:normal;font-size:5.2pt;letter-spacing:.18em;text-transform:uppercase;color:#B9863F;font-weight:600}
.pg{display:flex;justify-content:space-between;align-items:center;border-top:.25mm solid #DDDEE6;margin-top:1.8mm;padding-top:1.4mm;font-size:6.2pt;color:#7C7E8C}
"""

BAND = ('<svg class="band" viewBox="0 0 1000 40" preserveAspectRatio="none">'
        '<path d="M0 26 C 250 8, 520 6, 1000 4 L1000 40 L0 40 Z" fill="#fff"/>'
        '<path d="M0 22 C 260 6, 540 4, 1000 2" stroke="#CF9C51" stroke-width="5" fill="none"/>'
        '<path d="M0 28 C 270 12, 560 9, 1000 8" stroke="#2E3192" stroke-width="3" fill="none"/>'
        '<path d="M0 33 C 280 18, 580 15, 1000 14" stroke="#B6BBDD" stroke-width="2.5" fill="none"/>'
        '</svg>')

e = lambda s: html.escape(str(s or ""))


def _pct(v, d=2, sign=True):
    if v is None:
        return '<span class="na">–</span>'
    cls = "pos" if v > 0 else "neg" if v < 0 else ""
    s = f"{abs(v) * 100:.{d}f}%"
    if sign:
        s = ("+" if v > 0 else "−" if v < 0 else "") + s
    return f'<span class="{cls}">{s}</span>'


def _plain(v, d=1):
    return '<span class="na">–</span>' if v is None else f"{v * 100:.{d}f}%"


def _first(s, sep):
    s = str(s or "").strip()
    return (s.split(sep)[0].strip() if s else "–") or "–"


def _short_min(s):
    s = str(s or "")
    return "₹10 lakh" if s.replace(" ", "").startswith("₹10,00,000") else (_first(s, " multiple").rstrip(", ") or "–")


def _freq(s):
    s = _first(s, ";")
    return s.replace(" (business days)", "").replace(" (only Business Days)", "").replace(" (only business days)", "")


def _date(s):
    try:
        return datetime.strptime(str(s)[:10], "%Y-%m-%d").strftime("%d %b %Y")
    except ValueError:
        return e(s) or "–"


def page_html(f, peers, tax, ctx):
    fonts = "file://" + os.path.join(ASSETS, "fonts").replace(" ", "%20")
    logo = "file://" + os.path.join(ASSETS, "iifl_capital_logo.png").replace(" ", "%20")
    p = f.get("strategy") or {}
    a = f.get("allocation") or {}
    month = datetime.strptime(ctx["asof"], "%Y-%m-%d").strftime("%B %Y")
    cat_short = (f.get("category") or "").replace(" Fund", "")

    # snapshot
    ter = "–"
    if f.get("ter_reg") is not None:
        ter = f"{f['ter_reg'] * 100:.2f}% / {f['ter_dir'] * 100:.2f}%" if f.get("ter_dir") is not None else f"{f['ter_reg'] * 100:.2f}%"
    aum = f"₹{f['aum_cr']:,.0f} Cr" if f.get("aum_cr") else "–"
    snap = [("AUM", aum + (f"<br><small style='color:#7C7E8C;font-size:6.4pt'>{e(f.get('aum_date'))}</small>" if f.get("aum_date") else "")),
            ("Launched", _date(f.get("inception"))), ("Structure", e(f.get("structure"))),
            ("Benchmark", e(f.get("benchmark"))), ("Risk band", e(f.get("risk_band"))),
            ("Minimum investment", e(_short_min(f.get("min_inv")))), ("Exit load", e(_first(f.get("exit_load"), ","))),
            ("TER Regular / Direct", ter), ("Subscription / redemption", e(f"{_freq(f.get('subscription'))} / {_freq(f.get('redemption'))}")),
            ("Fund managers", e(f.get("managers")))]
    snap_html = "".join(f"<div><b>{k}</b><span>{v}</span></div>" for k, v in snap)

    # performance
    keys = [("1M", "r1m"), ("3M", "r3m"), ("6M", "r6m"), ("1Y", "r1y"), ("Since launch", "si_abs")]
    def avg(k):
        xs = [x[k] for x in peers if x.get(k) is not None]
        return sum(xs) / len(xs) if xs else None
    perf = (f"<table><tr><th>Returns (absolute)</th>{''.join(f'<th>{l}</th>' for l, _ in keys)}<th>Volatility</th><th>Max drawdown</th></tr>"
            f"<tr><td>{e(f['brand'])} · Regular – Growth</td>{''.join(f'<td>{_pct(f.get(k))}</td>' for _, k in keys)}<td>{_plain(f.get('vol'))}</td><td>{_pct(f.get('max_dd'), 1)}</td></tr>"
            f"<tr class='avg'><td>{e(cat_short)} average ({len(peers)} funds)</td>{''.join(f'<td>{_pct(avg(k))}</td>' for _, k in keys)}<td>{_plain(avg('vol'))}</td><td>{_pct(avg('max_dd'), 1)}</td></tr></table>")

    # strategy
    rows = [("Return engine", p.get("engine")), ("Net exposure", p.get("exposure")), ("Shorts & hedges", p.get("shorts")),
            ("Stock selection", p.get("selection")), ("What sets it apart", p.get("edge")), ("How it behaves", p.get("watch"))]
    strat = "".join(f"<dt>{k}</dt><dd>{e(v)}</dd>" for k, v in rows if v)

    # allocation
    sl = "".join(f'<div class="sl"><span>{e(l)}</span><div class="trk {e(a.get("basis"))}"><i style="left:{lo}%;width:{max(hi - lo, 1)}%"></i></div>'
                 f'<span class="rg">{lo}%{"" if lo == hi else f"–{hi}%"}</span></div>' for l, lo, hi in (a.get("sleeves") or [])[:7])
    basis = {"strategy": "AMC strategy split", "scheme": "Scheme limits", "category": "SEBI category limits"}.get(a.get("basis"), "")
    b, n = p.get("beta"), p.get("net")
    expo = ""
    if b or n:
        expo = '<div class="expo">'
        expo += (f"<div><b>{b['v']}%</b><small>Estimated equity exposure: beta to Nifty 500, last 3 months</small></div>" if b else "<div><b>–</b><small>Estimated equity exposure: needs 30 trading days</small></div>")
        expo += (f"<div><b>{n['v']}%</b><small>Disclosed net equity, {_date(n['asof'])}</small></div>" if n else "<div><b>–</b><small>Disclosed net equity: no recent figure</small></div>")
        expo += "</div>"

    # taxation
    reg = tax.get("_regimes", {}).get((tax.get(f["slug"]) or {}).get("regime"), {})
    tax_html = ""
    if reg:
        tax_html = (f'<div class="tax"><div class="h">Taxation · {e(reg["label"])}</div>'
                    f'<p><b>Short-term:</b> {e(reg["stcg"])}</p><p><b>Long-term:</b> {e(reg["ltcg"])}</p>'
                    f'<p class="n">{e(reg["note"])} Basis: {e(tax[f["slug"]].get("basis"))}. {e(tax.get("_common"))}</p></div>')

    # portfolio: top 10 holdings in two columns + largest sectors / asset mix
    port = ""
    h = f.get("holdings")
    if h:
        top = [r for r in h["rows"] if r[3] > 0][:10]
        cell = lambda r: f'<div class="hr"><span>{e(r[0])}</span><span class="rg">{r[3]:.2f}%</span></div>'
        half = (len(top) + 1) // 2
        hold = (f'<div class="hcols"><div>{"".join(cell(r) for r in top[:half])}</div><div>{"".join(cell(r) for r in top[half:])}</div></div>'
                if top else '<div class="hr"><span class="na">Holdings not disclosed</span></div>')
        secs = (h.get("sectors") or h.get("mix") or [])[:6]
        mx = max([abs(v) for _, v in secs] or [1])
        sec = "".join(f'<div class="sl"><span>{e(n)}</span><div class="trk"><i style="left:0;width:{abs(v) / mx * 100:.0f}%{";background:#B3261E" if v < 0 else ""}"></i></div><span class="rg">{v:.1f}%</span></div>' for n, v in secs)
        stats = " · ".join(x for x in [f"{h['n']} holdings" if h.get("n") else "", f"{h['shorts']} short" if h.get("shorts") else "",
                                        f"top 10 = {h['top10']:.1f}%" if h.get("top10") is not None else ""] if x)
        spl = h.get("split")
        if spl:
            pos = [b for b in spl["buckets"] if b[2] > 0]
            tot = max(100, sum(b[2] for b in pos))
            bar = "".join(f'<i style="width:{b[2] / tot * 100:.2f}%;background:{b[3]}"></i>' for b in pos)
            sec = (f'<div class="spb">{bar}</div>' + "".join(
                f'<div class="sl"><span><em style="background:{b[3]}"></em>{e(b[1])}</span><span></span><span class="rg">{b[2]:.1f}%</span></div>'
                for b in spl["buckets"]) + f'<div class="spn">{e(spl["basis"])}. {e(spl["note"])}</div>')
            G = {"long": "Long equity (unhedged)", "equity": "Equity holdings", "hedged": "Hedged / arbitrage",
                 "short": "Unhedged shorts", "fixed": "Fixed income"}
            gs = [(k, spl["groups"][k]) for k in ("long", "equity", "hedged", "short", "fixed") if spl["groups"].get(k)][:2]
            if gs:
                hold = '<div class="hcols">' + "".join(
                    f'<div><div class="gh">{G[k]}</div>{"".join(cell(r) for r in rs[:5])}</div>' for k, rs in gs) + "</div>"
        port = (f'<h3>Portfolio <span class="asof">as on {e(h["asof"])}{" · " + stats if stats else ""}</span></h3>'
                f'<div class="cols"><div><div class="lbl">{"Top holdings by strategy" if spl and gs else "Top 10 holdings"} · % of net assets</div>{hold}</div>'
                f'<div><div class="lbl">{"Strategy-wise split" if spl else "Largest sectors" if h.get("sectors") else "Asset mix"}</div>{sec or "<span class=na>–</span>"}</div></div>')

    lead = e(p.get("engine") or f.get("objective"))
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>{e(f['name'])}</title><style>{CSS.replace('__FONTS__', fonts)}</style></head>
<body><div class="page"><div class="topbar"></div>
<div class="main"><div class="fit"><div class="hdr"><img src="{logo}" alt="IIFL Capital"><div class="eyebrow">Wealth management · Product and research</div></div>
<div class="title"><div><h1>{e(f['name'])}</h1><div class="sub">SIF one-pager · {month}</div></div>
<div class="lead">{f'<span class="sty">{e(p.get("style"))}</span>' if p.get("style") else ""}<h2>{e(f['amc'])}</h2><p>{lead}</p>
<div class="meta">{e(f.get('category'))} · NAV data as on {_date(ctx['asof'])}</div></div></div>
{BAND}
<div class="lbl" style="margin-top:2mm">Fund snapshot</div><div class="snap">{snap_html}</div>
<h3>Performance</h3>{perf}
<div class="cols"><div><h3>Strategy</h3><dl>{strat}</dl></div>
<div><h3>Strategic allocation</h3><div class="lbl">{e(basis)} · % of net assets</div>{sl}{expo}{tax_html}</div></div>
{port}
</div></div>
<div class="foot"><div class="disc"><b>Disclaimer</b>{e(DISCLAIMER)} {e(COMPANY)}</div>
<div class="risk">Investments are subject to market risks. Read all scheme-related documents carefully.</div>
<div class="regn">{''.join(f'<div><em>{e(k)}</em>{e(v)}</div>' for k, v in REGNS)}</div>
<div class="pg"><span>IIFL Capital Services Limited · NAV data as on {_date(ctx['asof'])}; returns are absolute, Regular Plan – Growth</span><span>IIFL Capital · Private and confidential, for the intended recipient only</span></div></div>
</div>
<script>(function(){{var m=document.querySelector('.main'),f=document.querySelector('.fit'),z=1;
function over(){{return f.getBoundingClientRect().height>m.getBoundingClientRect().height}}
function fit(){{f.style.zoom=1;var mh=m.getBoundingClientRect().height,fh=f.scrollHeight;
z=fh>mh?Math.max(0.75,Math.floor(mh/fh*100)/100):1;f.style.zoom=z;document.body.setAttribute('data-zoom',z)}}
(document.fonts&&document.fonts.ready?document.fonts.ready:Promise.resolve()).then(fit)}})();</script></body></html>"""


def chrome():
    for c in CHROME_PATHS:
        if c and os.path.exists(c):
            return c
    return None


def write_all(funds, ctx, out_dir, tax, log=print):
    """Render every fund's one-pager. Returns {slug: relative pdf path} for those that succeeded."""
    exe = chrome()
    if not exe:
        log("  One-pagers skipped: Chrome not found")
        return {}
    pdf_dir = os.path.join(out_dir, "onepagers")
    tmp = os.path.join(out_dir, "_onepager_html")
    os.makedirs(pdf_dir, exist_ok=True)
    os.makedirs(tmp, exist_ok=True)
    done = {}
    for f in funds:
        peers = [x for x in funds if x.get("category") == f.get("category")]
        src = os.path.join(tmp, f["slug"] + ".html")
        with open(src, "w", encoding="utf-8") as fh:
            fh.write(page_html(f, peers, tax, ctx))
        pdf = os.path.join(pdf_dir, f["slug"] + ".pdf")
        try:
            subprocess.run([exe, "--headless=new", "--disable-gpu", "--no-sandbox", "--no-pdf-header-footer",
                            "--allow-file-access-from-files", "--virtual-time-budget=4000",
                            f"--print-to-pdf={pdf}", "file://" + src], check=True, timeout=90,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if os.path.exists(pdf) and os.path.getsize(pdf) > 5000:
                done[f["slug"]] = f"onepagers/{f['slug']}.pdf"
        except Exception as ex:
            log(f"  One-pager failed for {f['slug']}: {ex}")
    shutil.rmtree(tmp, ignore_errors=True)
    log(f"  One-pagers: {len(done)} of {len(funds)} PDFs")
    return done
