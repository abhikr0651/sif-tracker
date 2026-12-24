"""One spelling per company, so a stock held by several SIFs is counted once whatever each AMC calls it."""
import re
from collections import Counter

ALIAS = {  # squashed variant -> squashed standard form; only names that are the same listed company
    "titan": "titancompany", "creditanalysisresearch": "careratings", "sbilifeinsurancecompany": "sbilifeinsurance", "hdfcassetmanagementcompany": "hdfcassetmanagement",
    "hdfcamc": "hdfcassetmanagement", "multicommodityexchangeofindia": "multicommodityexchange", "mcx": "multicommodityexchange",
    "ltm": "ltimindtree", "kotakbank": "kotakmahindrabank", "adaniportspecialeconomiczone": "adaniportsspecialeconomiczone",
    "adaniportssez": "adaniportsspecialeconomiczone", "centraldepositoryservicesi": "centraldepositoryservices",
    "cromptongreavesconsumerelectrical": "cromptongreavesconsumerelectricals", "drreddyslabaratories": "drreddyslaboratories",
    "hdfclifeinsurancecoltd": "hdfclifeinsurance", "lifeinsurancecorpora": "lifeinsurance", "lupinlaboratories": "lupin",
    "maxfinancialservice": "maxfinancialservices", "multicommodityexch": "multicommodityexchange", "schaeffleri": "schaeffler",
    "schneiderelectricinfra": "schneiderelectricinfrastructure", "shreecements": "shreecement", "steelauthorind": "steelauthority",
    "tvsmotors": "tvsmotor", "zetwerkmanufacturingbusinesses": "zetwerkmanufacturingbusiness",
    "oilnatugas": "oilnaturalgas", "fsnecommerceventuresnykaa": "fsnecommerceventures", "affle3i": "affle",
    "iciciprudentiallifeinsurance": "icicilifeinsurance",   # renamed in September 2026
    "billionbrainsgarageventuresgroww": "billionbrainsgarageventures", "adaniportsspecialeconomiczonelt": "adaniportsspecialeconomiczone",
}
PLAIN = [  # abbreviations some AMCs print in bond and commodity lines
    (r"\bUnsncd Nabard\b", "NABARD unsecured NCD"), (r"\bUnsec NCD\b", "unsecured NCD"), (r"\bNCPRS\b", "preference shares"), (r"\(MD (?=\d)", "(matures "),
    (r"\bEtcd\b", "futures"), (r"\bHDFC BANK\b", "HDFC Bank"), (r" -(?=\d\d/)", " - "), (r"^0(?=\d\.\d+%)", ""),
    (r"\b(\d\d) (JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC) (20\d\d)\b", lambda m: f"{int(m[1])} {m[2].title()} {m[3]}"),
]
OPTION = re.compile(r"\s*(?:\((call|put)?(?: ?option)?\)|- option)\s*$", re.I)
DROP = re.compile(r"\b(ltd|limited|lt|pvt|private|the|and|co|company|corp|corporation|inc|of|india|indian(?= hotels))\b")


def key(name):
    n = name.lower().replace("&", " and ").replace("l t ", "lt ")
    n = re.sub(r"\((formerly|erstwhile|earlier|prev(iously)?)\b[^)]*\)", " ", n)
    n = re.sub(r"[^a-z0-9 ]", " ", n.replace("'", "").replace(".", ""))
    k = re.sub(r"\s+", "", DROP.sub(" ", n)) or re.sub(r"\s+", "", n)
    return ALIAS.get(k, k)


def tidy(n):
    """Title case for names printed in capitals; 'Ltd.' for every form of Limited."""
    n = re.sub(r"(?i)\s*\((formerly|erstwhile|earlier|prev(iously)?)\b[^)]*\)", "", n).strip()  # a company's old name
    letters = [c for c in n if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) > 0.85 * len(letters) and len(n) > 5:
        small = {"OF", "AND", "THE", "FOR"}
        out = []
        for w in n.split():
            core = re.sub(r"[^A-Z]", "", w)
            if core in small:
                out.append(w.lower())
            elif core in ("LTD", "CO", "PVT", "NEW") or (len(core) > 3 and re.search("[AEIOUY]", core) and core not in ("REIT", "NTPC", "NHPC")):
                out.append(re.sub(r"[A-Za-z]+", lambda m: m.group(0).capitalize(), w).replace("'S", "'s"))
            else:
                out.append(w)
        n = " ".join(out)
        n = n[:1].upper() + n[1:]
    n = re.sub(r"\bLimited\b|\bLTD\b\.?|\bLtd\b\.?|\bLT$", "Ltd.", n)
    n = re.sub(r"\binvit\b", "InvIT", n, flags=re.I)
    for pat, out in PLAIN:
        n = re.sub(pat, out, n)
    return re.sub(r"\s+", " ", n).strip()


def split_option(name):
    """'ITC Ltd. (Call Option)' -> ('ITC Ltd.', ' (call option)')."""
    n = re.sub(r"^CALL (?=.*\(option\))", "", name)
    m = OPTION.search(n)
    if not m:
        return name, ""
    side = (m.group(1) or ("call" if n != name else "")).lower()
    return n[:m.start()], f" ({side} option)" if side else " (option)"


def standard(all_names):
    """{key: display name}: the spelling most AMCs use, preferring one that is not cut short."""
    seen = {}
    for n in all_names:
        seen.setdefault(key(n), Counter())[tidy(n)] += 1
    return {k: max(c.items(), key=lambda x: (x[1], x[0].endswith("Ltd."), len(x[0])))[0] for k, c in seen.items()}
