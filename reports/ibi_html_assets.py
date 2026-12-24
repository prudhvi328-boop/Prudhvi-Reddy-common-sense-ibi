"""Static CSS (Light & Dark themes, desktop + mobile bottom nav) and client-side JS for the 5-section Common Sense IBI HTML Report."""

from __future__ import annotations

HTML_CSS = """
:root{
  --bg:#f8fafc;--card:#ffffff;--card2:#f1f5f9;--ink:#0f172a;--muted:#64748b;--line:#e2e8f0;
  --accent:#2563eb;--accent-bg:#dbeafe;--pos:#059669;--pos-bg:#dcfce7;--neg:#dc2626;--neg-bg:#fee2e2;
  --warn:#d97706;--warn-bg:#fef3c7;--slate-bg:#e2e8f0;--shadow:0 1px 3px rgba(15,23,42,.06);
}
html[data-theme="dark"]{
  --bg:#0b1120;--card:#111827;--card2:#1e293b;--ink:#f1f5f9;--muted:#94a3b8;--line:#1e293b;
  --accent:#60a5fa;--accent-bg:rgba(59,130,246,.16);--pos:#34d399;--pos-bg:rgba(16,185,129,.16);
  --neg:#f87171;--neg-bg:rgba(239,68,68,.16);--warn:#fbbf24;--warn-bg:rgba(245,158,11,.16);
  --slate-bg:#1e293b;--shadow:0 1px 3px rgba(0,0,0,.35);
}
*{box-sizing:border-box;margin:0;padding:0;}
body{
  font-family:"Inter",-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
  background:var(--bg);color:var(--ink);font-size:13.5px;line-height:1.5;padding-bottom:76px;
}
a{color:var(--accent);text-decoration:none;}a:hover{text-decoration:underline;}
code{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12px;}

/* Header & Persistent Integrity Strip */
.topbar{
  background:var(--card);border-bottom:1px solid var(--line);position:sticky;top:0;z-index:40;
  box-shadow:var(--shadow);
}
.topbar-in{
  max-width:1360px;margin:0 auto;padding:12px 18px;display:flex;flex-wrap:wrap;
  justify-content:space-between;align-items:center;gap:12px;
}
.brand-row{display:flex;align-items:center;gap:10px;flex-wrap:wrap;}
.brand-title{font-size:17px;font-weight:800;letter-spacing:-.2px;}
.brand-sub{font-size:12px;color:var(--muted);}
.meta-pills{display:flex;flex-wrap:wrap;gap:6px;margin-top:5px;align-items:center;}
.mpill{
  display:inline-flex;align-items:center;gap:5px;padding:3px 9px;border-radius:999px;
  font-size:11px;font-weight:600;background:var(--card2);color:var(--ink);border:1px solid var(--line);
}
.mpill.closed{background:var(--neg-bg);color:var(--neg);border-color:transparent;}
.mpill.live{background:var(--accent-bg);color:var(--accent);border-color:transparent;}
.top-ctrl{display:flex;align-items:center;gap:8px;flex-wrap:wrap;}
.btn-ui{
  border:1px solid var(--line);background:var(--card2);color:var(--ink);border-radius:8px;
  padding:6px 11px;font-size:12px;font-weight:600;cursor:pointer;
}
.btn-ui:hover{border-color:var(--accent);}

/* Desktop 5-Section Nav */
.dnav{
  background:var(--card2);border-top:1px solid var(--line);border-bottom:1px solid var(--line);
}
.dnav-in{
  max-width:1360px;margin:0 auto;padding:6px 18px;display:flex;gap:6px;overflow-x:auto;
}
.ntab{
  border:1px solid transparent;background:transparent;color:var(--muted);padding:7px 14px;
  border-radius:8px;font-size:13px;font-weight:600;cursor:pointer;white-space:nowrap;
  display:inline-flex;align-items:center;gap:7px;
}
.ntab .num{font-size:11px;opacity:.75;font-weight:700;}
.ntab:hover{color:var(--ink);background:var(--card);}
.ntab.on{background:var(--card);color:var(--accent);border-color:var(--line);box-shadow:var(--shadow);}

/* Mobile Bottom Nav */
.mnav{display:none;}
@media(max-width:768px){
  .dnav{display:none;}
  .mnav{
    display:grid;grid-template-columns:repeat(5,1fr);position:fixed;bottom:0;left:0;right:0;z-index:50;
    background:var(--card);border-top:1px solid var(--line);box-shadow:0 -2px 10px rgba(0,0,0,.08);
  }
  .mbtn{
    border:none;background:transparent;color:var(--muted);padding:8px 4px;font-size:10.5px;
    font-weight:600;cursor:pointer;display:flex;flex-direction:column;align-items:center;gap:2px;
  }
  .mbtn span.ico{font-size:15px;}
  .mbtn.on{color:var(--accent);}
  .topbar-in{padding:10px 12px;}
}

/* Integrity Strip */
.int-strip{
  max-width:1360px;margin:12px auto 0;padding:0 18px;
}
.int-box{
  background:var(--card);border:1px solid var(--line);border-radius:10px;padding:8px 14px;
  display:flex;flex-wrap:wrap;gap:14px;align-items:center;font-size:11.5px;
}
.int-lbl{font-weight:700;color:var(--muted);text-transform:uppercase;letter-spacing:.4px;font-size:10.5px;}
.int-item{display:inline-flex;align-items:center;gap:5px;}
.dot{width:7px;height:7px;border-radius:50%;display:inline-block;}
.d-g{background:var(--pos);}.d-a{background:var(--warn);}.d-r{background:var(--neg);}.d-gy{background:var(--muted);}

/* Page Containers */
.wrap{max-width:1360px;margin:0 auto;padding:14px 18px 28px;}
@media(max-width:768px){.wrap{padding:12px 12px 24px;}.int-strip{padding:0 12px;}}
.sec-panel{display:none;flex-direction:column;gap:16px;}
.sec-panel.on{display:flex;}

/* Cards, Grids & Typography */
.card{
  background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px;
  box-shadow:var(--shadow);
}
.ctitle{
  font-size:15px;font-weight:700;margin-bottom:10px;display:flex;justify-content:space-between;
  align-items:center;gap:8px;flex-wrap:wrap;
}
.csub{font-size:12px;color:var(--muted);font-weight:500;}
.g6{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;}
@media(max-width:980px){.g6{grid-template-columns:repeat(2,minmax(0,1fr));}}
@media(max-width:560px){.g6{grid-template-columns:1fr;}}
.g2{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;}
@media(max-width:900px){.g2{grid-template-columns:1fr;}}
.g3{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;}
@media(max-width:960px){.g3{grid-template-columns:repeat(2,minmax(0,1fr));}}
@media(max-width:600px){.g3{grid-template-columns:1fr;}}

.mcard{
  background:var(--card);border:1px solid var(--line);border-radius:12px;padding:13px 15px;
  box-shadow:var(--shadow);
}
.mlbl{font-size:11px;text-transform:uppercase;letter-spacing:.4px;color:var(--muted);font-weight:700;}
.mval{font-size:19px;font-weight:800;margin:4px 0 3px;font-variant-numeric:tabular-nums;}
.msub{font-size:11.5px;color:var(--muted);}

.pill{
  display:inline-block;padding:2px 8px;border-radius:999px;font-size:11px;font-weight:700;
  white-space:nowrap;
}
.p-g{background:var(--pos-bg);color:var(--pos);}
.p-r{background:var(--neg-bg);color:var(--neg);}
.p-a{background:var(--warn-bg);color:var(--warn);}
.p-b{background:var(--accent-bg);color:var(--accent);}
.p-gy{background:var(--slate-bg);color:var(--muted);}

.pos{color:var(--pos);font-weight:700;}.neg{color:var(--neg);font-weight:700;}
.warn{color:var(--warn);font-weight:700;}.muted{color:var(--muted);}

.callout{
  background:var(--card2);border-left:3px solid var(--accent);border-radius:8px;padding:12px 14px;
  font-size:13.5px;line-height:1.55;
}
.callout.warn-box{border-left-color:var(--warn);background:var(--warn-bg);}

/* Opportunity Summary Strip */
.opp-strip{display:flex;flex-wrap:wrap;gap:8px;margin-top:8px;}
.opp-chip{
  background:var(--card2);border:1px solid var(--line);border-radius:8px;padding:6px 11px;
  font-size:12px;font-weight:600;
}

/* Research Stock Card */
.scard-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;}
@media(max-width:1120px){.scard-grid{grid-template-columns:repeat(2,minmax(0,1fr));}}
@media(max-width:680px){.scard-grid{grid-template-columns:1fr;}}
.scard{
  background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 15px;
  display:flex;flex-direction:column;gap:8px;box-shadow:var(--shadow);
}
.scard-head{display:flex;justify-content:space-between;align-items:flex-start;gap:8px;}
.ssym{font-size:16px;font-weight:800;}
.smeta{font-size:11.5px;color:var(--muted);}
.skpis{
  display:grid;grid-template-columns:repeat(3,1fr);gap:6px;background:var(--card2);
  border-radius:8px;padding:8px 10px;text-align:center;
}
.skpi-l{font-size:10.5px;color:var(--muted);font-weight:600;}
.skpi-v{font-size:13px;font-weight:700;font-variant-numeric:tabular-nums;}
.sqa{font-size:12px;display:flex;flex-direction:column;gap:4px;}
.sqa b{color:var(--ink);}
.scard-foot{
  margin-top:auto;padding-top:6px;border-top:1px solid var(--line);display:flex;
  justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;font-size:11.5px;
}
.slinks{display:flex;gap:8px;font-weight:600;}
.btn-expand{
  border:1px solid var(--line);background:var(--card2);color:var(--accent);border-radius:6px;
  padding:4px 9px;font-size:11.5px;font-weight:600;cursor:pointer;
}
.btn-expand:hover{border-color:var(--accent);}

/* Radar Discovery Buckets */
.bucket-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;}
@media(max-width:860px){.bucket-grid{grid-template-columns:1fr;}}
.bucket-card{
  background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;
}
.empty-slot{
  padding:10px 12px;border:1px dashed var(--line);border-radius:8px;background:var(--card2);
  color:var(--muted);font-size:12px;margin-top:6px;
}

/* Filter Toolbar */
.toolbar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;justify-content:space-between;margin-bottom:10px;}
.chips{display:flex;flex-wrap:wrap;gap:5px;}
.chip{
  border:1px solid var(--line);background:var(--card2);color:var(--ink);padding:5px 10px;
  border-radius:999px;font-size:11.5px;font-weight:600;cursor:pointer;
}
.chip.on{background:var(--accent);color:#fff;border-color:var(--accent);}
.srch{
  border:1px solid var(--line);background:var(--card);color:var(--ink);border-radius:8px;
  padding:6px 11px;font-size:12.5px;min-width:220px;
}
@media(max-width:560px){.srch{width:100%;min-width:0;}}

/* Tables & Bars */
.tscroll{overflow-x:auto;}
table{width:100%;border-collapse:collapse;font-size:12.5px;}
th{
  background:var(--card2);color:var(--muted);font-weight:700;text-align:left;padding:8px 9px;
  border-bottom:1px solid var(--line);white-space:nowrap;font-size:11px;text-transform:uppercase;
}
td{padding:8px 9px;border-bottom:1px solid var(--line);vertical-align:top;}
.bar-row{display:grid;grid-template-columns:110px 1fr 110px;gap:8px;align-items:center;font-size:12.5px;margin-bottom:7px;}
.bar-track{background:var(--card2);height:8px;border-radius:999px;overflow:hidden;}
.bar-fill{height:100%;border-radius:999px;}

/* Sector Pills Row */
.sec-row{display:grid;grid-template-columns:repeat(auto-fill,minmax(130px,1fr));gap:8px;}
.sec-tile{padding:8px 10px;border-radius:8px;border:1px solid var(--line);background:var(--card2);}
.sec-up{border-color:var(--pos);background:var(--pos-bg);}
.sec-dn{border-color:var(--neg);background:var(--neg-bg);}

/* Expandable Accordions */
details.acc{
  background:var(--card);border:1px solid var(--line);border-radius:10px;padding:11px 14px;
}
details.acc summary{
  cursor:pointer;font-weight:700;font-size:13.5px;list-style:none;display:flex;
  justify-content:space-between;align-items:center;gap:8px;
}
details.acc summary::-webkit-details-marker{display:none;}
details.acc[open] summary{margin-bottom:10px;padding-bottom:8px;border-bottom:1px solid var(--line);}

/* Stock & Event Detail Modal / Drawer */
.modal-bg{
  display:none;position:fixed;inset:0;background:rgba(15,23,42,.58);z-index:80;
  padding:20px;overflow-y:auto;justify-content:center;align-items:flex-start;
}
.modal-bg.open{display:flex;}
.modal-box{
  background:var(--card);color:var(--ink);border:1px solid var(--line);border-radius:14px;
  max-width:860px;width:100%;padding:18px 20px;box-shadow:0 20px 50px rgba(0,0,0,.3);
}
.modal-top{display:flex;justify-content:space-between;align-items:flex-start;gap:10px;border-bottom:1px solid var(--line);padding-bottom:10px;margin-bottom:12px;}
.mgrid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;}
@media(max-width:680px){.mgrid{grid-template-columns:1fr;}.modal-bg{padding:10px;}}
.mbox{background:var(--card2);border:1px solid var(--line);border-radius:9px;padding:10px 12px;font-size:12.5px;}
.mbox h4{font-size:11px;text-transform:uppercase;color:var(--muted);margin-bottom:5px;letter-spacing:.4px;}

.disc{
  background:var(--warn-bg);border:1px solid var(--line);border-radius:10px;padding:11px 14px;
  font-size:12px;margin-top:8px;
}
"""

HTML_SCRIPT = """
<script>
const STOCKS = __STOCKS_JSON__;
const EVENTS_G = __EVENTS_G_JSON__;
const S1_HIGH = __S1_HIGH_JSON__;
const S1_CHURN = __S1_CHURN_JSON__;
const DEALS = __DEALS_JSON__;

let activeSec = "sec-overview";
let radarFilter = "ALL";

function esc(x){
  return String(x == null ? "" : x)
    .replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;")
    .replace(/"/g,"&quot;").replace(/'/g,"&#39;");
}
function decPill(d){
  if(d==="BUY"||d==="ELIGIBLE") return "p-g";
  if(d==="WATCH") return "p-b";
  if(d==="AVOID") return "p-r";
  return "p-a";
}
function pc(s){
  if(!s) return "muted";
  return String(s).startsWith("+") ? "pos" : (String(s).startsWith("-") ? "neg" : "muted");
}

function showSection(secId){
  activeSec = secId;
  document.querySelectorAll(".sec-panel").forEach(p=>p.classList.toggle("on", p.id===secId));
  document.querySelectorAll(".ntab,.mbtn").forEach(b=>b.classList.toggle("on", b.dataset.sec===secId));
  window.scrollTo({top:0, behavior:"smooth"});
}
document.querySelectorAll(".ntab,.mbtn").forEach(b=>b.onclick=()=>showSection(b.dataset.sec));

// Theme persistence
(function(){
  const saved = localStorage.getItem("ibi_theme") || "light";
  document.documentElement.setAttribute("data-theme", saved);
  const tb = document.getElementById("themeBtn");
  if(tb) tb.textContent = saved==="dark" ? "Light Theme" : "Dark Theme";
})();
document.getElementById("themeBtn").onclick = function(){
  const cur = document.documentElement.getAttribute("data-theme") || "light";
  const nxt = cur==="dark" ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", nxt);
  localStorage.setItem("ibi_theme", nxt);
  this.textContent = nxt==="dark" ? "Light Theme" : "Dark Theme";
};

function matchesStock(r, q){
  if(radarFilter==="WATCH" && r.dec!=="WATCH") return false;
  if(radarFilter==="WAIT" && r.dec!=="WAIT") return false;
  if(radarFilter==="AVOID" && r.dec!=="AVOID") return false;
  if(radarFilter==="EARLY" && !["EARLY_DISCOVERY","DEVELOPING_ACCUMULATION"].includes(r.stage)) return false;
  if(radarFilter==="LARGE" && r.cap!=="LARGE") return false;
  if(radarFilter==="MIDSMALL" && !["MID","SMALL","MICRO"].includes(r.cap)) return false;
  if(radarFilter==="HDEL" && (r.deliv==null || r.deliv < 50)) return false;
  if(q){
    const hay = (r.sym+" "+r.sector+" "+r.stage_plain+" "+r.prov_plain+" "+r.why_watching+" "+r.dec+" "+r.cap).toLowerCase();
    if(!hay.includes(q)) return false;
  }
  return true;
}

function stockCardHTML(r){
  return `
  <div class="scard">
    <div class="scard-head">
      <div>
        <div class="ssym">${esc(r.sym)}</div>
        <div class="smeta">${esc(r.cap_plain)} · ${esc(r.sector)}</div>
      </div>
      <span class="pill ${decPill(r.dec)}">${esc(r.dec)}</span>
    </div>
    <div style="font-size:11px;"><span class="pill p-gy">${esc(r.stage_plain)}</span> <span class="muted">${esc(r.prov_plain)}</span></div>
    <div class="skpis">
      <div><div class="skpi-l">Daily move</div><div class="skpi-v ${pc(r.ret1_s)}">${esc(r.ret1_s)}</div></div>
      <div><div class="skpi-l">Volume</div><div class="skpi-v">${esc(r.vol_plain)}</div></div>
      <div><div class="skpi-l">Delivery</div><div class="skpi-v">${esc(r.deliv_s)}</div></div>
    </div>
    <div class="sqa">
      <div><b>Why watch?</b> ${esc(r.why_watching)}</div>
      <div><b class="pos">Positive:</b> ${esc(r.pos_one)}</div>
      <div><b class="neg">Concern:</b> ${esc(r.con_one)}</div>
      <div><b>Next step:</b> ${esc(r.next_chk)}</div>
    </div>
    <div class="scard-foot">
      <div class="slinks">
        <a href="${esc(r.gochart)}" target="_blank" rel="noopener">GoChart</a>
        <a href="${esc(r.screener)}" target="_blank" rel="noopener">Screener</a>
        <a href="${esc(r.nse)}" target="_blank" rel="noopener">NSE</a>
      </div>
      <button type="button" class="btn-expand" onclick="openStockModal('${esc(r.sym)}')">Full Details ↗</button>
    </div>
  </div>`;
}

function renderRadar(){
  const q = ((document.getElementById("radarSrch")||{}).value || (document.getElementById("topSrch")||{}).value || "").trim().toLowerCase();
  const cardsEl = document.getElementById("radarCards");
  const ledgerEl = document.getElementById("fullLedgerTb");
  const cntEl = document.getElementById("radarCnt");
  const shown = STOCKS.filter(r => matchesStock(r, q));
  if(cardsEl){
    cardsEl.innerHTML = shown.length ? shown.map(stockCardHTML).join("") : '<div class="empty-slot">No stocks matched your current search or filter.</div>';
  }
  if(cntEl) cntEl.textContent = `Showing ${shown.length} of ${STOCKS.length} evaluated stocks`;
  if(ledgerEl){
    ledgerEl.innerHTML = shown.map(r=>`<tr>
      <td><b>${esc(r.rank)}</b></td>
      <td><b>${esc(r.sym)}</b><div class="muted" style="font-size:10.5px;">${esc(r.cap)} (${r.cap_verified?"Verified":"Unverified"}) · ${esc(r.sector)}</div>
        <div class="slinks" style="font-size:10.5px;"><a href="${esc(r.gochart)}" target="_blank" rel="noopener">GoChart</a> <a href="${esc(r.screener)}" target="_blank" rel="noopener">Screener</a> <a href="${esc(r.nse)}" target="_blank" rel="noopener">NSE</a></div>
      </td>
      <td class="${pc(r.ret1_s)}">${esc(r.ret1_s)}<div class="muted" style="font-size:10.5px;">5D ${esc(r.ret5_s)}</div></td>
      <td>${esc(r.vol_s)}</td>
      <td>${esc(r.deliv_s)}</td>
      <td>${esc(r.rs_n_s)}</td>
      <td>${esc(r.stage_plain)}<div class="muted" style="font-size:10.5px;">${esc(r.prov)}</div></td>
      <td><span class="pill ${decPill(r.dec)}">${esc(r.dec)}</span></td>
      <td>${esc(r.entry)}<div class="muted" style="font-size:10.5px;">SL ${esc(r.sl)} · Tgt ${esc(r.tgt)}</div></td>
      <td><button type="button" class="btn-expand" onclick="openStockModal('${esc(r.sym)}')">Inspect</button></td>
    </tr>`).join("");
  }
}

document.querySelectorAll(".chip").forEach(c=>c.onclick=function(){
  document.querySelectorAll(".chip").forEach(x=>x.classList.remove("on"));
  this.classList.add("on");
  radarFilter = this.dataset.f;
  renderRadar();
});
const rsEl = document.getElementById("radarSrch");
if(rsEl) rsEl.oninput = renderRadar;
const tsEl = document.getElementById("topSrch");
if(tsEl) tsEl.oninput = function(){
  if(rsEl) rsEl.value = this.value;
  if(this.value.trim() && activeSec!=="sec-radar") showSection("sec-radar");
  renderRadar();
};

function openStockModal(sym){
  const r = STOCKS.find(x => x.sym===sym);
  if(!r) return;
  const mb = document.getElementById("modalBody");
  const histRows = (r.history_5d && r.history_5d.length) ? r.history_5d.map(h=>`<tr><td>${esc(h.date)}</td><td class="${pc(h.chg)}">${esc(h.chg)}</td><td>${esc(h.vol_x)}</td><td>${esc(h.deliv)}</td><td>${esc(h.note)}</td></tr>`).join("") : '<tr><td colspan="5" class="muted">Cached multi-session OHLCV unavailable.</td></tr>';
  const srcA = r.src_url ? `<a href="${esc(r.src_url)}" target="_blank" rel="noopener">Original Filing / Article ↗</a>` : '<span class="muted">No direct filing URL</span>';
  mb.innerHTML = `
    <div class="modal-top">
      <div>
        <h2 style="font-size:20px;">${esc(r.sym)} <span class="pill ${decPill(r.dec)}">${esc(r.dec)}</span></h2>
        <div class="muted">${esc(r.cap_plain)} (${r.cap_verified?"Verified cap":"Unverified cap"}) · Sector: ${esc(r.sector)} · Index: ${esc(r.indices)}</div>
      </div>
      <button type="button" class="btn-ui" onclick="closeModal()">Close ✕</button>
    </div>
    <div class="mgrid">
      <div class="mbox">
        <h4>Why Discovered &amp; Confidence</h4>
        <div><b>Stage:</b> ${esc(r.stage_plain)} (<code>${esc(r.stage)}</code>)</div>
        <div><b>Source Origin:</b> ${esc(r.prov_plain)} (<code>${esc(r.prov)}</code>)</div>
        <div><b>Confidence / Stance:</b> ${esc(r.exec_stance)} · ${esc(r.reaction)}</div>
        <div><b>Claim Summary:</b> ${esc(r.claim)}</div>
      </div>
      <div class="mbox">
        <h4>Key Market &amp; Price Numbers</h4>
        <div><b>Daily Move:</b> ${esc(r.ret1_s)} · <b>5-Day Move:</b> ${esc(r.ret5_s)}</div>
        <div><b>Volume:</b> ${esc(r.vol_plain)} (${esc(r.vol_s)})</div>
        <div><b>Delivery:</b> ${esc(r.deliv_s)}</div>
        <div><b>Performance vs Market (5D):</b> Nifty ${esc(r.rs_n_s)} · Sector ${esc(r.rs_s_s)}</div>
      </div>
      <div class="mbox">
        <h4>Positive Evidence</h4>
        <div>${esc(r.support)}</div>
      </div>
      <div class="mbox">
        <h4>Concerns &amp; Invalidation</h4>
        <div><b class="neg">Risks:</b> ${esc(r.contra)}</div>
        <div style="margin-top:4px;"><b>Invalidation:</b> ${esc(r.inval)}</div>
      </div>
    </div>
    <div class="mbox" style="margin-top:10px;">
      <h4>Last 5 Completed Sessions (Historical Tape)</h4>
      <div class="tscroll">
        <table><thead><tr><th>Date</th><th>Price Move</th><th>Rel Volume</th><th>Delivery</th><th>Interpretation</th></tr></thead><tbody>${histRows}</tbody></table>
      </div>
    </div>
    <details class="acc" style="margin-top:10px;">
      <summary><span>Technical Details, DMA / CPR Structure, Sizing &amp; Sources</span><span class="csub">Expand raw institutional fields</span></summary>
      <div class="mgrid">
        <div class="mbox">
          <h4>DMA, Trend &amp; CPR Pivots</h4>
          <div><b>M/W/D Trend:</b> ${esc(r.tve_trends)}</div>
          <div><b>DMAs:</b> ${esc(r.dma)}</div>
          <div><b>CPR:</b> ${esc(r.cpr)}</div>
          <div><b>Value Zones:</b> ${esc(r.zones)}</div>
        </div>
        <div class="mbox">
          <h4>Trade Plan &amp; Position Sizing</h4>
          <div><b>Entry:</b> ${esc(r.entry)} (Max ${esc(r.max_entry)})</div>
          <div><b>Stop-Loss:</b> ${esc(r.sl)} · <b>Target:</b> ${esc(r.tgt)} (${esc(r.rr)})</div>
          <div><b>Liquidity:</b> ${esc(r.liq)}</div>
          <div><b>1% Risk Qty (₹1L):</b> ${esc(r.tve_qty)}</div>
        </div>
      </div>
      <div class="muted" style="font-size:11.5px;margin-top:8px;"><b>Chronology:</b> ${esc(r.sig_dates)} | <b>Next Step:</b> ${esc(r.next_chk)}</div>
      <div class="slinks" style="margin-top:8px;font-size:12px;">
        <a href="${esc(r.gochart)}" target="_blank" rel="noopener">GoCharting ↗</a>
        <a href="${esc(r.screener)}" target="_blank" rel="noopener">Screener ↗</a>
        <a href="${esc(r.nse)}" target="_blank" rel="noopener">NSE Quote ↗</a>
        ${srcA}
      </div>
    </details>
  `;
  document.getElementById("modalBg").classList.add("open");
}

function openEventModal(idx){
  const ev = EVENTS_G[idx];
  if(!ev) return;
  const mb = document.getElementById("modalBody");
  mb.innerHTML = `
    <div class="modal-top">
      <div>
        <h2 style="font-size:18px;">${esc(ev.title)}</h2>
        <div class="muted">${esc(ev.case_id)} · ${esc(ev.outcome_label)} · Data Date: ${esc(ev.data_as_of)}</div>
      </div>
      <button type="button" class="btn-ui" onclick="closeModal()">Close ✕</button>
    </div>
    <div class="callout" style="margin-bottom:10px;"><b>What happened &amp; Financial Transmission:</b> ${esc(ev.why_care)}</div>
    <div class="mgrid">
      <div class="mbox"><h4>Potential Beneficiaries (1st &amp; 2nd Order)</h4><div><b class="pos">Direct (1st+):</b> ${esc(ev.w1)}</div><div style="margin-top:4px;"><b>Indirect (2nd+):</b> ${esc(ev.w2)}</div></div>
      <div class="mbox"><h4>Potential Risks &amp; Exposed Negatively</h4><div><b class="neg">Negative Exposure (-):</b> ${esc(ev.neg)}</div><div style="margin-top:4px;"><b>Risks:</b> ${esc(ev.risks)}</div></div>
    </div>
    <div class="mbox" style="margin-top:10px;"><h4>What Evidence Do We Need Next?</h4><div>${esc(ev.watch_next)}</div></div>
  `;
  document.getElementById("modalBg").classList.add("open");
}

function closeModal(){
  document.getElementById("modalBg").classList.remove("open");
}
document.getElementById("modalBg").onclick = function(e){
  if(e.target === this) closeModal();
};

// Render Side Tables (Section 04)
(function(){
  const s1tb = document.getElementById("s1tb");
  if(s1tb) s1tb.innerHTML = S1_HIGH.length ? S1_HIGH.map(x=>`<tr><td><b>${esc(x[0])}</b> <span class="slinks"><a href="${esc(x[6])}" target="_blank" rel="noopener">GoChart</a> <a href="${esc(x[7])}" target="_blank" rel="noopener">Screener</a></span></td><td class="${pc(x[1])}">${esc(x[1])}</td><td>${esc(x[2])}</td><td><b>${esc(x[3])}</b></td><td>${esc(x[4])}</td><td>${esc(x[5])}</td></tr>`).join("") : '<tr><td colspan="6" class="muted">No unusual high-delivery items cached.</td></tr>';
  const chtb = document.getElementById("chtb");
  if(chtb) chtb.innerHTML = S1_CHURN.length ? S1_CHURN.map(x=>`<tr><td><b>${esc(x[0])}</b> <span class="slinks"><a href="${esc(x[5])}" target="_blank" rel="noopener">GoChart</a></span></td><td class="${pc(x[1])}">${esc(x[1])}</td><td>${esc(x[2])}</td><td class="neg">${esc(x[3])}</td><td>${esc(x[4])}</td></tr>`).join("") : '<tr><td colspan="5" class="muted">No low-delivery churn flags cached.</td></tr>';
  const dltb = document.getElementById("dltb");
  if(dltb) dltb.innerHTML = DEALS.length ? DEALS.map(x=>`<tr><td><b>${esc(x[0])}</b></td><td>${esc(x[1])}</td><td><span class="pill p-gy">${esc(x[2])}</span></td><td>${esc(x[3])}</td></tr>`).join("") : '<tr><td colspan="4" class="muted">No bulk/block deals recorded for this session.</td></tr>';
})();

renderRadar();

document.getElementById("szBtn").onclick = function(){
  const bytes = new Blob([document.documentElement.outerHTML]).size;
  this.textContent = `Size: ${(bytes/1024).toFixed(1)} KB`;
};
</script>
"""
