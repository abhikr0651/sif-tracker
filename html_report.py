"""Writes the dashboard, output/index.html: template.html with the day's data in it as plain JSON (const D=...)."""
import json
import os

import config
import pages
import strategy_split
from allocation import basis_label

KEEP = ["slug", "name", "brand", "amc", "category", "structure", "inception", "nav", "nav_date", "stale", "r1d", "r1w", "r1m", "r3m", "r6m", "r1y", "si_abs", "si_cagr",
        "vol", "max_dd", "cur_dd", "aum_cr", "aum_date", "aum_src", "ter_reg", "ter_dir", "ter_date", "ter_src", "min_inv", "exit_load", "load_note", "subscription", "redemption",
        "risk_band", "benchmark", "managers", "objective", "facts_src", "facts_checked", "portfolio", "amc_docs", "amfi_doc", "amfi_code", "is_new", "allocation", "monthly",
        "strategy", "tax", "onepager", "page", "holdings", "port"]


def _clean(f):
    d = {k: f.get(k) for k in KEEP}
    d["allocation"] = {**d["allocation"], "label": basis_label(d["allocation"])}
    d["allocation"].pop("src", None)   # shown as "sources", split into the fund house's own and third-party
    return d


def write_html(path, ctx):
    payload = {
        "asof": ctx["asof_label"], "asof_iso": ctx["asof"], "generated": ctx["generated"], "funds": [_clean(f) for f in ctx["funds"]], "averages": ctx["averages"],
        "benchmarks": ctx["benchmarks"], "show_index": ctx["show_index"], "live": ctx["live_nfos"], "upcoming": ctx["upcoming_nfos"], "closed": ctx["closed_nfos"],
        "filings": ctx["filings"], "events": ctx["events"], "months": ctx["months"], "categories": [c["name"] for c in ctx["categories"]], "why": ctx["why"], "videos": ctx["videos"],
        "amfi": ctx["amfi"], "fresh": ctx["fresh"], "checked": ctx["checked"], "notes": ctx["errors"], "buckets": [[k, l, c] for k, l, c in strategy_split.BUCKETS],
        "site": config.SITE_URL, "xlsx": f"SIF_Tracker_{ctx['today']}.xlsx",
    }
    title = f"{config.SITE_NAME}: {config.TAGLINE.replace(' · ', ', ')}"
    ld = {"@context": "https://schema.org", "@graph": [
        {"@type": "WebSite", "@id": config.SITE_URL, "url": config.SITE_URL, "name": config.SITE_NAME, "description": config.DESCRIPTION, "inLanguage": "en-IN"},
        {"@type": "Dataset", "name": "NAVs, returns and month-end portfolios of India's Specialised Investment Funds", "url": config.SITE_URL, "dateModified": ctx["today"],
         "description": f"Daily NAVs and returns of {len(ctx['funds'])} SIF strategies from AMFI, with expense ratios, month-end portfolios, allocation ranges and tax notes read from fund house documents.",
         "isAccessibleForFree": True, "spatialCoverage": "India", "variableMeasured": ["NAV", "Return", "Assets under management", "Total expense ratio"],
         "distribution": [{"@type": "DataDownload", "encodingFormat": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "contentUrl": config.SITE_URL + "SIF_Tracker_latest.xlsx"}]}]}
    with open(os.path.join(config.HERE, "template.html"), encoding="utf-8") as fh:
        html = fh.read()
    for k, v in {
        "__TITLE__": pages.e(title), "__DESC__": pages.e(config.DESCRIPTION), "__SITE_URL__": pages.e(config.SITE_URL), "__SITE_NAME__": pages.e(config.SITE_NAME), "__TAGLINE__": pages.e(config.TAGLINE),
        "__SHARE__": pages.share_tags(title, config.DESCRIPTION, config.SITE_URL), "__LD__": pages.ld_json(ld), "__FOOT__": pages.e(pages.FOOT_LINE), "__FOOTNAV__": pages.foot_nav(""),
        "__ASOF__": ctx["asof_label"], "__COUNT__": str(len(ctx["funds"])),
        "__DATA__": json.dumps(payload, ensure_ascii=False, default=str).replace("</", "<\\/"),   # last, so nothing inside the data is replaced
    }.items():
        html = html.replace(k, v)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(html)
