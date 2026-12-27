(function () {
  const KEY = "marketpulse_watchlist_v2";
  const DEFAULTS = [
    { name: "Tata Motors NSE", sector: "Auto", cmp: null },
    { name: "Wipro NSE", sector: "IT", cmp: null },
    { name: "Infosys NSE", sector: "IT", cmp: null },
    { name: "HDFC Bank NSE", sector: "Banking", cmp: null },
    { name: "Nifty 50", sector: "Index", cmp: null },
    { name: "Bitcoin USDT", sector: "Crypto", cmp: null }
  ];
  const IMPACT_RE = /earnings|result|q[1-4]|profit|loss|dividend|order|merger|rbi|fed|sec|crash|rally|surge|plunge|breakout|target|split|demerger|bonus|ipo|buyback|deal|upgrade|downgrade/i;

  const $ = id => document.getElementById(id);
  let watchlist = loadWL();
  let results = {};
  let activeSrc = "All";
  let impactOnly = false;
  let activeHorizon = "All";
  let sortState = { col: "score", dir: "desc" };
  let hlAsset = null;
  let busy = false;
  let chart = null;

  function loadWL() {
    try {
      const a = JSON.parse(localStorage.getItem(KEY) || "null");
      if (Array.isArray(a) && a.length) return a;
    } catch (e) {}
    return DEFAULTS.map(x => ({ ...x }));
  }
  function saveWL() {
    try { localStorage.setItem(KEY, JSON.stringify(watchlist)); } catch (e) {}
  }
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, m => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[m]));
  const safeUrl = u => /^https?:\/\//i.test(String(u || "")) ? String(u) : "#";
  const sigCls = s => s === "Bullish" ? "pill-bull" : (s === "Bearish" ? "pill-bear" : "pill-neut");
  const scTxt = v => { const n = Number(v || 0); return (n > 0 ? "+" : "") + n.toFixed(1); };
  const scClr = v => { const n = Number(v || 0); return n >= 1 ? "text-green" : (n <= -1 ? "text-red" : "text-amber"); };
  const isCrypto = n => /btc|bitcoin|eth|ethereum|usdt|crypto|sol|bnb|xrp/i.test(n || "");
  const fmtP = (v, c) => Number.isFinite(Number(v)) ? (c ? "$" : "₹") + Number(v).toLocaleString("en-IN", { maximumFractionDigits: 2 }) : "—";
  const calcRR = (cmp, sl, t) => { const r = Math.abs(cmp - sl); return r > 0 ? "1:" + (Math.abs(t - cmp) / r).toFixed(1) : "—"; };
  const pct = (v, mn, mx) => mx > mn ? Math.max(3, Math.min(97, ((v - mn) / (mx - mn)) * 100)) : 50;

  function fmtTime(pub) {
    if (!pub) return "Recent";
    const d = new Date(pub);
    if (isNaN(d.getTime())) return pub;
    try {
      return new Intl.DateTimeFormat("en-IN", { timeZone: "Asia/Kolkata", day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", hour12: true }).format(d) + " IST";
    } catch (e) { return pub; }
  }

  function updateClock() {
    const el = $("ist-clock");
    if (!el) return;
    try {
      el.textContent = new Intl.DateTimeFormat("en-IN", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: true }).format(new Date()).toUpperCase() + " IST";
    } catch (e) { el.textContent = new Date().toLocaleTimeString() + " IST"; }
  }

  async function fetchAsset(q, cmp) {
    const base = cmp && Number(cmp) > 0 ? Number(cmp) : 1000;
    const res = await fetch("/api/analyze?q=" + encodeURIComponent(q) + "&cmp=" + encodeURIComponent(base), { cache: "no-store" });
    if (!res.ok) throw new Error("HTTP " + res.status);
    return await res.json();
  }

  function allNews() {
    const out = [];
    Object.keys(results).forEach(name => {
      (results[name].news || []).forEach(n => {
        const title = n.title || "";
        out.push({
          asset: name, title, link: safeUrl(n.link), source: n.source || "Market News",
          published: n.published || "", ts: new Date(n.published || 0).getTime() || 0,
          score: Number(n.score || 0), signal: n.signal || "Neutral", impact: IMPACT_RE.test(title)
        });
      });
    });
    return out.sort((a, b) => b.ts - a.ts);
  }

  function renderGauge() {
    const vals = Object.values(results).map(d => Number(d.avg_score || 0));
    if (!vals.length) return;
    const avg = vals.reduce((a, b) => a + b, 0) / vals.length;
    const fg = Math.round(Math.max(0, Math.min(100, (avg + 10) * 5)));
    $("gauge-needle").setAttribute("transform", "rotate(" + ((fg / 100) * 180 - 90).toFixed(1) + " 100 100)");
    let lbl = "Neutral", cls = "text-amber";
    if (fg <= 24) { lbl = "Extreme Fear"; cls = "text-red"; }
    else if (fg <= 44) { lbl = "Fear"; cls = "text-red"; }
    else if (fg >= 75) { lbl = "Extreme Greed"; cls = "text-green"; }
    else if (fg >= 56) { lbl = "Greed"; cls = "text-green"; }
    $("fg-score").textContent = fg;
    $("fg-score").className = "gauge-score " + cls;
    $("fg-label").textContent = lbl + " (Avg " + scTxt(avg) + ")";
    $("fg-label").className = "gauge-label " + cls;
  }

  function renderBuzz() {
    const list = watchlist.filter(w => results[w.name]).map(w => ({
      name: w.name, sector: w.sector, score: Number(results[w.name].avg_score || 0),
      count: (results[w.name].news || []).length, signal: (results[w.name].strategy || {}).signal || "Neutral"
    })).sort((a, b) => (b.count * 2 + Math.abs(b.score)) - (a.count * 2 + Math.abs(a.score))).slice(0, 5);

    $("buzz-list").innerHTML = list.length ? list.map((x, i) =>
      `<div class="buzz-item" data-jump="${esc(x.name)}"><div><div class="buzz-name">${i + 1}. ${esc(x.name)}</div><div class="buzz-meta">${esc(x.sector)} · ${x.count} headlines</div></div><div style="display:flex;align-items:center;gap:6px;"><span class="pill ${sigCls(x.signal)}">${esc(x.signal)}</span><span class="${scClr(x.score)}" style="font-size:12px;font-weight:700;">${scTxt(x.score)}</span></div></div>`
    ).join("") : '<div class="empty-box">Fetching live buzz...</div>';
  }

  function renderSectors() {
    const b = {};
    watchlist.forEach(w => {
      if (!results[w.name]) return;
      (b[w.sector] = b[w.sector] || []).push(Number(results[w.name].avg_score || 0));
    });
    const labels = Object.keys(b);
    const avgs = labels.map(k => Number((b[k].reduce((x, y) => x + y, 0) / b[k].length).toFixed(1)));
    const cw = $("sector-canvas-wrap"), bars = $("sector-bars");
    if (!labels.length) return;

    if (typeof window.Chart === "function") {
      try {
        cw.classList.remove("hidden"); bars.classList.add("hidden");
        if (chart) chart.destroy();
        chart = new window.Chart($("sector-canvas"), {
          type: "bar",
          data: { labels, datasets: [{ data: avgs, backgroundColor: avgs.map(v => v >= 1 ? "#10b981" : (v <= -1 ? "#ef4444" : "#f59e0b")), borderRadius: 6 }] },
          options: {
            responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } },
            scales: { y: { min: -10, max: 10, grid: { color: "rgba(148,163,184,0.14)" }, ticks: { color: "#94a3b8" } }, x: { grid: { display: false }, ticks: { color: "#cbd5e1" } } }
          }
        });
        return;
      } catch (e) {}
    }
    cw.classList.add("hidden"); bars.classList.remove("hidden");
    bars.innerHTML = labels.map((l, i) => {
      const v = avgs[i], w = Math.min(50, Math.abs(v) * 5), left = v >= 0 ? 50 : 50 - w;
      const bg = v >= 1 ? "#10b981" : (v <= -1 ? "#ef4444" : "#f59e0b");
      return `<div class="sbar-row"><div class="sbar-head"><span>${esc(l)}</span><strong class="${scClr(v)}">${scTxt(v)}</strong></div><div class="sbar-track"><div class="sbar-center"></div><div class="sbar-fill" style="left:${left}%;width:${Math.max(w, 2)}%;background:${bg};"></div></div></div>`;
    }).join("");
  }

  function renderNews() {
    const all = allNews(), sm = {};
    all.forEach(n => { sm[n.source] = (sm[n.source] || 0) + 1; });
    const srcs = Object.keys(sm).sort((a, b) => sm[b] - sm[a]).slice(0, 7);
    $("news-filters").innerHTML =
      `<button class="chip ${activeSrc === "All" ? "active" : ""}" data-src="All" type="button">All Sources (${all.length})</button>` +
      srcs.map(s => `<button class="chip ${activeSrc === s ? "active" : ""}" data-src="${esc(s)}" type="button">${esc(s)}</button>`).join("") +
      `<button class="chip ${impactOnly ? "impact-on" : ""}" id="impact-toggle" type="button">High-Impact Only</button>`;

    const items = all.filter(n => (activeSrc === "All" || n.source === activeSrc) && (!impactOnly || n.impact)).slice(0, 30);
    $("news-list").innerHTML = !all.length
      ? '<div class="empty-box">Loading live RSS headlines...</div>'
      : (!items.length ? '<div class="empty-box">No headlines match this filter.</div>' : items.map(n =>
        `<article class="news-item"><a class="news-title" href="${esc(n.link)}" target="_blank" rel="noopener noreferrer">${esc(n.title)}</a><div class="news-meta"><span class="pill pill-cyan">${esc(n.asset)}</span><span class="pill pill-muted">${esc(n.source)}</span><span class="pill ${sigCls(n.signal)}">${esc(n.signal)} ${scTxt(n.score)}</span>${n.impact ? '<span class="pill pill-neut">High Impact</span>' : ''}<span>${esc(fmtTime(n.published))}</span></div></article>`
      ).join(""));
  }

  function renderPreds() {
    const items = watchlist.filter(w => results[w.name]).map(w => ({ w, d: results[w.name] }))
      .filter(({ d }) => activeHorizon === "All" || ((d.strategy || {}).horizon || "") === activeHorizon);
    if (!Object.keys(results).length) return;
    $("pred-grid").innerHTML = items.length ? items.map(({ w, d }) => {
      const st = d.strategy || {}, cr = isCrypto(w.name), hasC = w.cmp && Number(w.cmp) > 0;
      const cmp = hasC ? Number(w.cmp) : 1000, sl = Number(st.stop_loss || cmp * 0.95);
      const t1 = Number(st.target_1 || cmp * 1.08), t2 = Number(st.target_2 || cmp * 1.14);
      const mn = Math.min(sl, cmp, t1, t2), mx = Math.max(sl, cmp, t1, t2);
      return `<div class="pred-card${hlAsset === w.name ? " highlight" : ""}" id="pred-${esc(w.name.replace(/[^a-z0-9]+/gi, "-"))}">
        <div class="pred-top"><div><div class="pred-name">${esc(w.name)}</div><div class="pred-sub">${esc(w.sector)} · Score <strong class="${scClr(d.avg_score)}">${scTxt(d.avg_score)}</strong> · ${hasC ? "CMP " + fmtP(cmp, cr) : "Base ₹1,000*"}</div></div>
        <div style="display:flex;flex-direction:column;align-items:flex-end;gap:4px;"><span class="pill ${sigCls(st.signal)}">${esc(st.signal || "Neutral")}</span><span class="pill pill-muted">${esc(st.horizon || "Short Term")}</span></div></div>
        <div class="pred-grid">
          <div class="stat-box"><div class="stat-label">Stop Loss</div><div class="stat-val text-red">${fmtP(sl, cr)}</div></div>
          <div class="stat-box"><div class="stat-label">Target 1 / 2</div><div class="stat-val text-green">${fmtP(t1, cr)} / ${fmtP(t2, cr)}</div></div>
          <div class="stat-box"><div class="stat-label">Hold Period</div><div class="stat-val" style="font-size:12px;">${esc(st.hold_period || "—")}</div></div>
          <div class="stat-box"><div class="stat-label">Risk : Reward</div><div class="stat-val text-cyan">${calcRR(cmp, sl, t1)} / ${calcRR(cmp, sl, t2)}</div></div>
        </div>
        <div class="range-wrap"><div class="range-track">
          <span class="range-dot" style="left:${pct(sl, mn, mx)}%;background:#ef4444;"></span>
          <span class="range-dot" style="left:${pct(cmp, mn, mx)}%;background:#f8fafc;"></span>
          <span class="range-dot" style="left:${pct(t1, mn, mx)}%;background:#10b981;"></span>
          <span class="range-dot" style="left:${pct(t2, mn, mx)}%;background:#06b6d4;"></span>
        </div><div class="range-legend"><span>SL ${fmtP(sl, cr)}</span><span>CMP ${fmtP(cmp, cr)}</span><span>T2 ${fmtP(t2, cr)}</span></div></div>
      </div>`;
    }).join("") : '<div class="empty-box">No stocks match "' + esc(activeHorizon) + '".</div>';
  }

  function renderTable() {
    $("watchlist-count").textContent = watchlist.length + " Assets";
    const rows = watchlist.map(w => {
      const d = results[w.name], st = d ? (d.strategy || {}) : {};
      return {
        name: w.name, sector: w.sector, cmp: w.cmp && Number(w.cmp) > 0 ? Number(w.cmp) : 0,
        hasCmp: !!(w.cmp && Number(w.cmp) > 0), score: d ? Number(d.avg_score || 0) : -99, loaded: !!d,
        signal: d ? (st.signal || "Neutral") : "Syncing", horizon: d ? (st.horizon || "—") : "—", hold: d ? (st.hold_period || "—") : "Syncing..."
      };
    }).sort((a, b) => {
      const m = sortState.dir === "asc" ? 1 : -1, c = sortState.col;
      return typeof a[c] === "number" ? (a[c] - b[c]) * m : String(a[c]).localeCompare(String(b[c])) * m;
    });

    $("signals-tbody").innerHTML = rows.map(r => {
      const cr = isCrypto(r.name), cmpTxt = r.hasCmp ? fmtP(r.cmp, cr) : "Base ₹1,000*";
      return `<tr data-row="${esc(r.name)}"><td><strong>${esc(r.name)}</strong></td><td>${esc(r.sector)}</td><td><span class="cmp-edit" data-edit-cmp="${esc(r.name)}">${esc(cmpTxt)}</span></td><td class="${r.loaded ? scClr(r.score) : ""}" style="font-weight:700;">${r.loaded ? scTxt(r.score) : "—"}</td><td><span class="pill ${r.loaded ? sigCls(r.signal) : "pill-muted"}">${esc(r.signal)}</span></td><td>${esc(r.horizon)}</td><td style="font-size:12px;color:#cbd5e1;">${esc(r.hold)}</td><td><button class="btn btn-sm btn-danger" data-del="${esc(r.name)}" type="button">Remove</button></td></tr>`;
    }).join("");
  }

  function renderAll() { renderGauge(); renderBuzz(); renderSectors(); renderNews(); renderPreds(); renderTable(); }

  async function runAnalyzer(q, cmp) {
    const btn = $("analyze-btn"), box = $("search-result");
    btn.disabled = true; btn.textContent = "Analyzing...";
    box.classList.remove("hidden");
    box.innerHTML = `<div class="empty-box">Fetching live RSS &amp; VADER scores for "${esc(q)}"...</div>`;
    try {
      const d = await fetchAsset(q, cmp), st = d.strategy || {}, cr = isCrypto(q);
      const hasC = cmp && Number(cmp) > 0, base = hasC ? Number(cmp) : 1000;
      const sl = Number(st.stop_loss || base * 0.95), t1 = Number(st.target_1 || base * 1.08), t2 = Number(st.target_2 || base * 1.14);
      const news = (d.news || []).slice(0, 5);
      box.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:10px;flex-wrap:wrap;">
          <div><div style="font-size:17px;font-weight:700;">${esc(d.asset || q)}</div><div style="font-size:12px;color:var(--muted);">Score: <strong class="${scClr(d.avg_score)}">${scTxt(d.avg_score)}</strong> · ${hasC ? "CMP " + fmtP(base, cr) : "Base ₹1,000*"}</div></div>
          <div style="display:flex;gap:6px;flex-wrap:wrap;"><span class="pill ${sigCls(st.signal)}">${esc(st.signal || "Neutral")}</span><span class="pill pill-cyan">${esc(st.horizon || "Short Term")}</span><button class="btn btn-sm btn-ghost" id="quick-add-btn" type="button">+ Watchlist</button></div>
        </div>
        <div class="stat-strip">
          <div class="stat-box"><div class="stat-label">Horizon</div><div class="stat-val">${esc(st.horizon || "—")}</div></div>
          <div class="stat-box"><div class="stat-label">Hold Period</div><div class="stat-val" style="font-size:12px;">${esc(st.hold_period || "—")}</div></div>
          <div class="stat-box"><div class="stat-label">Stop Loss</div><div class="stat-val text-red">${fmtP(sl, cr)}</div></div>
          <div class="stat-box"><div class="stat-label">Target 1 / 2</div><div class="stat-val text-green">${fmtP(t1, cr)} / ${fmtP(t2, cr)}</div></div>
          <div class="stat-box"><div class="stat-label">Risk : Reward</div><div class="stat-val text-cyan">${calcRR(base, sl, t1)} / ${calcRR(base, sl, t2)}</div></div>
        </div>
        <div class="news-list">${news.length ? news.map(n => `<div class="news-item" style="padding:9px 10px;"><a class="news-title" style="font-size:13px;" href="${esc(safeUrl(n.link))}" target="_blank" rel="noopener noreferrer">${esc(n.title)}</a><div class="news-meta"><span class="pill pill-muted">${esc(n.source || "News")}</span><span class="pill ${sigCls(n.signal)}">${esc(n.signal)} ${scTxt(n.score)}</span><span>${esc(fmtTime(n.published))}</span></div></div>`).join("") : '<div class="empty-box">No recent headlines found.</div>'}</div>`;
      $("quick-add-btn").addEventListener("click", function () {
        const name = String(d.asset || q).trim();
        if (!watchlist.some(w => w.name.toLowerCase() === name.toLowerCase())) {
          watchlist.push({ name, sector: cr ? "Crypto" : "Other", cmp: hasC ? Number(cmp) : null });
          saveWL();
        }
        results[name] = d; renderAll(); this.textContent = "Added"; this.disabled = true;
      });
    } catch (e) {
      box.innerHTML = `<div class="empty-box text-red">Error: ${esc(e.message)}</div>`;
    } finally {
      btn.disabled = false; btn.textContent = "Analyze Live";
    }
  }

  async function refreshAll() {
    if (busy) return;
    busy = true;
    const btn = $("refresh-btn"), st = $("sync-status");
    btn.disabled = true; btn.textContent = "Syncing...";
    let done = 0, fail = 0;
    for (const w of watchlist) {
      st.textContent = `Syncing ${done + 1}/${watchlist.length}: ${w.name}...`;
      try { results[w.name] = await fetchAsset(w.name, w.cmp); renderAll(); } catch (e) { fail++; }
      done++;
    }
    const t = new Date().toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" });
    st.textContent = fail ? `Synced ${done - fail}/${done} at ${t} IST` : `Live synced at ${t} IST`;
    btn.disabled = false; btn.textContent = "Refresh Analysis"; busy = false;
  }

  function setTab(tab) {
    document.querySelectorAll("#nav-tabs .tab-btn").forEach(b => b.classList.toggle("active", b.dataset.tab === tab));
    $("sec-news").classList.toggle("hidden", tab !== "all" && tab !== "news");
    $("sec-prediction").classList.toggle("hidden", tab !== "all" && tab !== "prediction");
    $("sec-signals").classList.toggle("hidden", tab !== "all" && tab !== "signals");
  }

  $("nav-tabs").addEventListener("click", e => { const b = e.target.closest(".tab-btn"); if (b) setTab(b.dataset.tab); });
  $("refresh-btn").addEventListener("click", refreshAll);
  $("search-form").addEventListener("submit", e => { e.preventDefault(); const q = $("search-query").value.trim(); if (q) runAnalyzer(q, $("search-cmp").value.trim()); });
  $("buzz-list").addEventListener("click", e => {
    const el = e.target.closest("[data-jump]"); if (!el) return;
    const w = watchlist.find(x => x.name === el.dataset.jump);
    $("search-query").value = el.dataset.jump; $("search-cmp").value = w && w.cmp ? w.cmp : "";
    runAnalyzer(el.dataset.jump, w ? w.cmp : null);
    $("sec-analyzer").scrollIntoView({ behavior: "smooth" });
  });
  $("news-filters").addEventListener("click", e => {
    if (e.target.id === "impact-toggle") { impactOnly = !impactOnly; renderNews(); return; }
    const c = e.target.closest("[data-src]"); if (c) { activeSrc = c.dataset.src; renderNews(); }
  });
  $("horizon-filters").addEventListener("click", e => {
    const c = e.target.closest("[data-horizon]"); if (!c) return;
    activeHorizon = c.dataset.horizon;
    document.querySelectorAll("#horizon-filters .chip").forEach(x => x.classList.toggle("active", x.dataset.horizon === activeHorizon));
    renderPreds();
  });
  $("add-stock-form").addEventListener("submit", async e => {
    e.preventDefault();
    const name = $("new-stock-name").value.trim(), sector = $("new-stock-sector").value, c = parseFloat($("new-stock-cmp").value);
    const cmp = Number.isFinite(c) && c > 0 ? c : null;
    if (!name) return;
    if (!watchlist.some(w => w.name.toLowerCase() === name.toLowerCase())) {
      watchlist.push({ name, sector, cmp }); saveWL(); renderTable();
      try { results[name] = await fetchAsset(name, cmp); } catch (err) {}
      renderAll();
    }
    $("new-stock-name").value = ""; $("new-stock-cmp").value = "";
  });
  $("signals-tbody").addEventListener("click", async e => {
    const del = e.target.closest("[data-del]");
    if (del) { e.stopPropagation(); watchlist = watchlist.filter(w => w.name !== del.dataset.del); delete results[del.dataset.del]; saveWL(); renderAll(); return; }
        const ed = e.target.closest("[data-edit-cmp]");
    if (ed) {
      e.stopPropagation();
      const w = watchlist.find(x => x.name === ed.dataset.editCmp); if (!w) return;
      const inp = prompt("Enter CMP for " + w.name + " (blank = Base 1000):", w.cmp || "");
      if (inp === null) return;
      const v = parseFloat(inp); w.cmp = Number.isFinite(v) && v > 0 ? v : null; saveWL();
      try { results[w.name] = await fetchAsset(w.name, w.cmp); } catch (err) {}
      renderAll(); return;
    }
    const row = e.target.closest("[data-row]");
    if (row) {
      hlAsset = row.dataset.row; setTab("all"); renderPreds();
      const t = $("pred-" + hlAsset.replace(/[^a-z0-9]+/gi, "-"));
      if (t) t.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  });
  document.querySelectorAll("th[data-sort]").forEach(th => th.addEventListener("click", () => {
    const col = th.dataset.sort;
    sortState = sortState.col === col ? { col, dir: sortState.dir === "asc" ? "desc" : "asc" } : { col, dir: col === "score" || col === "cmp" ? "desc" : "asc" };
    renderTable();
  }));

  updateClock(); setInterval(updateClock, 1000); renderTable(); refreshAll();
})();
