"""Collects the day's data from official sources only.

  AMFI   fund list, category, structure, NAV history and returns, quarterly average AUM (fetch_amfi.py)
         NFO dates, offer documents, summary documents and daily expense ratios (fetch_official.py)
  SEBI   draft offer documents filed for new SIF strategies (fetch_official.py)

Every feed keeps its last good copy, so an outage or a changed page never blanks the site and never stops the build.
"""
import re
from datetime import date

import fetch_amfi
import fetch_official


def _brand_of(amfi_name):
    m = re.match(r"^(.*?)\s+(Equity|Hybrid|Sector|Active)\b", amfi_name)
    return (m.group(1) if m else amfi_name.split()[0]).strip()


def fetch_everything(log=print):
    errors = []
    try:
        amfi, errs = fetch_amfi.fetch_all(log)
        errors += errs
    except Exception as e:
        amfi = fetch_amfi.saved_funds()
        errors.append(f"AMFI's NAV file could not be read ({str(e)[:90]}); showing the last saved NAVs")
        log("AMFI FAILED, using saved NAVs:", e)
    funds = [{"slug": a["slug"], "brand": _brand_of(a["amfi_name"]), "brand_line": a["brand_line"], "category": a["category"], "structure": a["structure"],
              "navs": a["navs"], "held": a.get("held", []), "amfi_code": a["sd_id"], "avg_aum": a["amfi_aum_cr"], "avg_aum_period": a["amfi_aum_period"]} for a in amfi]
    log("AMFI and SEBI: NFOs, expense ratios, summary documents, filings ...")
    off, errs = fetch_official.refresh({f["slug"] for f in funds}, log)
    return {"date": date.today().isoformat(), "funds": funds, "official": off, "errors": errors + errs}
