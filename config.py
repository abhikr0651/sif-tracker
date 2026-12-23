"""Site settings (site_config.json) used by every part of the build, and the user agent the tracker sends."""
import json
import os
import time

os.environ["TZ"] = "Asia/Kolkata"   # every date and time on the site is Indian time, wherever the build runs
if hasattr(time, "tzset"):
    time.tzset()

HERE = os.path.dirname(os.path.abspath(__file__))

with open(os.path.join(HERE, "site_config.json"), encoding="utf-8") as _f:
    _C = json.load(_f)

SITE_NAME = _C["site_name"]
SITE_URL = _C["site_url"].rstrip("/") + "/"
TAGLINE = _C["tagline"]
DESCRIPTION = _C["description"]
CONTACT_URL = _C["contact_url"]
CONTACT_LABEL = _C["contact_label"]
HOST_NAME = _C["host_name"]
HOST_PRIVACY_URL = _C["host_privacy_url"]
PAGES_UPDATED = _C["pages_updated"]
SHOW_INDEX = bool(_C.get("show_index_data", True))

# Says plainly what is asking. Sites that refuse it are left alone and the last saved copy is used.
USER_AGENT = f"SIFDailyTracker/1.0 (+{SITE_URL})"

# House palette. Text pairs meet WCAG AA on white: TEAL 9.9, COPPER 5.6, INK2 6.9, INK3 5.2.
TEAL = "#17494D"
COPPER = "#A8551F"
