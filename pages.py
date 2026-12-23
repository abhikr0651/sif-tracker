"""The site's static pages: one page per fund, the information pages, sitemap, robots.txt, 404 page, icons and share picture.

All of them are plain HTML that works without JavaScript and loads nothing from other sites. Site name, address and
contact link come from site_config.json; the text of the information pages is in this file.
"""
import html
import json
import os
import shutil
import subprocess
import tempfile
from datetime import date
from urllib.parse import quote

import config
import fetch_aum
import onepager

HERE = config.HERE
ASSETS = os.path.join(HERE, "assets")
e = lambda s: html.escape(str(s if s is not None else ""))
nice = fetch_aum.nice
long_date = lambda iso: f"{date.fromisoformat(iso).day} {date.fromisoformat(iso):%B %Y}" if iso else ""

FOOT_LINE = ("For information and learning only. Not investment advice or a recommendation. Investments in SIFs are subject to market risks, and past performance does not show "
             "future results: read the fund's offer document first. An independent personal project, not run under any SEBI registration and not endorsed by any fund house, AMFI or SEBI.")
NAV = [("about.html", "About"), ("sources.html", "Sources and methodology"), ("glossary.html", "Glossary"), ("disclaimer.html", "Disclaimer"), ("terms.html", "Terms of use"),
       ("privacy.html", "Privacy"), ("contact.html", "Contact and corrections"), ("copyright.html", "Copyright and licences")]
RET = [("1 month", "r1m"), ("3 months", "r3m"), ("6 months", "r6m"), ("1 year", "r1y"), ("Since launch", "si_abs")]


def foot_nav(root):
    return "".join(f'<a href="{root}{h}">{t}</a>' for h, t in [("funds/", "All funds")] + NAV)


def shell(path, title, desc, body, ld=None, absolute=False, index=True):
    """One complete page. path is relative to the site; links are relative too, except on the 404 page."""
    root = "/" + config.SITE_URL.split("/", 3)[3] if absolute else "../" * path.count("/")   # the 404 page can be shown at any address
    url = config.SITE_URL + ("" if path == "index.html" else path[:-10] if path.endswith("/index.html") else path)
    here = lambda h: ' aria-current="page"' if h == path else ""
    meta = f'<link rel="canonical" href="{e(url)}">' if index else '<meta name="robots" content="noindex">'
    data = f'<script type="application/ld+json">{ld_json(ld)}</script>' if ld else ""
    full = title if config.SITE_NAME in title else f"{title} · {config.SITE_NAME}"
    return f"""<!DOCTYPE html>
<html lang="en-IN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(full)}</title><meta name="description" content="{e(desc)}">{meta}
{share_tags(full, desc, url)}
<link rel="icon" href="{root}assets/favicon.svg" type="image/svg+xml"><link rel="apple-touch-icon" href="{root}assets/icon-180.png"><meta name="theme-color" content="{config.TEAL}">
<link rel="stylesheet" href="{root}assets/site.css">{data}</head><body>
<a class="skip" href="#main">Skip to content</a>
<header class="mast"><div class="wrap"><a class="nm" href="{root or './'}">{e(config.SITE_NAME)}</a>
<nav aria-label="Main"><a href="{root or './'}">Dashboard</a><a href="{root}funds/"{here("funds/index.html")}>All funds</a><a href="{root}sources.html"{here("sources.html")}>Sources</a><a href="{root}about.html"{here("about.html")}>About</a></nav></div></header>
<main class="wrap" id="main">{body}</main>
<footer><div class="wrap"><p>{e(FOOT_LINE)}</p><nav aria-label="About this site">{foot_nav(root)}</nav></div></footer>
</body></html>"""


def ld_json(o):
    return json.dumps(o, ensure_ascii=False).replace("</", "<\\/")


def share_tags(title, desc, url):
    img = config.SITE_URL + "assets/share.png"
    return (f'<meta property="og:type" content="website"><meta property="og:site_name" content="{e(config.SITE_NAME)}"><meta property="og:title" content="{e(title)}">'
            f'<meta property="og:description" content="{e(desc)}"><meta property="og:url" content="{e(url)}"><meta property="og:image" content="{e(img)}">'
            f'<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta property="og:image:alt" content="{e(config.SITE_NAME)}: {e(config.TAGLINE)}">'
            f'<meta name="twitter:card" content="summary_large_image">')


# ------------------------------------------------------------------ fund pages
def pct(v, d=2):
    if v is None:
        return "–"
    s = f"{abs(v) * 100:.{d}f}"
    if float(s) == 0:
        return s + "%"
    return f'<span class="{"up" if v > 0 else "dn"}">{"+" if v > 0 else "−"}{s}%</span>'


def rng(rows):
    return "".join(f'<tr><th scope="row">{e(n)}</th><td class="r">{lo}%{"" if lo == hi else f" to {hi}%"}</td></tr>' for n, lo, hi in rows)


def fund_page(f, ctx):
    a, amc, s = f["allocation"], f["allocation"].get("amc") or {}, f.get("strategy") or {}
    avg, short = ctx["averages"][f["category"]], f["category"].replace(" Fund", "")
    ext = lambda u, t: f'<a href="{e(u)}" rel="noopener">{e(t)}</a>'
    aum = (f"₹{f['aum_cr']:,.0f} Cr", f"{f['aum_date']}, {f['aum_src'] or 'fund house'}") if f["aum_cr"] else ("Not published yet", "")
    ter = (f"{f['ter_reg'] * 100:.2f}% / {f['ter_dir'] * 100:.2f}%", f"on {nice(f['ter_date'])}, {f['ter_src']}") if f["ter_reg"] and f["ter_dir"] else ("–", "")
    kf = [("NAV, Regular plan, Growth", f"₹{f['nav']:,.4f}".rstrip("0").rstrip("."), f"on {nice(f['nav_date'])}, AMFI" + (". Old: not updated since" if f["stale"] else "")), ("Fund size (AUM)", *aum), ("Yearly cost (TER), Regular / Direct", *ter),
          ("Risk band", f["risk_band"] or "–", "on SEBI's scale, 1 (lowest) to 5 (highest)")]
    ret = "".join(f'<tr><th scope="row">{l}</th><td class="r">{pct(f[k])}</td><td class="r">{pct(avg[k][0])}</td><td class="r">{avg[k][1] or "–"}</td></tr>' for l, k in RET)
    facts = [("Fund house", f["amc"]), ("Category", short), ("Structure", f["structure"]), ("First NAV", nice(f["inception"])), ("Benchmark", f["benchmark"]), ("Fund managers", f["managers"]),
             ("Minimum investment", f["min_inv"] + ("" if not f["min_inv"] else ", counted across the fund house's SIF strategies")), ("Exit load", f["exit_load"] + (f" ({f['load_note']})" if f["load_note"] else "")),
             ("Subscription", f["subscription"]), ("Redemption", f["redemption"])]
    fact_rows = "".join(f'<tr><th scope="row">{k}</th><td>{e(v)}</td></tr>' for k, v in facts if v)
    checked = f'<p class="muted small">Facts from: {e(f["facts_src"])}{", checked " + nice(f["facts_checked"]) if f["facts_checked"] else ""}.</p>' if f["facts_src"] else ""

    allow = ""
    if amc:
        allow = (f'<h3>What the fund house allows</h3><table><tbody>{rng(amc["limits"])}{f"""<tr><th scope="row">of which unhedged shorts, up to</th><td class="r">{amc["short"]}%</td></tr>""" if amc.get("short") else ""}</tbody></table>'
                 f'<p class="muted small">Share of total assets, counting derivatives. Source: {ext(amc["doc"], "offer document on AMFI") if amc.get("doc") else "offer document"}.</p>')
        if amc.get("plan"):
            allow += f'<h3>How it plans to split it</h3><table><tbody>{rng(amc["plan"])}</tbody></table><p class="muted small">Source: {ext(amc["plan_url"], amc["plan_src"]) if amc.get("plan_url") else e(amc.get("plan_src"))}. It can change with the market.</p>'
    held = ""
    if a.get("sleeves") and a["basis"] != "plan":
        title = "What third-party trackers show" if a.get("third") else "What its first portfolio held" if a["basis"] == "first" else "What it has held at past month-ends"
        held = (f'<h3>{title}</h3><table><tbody>{rng(a["sleeves"])}</tbody></table>'
                + (f'<p>Open to the market (net equity): <b>{a["net_equity"]:g}%</b> on {e(a["asof"])}.{" " + e(a["open_note"]) if a.get("open_note") else ""}</p>' if a.get("net_equity") is not None else "")
                + f'<p class="muted small">Read from: {e(a.get("read"))}. This is history, not a limit. It will change as the market changes.</p>')
    h, port = f["holdings"], ""
    if h:
        b = ((h.get("split") or {}).get("buckets") or [])
        port = f'<h2>Portfolio on {e(h["asof"])}</h2><div class="two">'
        if b:
            port += f'<div><h3>Split by strategy</h3><table><tbody>{"".join(f"""<tr><th scope="row">{e(x[1])}</th><td class="r">{x[2]:.1f}%</td></tr>""" for x in b)}</tbody></table><p class="muted small">{e(h["split"]["basis"])}. {e(h["split"]["note"])}</p></div>'
        top = [r for r in h["rows"] if r[3] > 0 and r[1] != "Cash"][:10]
        if top:
            port += f'<div><h3>Largest holdings</h3><table><tbody>{"".join(f"""<tr><th scope="row">{e(r[0])}</th><td class="r">{r[3]:.2f}%</td></tr>""" for r in top)}</tbody></table><p class="muted small">Share of net assets. Source: {ext(h["url"], h["src"]) if h.get("url") else e(h["src"])}.</p></div>'
        port += "</div>"
    else:
        port = f'<h2>Portfolio</h2><p class="note"><b>{e(f["port"]["label"])}.</b> {e(f["port"]["text"])}</p>'
    t = f.get("tax")
    tax = (f'<h2>Tax</h2><p><b>{e(t["label"])}.</b> Short-term: {e(t["stcg"])}. Long-term: {e(t["ltcg"])}.</p><p class="muted small">{e(t["note"])} {e(t["common"])} Basis: {e(t["basis"])}.</p>' if t else "")
    docs = ([[f["amfi_doc"], "Offer document on AMFI"]] if f["amfi_doc"] else []) + [[u, l] for l, u in f["amc_docs"]["links"]]
    video = any(v["id"] == f["slug"] for v in ctx["videos"])
    peers = [x for x in ctx["funds"] if x["category"] == f["category"] and x["slug"] != f["slug"]]
    row = lambda k, l: f'<tr><th scope="row">{l}</th><td>{e(s[k])}</td></tr>' if s.get(k) else ""
    strat = "".join(row(k, l) for k, l in (("engine", "Where returns come from"), ("shorts", "Shorts and hedges"), ("selection", "How it picks"), ("edge", "What sets it apart"), ("watch", "How it behaves")))
    body = f"""<p class="crumb"><a href="../">Dashboard</a> / <a href="./">All funds</a> / {e(short)}</p>
<h1>{e(f["name"])}</h1><p class="lead">{e(f["amc"])}. {e(f["structure"])}. {e(f["objective"])}</p>
<div class="btns"><a class="btn" href="../#fund={f["slug"]}">Open in the dashboard</a>{f'<a class="btn b2" href="../{e(f["onepager"])}">One-page PDF</a>' if f.get("onepager") else ""}{f'<a class="btn b2" href="../#v={f["slug"]}">Watch the video</a>' if video else ""}</div>
<div class="kf">{"".join(f'<div><div class="l">{l}</div><div class="v">{v}</div><div class="s">{e(x)}</div></div>' for l, v, x in kf)}</div>
<h2>Returns to {nice(f["nav_date"])}</h2><div class="tw"><table><thead><tr><th scope="col">Period</th><th scope="col" class="r">{e(f["brand"])}</th><th scope="col" class="r">Category average</th><th scope="col" class="r">Funds in the average</th></tr></thead><tbody>{ret}</tbody></table></div>
<p class="muted small">Calculated here from AMFI NAVs, Regular plan, Growth option. Not annualised. Since launch is measured from the issue price. Past performance does not show future results.</p>
<h2>Fund facts</h2><table><tbody>{fact_rows}</tbody></table>{checked}
{f'<h2>Strategy</h2><p>{e(a.get("approach"))}</p><table><tbody>{strat}</tbody></table>' if strat else ""}
<h2>Allocation</h2><div class="two"><div>{allow}</div><div>{held or f'<h3>What it has held</h3><p>{e(f["port"]["text"] or a.get("read"))}</p>'}</div></div>
{port}{tax}
<h2>Documents</h2><p class="links">{"".join(ext(u, l) for u, l in docs)}</p>
<h2>Other {e(short)} funds</h2><p class="links">{"".join(f'<a href="{x["slug"]}.html">{e(x["brand"])}</a>' for x in peers) or "None yet."}</p>"""
    desc = f"{f['name']} by {f['amc']}: NAV, returns, cost, exit load, what the fund house allows, month-end portfolio and tax, with sources and dates."
    url = config.SITE_URL + f["page"]
    ld = {"@context": "https://schema.org", "@graph": [
        {"@type": "WebPage", "@id": url, "url": url, "name": f["name"], "description": desc, "dateModified": ctx["today"], "inLanguage": "en-IN",
         "about": {"@type": "InvestmentFund", "name": f["name"], "category": short, "provider": {"@type": "Organization", "name": f["amc"]}}},
        {"@type": "BreadcrumbList", "itemListElement": [{"@type": "ListItem", "position": i, "name": n, "item": u} for i, (n, u) in enumerate(
            [("Dashboard", config.SITE_URL), ("All funds", config.SITE_URL + "funds/"), (f["name"], url)], 1)]}]}
    return shell(f["page"], f["name"], desc, body, ld)


def funds_index(ctx):
    body = [f'<h1>All SIF strategies</h1><p class="lead">{len(ctx["funds"])} strategies with a NAV on AMFI, by category and then by name. The order is not a rating.</p>']
    for c in ctx["categories"]:
        g = [f for f in ctx["funds"] if f["category"] == c["name"]]
        body.append(f'<h2>{e(c["name"])}s</h2><div class="tw"><table><thead><tr><th scope="col">Fund</th><th scope="col">Fund house</th><th scope="col">First NAV</th><th scope="col" class="r">AUM (₹ Cr)</th><th scope="col" class="r">NAV (₹)</th></tr></thead><tbody>'
                    + "".join(f'<tr><th scope="row"><a href="{f["slug"]}.html">{e(f["name"])}</a></th><td>{e(f["amc"])}</td><td>{nice(f["inception"])}</td><td class="r">{format(f["aum_cr"], ",.0f") if f["aum_cr"] else "–"}</td><td class="r">{f["nav"]:,.4f}</td></tr>' for f in g)
                    + "</tbody></table></div>")
    body.append(f'<p class="muted small">NAVs: AMFI, to {ctx["asof_label"]}. AUM: latest month-end figure from each fund house.</p>')
    return shell("funds/index.html", "All SIF strategies", f"Every Specialised Investment Fund strategy with a NAV on AMFI: {len(ctx['funds'])} funds by category, with fund house, size and NAV.", "".join(body))


# ------------------------------------------------------------------ information pages
def info_pages(ctx):
    """{file: (title, description, body)}"""
    contact = f'<a href="{e(config.CONTACT_URL)}" rel="noopener">{e(config.CONTACT_LABEL)}</a>'
    updated = f'<p class="muted small">Last updated: {long_date(config.PAGES_UPDATED)}</p>'
    third = [f["name"] for f in ctx["funds"] if f["port"]["k"] == "third"]
    n_third = sum(bool(f["allocation"]["sources"]["third"]) for f in ctx["funds"])
    old_filings = sum(not x["url"] for x in ctx["filings"])
    P = {}
    P["about.html"] = ("About this site", "What this site covers, who it is for and how it is run.", f"""<h1>About this site</h1>
<p class="lead">This site follows India's Specialised Investment Funds (SIFs): their NAVs, returns, portfolios, costs, allocation ranges and tax rules, with short videos that explain how each fund works.</p>
<p>It is an independent personal project, made for information and learning. It is not run, sponsored or endorsed by any fund house, AMFI or SEBI.</p>
<h2>What it does not do</h2><p>The site is not run under any SEBI registration. It does not offer investment advice or research services, and it does not sell or distribute funds. It does not rate or rank funds: lists are in name order unless you sort them.</p>
<h2>How it is made</h2><p>A program reads AMFI's published data every morning and rebuilds the pages. Fund facts, allocation ranges and tax notes are read from scheme documents and fund house publications and are updated when those change. The <a href="sources.html">Sources and methodology</a> page lists each source and how figures are worked out.</p>
<h2>How it is paid for</h2><p>There are no advertisements, sponsored items or paid links on the site.</p>
<p>Found a mistake? Please use the <a href="contact.html">Contact and corrections</a> page.</p>""")

    rows = [("Fund list, category and NAVs", "AMFI's daily SIF NAV file and NAV history", "Daily"),
            ("Returns, volatility, drawdown and category averages", "Calculated here from AMFI NAVs", "Daily"),
            ("Expense ratios (TER)", "AMFI's daily disclosure: the base expense ratio plus brokerage, transaction costs and statutory levies. Some factsheets print a lower figure that leaves part of this out", "Daily"),
            ("NFO dates", "AMFI's list of SIF strategies", "Daily"),
            ("Filings", "SEBI's list of mutual fund filings" + (f". {old_filings} noted earlier from a third-party tracker carr{'y' if old_filings > 1 else 'ies'} no SEBI link" if old_filings else ""), "Daily"),
            ("Objective", "AMFI's record of the strategy", "When it changes"),
            ("Exit load, exit days, managers, risk band, benchmark, minimum investment", "Scheme documents filed with AMFI and fund house notices, checked against the documents on the date shown on each fund's page", "When documents change"),
            ("Industry and category assets (AUM)", "AMFI's monthly report", "Monthly"),
            ("Each fund's assets and month-end portfolio", "The fund house's own factsheet or portfolio file" + (f". Not found for {' and '.join(third)}: their split comes from third-party trackers and is marked so" if third else ""), "Monthly"),
            ("What each fund allows and plans", "Asset allocation table in the offer document, and the fund house's own presentation or factsheet", "When documents change"),
            ("What each fund has held (“held so far”)", f"Month-end portfolios from fund houses. For {n_third} funds, some earlier months were first read from third-party trackers; those links are listed separately under each fund", "Monthly")]
    if ctx["show_index"]:
        rows.append(("Index levels and returns", "NSE's daily closing file: NIFTY 50, NIFTY 500 and NIFTY MidSmallcap 400. These are price indices, so dividends are not included", "Daily"))
    rows.append(("Tax notes", "Income-tax law and scheme documents" + (f", last reviewed {long_date(ctx['tax_checked'])}" if ctx["tax_checked"] else ""), "When reviewed"))
    checked = ctx["checked"]
    est = """<h3>Est. equity exposure</h3><p>A statistical estimate (beta): how much the fund's daily NAV moved for each 1% move in the NIFTY 500 over the last 63 trading days, with at least 30 days of NAVs. The fund house does not publish it, and it can be well off, above all for new funds and small-cap funds.</p>""" if ctx["show_index"] else ""
    notes = "".join(f"<li>{e(x)}</li>" for x in ctx["errors"])
    P["sources.html"] = ("Sources and methodology", "Where every figure on the site comes from, how often it is updated and how returns, net equity and averages are worked out.", f"""<h1>Sources and methodology</h1>
<p class="lead">Official sources come first: AMFI, SEBI, NSE and the fund houses themselves. Anything from another site is marked “third-party”.</p>
<div class="tw"><table><thead><tr><th scope="col">What you see</th><th scope="col">Where it comes from</th><th scope="col">Updated</th></tr></thead><tbody>{"".join(f'<tr><th scope="row">{e(a)}</th><td>{e(b)}.</td><td>{e(c)}</td></tr>' for a, b, c in rows)}</tbody></table></div>
<p class="muted small">Latest NAVs: {ctx["asof_label"]}. NFO list last read {nice(checked.get("nfo"))}, expense ratios {nice(checked.get("ter"))}, SEBI filings {nice(checked.get("filings"))}. Month-end reference: {nice(ctx["month_end"])}.</p>
{f'<h2>Notes from the last update</h2><ul>{notes}</ul>' if notes else ""}
<h2>How figures are worked out</h2>
<h3>Returns</h3><p>From the NAVs of the Regular plan, Growth option. A 3-month return starts from the NAV on the same calendar day three months earlier, or the last one before it. Returns are not annualised; “CAGR” appears only for funds older than a year. Since launch is measured from the issue price (₹10, or ₹1,000 for a few funds).</p>
<h3>First NAV</h3><p>The date of the first NAV on AMFI. Units are usually allotted a few days earlier.</p>
<h3>Category averages</h3><p>Simple averages of the funds that have a return for that period. A fund whose NAV is more than five working days behind the others is flagged and left out.</p>
<h3>Open to the market (net equity)</h3><p>Shares held, plus futures and options bought, less hedges and shorts, as a share of the fund. It comes from a month-end portfolio, so it can be weeks old.</p>{est}
<h3>Split by strategy</h3><p>If the fund house publishes its own split, that is used. Otherwise each future sold is matched to the share it hedges: matched shares count as hedged, the rest as long, and futures sold with no matching share as unhedged shorts. The method used is named beside each split.</p>
<h3>Volatility and maximum drawdown</h3><p>Volatility is the yearly standard deviation of daily returns. Maximum drawdown is the largest fall from an earlier high. Both use daily NAVs since the first one.</p>
<h3>Checks</h3><p>A NAV that jumps more than 15% in a day is held back until later NAVs confirm it. If a source cannot be read, the last good copy stays with its date, and the page says so.</p>
<h2>Videos</h2><p>Each video describes the fund on the date it shows and is not updated daily.</p>
<h2>Known limits</h2><p>New funds have no portfolio until their first month-end. Fund houses report derivatives in different ways, so figures may not match exactly across funds. Fund descriptions are summaries written for this site from scheme documents, factsheets and fund house presentations.</p>""")

    P["glossary.html"] = ("Glossary", "Plain meanings of the terms used on this site: SIF, NAV, AUM, TER, NFO, net equity, arbitrage, covered call, risk band and more.", "<h1>Glossary</h1><p class='lead'>What the terms on this site mean.</p><dl class='gl'>"
                          + "".join(f"<dt>{e(a)}</dt><dd>{e(b)}</dd>" for a, b in GLOSSARY if ctx["show_index"] or a not in ("Est. equity exposure", "Price index and total return index (TRI)")) + "</dl>")

    P["disclaimer.html"] = ("Disclaimer", "The site is for information and learning only. It is not investment, legal or tax advice.", f"""<h1>Disclaimer</h1>{updated}
<p><b>For information and learning only.</b> Nothing on this site, in its one-page PDFs, its workbook or its videos is investment, legal or tax advice, a research report, a recommendation, or an offer to buy or sell any fund or security. It does not take account of your goals, finances or risk tolerance. Fund names and holdings are shown as facts or examples, not as recommendations.</p>
<p><b>Not registered.</b> The site is not run under any SEBI registration and does not offer investment advice or research services.</p>
<p><b>Risk.</b> SIFs can use derivatives and short positions, and you can lose money. They have a minimum investment of ₹10 lakh per fund house across its SIF strategies, except for accredited investors. Read the fund's latest Investment Strategy Information Document (ISID) before you decide, and consider speaking to a SEBI-registered investment adviser.</p>
<p><b>Past performance.</b> Returns are for past periods and do not show what will happen next. Many SIFs are new, so their record is short. Unless a table says otherwise, returns are for the Regular plan, Growth option.</p>
<p><b>Order of lists.</b> Lists are in name order unless you sort them. Sorting orders a list by one number for one period. It is not a rating of the funds.</p>
<p><b>Allocation ranges.</b> “What the fund house allows” comes from the scheme document. “What it has held” is what past month-end portfolios showed. That is history, not a limit, and it can change at any time.</p>
<p><b>Estimates.</b> Figures marked “Est.” are calculated for this site. The method is on the <a href="sources.html">Sources and methodology</a> page.</p>
<p><b>Accuracy.</b> Data is collected partly by software and can be late, incomplete or wrong. Always check the fund house's or AMFI's own page before relying on a figure.</p>
<p><b>Tax.</b> Tax notes are general{f" and were last reviewed on {long_date(ctx['tax_checked'])}" if ctx["tax_checked"] else ""}. Check with a tax adviser.</p>""")

    P["terms.html"] = ("Terms of use", "The terms for using this site, its PDFs, workbook and videos.", f"""<h1>Terms of use</h1>{updated}
<p><b>What this is.</b> {e(config.SITE_NAME)} is an information site run as an independent personal project. By using it you accept these terms.</p>
<p><b>No advice.</b> Please read the <a href="disclaimer.html">Disclaimer</a>. It is part of these terms. Using the site or writing to it does not create an adviser and client relationship.</p>
<p><b>Using the content.</b> You may read, link to and share pages, and download the PDFs and workbook for your own personal use. Please do not copy the site or its videos in bulk, or sell them, without permission. Data and documents that belong to others stay subject to their terms.</p>
<p><b>No guarantee.</b> The site is provided as it is. It may contain errors, be out of date or be unavailable.</p>
<p><b>Liability.</b> As far as the law allows, the person running this site is not liable for losses that come from relying on it. Nothing here limits any liability or consumer right that cannot be limited by law.</p>
<p><b>Other websites.</b> Links are for convenience. This site does not control those pages, and a link is not an endorsement.</p>
<p><b>Paid content.</b> There are no advertisements or paid links.</p>
<p><b>Changes.</b> The site and these terms may change. The date above shows the last change.</p>
<p><b>Law.</b> Indian law applies.</p><p>Questions: see <a href="contact.html">Contact and corrections</a>.</p>""")

    P["privacy.html"] = ("Privacy", "The site has no sign-up, forms, analytics, advertising or cookies.", f"""<h1>Privacy</h1>{updated}
<p><b>In short.</b> You do not need an account to use this site. It has no sign-up, forms, analytics or advertising, and it sets no cookies. Pages, fonts and videos are all served from the site itself, so opening a page contacts no other company.</p>
<p><b>Hosting.</b> The site is served by {e(config.HOST_NAME)}. Like any host, it receives your IP address and basic browser details to deliver pages and keep them secure. See <a href="{e(config.HOST_PRIVACY_URL)}" rel="noopener">the host's privacy statement</a>.</p>
<p><b>Links.</b> If you follow a link to AMFI, SEBI, a fund house or another site, that site's own privacy policy applies.</p>
<p><b>If you write in.</b> Messages go through {contact}, which is public and is run by GitHub under its own privacy policy. Please do not post personal or financial details there. If you did so by mistake, you can edit or delete your message, or ask on the same page for it to be removed.</p>
<p><b>Questions.</b> See <a href="contact.html">Contact and corrections</a>.</p>""")

    log = json.load(open(os.path.join(HERE, "data", "corrections.json"), encoding="utf-8"))["log"]
    P["contact.html"] = ("Contact and corrections", "How to report an error or a rights concern, and a log of important corrections.", f"""<h1>Contact and corrections</h1>
<p class="lead">Please write through {contact}. It is public and needs a free GitHub account, so leave out personal and financial details.</p>
<h2>Report an error</h2><p>Please give the fund's name, what the page, PDF or video says, what it should say, and a link to the document that shows it. Confirmed errors are corrected, and important corrections are listed below with the date.</p>
<h2>Fund houses and rights holders</h2><p>If you think something here is wrong, unfair or uses your material without permission, write to the same place with the page and the reason. The item can be taken down while it is checked.</p>
<h2>What this site cannot help with</h2><p>It cannot tell you which fund to buy, sell or hold, and it cannot act on a complaint about a fund house, broker or distributor. For those, contact the firm first, then <a href="https://scores.sebi.gov.in" rel="noopener">SEBI's SCORES portal</a>.</p>
<h2>Corrections</h2><div class="tw"><table><thead><tr><th scope="col">Date</th><th scope="col">Where</th><th scope="col">What changed</th></tr></thead><tbody>{"".join(f'<tr><td>{nice(x["date"])}</td><td>{e(x["page"])}</td><td>{e(x["what"])}</td></tr>' for x in log)}</tbody></table></div>""")

    lic = lambda f, t: f'<a href="licences/{f}">{t}</a>'
    P["copyright.html"] = ("Copyright and licences", "Trademarks, third-party material and the open-source fonts and software used by this site.", f"""<h1>Copyright and licences</h1>
<p>Data, documents and names that belong to others stay theirs. This site uses facts from them, names the source beside the figure and links to it where it can.</p>
<p>Fund, fund house and index names, including Nifty, BSE and CRISIL names, are trademarks of their owners. They are used only to identify the fund or benchmark being described. No sponsorship or endorsement is implied.</p>
<p>Rights holders can write through the <a href="contact.html">Contact and corrections</a> page. Please name the page, the material and your right in it.</p>
<h2>Open-source items</h2><table><thead><tr><th scope="col">Item</th><th scope="col">Used for</th><th scope="col">Licence</th></tr></thead><tbody>
<tr><th scope="row">Jost</th><td>Text on the site (Latin subset)</td><td>{lic("Jost-OFL.txt", "SIL Open Font License 1.1")}</td></tr>
<tr><th scope="row">Inter</th><td>One-page PDFs</td><td>{lic("Inter-OFL.txt", "SIL Open Font License 1.1")}</td></tr>
<tr><th scope="row">Source Serif 4</th><td>One-page PDFs</td><td>{lic("SourceSerif4-OFL.txt", "SIL Open Font License 1.1")}</td></tr>
<tr><th scope="row">openpyxl, et_xmlfile</th><td>Building the Excel workbook</td><td>{lic("openpyxl-MIT.txt", "MIT")}, {lic("et_xmlfile-MIT.txt", "MIT")}</td></tr>
<tr><th scope="row">pypdf</th><td>Reading fund house PDFs</td><td>{lic("pypdf-BSD.txt", "BSD 3-Clause")}</td></tr></tbody></table>""")
    return P


GLOSSARY = [
    ("SIF", "Specialised Investment Fund. A category SEBI created between mutual funds and portfolio management services. It can take limited short positions and needs at least ₹10 lakh per fund house, except for accredited investors."),
    ("NAV", "Net asset value: the price of one unit of a fund, published on every business day."),
    ("AUM", "Assets under management: the total money in a fund. Shown in ₹ crore (1 crore = 10 million)."),
    ("TER", "Total expense ratio: the yearly cost of the fund as a share of its assets. It is already taken out of the NAV. The figure here is AMFI's total, which includes brokerage, transaction costs and statutory levies. The Direct plan costs less than the Regular plan because it pays no distributor commission."),
    ("NFO", "New fund offer: the first sale of a new fund's units, open for a few days."),
    ("ISID", "Investment Strategy Information Document: the offer document of a SIF strategy."),
    ("AMC", "Asset management company, also called the fund house."),
    ("Risk band", "SEBI's risk scale for SIFs. Level 1 is the lowest risk and Level 5 the highest. The fund house sets it and can change it."),
    ("Open to the market, or net equity", "The part of the fund that gains or loses directly when shares move, after hedges and shorts are taken off."),
    ("Est. equity exposure", "An estimate of how much the fund moves when the NIFTY 500 moves by 1%. Also called beta."),
    ("Hedged equity, or arbitrage", "Shares held with futures sold against them. A fall in the share is made up by the future, so the return comes from the price gap between the two."),
    ("Covered call", "Holding a share and selling an option on it. The fund earns the option premium but gives up gains above a set price."),
    ("Collar", "Holding a share, buying a put option for protection and selling a call option to help pay for it. It limits both the loss and the gain."),
    ("Unhedged short", "A bet that a share or index will fall, with nothing held against it. SEBI limits it to 25% of a SIF."),
    ("REITs and InvITs", "Listed trusts that own offices and malls (REITs) or roads, power lines and similar assets (InvITs) and pay out most of their income."),
    ("Max DD, or maximum drawdown", "The largest fall in NAV from an earlier high."),
    ("Volatility", "How much the NAV swings from day to day, stated as a yearly figure."),
    ("CAGR", "Compound annual growth rate: the steady yearly rate that gives the same total return. Used only for periods over a year."),
    ("Price index and total return index (TRI)", "A price index leaves out dividends; a TRI includes them. Most funds are measured against a TRI, which is higher than the price index shown on this site."),
    ("Exit load", "A charge taken from your money if you leave before a set time."),
    ("Interval fund", "A fund you can leave only on set days, sometimes with notice. An open-ended fund can be left on any business day."),
    ("Accredited investor", "An investor certified under SEBI's rules on income or net worth, who can invest a smaller minimum."),
    ("IDCW", "Income distribution cum capital withdrawal: the option that pays money out from time to time. The Growth option does not."),
    ("Split not disclosed", "The fund house does not say how much of its shares are hedged."),
]


# ------------------------------------------------------------------ pictures, sitemap, 404
def pictures(out):
    """assets/share.png (1200 x 630) and assets/icon-180.png, drawn with Chrome so they follow the site name. The last good copies stay in assets/."""
    exe = onepager.chrome()
    if exe:
        font = "file://" + os.path.join(ASSETS, "fonts", "jost.woff2").replace(" ", "%20")
        mark = open(os.path.join(ASSETS, "favicon.svg"), encoding="utf-8").read()
        base = f"<style>@font-face{{font-family:Jost;src:url('{font}');font-weight:400 700}}*{{margin:0;box-sizing:border-box}}body{{font-family:Jost,sans-serif}}svg{{display:block}}</style>"
        share = (base + f"<div style='width:1200px;height:630px;background:{config.TEAL};color:#fff;padding:84px 90px;border-bottom:18px solid #F0C29B'><div style='width:104px;box-shadow:0 0 0 2px #6E9A9A;border-radius:20px'>{mark}</div>"
                 f"<div style='font-weight:600;font-size:92px;line-height:1.02;margin-top:52px;letter-spacing:-.02em'>{e(config.SITE_NAME)}</div><div style='font-size:36px;line-height:1.35;margin-top:24px;color:#D5E3E2;max-width:960px'>NAVs, portfolios, costs and allocation ranges of India's Specialised Investment Funds</div></div>")
        icon = base + f"<div style='width:180px;height:180px;background:{config.TEAL}'>{mark}</div>"
        for name, page, w, h in (("share.png", share, 1200, 630), ("icon-180.png", icon, 180, 180)):
            with tempfile.TemporaryDirectory() as t:
                src, png = os.path.join(t, "p.html"), os.path.join(t, "p.png")
                with open(src, "w", encoding="utf-8") as fh:
                    fh.write("<!DOCTYPE html><meta charset=utf-8>" + page)
                try:
                    subprocess.run([exe, "--headless=new", "--disable-gpu", "--no-sandbox", "--hide-scrollbars", "--allow-file-access-from-files", "--force-device-scale-factor=1",
                                    f"--window-size={max(w, 500)},{h}", f"--screenshot={png}", "file://" + src], check=True, timeout=60, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    if w < 500:   # Chrome's window cannot be that narrow
                        from PIL import Image
                        Image.open(png).crop((0, 0, w, h)).save(png)
                    if os.path.getsize(png) > 1000:
                        shutil.copyfile(png, os.path.join(ASSETS, name))
                except Exception:  # the committed picture is used
                    pass
    for name in ("share.png", "icon-180.png", "favicon.svg", "site.css"):
        if os.path.exists(os.path.join(ASSETS, name)):
            shutil.copyfile(os.path.join(ASSETS, name), os.path.join(out, "assets", name))
    os.makedirs(os.path.join(out, "assets", "fonts"), exist_ok=True)
    shutil.copyfile(os.path.join(ASSETS, "fonts", "jost.woff2"), os.path.join(out, "assets", "fonts", "jost.woff2"))


def write_all(ctx, out, log=print):
    os.makedirs(os.path.join(out, "assets"), exist_ok=True)
    pictures(out)
    for d, src in (("licences", os.path.join(HERE, "licences")),):
        shutil.rmtree(os.path.join(out, d), ignore_errors=True)
        shutil.copytree(src, os.path.join(out, d))
    shutil.rmtree(os.path.join(out, "funds"), ignore_errors=True)
    os.makedirs(os.path.join(out, "funds"))

    def put(path, text):
        with open(os.path.join(out, path), "w", encoding="utf-8") as fh:
            fh.write(text)
    urls = [("", ctx["today"]), ("funds/", ctx["today"])]
    put("funds/index.html", funds_index(ctx))
    for f in ctx["funds"]:
        put(f["page"], fund_page(f, ctx))
        urls.append((f["page"], ctx["today"]))
    for name, (title, desc, body) in info_pages(ctx).items():
        put(name, shell(name, title, desc, body))
        urls.append((name, ctx["today"] if name == "sources.html" else config.PAGES_UPDATED))
    put("404.html", shell("404.html", "Page not found", "This page does not exist.", f"""<h1>Page not found</h1><p class="lead">The address may have changed, or the fund may no longer be listed.</p>
<div class="btns"><a class="btn" href="{config.SITE_URL}">Open the dashboard</a><a class="btn b2" href="{config.SITE_URL}funds/">See all funds</a></div>""", absolute=True, index=False))
    put("robots.txt", f"User-agent: *\nAllow: /\n\nSitemap: {config.SITE_URL}sitemap.xml\n")
    put("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"<url><loc>{e(config.SITE_URL + quote(u))}</loc><lastmod>{d}</lastmod></url>\n" for u, d in urls) + "</urlset>\n")
    log(f"Pages: {len(ctx['funds'])} funds and {len(NAV)} information pages")
