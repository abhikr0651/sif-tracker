"""'How every SIF works': one summary page and one landscape page per fund, as a single PDF.

    python how_it_works.py output/index.html How_every_SIF_works.pdf

Every figure is read from the finished tracker page, so the PDF cannot differ from the site.
"""
import base64, html, json, os, re, subprocess, sys, tempfile
from datetime import date

import onepager

HERE = os.path.dirname(os.path.abspath(__file__))
e = lambda s: html.escape(str(s if s is not None else ""))
CATS = [("Hybrid Long-Short Fund", "Hybrid long-short", "Hybrid"), ("Active Asset Allocator Long-Short Fund", "Active asset allocator long-short", "Asset Allocator"),
        ("Equity Ex-Top 100 Long-Short Fund", "Equity ex-top 100 long-short", "Ex-Top 100"), ("Equity Long-Short Fund", "Equity long-short", "Equity"),
        ("Sector Rotation Long-Short Fund", "Sector rotation long-short", "Sector Rotation")]
SHORT = {c[0]: c[2] for c in CATS}
NAVY, GOLD = "#17494D", "#A8551F"
PAL = {"open": "#17494D", "hedge": "#7FA9A8", "debt": "#D9A066", "cash": "#E9DDC4", "reit": "#8B8F98", "special": "#4F7F5B", "metal": "#C9A227", "option": "#9C7FB0"}

# what each kind of holding is, in plain words: (words in the label, colour, description)
KIND = [
    (r"synthetic arb", "hedge", "Share bought. Its selling price is fixed with a call and a put."),
    (r"silver \+ gold arb", "metal", "Metal bought, its future sold."),
    (r"merger", "special", "Buys the company being taken over and sells the one it joins."),
    (r"arbitrage \+ covered|covered calls \+ arb", "hedge", "Owns shares, and sells calls or futures against them."),
    (r"cash \+ arb", "cash", "Ready money, and shares with futures sold against them."),
    (r"covered calls with puts", "hedge", "Owns shares, sells calls, buys puts."),
    (r"covered calls \+ option", "option", "Sells calls for extra income."),
    (r"covered call|calls sold", "hedge", "Owns shares and sells calls. Keeps the premium, gives up part of a rally."),
    (r"collar", "hedge", "Owns shares, buys puts, sells calls. A floor below, a ceiling above."),
    (r"fully hedged", "hedge", "Every share bought is also sold in futures."),
    (r"protected|hedged shares", "hedge", "Shares covered with options or futures."),
    (r"hedged \+ open", "open", "Some shares hedged, some open to the market."),
    (r"arbitrage, shares", "hedge", "Buys shares, gold and silver, and sells their futures."),
    (r"arbitrage", "hedge", "Buys the share, sells its future."),
    (r"option trades", "option", "Sells and buys options. Earns if shares do not move much."),
    (r"option and futures", "option", "Other option and futures trades."),
    (r"special|ipo|block", "special", "IPOs, buybacks, block deals and other company events."),
    (r"relative value", "special", "Buys one share, sells a related one."),
    (r"retail loan", "reit", "Many small loans, bundled together."),
    (r"reits? \+ inv", "reit", "Trusts that own offices, malls, roads and power lines."),
    (r"invit", "reit", "Trusts that own roads, power lines and similar assets."),
    (r"reit", "reit", "Trusts that own offices and malls."),
    (r"silver|gold|commodit", "metal", "Moves with metal and commodity prices."),
    (r"not in shares", "cash", "Cash and margin."),
    (r"bank cd", "debt", "Short-term bank paper."),
    (r"t-bills$", "debt", "Short-term government paper."),
    (r"bond|debt|money market|g-sec", "debt", "Bonds, short-term paper and cash that earn interest."),
    (r"margin", "cash", "Money kept with the exchange to back futures and options."),
    (r"etf", "cash", "Ready money, exchange traded funds and backing for futures."),
    (r"cash|t-bill|fund|other[s]?$", "cash", "Ready money, and backing for futures."),
    (r"telecom|health|metal|oil", "open", "One of the sectors held at that month-end."),
    (r"small", "open", "Smaller companies. Open to the market."),
    (r"mid", "open", "Mid-sized companies. Open to the market."),
    (r"large", "open", "The biggest companies. Open to the market."),
    (r"share|compan", "open", "Open to the market."),
]
def num(v):
    return f"{v:.1f}".rstrip("0").rstrip(".") if v is not None else "–"


def rng(lo, hi):
    return f"{num(lo)}%" if lo == hi else f"{num(lo)}–{num(hi)}%"


def whole(v):  # one rounding rule everywhere: half goes up
    return int(v + 0.5)


def kind(label):
    for pat, col, txt in KIND:
        if re.search(pat, label, re.I):
            return PAL[col], txt
    raise SystemExit(f"no description for holding '{label}'")


def key(f):
    return f["slug"].replace("-long-short-fund", "")


def title(f):
    return f"{f['brand']} {SHORT[f['category']]}"


def tax(f):
    r = (f.get("tax") or {}).get("regime")
    return {"equity": "equity, 20%, then 12.5% after 12 months", "nonequity12": "your slab rate, then 12.5% after 12 months",
            "nonequity24": "your slab rate, then 12.5% after 24 months"}[r] + (" (confirm with the AMC)" if "onfirm with" in json.dumps(f["tax"].get("basis", "")) else "")


def bars(rows, cls=""):
    return "".join(f'<div class="lr {cls}"><span>{e(l)}</span><i><b style="left:{lo}%;width:{max(hi - lo, 1.2)}%"></b></i><em>{rng(lo, hi)}</em></div>' for l, lo, hi in rows)


def fund_page(f, n):
    a, w = f["allocation"], f["allocation"]["amc"]
    now, new = a.get("now") or {}, not a.get("now")
    chips = [("Runs like", a["runs_like"][0].lower() + a["runs_like"][1:] if not a["runs_like"].split()[0][:2].isupper() or a["runs_like"].startswith("A ") else a["runs_like"], 1), ("", f["amc"], 0), ("Exit", a["exit"], 0),
             ("Exit load", a["exit_load"] + (" (confirm with the AMC)" if "confirm with" in f["exit_load"] + (f.get("load_note") or "") else ""), 0), ("Tax", tax(f), 0)]
    top = "".join(f'<span class="{"k" if k else ""}">{e(l) + ": " if l else ""}{e(v)}</span>' for l, v, k in chips)
    left = bars(w["limits"]) + (f'<p class="sh">Shorts that are not a hedge: up to {num(w["short"])}% of the fund.</p>' if w.get("short") else "")
    extra = ""
    if w.get("plan"):
        extra = f'<h4>Its own finer plan</h4>{bars(w["plan"], "p")}'
    elif w.get("market"):
        m = w["market"]
        extra = '<h4>Its own finer plan</h4><table><tr><th></th>' + "".join(f"<th>{e(c)}</th>" for c in m["cols"]) + "</tr>" + "".join(
            f"<tr><td>{e(r[0])}</td>" + "".join(f"<td>{e(c)}</td>" for c in r[1:]) + "</tr>" for r in m["rows"]) + "</table>"
    if w.get("market") and w.get("plan"):
        m = w["market"]
        extra = '<h4>Its own finer plan, by market</h4><table><tr><th></th>' + "".join(f"<th>{e(c)}</th>" for c in m["cols"]) + "</tr>" + "".join(
            f"<tr><td>{e(r[0])}</td>" + "".join(f"<td>{e(c)}</td>" for c in r[1:]) + "</tr>" for r in m["rows"]) + "</table>"
    note = f'<p class="nt">{e(w["note"])}</p>' if w.get("note") else ""
    base = [s for s in a["sleeves"] if "on top" not in s[0]]
    over = [s for s in a["sleeves"] if "on top" in s[0]]
    if new:
        right = ('<h3>What it holds</h3><div class="none"><b>No portfolio published yet</b><p>This fund is new. Until its first month-end portfolio is out, only the limits on the left are known. '
                 f'{e(a.get("difference", ""))}</p></div>')
    else:
        tot = sum(now[s[0]] for s in base)
        bar = "".join(f'<i style="width:{now[s[0]] / tot * 100:.2f}%;background:{kind(s[0])[0]}" class="{"d" if kind(s[0])[0] in (PAL["debt"], PAL["cash"], PAL["hedge"], PAL["metal"]) else ""}">{num(now[s[0]]) + "%" if now[s[0]] / tot * 100 >= (3.5 if float(now[s[0]]).is_integer() else 5) else ""}</i>' for s in base)
        cards = "".join(f'<div class="card"><u style="background:{kind(l)[0]}"></u><div><b>{e(l)}</b><p>{e(kind(l)[1])}</p></div><div class="v"><strong>{num(now[l])}%</strong>'
                        + (f"<small>was {rng(lo, hi)}</small>" if lo != hi else "") + "</div></div>" for l, lo, hi in base)
        right = f'<h3>What it held on {e(a["asof"].replace("Nov", "November").replace("Oct", "October"))}</h3><div class="bar">{bar}</div><div class="cards c{min(len(base), 8)}">{cards}</div>'
    pan = []
    if over:
        pan.append('<div class="pn"><h4>On top, through futures and options</h4>' + "".join(
            f'<p class="ot"><b class="{"neg" if re.search("short|sold|hedge", l, re.I) else ""}">{"" if not now.get(l, hi) else "−" if re.search("short|sold|hedge", l, re.I) else "+"}{num(now.get(l, hi))}%</b>{e(l.replace(", on top", ""))}'
            + (f" <small>was {rng(lo, hi)}</small>" if lo != hi else "") + "</p>" for l, lo, hi in over) + "</div>")
    if a.get("net_equity") is not None:
        ob = a.get("open_by_month") or {}
        months = "".join(f'<span><em>{num(v)}</em><i style="height:{max(v, 1) * .34:.0f}px" class="{"on" if j == len(ob) - 1 else ""}"></i>{e(m)}</span>' for j, (m, v) in enumerate(ob.items())) if len(ob) > 1 else ""
        big = f'<b>{num(a["net_equity"])}%</b>'
        body = f'<div class="op">{big}<div class="ms">{months}</div></div>' if months else f'<div class="o1">{big}</div>' + ("" if a.get("open_note") else '<p class="on">Shares covered by futures, calls or collars are not counted.</p>')
        pan.append(f'<div class="pn"><h4>Open to the market</h4>{body}' + (f'<p class="on">{e(a["open_note"])}</p>' if a.get("open_note") else "") + "</div>")
    watch = f['strategy']['watch']
    apart = "" if new else f'<div class="ap"><h4>What sets it apart</h4><p>{e(a["difference"])}</p></div>'
    pan.append(f'<div class="pn w"><h4>Watch</h4><p>{e(watch)}</p></div>')
    src = "Fund house's range: offer document (ISID)" + (f", and {w['plan_src'][0].lower() + w['plan_src'][1:] if not w['plan_src'][:3].isupper() else w['plan_src']}" if w.get("plan_src") else "") + "."
    hist = "" if new else f" Holdings: {a['read']}. “Was” is the lowest and highest month-end level read. It is history, not a limit."
    return f'''<section class="pg" id="{key(f)}"><header><div><h1>{e(title(f))}: how it works</h1><p>{e(a["approach"])}</p></div><span>{e(f["category"])}</span></header>
<div class="chips">{top}</div><div class="body"><div class="l"><h3>What the fund house allows</h3>{left}{extra}{note}</div><div class="r">{right}<div class="pans">{"".join(pan)}</div>{apart}</div></div>
<footer><span>{e(src + hist)}</span><span>For learning only. Not investment advice.</span><b>{n}</b></footer></section>'''


def summary(groups, asof, total):
    cols = ""
    for cat, name, _ in CATS:
        rows = "".join(f'<div class="s"><div><b>{e(title(f))}</b><p>{e(f["allocation"]["runs_like"])}</p></div><strong>{num(f["allocation"]["net_equity"]) + "%" if f["allocation"].get("net_equity") is not None else "<small>New</small>"}</strong></div>' for f in groups[cat])
        cols += f"<h3>{e(name)}</h3>{rows}"
    late = [f"{title(f)}: {f['allocation']['asof']}" for g in groups.values() for f in g if f["allocation"].get("now") and f["allocation"]["asof"] != asof]
    return f'''<section class="pg sum" id="summary"><header><div><h1>All {total} SIFs: what each one runs like</h1><p>The number is how much of the fund was open to the share market. Shares covered by futures, calls or collars are not counted.</p></div><span>Specialised Investment Funds, India</span></header>
<div class="cols">{cols}</div><footer><span>Net equity on {e(asof)}; for the qsif funds, their November average{". " + e("; ".join(late)) if late else ""}. In order of open equity, which is not a rating. “New” means no portfolio yet. Where a fund house does not state the open part, it is worked out from its holdings.</span><span>For learning only. Not investment advice.</span><b>1</b></footer></section>'''


CSS = """@page{size:1200px 676px;margin:0}*{box-sizing:border-box;margin:0;padding:0}
@font-face{font-family:Inter;src:url(INTER) format('woff2');font-weight:100 900}
body{font-family:Inter,sans-serif;color:#23282B;-webkit-print-color-adjust:exact;print-color-adjust:exact;font-size:12px;line-height:1.4}
.pg{width:1200px;height:676px;background:#FBF9F4;position:relative;overflow:hidden;page-break-after:always;break-after:page}
header{background:NAVY;color:#fff;height:102px;padding:0 44px;display:flex;justify-content:space-between;align-items:center;gap:40px}
header h1{font-size:29px;font-weight:800;letter-spacing:-.02em;line-height:1.15}header p{font-size:13.5px;color:#DCE8E7;margin-top:4px;max-width:900px;line-height:1.35}
header span{font-size:11px;color:#DCE8E7;border:1px solid #6E9A9A;border-radius:99px;padding:5px 13px;white-space:nowrap}
.chips{padding:13px 44px 0;display:flex;flex-wrap:wrap;gap:7px}.chips span{font-size:11.5px;border:1px solid #D9D2C3;background:#fff;border-radius:6px;padding:3px 10px}.chips .k{background:#F3DDC9;border-color:#E3BF9F;font-weight:700}
.body{display:grid;grid-template-columns:400px minmax(0,1fr);gap:30px;align-items:start;padding:14px 44px 0;height:492px}
h3{font-size:15px;font-weight:800;color:NAVY;margin-bottom:9px;letter-spacing:-.01em}h4{font-size:12.5px;font-weight:700;color:#23282B;margin:12px 0 6px}
.l{background:#fff;border:1px solid #E3DDD0;border-radius:10px;padding:13px 16px;align-self:start}
.lr{display:grid;grid-template-columns:142px 1fr 62px;gap:10px;align-items:center;padding:3.5px 0;font-size:12px}.lr i{height:9px;border-radius:5px;background:#EFEBE1;position:relative;display:block}.lr i b{position:absolute;top:0;bottom:0;background:NAVY;border-radius:5px}.lr.p i b{background:#7FA9A8}.lr em{font-style:normal;font-weight:700;text-align:right;white-space:nowrap}
.sh,.nt{font-size:11.5px;color:#5A6164;margin-top:7px}table{border-collapse:collapse;width:100%;font-size:11px}th{font-weight:600;color:#5A6164;text-align:left;padding:3px 6px 4px 0;vertical-align:bottom;line-height:1.25}td{border-top:1px solid #EBE6DA;padding:4px 6px 4px 0}td+td{font-weight:700;white-space:nowrap}
.bar{display:flex;height:29px;border-radius:6px;overflow:hidden;margin-bottom:11px}.bar i{font-style:normal;font-weight:700;font-size:12px;color:#fff;display:flex;align-items:center;justify-content:center;border-right:1.5px solid #FBF9F4;overflow:hidden}.bar i.d{color:#23282B}
.cards{display:grid;grid-template-columns:1fr 1fr;gap:7px 10px}.card{display:grid;grid-template-columns:5px 1fr auto;gap:10px;background:#fff;border:1px solid #E3DDD0;border-radius:8px;padding:7px 11px 7px 0;overflow:hidden;align-items:center;min-height:52px}.card u{align-self:stretch;margin:-7px 0;text-decoration:none}.card b{font-size:12.5px}.card p{font-size:10.8px;color:#5A6164;line-height:1.3}.card .v{text-align:right;white-space:nowrap}.card strong{font-size:19px;font-weight:800;color:NAVY;display:block;line-height:1.1}.card small,.ot small{font-size:10.3px;color:#6A7073}
.c1,.c2{grid-template-columns:1fr 1fr}.none{background:#fff;border:1px dashed #C9BFA9;border-radius:10px;padding:20px 22px;font-size:13px}.none b{font-size:16px;color:NAVY}.none p{margin-top:6px;color:#454B4E}
.pans{display:grid;grid-auto-flow:column;grid-auto-columns:1fr;gap:14px;margin-top:14px}.pn{border-top:3px solid NAVY;padding-top:7px}.pn.w{border-color:GOLD}.pn h4{margin:0 0 5px}.pn p{font-size:12.3px;color:#3B4144}.pn .ot{display:block;white-space:nowrap;margin-bottom:2px}.ot b{font-size:15.5px;color:NAVY;margin-right:7px;font-weight:800}.ot b.neg{color:#A23B2A}
.pn p.on{font-size:10.6px;color:#5A6164;margin-top:5px}.ap{margin-top:13px;background:#E9F0EE;border-radius:8px;padding:9px 14px 10px}.ap h4{margin:0 0 3px;color:NAVY}.ap p{font-size:12.5px;color:#2E3538}.op{display:flex;align-items:flex-end;gap:14px}.op>b,.o1 b{font-size:32px;font-weight:800;color:NAVY;line-height:1;letter-spacing:-.02em}.op p{font-size:10.8px;color:#5A6164}.ms{display:flex;gap:6px;align-items:flex-end}.ms span{display:flex;flex-direction:column;align-items:center;font-size:9.8px;color:#5A6164;min-width:23px}.ms em{font-style:normal;font-weight:600;color:#23282B}.ms i{display:block;width:17px;background:#A9C4C3;border-radius:2px 2px 0 0}.ms i.on{background:NAVY}
footer{position:absolute;left:0;right:0;bottom:0;height:37px;background:#EFE9DC;padding:0 44px;display:grid;grid-template-columns:1fr auto 22px;gap:24px;align-items:center;font-size:9.9px;color:#5A6164;line-height:1.3}footer b{text-align:right}
.sum .cols{columns:4;column-gap:30px;padding:16px 44px 0;height:530px;column-fill:auto}.sum h3{border-bottom:2px solid GOLD;padding-bottom:3px;margin:0 0 3px;font-size:14px;break-after:avoid}.sum .s~h3{margin-top:11px}.s{display:flex;justify-content:space-between;align-items:center;gap:8px;border-bottom:1px solid #E6E0D2;padding:3.6px 0;break-inside:avoid}.s b{font-size:11.6px}.s p{font-size:10.2px;color:#5A6164;line-height:1.25}.s strong{font-size:15px;font-weight:800;color:NAVY}.s small{font-size:10.5px;color:#6A7073}"""
FIT = """<script>document.fonts.ready.then(()=>{for(const b of document.querySelectorAll('.pg')){const k=b.querySelector('.body')||b.querySelector('.cols');let z=1;const L=b.querySelector('.l'),R=b.querySelector('.r');
const over=()=>L?Math.max(L.getBoundingClientRect().bottom,R.getBoundingClientRect().bottom,...[...R.querySelectorAll('.pans>*,.ap')].map(x=>x.getBoundingClientRect().bottom))-(b.getBoundingClientRect().bottom-42):Math.max(0,k.scrollWidth-k.clientWidth);
const W=L?k.clientWidth-88-430:0,set=()=>{for(const [x,w] of [[L,400],[R,W]]){x.style.transformOrigin='0 0';x.style.transform=`scale(${z})`;x.style.width=w/z+'px'}};if(L){z=1.22;set();while(over()>0&&z>.72){z-=.01;set()}}b.dataset.zoom=z.toFixed(2);b.dataset.over=Math.max(0,Math.ceil(over()))}})</script>"""


def build(page, out):
    h = open(page, encoding="utf-8").read()
    D, _ = json.JSONDecoder().raw_decode(h[h.index("const D=") + 8:])
    F = D["funds"]
    asof = max({f["allocation"]["asof"] for f in F if f["allocation"].get("now")}, key=[f["allocation"]["asof"] for f in F].count)
    order = lambda f: (f["allocation"].get("net_equity") is None, f["allocation"].get("net_equity") or 0, f["brand"].lower())
    groups = {c[0]: sorted((f for f in F if f["category"] == c[0]), key=order) for c in CATS}
    assert sum(map(len, groups.values())) == len(F)
    pages = [summary(groups, asof, len(F))]
    for c in CATS:
        for f in groups[c[0]]:
            pages.append(fund_page(f, len(pages) + 1))
    font = "data:font/woff2;base64," + base64.b64encode(open(os.path.join(HERE, "assets", "fonts", "inter.woff2"), "rb").read()).decode()
    doc = f'<!doctype html><html lang="en"><meta charset="utf-8"><title>How every SIF works</title><style>{CSS.replace("INTER", font).replace("NAVY", NAVY).replace("GOLD", GOLD)}</style>{"".join(pages)}{FIT}</html>'
    src = os.path.join(tempfile.mkdtemp(), "deck.html")
    open(src, "w", encoding="utf-8").write(doc)
    subprocess.run([onepager.chrome(), "--headless=new", "--disable-gpu", "--no-sandbox", "--no-pdf-header-footer", "--virtual-time-budget=8000",
                    f"--print-to-pdf={os.path.abspath(out)}", "file://" + src], check=True, timeout=120, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return src, len(pages)


if __name__ == "__main__":
    print(*build(sys.argv[1], sys.argv[2]))
