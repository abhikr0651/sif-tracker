#!/bin/bash
# Runs the SIF tracker build. Used by the daily scheduler; safe to run by hand.
cd "$(dirname "$0")" || exit 1
[ -x .venv/bin/python ] || { python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt; }
mkdir -p logs
{ .venv/bin/python build.py && .venv/bin/python prepublish.py; } >> "logs/build_$(date +%Y-%m).log" 2>&1
status=$?
# keep 60 days of dated Excel files
find output -name 'SIF_Tracker_20*.xlsx' -mtime +60 -delete 2>/dev/null
exit $status
