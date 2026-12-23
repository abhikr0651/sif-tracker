"""Writes a single self-contained HTML dashboard (data + Excel file embedded, works offline / as email attachment)."""
import base64
import json
from datetime import date


def _clean(f):
    keep = ["slug", "name", "brand", "amc", "category", "structure", "inception", "r1d", "r1w",
            "r1m", "r3m", "r6m", "r1y", "si_abs", "si_cagr", "vol", "max_dd", "cur_dd", "aum_cr", "aum_date", "aum_src",
            "ter_reg", "ter_dir", "min_inv", "exit_load", "subscription", "redemption", "risk_band", "benchmark",
            "managers", "objective", "portfolio", "return_profile", "factsheet", "amfi_code", "is_new",
            "allocation", "monthly", "strategy", "tax", "onepager", "holdings"]
    d = {k: f.get(k) for k in keep}
    if d.get("allocation"):
        d["allocation"] = {**d["allocation"], "src": [x for x in d["allocation"].get("src", []) if "sif360" not in x.lower()]}
    return d


def write_html(path, ctx, xlsx_path):
    with open(xlsx_path, "rb") as fh:
        xb64 = base64.b64encode(fh.read()).decode()
    payload = {
        "asof": ctx["asof_label"], "generated": ctx["generated"],
        "funds": [_clean(f) for f in ctx["funds"]],
        "benchmarks": ctx["benchmarks"], "live": ctx["live_nfos"], "upcoming": ctx["upcoming_nfos"],
        "filings": ctx["filings"], "events": ctx["events"], "months": ctx["months"],
        "categories": [c["name"] for c in ctx["categories"]], "why": ctx.get("why", {}),
        "videos": ctx.get("videos", []), "amfi": ctx.get("amfi"), "fresh": ctx.get("fresh"), "closed": ctx.get("closed_nfos", []),
    }
    data = json.dumps(payload, ensure_ascii=False, default=str).replace("</", "<\\/")
    html = TEMPLATE.replace("__DATA__", data).replace("__XLSX__", xb64) \
                   .replace("__XLSXNAME__", f"SIF_Tracker_{date.today().isoformat()}.xlsx") \
                   .replace("__ASOF__", ctx["asof_label"])
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(html)


TEMPLATE = open(__import__("os").path.join(__import__("os").path.dirname(__file__), "template.html"), encoding="utf-8").read()
