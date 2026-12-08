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


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>SIF Tracker – __ASOF__</title>
<style>
:root{--bg:#f5f6f8;--card:#fff;--ink:#191919;--ink2:#5f6670;--line:#e3e6eb;--accent:#1f3864;--accent2:#257de0;
--pos1:#dbe9fb;--pos2:#a9cbf3;--pos3:#5d9ee6;--neg1:#fbe0dc;--neg2:#f3ada4;--neg3:#e3685b;--mid:#efefef;--new:#fff2cc;--newink:#7a5b00}
@media (prefers-color-scheme:dark){:root{--bg:#121417;--card:#1b1e22;--ink:#efefef;--ink2:#9ca3ad;--line:#2c3138;--accent:#9db7e6;--accent2:#338ced;
--pos1:#1c3350;--pos2:#22497a;--pos3:#2f6bb3;--neg1:#4a2622;--neg2:#74342c;--neg3:#a8473b;--mid:#383838;--new:#4a3d10;--newink:#ffe08a}}
*{box-sizing:border-box}body{margin:0;font:14px/1.45 -apple-system,"Segoe UI",Roboto,Arial,sans-serif;background:var(--bg);color:var(--ink)}
header{background:var(--accent);color:#fff;padding:18px 28px;display:flex;flex-wrap:wrap;gap:12px;align-items:center;justify-content:space-between}
@media (prefers-color-scheme:dark){header{background:#1f2a3d}}
header h1{margin:0;font-size:21px;letter-spacing:.2px}header .sub{opacity:.8;font-size:12.5px;margin-top:2px}
.btn{border:1px solid rgba(255,255,255,.5);background:rgba(255,255,255,.12);color:#fff;padding:8px 14px;border-radius:8px;cursor:pointer;font-weight:600;font-size:13px}
.btn:hover{background:rgba(255,255,255,.22)}.btn.alt{background:var(--card);color:var(--accent);border-color:var(--line)}
nav{display:flex;gap:4px;padding:0 28px;background:var(--card);border-bottom:1px solid var(--line);position:sticky;top:0;z-index:5;overflow-x:auto}
nav button{border:0;background:none;padding:13px 14px;font-weight:600;color:var(--ink2);cursor:pointer;border-bottom:2px solid transparent;white-space:nowrap;font-size:13.5px}
nav button.on{color:var(--accent2);border-color:var(--accent2)}
main{padding:22px 28px;max-width:1600px;margin:0 auto}section{display:none}section.on{display:block}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin-bottom:18px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px}
.kpi .v{font-size:26px;font-weight:700;font-variant-numeric:tabular-nums}.kpi .l{color:var(--ink2);font-size:12.5px}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:16px}@media(max-width:1000px){.grid2{grid-template-columns:1fr}}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px;margin-bottom:16px;overflow:auto}
.card h2{font-size:15px;margin:0 0 10px;color:var(--ink)}.muted{color:var(--ink2);font-size:12.5px}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
th,td{padding:7px 9px;border-bottom:1px solid var(--line);text-align:left;white-space:nowrap;font-size:13px}
th{font-size:11.5px;text-transform:uppercase;letter-spacing:.3px;color:var(--ink2);font-weight:700;background:var(--card);position:sticky;top:0;cursor:pointer;user-select:none}
th.num,td.num{text-align:right}tbody tr:hover td{background:rgba(37,125,224,.06)}
tr.click{cursor:pointer}.fname{font-weight:600}.amc{color:var(--ink2);font-size:12px}
.tag{display:inline-block;font-size:10.5px;font-weight:700;padding:1px 6px;border-radius:5px;background:var(--new);color:var(--newink);margin-left:6px;vertical-align:1px}
.chip{display:inline-block;padding:2px 8px;border-radius:999px;border:1px solid var(--line);font-size:11.5px;color:var(--ink2)}
.filters{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:12px;align-items:center}
select,input[type=search]{padding:7px 10px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--ink);font-size:13px}
input[type=search]{min-width:230px}
.p1{background:var(--pos1)}.p2{background:var(--pos2)}.p3{background:var(--pos3);color:#fff}
.n1{background:var(--neg1)}.n2{background:var(--neg2)}.n3{background:var(--neg3);color:#fff}.z{background:var(--mid)}
.legend{display:flex;gap:4px;align-items:center;font-size:11.5px;color:var(--ink2);margin:6px 0 10px}.legend span.sw{width:26px;height:12px;display:inline-block;border-radius:2px}
.drawer{position:fixed;top:0;right:0;width:min(720px,100%);height:100%;background:var(--card);box-shadow:-8px 0 30px rgba(0,0,0,.2);transform:translateX(105%);transition:.25s;z-index:20;overflow:auto;padding:22px}
.drawer.on{transform:none}.shade{position:fixed;inset:0;background:rgba(0,0,0,.3);display:none;z-index:15}.shade.on{display:block}
.facts{display:grid;grid-template-columns:repeat(3,1fr);gap:1px;background:var(--line);border:1px solid var(--line);border-radius:10px;overflow:hidden;margin:12px 0}
.facts div{background:var(--card);padding:9px 11px}.facts b{display:block;font-size:10.5px;text-transform:uppercase;color:var(--ink2);letter-spacing:.3px}
.chart{position:relative}.chart svg{width:100%;height:240px;display:block}.tip{position:absolute;pointer-events:none;background:var(--ink);color:var(--card);padding:5px 8px;border-radius:6px;font-size:12px;display:none;white-space:nowrap}
.rng button{border:1px solid var(--line);background:var(--card);color:var(--ink2);padding:3px 9px;border-radius:6px;cursor:pointer;font-size:12px}.rng button.on{background:var(--accent2);color:#fff;border-color:var(--accent2)}
footer{color:var(--ink2);font-size:11.5px;padding:10px 28px 30px;max-width:1600px;margin:auto}
a{color:var(--accent2)}
@media print{nav,.btn,.filters{display:none}section{display:block!important;page-break-after:always}}
</style></head><body>
<header><div><h1>SIF Daily Tracker</h1><div class="sub" id="sub"></div></div>
<div style="display:flex;gap:8px"><button class="btn" onclick="dlXlsx()">⬇ Download Excel</button><button class="btn" onclick="dlCsv()">⬇ CSV (current view)</button></div></header>
<nav id="tabs"></nav>
<main>
<section id="overview"></section>
<section id="performance"><div class="filters">
<input type="search" id="q" placeholder="Search fund or AMC…">
<select id="fcat"><option value="">All categories</option></select>
<select id="famc"><option value="">All AMCs</option></select>
<select id="fstr"><option value="">Open-ended & Interval</option><option>Open-ended</option><option>Interval</option></select>
<label class="muted"><input type="checkbox" id="fnew"> New only</label>
<span class="muted" id="cnt"></span></div>
<div class="legend">Return shading: <span class="sw n3"></span><span class="sw n2"></span><span class="sw n1"></span><span class="sw z"></span><span class="sw p1"></span><span class="sw p2"></span><span class="sw p3"></span> &nbsp;negative → positive (relative to peers in each column). Click a row for fund facts & NAV chart.</div>
<div class="card" style="padding:0;max-height:75vh"><table id="perf"></table></div></section>
<section id="monthly"><div class="card"><h2>Calendar-month returns</h2><div class="muted">Month-end to month-end NAV; current month is month-to-date; launch month measured from issue price.</div>
<div class="legend"><span class="sw n3"></span><span class="sw n2"></span><span class="sw n1"></span><span class="sw z"></span><span class="sw p1"></span><span class="sw p2"></span><span class="sw p3"></span>&nbsp; ≤-3% … 0 … ≥+3%</div>
<table id="mtab"></table></div></section>
<section id="nfo"></section>
<section id="notes"></section>
</main>
<div class="shade" id="shade" onclick="closeD()"></div><aside class="drawer" id="drawer"></aside>
<footer>Source: sif360.com (NAVs from AMFI; Regular plan, Growth option). For internal use by Relationship Managers only – not investment advice. Past performance may or may not be sustained in future. Verify with the AMC before client communication.</footer>
<script>
const D=__DATA__;const XLSX_B64="__XLSX__";const XNAME="__XLSXNAME__";
const $=s=>document.querySelector(s);const esc=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const pc=(v,d=2)=>v==null?"–":(v>0?"+":v<0?"−":"")+Math.abs(v*100).toFixed(d)+"%";
const pp=(v,d=2)=>v==null?"–":(v*100).toFixed(d)+"%";
const num=(v,d=2)=>v==null?"–":Number(v).toLocaleString("en-IN",{minimumFractionDigits:d,maximumFractionDigits:d});
const fdt=s=>{if(!s)return"–";const d=new Date(s);return isNaN(d)?s:d.toLocaleDateString("en-GB",{day:"2-digit",month:"short",year:"2-digit"})};
$("#sub").textContent=`NAV as of ${D.asof} · refreshed ${D.generated} · ${D.funds.length} live SIF strategies`;
const TABS=[["overview","Overview"],["performance","Performance"],["monthly","Monthly returns"],["nfo","NFOs & pipeline"],["notes","Methodology"]];
$("#tabs").innerHTML=TABS.map(([id,l],i)=>`<button data-t="${id}" class="${i?"":"on"}">${l}</button>`).join("");
document.querySelectorAll("#tabs button").forEach(b=>b.onclick=()=>{document.querySelectorAll("#tabs button,section").forEach(x=>x.classList.remove("on"));b.classList.add("on");$("#"+b.dataset.t).classList.add("on")});
$("#overview").classList.add("on");

// shading relative to the column's spread, so 1D and SI are both readable
function shade(v,scale){if(v==null)return"";if(Math.abs(v)<1e-9)return"z";const t=Math.min(1,Math.abs(v)/scale);const k=t>.66?3:t>.33?2:1;return(v>0?"p":"n")+k}
function scaleOf(key,rows){const a=rows.map(r=>Math.abs(r[key]??0)).sort((x,y)=>x-y);return a[Math.floor(a.length*.9)]||.01}

// ---------------- Overview
(function(){
 const F=D.funds,amcs=new Set(F.map(f=>f.amc)),aum=F.reduce((s,f)=>s+(f.aum_cr||0),0),nw=F.filter(f=>f.is_new).length;
 const k=[[F.length,"Live SIF strategies"],[amcs.size,"AMCs with a live SIF"],["₹"+num(aum,0)+" Cr","Total AUM (latest reported)"],[D.live.length,"NFOs open now"],[D.upcoming.length,"Upcoming NFOs"],[nw,"New funds (flagged)"]];
 let h=`<div class="kpis">${k.map(([v,l])=>`<div class="kpi"><div class="v">${v}</div><div class="l">${l}</div></div>`).join("")}</div>`;
 // category table
 const rows=D.categories.map(c=>{const g=F.filter(f=>f.category===c);const av=k=>{const x=g.filter(f=>f[k]!=null);return x.length?x.reduce((s,f)=>s+f[k],0)/x.length:null};
  const kk=g.some(f=>f.r3m!=null)?"r3m":"r1m";const best=g.filter(f=>f[kk]!=null).sort((a,b)=>b[kk]-a[kk])[0];
  return{c,n:g.length,aum:g.reduce((s,f)=>s+(f.aum_cr||0),0),r1w:av("r1w"),r1m:av("r1m"),r3m:av("r3m"),r6m:av("r6m"),si:av("si_abs"),best:best?`${best.name} (${pc(best[kk])} ${kk.slice(1).toUpperCase()})`:"–"}});
 h+=`<div class="card"><h2>Category snapshot</h2><table><thead><tr><th>Category</th><th class="num">Funds</th><th class="num">AUM ₹ Cr</th><th class="num">Avg 1W</th><th class="num">Avg 1M</th><th class="num">Avg 3M</th><th class="num">Avg 6M</th><th class="num">Avg since launch</th><th>Leader</th></tr></thead><tbody>`+
 rows.map(r=>`<tr><td class="fname">${esc(r.c)}</td><td class="num">${r.n}</td><td class="num">${num(r.aum,0)}</td>${["r1w","r1m","r3m","r6m","si"].map(k=>`<td class="num">${pc(r[k])}</td>`).join("")}<td>${esc(r.best)}</td></tr>`).join("")+`</tbody></table></div>`;
 h+=`<div class="card"><h2>Benchmarks</h2><table><thead><tr><th>Index</th><th class="num">Level</th><th>As of</th><th class="num">1D</th><th class="num">1W</th><th class="num">1M</th><th class="num">3M</th><th class="num">6M</th></tr></thead><tbody>`+
 D.benchmarks.map(b=>`<tr><td class="fname">${esc(b.label)}</td><td class="num">${num(b.level)}</td><td>${fdt(b.date)}</td>${["r1d","r1w","r1m","r3m","r6m"].map(k=>`<td class="num">${pc(b[k])}</td>`).join("")}</tr>`).join("")+`</tbody></table></div>`;
 const top=(k,t)=>`<div class="card"><h2>${t}</h2><table><tbody>`+F.filter(f=>f[k]!=null).sort((a,b)=>b[k]-a[k]).slice(0,5).map((f,i)=>`<tr class="click" onclick="openD('${f.slug}')"><td>${i+1}</td><td><div class="fname">${esc(f.name)}</div><div class="amc">${esc(f.amc)}</div></td><td class="num"><b>${pc(f[k])}</b></td></tr>`).join("")+`</tbody></table></div>`;
 h+=`<div class="grid2">${top("r1m","Top 5 · 1 month")}${top("r3m","Top 5 · 3 months")}</div>`;
 h+=`<div class="grid2"><div class="card"><h2>NFOs open now</h2>${D.live.length?`<table><tbody>${D.live.map(n=>`<tr><td><div class="fname">${esc(n.name)}</div><div class="amc">${esc(n.amc)}</div></td><td>closes ${esc(n.close_date)}</td><td><span class="chip">${esc(n.days_left)}</span></td></tr>`).join("")}</tbody></table>`:`<div class="muted">No NFO open today.</div>`}</div>
 <div class="card"><h2>What's new · last 30 days</h2>${D.events.length?`<table><tbody>${D.events.map(e=>`<tr><td>${fdt(e.date)}</td><td><span class="chip">${esc(e.type)}</span></td><td style="white-space:normal">${esc(e.detail)}</td></tr>`).join("")}</tbody></table>`:`<div class="muted">The tracker logs new launches, NFOs and SEBI filings here from its second daily run onward.</div>`}</div></div>`;
 $("#overview").innerHTML=h;
})();

// ---------------- Performance table
const COLS=[["name","Fund",0],["category","Category",0],["inception","Launch (1st NAV)",0],["nav","NAV ₹",1],["r1d","1D",2],["r1w","1W",2],["r1m","1M",2],["r3m","3M",2],["r6m","6M",2],["r1y","1Y",2],["si_abs","Since launch",2],["si_cagr","SI CAGR",2],["cat_rank_1m","Cat rank 1M",1],["vol","Volatility",3],["max_dd","Max DD",2],["aum_cr","AUM ₹ Cr",1],["ter_reg","TER Reg",3],["ter_dir","TER Dir",3],["structure","Structure",0]];
let sortK="r3m",sortD=-1,view=[];
[...new Set(D.funds.map(f=>f.category))].forEach(c=>$("#fcat").insertAdjacentHTML("beforeend",`<option>${esc(c)}</option>`));
[...new Set(D.funds.map(f=>f.amc))].sort().forEach(c=>$("#famc").insertAdjacentHTML("beforeend",`<option>${esc(c)}</option>`));
const SC={};["r1d","r1w","r1m","r3m","r6m","r1y","si_abs","si_cagr","max_dd"].forEach(k=>SC[k]=scaleOf(k,D.funds));
function renderPerf(){
 const q=$("#q").value.toLowerCase(),c=$("#fcat").value,a=$("#famc").value,s=$("#fstr").value,n=$("#fnew").checked;
 view=D.funds.filter(f=>(!q||(f.name+f.amc).toLowerCase().includes(q))&&(!c||f.category===c)&&(!a||f.amc===a)&&(!s||f.structure===s)&&(!n||f.is_new));
 view.sort((x,y)=>{const A=x[sortK],B=y[sortK];if(A==null&&B==null)return 0;if(A==null)return 1;if(B==null)return-1;return(A>B?1:A<B?-1:0)*sortD});
 $("#cnt").textContent=`${view.length} of ${D.funds.length} funds`;
 const cell=(f,[k,,t])=>{const v=f[k];
  if(k==="name")return`<td><div class="fname">${esc(v)}${f.is_new?'<span class="tag">NEW</span>':""}</div><div class="amc">${esc(f.amc)}</div></td>`;
  if(t===0)return`<td>${k==="inception"?fdt(v):esc(v)}</td>`;
  if(t===2)return`<td class="num ${shade(v,SC[k])}">${pc(v)}</td>`;
  if(t===3)return`<td class="num">${pp(v)}</td>`;
  return`<td class="num">${k==="aum_cr"?num(v,0):k==="cat_rank_1m"?(v??"–"):num(v,4)}</td>`};
 $("#perf").innerHTML=`<thead><tr>${COLS.map(([k,l,t])=>`<th class="${t?"num":""}" data-k="${k}">${l}${sortK===k?(sortD>0?" ▲":" ▼"):""}</th>`).join("")}</tr></thead><tbody>`+
  view.map(f=>`<tr class="click" onclick="openD('${f.slug}')">${COLS.map(c=>cell(f,c)).join("")}</tr>`).join("")+"</tbody>";
 document.querySelectorAll("#perf th").forEach(th=>th.onclick=()=>{const k=th.dataset.k;sortD=sortK===k?-sortD:(COLS.find(c=>c[0]===k)[2]?-1:1);sortK=k;renderPerf()});
}
["#q","#fcat","#famc","#fstr","#fnew"].forEach(s=>$(s).addEventListener("input",renderPerf));renderPerf();

// ---------------- Monthly heatmap
(function(){
 const M=D.months;let h=`<thead><tr><th>Fund</th>${M.map(m=>`<th class="num">${m.label}</th>`).join("")}</tr></thead><tbody>`;
 h+=D.funds.map(f=>`<tr class="click" onclick="openD('${f.slug}')"><td><div class="fname">${esc(f.name)}</div><div class="amc">${esc(f.amc)}</div></td>${M.map(m=>{const v=f.monthly[m.key];return`<td class="num ${shade(v,.03)}" title="${esc(f.name)} · ${m.label}: ${pc(v)}">${v==null?"":pc(v,1)}</td>`}).join("")}</tr>`).join("");
 $("#mtab").innerHTML=h+"</tbody>";
})();

// ---------------- NFO & pipeline
(function(){
 const t=(rows,cols,empty)=>rows.length?`<table><thead><tr>${cols.map(c=>`<th>${c[1]}</th>`).join("")}</tr></thead><tbody>${rows.map(r=>`<tr>${cols.map(c=>`<td>${c[0]==="name"?`<span class="fname">${esc(r.name)}</span>`:esc(r[c[0]])}</td>`).join("")}</tr>`).join("")}</tbody></table>`:`<div class="muted">${empty}</div>`;
 const nc=[["name","Fund"],["amc","AMC"],["open_date","Opens"],["close_date","Closes"],["days_left","Time left"]];
 $("#nfo").innerHTML=`<div class="card"><h2>NFOs open now (${D.live.length})</h2>${t(D.live,nc,"No NFO open today.")}</div>
 <div class="card"><h2>Upcoming NFOs (${D.upcoming.length})</h2>${t(D.upcoming,nc,"No upcoming NFO announced at present – see SEBI filings below for the pipeline.")}</div>
 <div class="card"><h2>Filed with SEBI – pipeline</h2><div class="muted" style="margin-bottom:8px">A filing comes before the NFO. History builds up from the tracker's first run.</div>${t(D.filings,[["name","Strategy"],["amc","AMC"],["category","Category"],["filed_on","Filed on"],["status","Status"]],"No filings recorded.")}</div>`;
})();
$("#notes").innerHTML=`<div class="card"><h2>Methodology</h2><ul style="line-height:1.7">
<li>NAVs, fund facts, TER and AUM are collected daily from sif360.com (NAVs originate from AMFI). Figures are for the Regular plan, Growth option.</li>
<li>Returns under one year are absolute, point-to-point. "Since launch" is measured from the issue price (₹10, or ₹1,000 where applicable). SI CAGR appears only after one year.</li>
<li>Volatility = standard deviation of daily NAV returns × √252. Max DD = largest peak-to-trough fall since launch.</li>
<li>Category rank orders funds in the same SIF strategy by 1-month return (1 = best).</li>
<li>NEW = added to the launched list within the last 14 days, or launched within the last 30 days.</li>
<li>Minimum investment in SIFs is ₹10 lakh per investor across an AMC's SIF strategies (accredited investors excepted).</li>
<li>Internal use only. Not investment advice. Past performance may or may not be sustained in future.</li></ul></div>`;

// ---------------- Drawer + NAV chart
let curF=null,curR="ALL";
function openD(slug){curF=D.funds.find(f=>f.slug===slug);curR="ALL";drawD();$("#drawer").classList.add("on");$("#shade").classList.add("on")}
function closeD(){$("#drawer").classList.remove("on");$("#shade").classList.remove("on")}
document.addEventListener("keydown",e=>{if(e.key==="Escape")closeD()});
function drawD(){const f=curF;const fact=(l,v)=>`<div><b>${l}</b>${v||"–"}</div>`;
 $("#drawer").innerHTML=`<button class="btn alt" style="float:right" onclick="closeD()">✕</button><h2 style="margin:0 0 2px">${esc(f.name)}${f.is_new?'<span class="tag">NEW</span>':""}</h2><div class="muted">${esc(f.amc)} · ${esc(f.category)} · ${esc(f.structure)}</div>
 <div class="facts">${fact("NAV",`₹${num(f.nav,4)} <span class="muted">(${fdt(f.nav_date)})</span>`)}${fact("Launched",fdt(f.inception))}${fact("Since launch",pc(f.si_abs))}
 ${fact("1M / 3M / 6M",`${pc(f.r1m)} / ${pc(f.r3m)} / ${pc(f.r6m)}`)}${fact("Volatility / Max DD",`${pp(f.vol)} / ${pc(f.max_dd)}`)}${fact("AUM",f.aum_cr!=null?`₹${num(f.aum_cr,0)} Cr <span class="muted">(${esc(f.aum_date)})</span>`:"–")}
 ${fact("TER Regular / Direct",`${pp(f.ter_reg)} / ${pp(f.ter_dir)}`)}${fact("Min investment",esc(f.min_inv))}${fact("Exit load",esc(f.exit_load))}
 ${fact("Subscription",esc(f.subscription))}${fact("Redemption",esc(f.redemption))}${fact("Risk band",esc(f.risk_band))}</div>
 <div style="display:flex;justify-content:space-between;align-items:center"><b>NAV since launch</b><span class="rng">${["1M","3M","6M","1Y","ALL"].map(r=>`<button class="${r===curR?"on":""}" onclick="curR='${r}';drawD()">${r}</button>`).join(" ")}</span></div>
 <div class="chart" id="ch"><svg></svg><div class="tip"></div></div>
 <p><b>Benchmark:</b> ${esc(f.benchmark)}</p><p><b>Fund managers:</b> ${esc(f.managers)}</p><p><b>Objective:</b> ${esc(f.objective)}</p>
 ${f.portfolio?`<p><b>Indicative allocation limits:</b><br>${esc(f.portfolio).replace(/\n/g,"<br>")}</p>`:""}
 <p>${f.url?`<a href="${esc(f.url)}" target="_blank" rel="noopener">Fund page ↗</a>`:""} ${f.factsheet?` · <a href="${esc(f.factsheet)}" target="_blank" rel="noopener">Factsheet ↗</a>`:""} ${f.invest_link?` · <a href="${esc(f.invest_link)}" target="_blank" rel="noopener">AMC invest link ↗</a>`:""}</p>`;
 navChart(f)}
function navChart(f){let p=f.navs;if(!p.length)return;const last=new Date(p[p.length-1][0]);
 const back={"1M":1,"3M":3,"6M":6,"1Y":12}[curR];if(back){const c=new Date(last);c.setMonth(c.getMonth()-back);p=p.filter(x=>new Date(x[0])>=c)}
 const box=$("#ch"),svg=box.querySelector("svg"),tip=box.querySelector(".tip"),W=box.clientWidth||660,H=240,L=52,R=12,T=12,B=26;
 const xs=p.map(x=>+new Date(x[0])),ys=p.map(x=>x[1]);let y0=Math.min(...ys),y1=Math.max(...ys);const pad=(y1-y0)*.08||y0*.01;y0-=pad;y1+=pad;
 const X=t=>L+(t-xs[0])/((xs[xs.length-1]-xs[0])||1)*(W-L-R),Y=v=>T+(1-(v-y0)/(y1-y0))*(H-T-B);
 const css=getComputedStyle(document.documentElement),ink2=css.getPropertyValue("--ink2"),line=css.getPropertyValue("--line"),acc=css.getPropertyValue("--accent2");
 let g="";for(let i=0;i<=4;i++){const v=y0+(y1-y0)*i/4;g+=`<line x1="${L}" x2="${W-R}" y1="${Y(v)}" y2="${Y(v)}" stroke="${line}"/><text x="${L-6}" y="${Y(v)+4}" text-anchor="end" font-size="11" fill="${ink2}">${v.toFixed(2)}</text>`}
 const ticks=[0,Math.floor(p.length/2),p.length-1];ticks.forEach((i,j)=>g+=`<text x="${X(xs[i])}" y="${H-6}" text-anchor="${["start","middle","end"][j]}" font-size="11" fill="${ink2}">${fdt(p[i][0])}</text>`);
 const d=p.map((x,i)=>(i?"L":"M")+X(xs[i]).toFixed(1)+","+Y(x[1]).toFixed(1)).join("");
 svg.setAttribute("viewBox",`0 0 ${W} ${H}`);
 svg.innerHTML=g+`<path d="${d}" fill="none" stroke="${acc}" stroke-width="2" stroke-linejoin="round"/><line id="cx" y1="${T}" y2="${H-B}" stroke="${ink2}" stroke-dasharray="3 3" visibility="hidden"/><circle id="cd" r="4.5" fill="${acc}" stroke="${css.getPropertyValue("--card")}" stroke-width="2" visibility="hidden"/><rect x="${L}" y="${T}" width="${W-L-R}" height="${H-T-B}" fill="transparent" id="hit"/>`;
 const hit=svg.querySelector("#hit"),cx=svg.querySelector("#cx"),cd=svg.querySelector("#cd");
 hit.onmousemove=e=>{const r=svg.getBoundingClientRect(),mx=(e.clientX-r.left)*W/r.width;let i=0,bd=1e18;xs.forEach((t,k)=>{const dd=Math.abs(X(t)-mx);if(dd<bd){bd=dd;i=k}});
  const px=X(xs[i]),py=Y(p[i][1]);[cx,cd].forEach(el=>el.setAttribute("visibility","visible"));cx.setAttribute("x1",px);cx.setAttribute("x2",px);cd.setAttribute("cx",px);cd.setAttribute("cy",py);
  const chg=p[i][1]/p[0][1]-1;tip.style.display="block";tip.innerHTML=`${fdt(p[i][0])} · ₹${p[i][1].toFixed(4)} · ${pc(chg)} in range`;
  const sx=px*r.width/W;tip.style.left=Math.min(Math.max(sx-80,0),r.width-200)+"px";tip.style.top=(py*r.height/H-34)+"px"};
 hit.onmouseleave=()=>{tip.style.display="none";[cx,cd].forEach(el=>el.setAttribute("visibility","hidden"))};
}
// ---------------- Downloads
function dlXlsx(){const b=atob(XLSX_B64),u=new Uint8Array(b.length);for(let i=0;i<b.length;i++)u[i]=b.charCodeAt(i);
 const a=document.createElement("a");a.href=URL.createObjectURL(new Blob([u],{type:"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}));a.download=XNAME;a.click()}
function dlCsv(){const ks=["name","amc","category","structure","inception","nav","nav_date","r1d","r1w","r1m","r3m","r6m","r1y","si_abs","si_cagr","vol","max_dd","aum_cr","ter_reg","ter_dir"];
 const q=v=>v==null?"":typeof v==="number"?v:`"${String(v).replace(/"/g,'""')}"`;
 const csv=[ks.join(",")].concat(view.map(f=>ks.map(k=>q(f[k])).join(","))).join("\n");
 const a=document.createElement("a");a.href=URL.createObjectURL(new Blob(["﻿"+csv],{type:"text/csv"}));a.download=XNAME.replace(".xlsx",".csv");a.click()}
</script></body></html>"""
