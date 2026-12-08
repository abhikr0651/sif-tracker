"""Return / risk calculations from a daily NAV series [{'date': 'YYYY-MM-DD', 'nav': float}, ...]."""
import math
from datetime import date, timedelta


def _d(s):
    return date.fromisoformat(s[:10])


def _months_back(d, n):
    y, m = d.year, d.month - n
    while m <= 0:
        m += 12
        y -= 1
    # clamp day to month length
    for day in (d.day, 30, 29, 28):
        try:
            return date(y, m, day)
        except ValueError:
            continue


def nav_on_or_before(navs, target):
    """Last NAV with date <= target, or None if the series starts after target."""
    best = None
    for n in navs:
        if _d(n["date"]) <= target:
            best = n
        else:
            break
    return best


def face_value(first_nav):
    # SIFs are issued at Rs 10 (a few at Rs 1,000). Infer from the first published NAV.
    if first_nav is None:
        return None
    return 1000.0 if first_nav > 200 else 10.0


def compute(navs, inception):
    out = {k: None for k in ("nav", "nav_date", "r1d", "r1w", "r1m", "r3m", "r6m", "r1y",
                             "si_abs", "si_cagr", "vol", "max_dd", "cur_dd", "days_since_launch")}
    if not navs:
        return out
    last = navs[-1]
    ld = _d(last["date"])
    out["nav"], out["nav_date"] = last["nav"], last["date"]

    def ret_since(target):
        base = nav_on_or_before(navs, target)
        if not base or base is last:
            return None
        # require the series to actually cover the start of the window (allow 5 day gap for holidays)
        if (target - _d(base["date"])).days > 5:
            return None
        return last["nav"] / base["nav"] - 1

    if len(navs) >= 2:
        out["r1d"] = last["nav"] / navs[-2]["nav"] - 1
    out["r1w"] = ret_since(ld - timedelta(days=7))
    out["r1m"] = ret_since(_months_back(ld, 1))
    out["r3m"] = ret_since(_months_back(ld, 3))
    out["r6m"] = ret_since(_months_back(ld, 6))
    out["r1y"] = ret_since(_months_back(ld, 12))

    fv = face_value(navs[0]["nav"])
    out["si_abs"] = last["nav"] / fv - 1
    start = _d(inception) if inception else _d(navs[0]["date"])
    days = (ld - start).days
    out["days_since_launch"] = days
    if days >= 365:
        out["si_cagr"] = (last["nav"] / fv) ** (365.0 / days) - 1

    # annualised volatility of daily returns
    rets = [navs[i]["nav"] / navs[i - 1]["nav"] - 1 for i in range(1, len(navs))]
    if len(rets) >= 20:
        mu = sum(rets) / len(rets)
        var = sum((r - mu) ** 2 for r in rets) / (len(rets) - 1)
        out["vol"] = math.sqrt(var) * math.sqrt(252)

    peak, mdd = navs[0]["nav"], 0.0
    for n in navs:
        peak = max(peak, n["nav"])
        mdd = min(mdd, n["nav"] / peak - 1)
    out["max_dd"] = mdd
    out["cur_dd"] = last["nav"] / peak - 1
    return out


def monthly_returns(navs):
    """{'YYYY-MM': return} using month-end NAVs; first month measured from face value."""
    if not navs:
        return {}
    month_end = {}
    for n in navs:
        month_end[n["date"][:7]] = n["nav"]
    keys = sorted(month_end)
    out, prev = {}, face_value(navs[0]["nav"])
    for k in keys:
        out[k] = month_end[k] / prev - 1
        prev = month_end[k]
    return out
