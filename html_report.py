"""Writes a single self-contained HTML dashboard (data + Excel file embedded, works offline / as email attachment)."""
import base64
import json
from datetime import date


def _clean(f):
    keep = ["slug", "name", "brand", "amc", "category", "structure", "inception", "nav", "nav_date", "r1d", "r1w",
            "r1m", "r3m", "r6m", "r1y", "si_abs", "si_cagr", "vol", "max_dd", "cur_dd", "aum_cr", "aum_date",
            "ter_reg", "ter_dir", "min_inv", "exit_load", "subscription", "redemption", "risk_band", "benchmark",
            "managers", "objective", "portfolio", "return_profile", "invest_link", "factsheet", "url", "is_new",
            "cat_rank_1m", "monthly"]
    d = {k: f.get(k) for k in keep}
    d["navs"] = [[n["date"], n["nav"]] for n in f["navs"]]
    return d


def write_html(path, ctx, xlsx_path):
    with open(xlsx_path, "rb") as fh:
        xb64 = base64.b64encode(fh.read()).decode()
    payload = {
        "asof": ctx["asof_label"], "generated": ctx["generated"],
        "funds": [_clean(f) for f in ctx["funds"]],
        "benchmarks": ctx["benchmarks"], "live": ctx["live_nfos"], "upcoming": ctx["upcoming_nfos"],
        "filings": ctx["filings"], "events": ctx["events"], "months": ctx["months"],
        "categories": [c["name"] for c in ctx["categories"]],
    }
    data = json.dumps(payload, ensure_ascii=False, default=str).replace("</", "<\\/")
    html = TEMPLATE.replace("__DATA__", data).replace("__XLSX__", xb64) \
                   .replace("__XLSXNAME__", f"SIF_Tracker_{date.today().isoformat()}.xlsx") \
                   .replace("__ASOF__", ctx["asof_label"])
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(html)


TEMPLATE = open(__import__("os").path.join(__import__("os").path.dirname(__file__), "template.html"), encoding="utf-8").read()
