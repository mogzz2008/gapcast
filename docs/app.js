/* Gapcast front end. Reads the agent's JSON, then keeps the board live straight from Base (DEX + RPC). */
const $ = s => document.querySelector(s);
const G = (window.__gapcast = { ready: false, sort: 'vol', sel: null });
const pct = (x, d = 2) => (x == null || isNaN(x)) ? '—' : (x >= 0 ? '+' : '−') + Math.abs(x * 100).toFixed(d) + '%';
const money = x => { x = +x || 0; for (const [u, v] of [['B', 1e9], ['M', 1e6], ['K', 1e3]]) if (Math.abs(x) >= v) return '$' + (x / v).toFixed(1) + u; return '$' + x.toFixed(0); };
const px = x => x == null ? '—' : '$' + (+x).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const cls = x => x > 0 ? 'up' : x < 0 ? 'dn' : '';
const ET = { timeZone: 'America/New_York' };
const dayName = iso => new Date(iso + 'T12:00:00Z').toLocaleDateString('en-US', { weekday: 'long', month: 'short', day: 'numeric', timeZone: 'UTC' });
async function j(u) { const r = await fetch(u + (u.includes('?') ? '&' : '?') + 't=' + Math.floor(Date.now() / 6e4)); if (!r.ok) throw new Error(u); return r.json(); }

async function boot() {
  const [L, B, LG, FI, BR] = await Promise.all([j('data/latest.json'), j('data/backtest.json'), j('data/ledger.json').catch(() => []), j('data/forecasts/index.json').catch(() => []), j('briefs/latest.json').catch(() => null)]);
  Object.assign(G, { L, B, LG, FI, BR });
  G.rows = L.rows.filter(r => r.implied_gap != null);
  status(); hero(); tape(); board(); proof(); ledger(); flows(); brief();
  setInterval(status, 1000);
  liveBlock(); setInterval(liveBlock, 4000);
  setTimeout(livePrices, 2500); setInterval(livePrices, 45000);
  G.ready = true;
}

function status() {
  const L = G.L, now = new Date(), open = new Date(L.next_open_at);
  let ph = L.phase;
  if (now >= open && ph !== 'open') ph = 'open';
  const dot = $('#phaseDot'); dot.className = 'dot ' + ph;
  const ms = open - now, h = Math.floor(ms / 36e5), m = Math.floor(ms % 36e5 / 6e4), s = Math.floor(ms % 6e4 / 1e3);
  const t = now.toLocaleTimeString('en-US', { ...ET, hour: 'numeric', minute: '2-digit' });
  if (ph === 'open') { $('#phaseText').textContent = `NYSE open · ${t} ET`; $('#countdown').innerHTML = '<small>NYSE</small>Open now: grading this morning\'s call'; return; }
  $('#phaseText').textContent = `${ph === 'weekend' ? 'Weekend / holiday' : 'Overnight'} · NYSE closed · ${t} ET`;
  $('#countdown').innerHTML = `<small>NYSE opens ${dayName(L.next_open)} · 9:30 AM ET</small>${h}h ${String(m).padStart(2, '0')}m ${String(s).padStart(2, '0')}s`;
}

function countUp(el, to, fmt, ms = 1200) {
  const t0 = performance.now(); const from = 0;
  const f = t => { const k = Math.min(1, (t - t0) / ms), e = 1 - Math.pow(1 - k, 3); el.textContent = fmt(from + (to - from) * e); if (k < 1) requestAnimationFrame(f); };
  requestAnimationFrame(f);
}
function marketMove() { let w = 0, s = 0; for (const r of G.rows) { s += r.implied_gap * r.vol24; w += r.vol24; } return w ? s / w : 0; }
function hero() {
  const mm = marketMove(), big = $('#hcBig');
  $('#hcLabel').textContent = G.L.phase === 'open' ? 'This morning\'s call' : `Implied open · ${dayName(G.L.next_open)}`;
  big.className = 'hc-big ' + cls(mm); countUp(big, mm, x => pct(x));
  countUp($('#sVol'), G.L.dex_volume_24h, money);
  const s = G.B.summary; countUp($('#sHit'), s.hit_rate * 100, x => x.toFixed(0) + '%'); countUp($('#sR2'), s.r2 * 100, x => x.toFixed(0) + '%');
}
function tape() {
  const items = G.rows.map(r => `<span><b>${r.ticker}</b><span class="${cls(r.implied_gap)}">${pct(r.implied_gap)}</span></span>`).join('');
  $('#tape').innerHTML = items + items;
}

function sparkSVG(r, w = 260, h = 46) {
  const pts = (r.spark || []).map(p => p[1]); if (pts.length < 2) return '';
  const lo = Math.min(...pts, r.dex_close || Infinity), hi = Math.max(...pts, r.dex_close || -Infinity), rg = hi - lo || 1;
  const X = i => (i / (pts.length - 1)) * w, Y = v => h - 3 - ((v - lo) / rg) * (h - 6);
  const d = pts.map((v, i) => (i ? 'L' : 'M') + X(i).toFixed(1) + ' ' + Y(v).toFixed(1)).join('');
  const c = r.implied_gap >= 0 ? '#22c55e' : '#f43f5e', id = 'g' + r.ticker.replace(/\W/g, '');
  const yc = r.dex_close ? Y(r.dex_close).toFixed(1) : null;
  return `<svg class="spark" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none"><defs><linearGradient id="${id}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${c}" stop-opacity=".35"/><stop offset="1" stop-color="${c}" stop-opacity="0"/></linearGradient></defs>${yc ? `<line x1="0" x2="${w}" y1="${yc}" y2="${yc}" stroke="#8a96bd" stroke-dasharray="3 4" stroke-width="1"/>` : ''}<path d="${d}L${w} ${h}L0 ${h}Z" fill="url(#${id})"/><path d="${d}" fill="none" stroke="${c}" stroke-width="1.8"/><circle cx="${X(pts.length - 1)}" cy="${Y(pts[pts.length - 1])}" r="3" fill="${c}"/></svg>`;
}
function sorted() {
  const r = [...G.rows];
  if (G.sort === 'up') r.sort((a, b) => b.implied_gap - a.implied_gap); else if (G.sort === 'down') r.sort((a, b) => a.implied_gap - b.implied_gap); else r.sort((a, b) => b.vol24 - a.vol24);
  return r;
}
function board() {
  $('#boardRows').innerHTML = sorted().map((r, i) => `
  <div class="tile${G.sel === r.symbol ? ' sel' : ''}" data-sym="${r.symbol}" style="animation-delay:${i * 25}ms">
    <div class="t-top"><img src="${r.icon || ''}" alt="" loading="lazy" onerror="this.style.visibility='hidden'"><div class="t-name"><b>${r.ticker}</b><div>${r.name || ''}</div></div>
      <div class="gap ${cls(r.implied_gap)}" data-gap>${pct(r.implied_gap)}<small>implied gap</small></div></div>
    <div class="t-mid"><span>Close <b>${px(r.last_close)}</b></span><span>Implied open <b data-open>${px(r.implied_open)}</b></span></div>
    ${sparkSVG(r)}
    <div class="t-foot"><span>±${(r.band * 100).toFixed(1)}% · ${money(r.vol24)} 24h</span><span class="chip ${r.confidence}">${r.confidence}</span></div>
  </div>`).join('');
  document.querySelectorAll('.tile').forEach(t => t.onclick = () => select(t.dataset.sym));
  setTimeout(() => $('#boardRows').classList.add('settled'), 1500);  // entrance animation only on first paint; re-sorts swap in place
}
document.addEventListener('click', e => { const b = e.target.closest('.seg button'); if (!b) return; document.querySelectorAll('.seg button').forEach(x => x.classList.toggle('on', x === b)); G.sort = b.dataset.sort; board(); });

function select(sym) {
  G.sel = G.sel === sym ? null : sym; board();
  const d = $('#detail'); if (!G.sel) { d.hidden = true; return; }
  const r = G.rows.find(x => x.symbol === sym); d.hidden = false;
  const nav = r.nav ? `<div><span>Chainlink NAV</span><b>${px(r.nav)}</b></div><div><span>Pool vs NAV</span><b class="${cls(r.nav_premium)}">${pct(r.nav_premium)}</b></div>` : '';
  d.innerHTML = `<div class="detail-head"><h3>${r.ticker} <span class="muted" style="font-size:15px;font-weight:500">${r.name} · ${r.pool_name}</span></h3><span class="chip ${r.confidence}">${r.confidence} confidence</span></div>
   <div class="kv" style="margin-top:12px"><div><span>NYSE close</span><b>${px(r.last_close)}</b></div><div><span>Base now</span><b>${px(r.dex_price)}</b></div><div><span>Base at the bell</span><b>${px(r.dex_close)}</b></div><div><span>Implied gap</span><b class="${cls(r.implied_gap)}">${pct(r.implied_gap)} ± ${(r.band * 100).toFixed(1)}%</b></div><div><span>Implied open</span><b>${px(r.implied_open)}</b></div>${nav}</div>${Math.abs(r.multiplier - 1) > 0.01 ? `<p class="muted small" style="margin:8px 0 0">1 ${r.symbol} = ${(+r.multiplier).toFixed(2)} shares, so token prices sit ${(+r.multiplier).toFixed(0)}× the share price. Gapcast only uses the Base move since the bell, so the ratio cancels.</p>` : ''}
   <svg id="bigChart"></svg>`;
  bigChart(r); d.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}
function bigChart(r) {
  const svg = $('#bigChart'), W = svg.clientWidth || 1100, H = 300, P = { l: 56, r: 120, t: 16, b: 28 };
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
  const s = r.spark || []; if (s.length < 2) return;
  const vals = s.map(p => p[1]).concat([r.dex_close]); const lo = Math.min(...vals) * 0.998, hi = Math.max(...vals) * 1.002;
  const t0 = s[0][0], t1 = s[s.length - 1][0];
  const X = t => P.l + (t - t0) / (t1 - t0) * (W - P.l - P.r), Y = v => P.t + (1 - (v - lo) / (hi - lo)) * (H - P.t - P.b);
  const d = s.map((p, i) => (i ? 'L' : 'M') + X(p[0]).toFixed(1) + ' ' + Y(p[1]).toFixed(1)).join('');
  const c = r.implied_gap >= 0 ? '#22c55e' : '#f43f5e';
  let grid = ''; for (let k = 0; k <= 4; k++) { const v = lo + (hi - lo) * k / 4; grid += `<line x1="${P.l}" x2="${W - P.r}" y1="${Y(v)}" y2="${Y(v)}" stroke="#1b2440"/><text x="${P.l - 8}" y="${Y(v) + 4}" fill="#8a96bd" font-size="11" text-anchor="end">${v.toFixed(2)}</text>`; }
  // NYSE sessions shading (9:30-16:00 ET weekdays)
  let sess = ''; for (const p of s) { const dd = new Date(p[0] * 1e3); const hh = +dd.toLocaleString('en-US', { ...ET, hour: 'numeric', hour12: false }); const wd = dd.toLocaleString('en-US', { ...ET, weekday: 'short' }); if (hh >= 10 && hh < 16 && !['Sat', 'Sun'].includes(wd)) sess += `<rect x="${X(p[0])}" y="${P.t}" width="${(W - P.l - P.r) / s.length + .5}" height="${H - P.t - P.b}" fill="#ffffff07"/>`; }
  let days = '', seen = new Set(); for (const p of s) { const dd = new Date(p[0] * 1e3); const lab = dd.toLocaleDateString('en-US', { ...ET, weekday: 'short', day: 'numeric' }); const hh = +dd.toLocaleString('en-US', { ...ET, hour: 'numeric', hour12: false }); if (hh === 0 && !seen.has(lab)) { seen.add(lab); days += `<line x1="${X(p[0])}" x2="${X(p[0])}" y1="${P.t}" y2="${H - P.b}" stroke="#ffffff10"/><text x="${X(p[0]) + 4}" y="${P.t + 12}" fill="#8a96bd" font-size="11">${lab}</text>`; } }
  const yc = Y(r.dex_close), xe = X(t1), ye = Y(s[s.length - 1][1]), b = r.band * r.dex_close;
  const len = 4000;
  svg.innerHTML = `${grid}${sess}<rect x="${xe}" y="${Y(r.dex_price + b)}" width="10" height="${Math.max(2, Y(r.dex_price - b) - Y(r.dex_price + b))}" fill="${c}" opacity=".25" rx="3"/>
   <line x1="${P.l}" x2="${W - P.r}" y1="${yc}" y2="${yc}" stroke="#cbd5ff" stroke-dasharray="5 6" opacity=".7"/><text x="${W - P.r + 8}" y="${yc + 4}" fill="#cbd5ff" font-size="12">Base at NYSE close</text>
   <path d="${d}" fill="none" stroke="${c}" stroke-width="2.4" stroke-dasharray="${len}" stroke-dashoffset="${len}"><animate attributeName="stroke-dashoffset" from="${len}" to="0" dur="1.4s" fill="freeze"/></path>
   <circle cx="${xe}" cy="${ye}" r="5" fill="${c}"><animate attributeName="r" values="5;9;5" dur="1.6s" repeatCount="indefinite"/></circle>
   <text x="${xe + 14}" y="${ye - 6}" fill="${c}" font-size="15" font-weight="800">${pct(r.implied_gap)}</text><text x="${xe + 14}" y="${ye + 12}" fill="#8a96bd" font-size="11">implied open ${px(r.implied_open)}</text>
   <text x="${P.l}" y="${H - 8}" fill="#8a96bd" font-size="11">Base DEX price, last ${s.length} hours · shaded = NYSE session</text>${days}`;
}

function proof() {
  const B = G.B, s = B.summary, o = B.regimes.overnight, w = B.regimes.weekend;
  $('#proofNote').textContent = `${s.n} real NYSE opens, ${s.symbols} stocks, ${s.first} to ${s.last}. The forecast has no fitted parameters (Base price now ÷ Base price at the last close), so every point is out of sample.`;
  $('#statGrid').innerHTML = [
    [s.hit_rate * 100, '%', `direction right when Base moved >0.5% (${s.hit_n} calls)`],
    [s.r2 * 100, '%', 'of the variance in opening gaps explained (R²)'],
    [s.skill * 100, '%', 'smaller error than assuming "no change"'],
    [w.hit_rate * 100, '%', `direction right over weekends & holidays (${w.hit_n} calls)`],
  ].map(([v, u, t]) => `<div class="stat"><b data-to="${v}" data-u="${u}">0${u}</b><span>${t}</span></div>`).join('');
  const io = new IntersectionObserver(es => es.forEach(e => { if (!e.isIntersecting) return; io.disconnect();
    document.querySelectorAll('.stat b').forEach(b => countUp(b, +b.dataset.to, x => x.toFixed(0) + b.dataset.u, 1400)); scatter(); lead(); }), { threshold: .2 });
  io.observe($('#proof'));
  const pm = B.vs_premarket, wk = B.lead_curve.weekend.find(x => x.hours_before_open === 24) || {};
  $('#honest').innerHTML = `<h3>What this does and doesn't show</h3><p class="muted">On weekday mornings the regulated pre-market already prices most of the gap: at 9:00 AM ET it explains ${(pm.premarket.r2 * 100).toFixed(0)}% of the open versus ${(pm.base.r2 * 100).toFixed(0)}% for Base, and the two agree closely (r = ${pm.agreement_r.toFixed(2)}). So Base is not a secret edge at 9 AM on a Tuesday. The new thing is <b>when</b>: Base trades on Saturdays and Sundays and through the evening, when no US venue does. Twenty-four hours before a Monday open, the Base tape already calls direction right ${wk.hit_rate ? (wk.hit_rate * 100).toFixed(0) : '—'}% of the time. Seven weeks of data is short; the live ledger below keeps score from here on.</p>`;
}
function scatter() {
  const c = $('#scatter'), x = c.getContext('2d'), W = c.width = c.clientWidth * 2, H = c.height = c.clientWidth * 2 * 0.72; x.scale(2, 2);
  const w = W / 2, h = H / 2, P = 40, R = 0.1; const X = v => P + (Math.max(-R, Math.min(R, v)) + R) / (2 * R) * (w - P - 10), Y = v => h - P + -(Math.max(-R, Math.min(R, v)) + R) / (2 * R) * (h - P - 10);
  const pts = G.B.scatter; let i = 0; const P2 = 0;
  function frame() {
    x.clearRect(0, 0, w, h); x.strokeStyle = '#1b2440'; x.lineWidth = 1; x.font = '11px Inter'; x.fillStyle = '#8a96bd';
    for (const v of [-0.1, -0.05, 0, 0.05, 0.1]) { x.beginPath(); x.moveTo(X(v), Y(-R)); x.lineTo(X(v), Y(R)); x.moveTo(X(-R), Y(v)); x.lineTo(X(R), Y(v)); x.stroke(); x.fillText(pct(v, 0), X(v) - 12, h - P + 16); x.fillText(pct(v, 0), 2, Y(v) + 4); }
    x.strokeStyle = '#cbd5ff66'; x.setLineDash([5, 5]); x.beginPath(); x.moveTo(X(-R), Y(-R)); x.lineTo(X(R), Y(R)); x.stroke(); x.setLineDash([]);
    for (let k = 0; k < i; k++) { const p = pts[k]; x.fillStyle = p[4] ? '#a78bfacc' : '#3d7bffcc'; x.beginPath(); x.arc(X(p[0]), Y(p[1]), 2.6, 0, 7); x.fill(); }
    x.fillStyle = '#cbd5ff'; x.fillText('Base implied gap at 9:00 AM →', w - 190, h - P - 8); x.fillText('↑ actual NYSE opening gap', P + 6, 14);
    if (i < pts.length) { i = Math.min(pts.length, i + 14); requestAnimationFrame(frame); }
  }
  frame();
}
function lead() {
  const c = $('#lead'), x = c.getContext('2d'), W = c.width = c.clientWidth * 2, H = c.height = c.clientWidth * 2 * .39; x.scale(2, 2);
  const w = W / 2, h = H / 2, P = { l: 40, r: 14, t: 12, b: 30 }, MAX = 60;
  const X = hr => P.l + (1 - hr / MAX) * (w - P.l - P.r), Y = v => P.t + (1 - v) * (h - P.t - P.b);
  x.font = '11px Inter'; x.strokeStyle = '#1b2440'; x.fillStyle = '#8a96bd';
  for (const v of [0, .25, .5, .75, 1]) { x.beginPath(); x.moveTo(P.l, Y(v)); x.lineTo(w - P.r, Y(v)); x.stroke(); x.fillText((v * 100) + '%', 4, Y(v) + 4); }
  for (const hr of [60, 48, 36, 24, 12, 0]) x.fillText(hr ? hr + 'h' : 'open', X(hr) - 10, h - 10);
  const draw = (pts, col, key) => { x.strokeStyle = col; x.lineWidth = 2.2; x.beginPath(); pts.filter(p => p.hours_before_open <= MAX).forEach((p, k) => { const f = k ? 'lineTo' : 'moveTo'; x[f](X(p.hours_before_open), Y(p[key])); }); x.stroke(); };
  draw(G.B.lead_curve.weekend, '#a78bfa', 'hit_rate'); draw(G.B.lead_curve.overnight, '#3d7bff', 'hit_rate');
  draw(G.B.lead_curve.weekend.map(p => ({ ...p })), '#a78bfa55', 'r2'); draw(G.B.lead_curve.overnight, '#3d7bff55', 'r2');
  $('#leadNote').textContent = 'Solid: share of opens where Base already had the direction right N hours before the bell. Faint: R². Purple = weekend/holiday, blue = overnight. Purple still runs high on Saturday and Sunday, when no US venue is trading.';
}

function ledger() {
  const FI = (G.FI || []).slice(-10).reverse(), LG = G.LG || [];
  if (!FI.length) { $('#ledgerBox').innerHTML = '<p class="muted">The first forecast is being written.</p>'; return; }
  $('#ledgerBox').innerHTML = FI.map(f => {
    const g = LG.filter(x => x.date === f.date && x.source === 'live');
    const big = g.filter(x => Math.abs(x.pred) > .005), hits = big.filter(x => (x.pred > 0) === (x.act > 0)).length;
    const res = g.length ? `<b class="up">${hits}/${big.length}</b> directions right` : `<span class="pending">● pending the 9:30 AM bell</span>`;
    const chips = (f.top || []).map(t => `<span class="mini ${cls(t[1])}">${t[0]} ${pct(t[1], 1)}</span>`).join('');
    return `<div class="lrow"><div><b>${dayName(f.date)}</b><div class="muted small">frozen ${f.made_at.slice(11, 16)} ET · block ${f.base_block ?? '—'}</div></div><div class="chips">${chips}</div><div>${res}<div class="muted small"><a href="data/forecasts/${f.date}.json">forecast json</a></div></div></div>`;
  }).join('');
}
function flows() {
  const F = G.L.flows || {}; const mv = (F.movers || []).filter(m => m.usd != null).slice(0, 8);
  if (!mv.length) $('#flowBox').innerHTML = `<p class="muted">The agent snapshots the supply of all ${G.L.tokens_live} live tokens every hour (${F.snapshots || 1} so far). Net creations show here once a full window builds up.</p>`;
  else { const mx = Math.max(...mv.map(m => Math.abs(m.usd))); $('#flowBox').innerHTML = `<p><b>${money(F.net_usd)}</b> net ${F.net_usd >= 0 ? 'created' : 'redeemed'} since ${F.since.slice(11, 16)} ET</p>` + mv.map(m => `<div class="bar-row"><b>${m.symbol}</b><div class="bar"><i style="left:${m.usd >= 0 ? 50 : 50 - 50 * Math.abs(m.usd) / mx}%;width:${50 * Math.abs(m.usd) / mx}%;background:${m.usd >= 0 ? '#22c55e' : '#f43f5e'}"></i></div><span class="mono ${cls(m.usd)}">${money(m.usd)}</span></div>`).join(''); }
  const nv = G.rows.filter(r => r.nav_premium != null).sort((a, b) => b.vol24 - a.vol24).slice(0, 9);
  const mx = Math.max(.002, ...nv.map(r => Math.abs(r.nav_premium)));
  $('#navBox').innerHTML = nv.map(r => `<div class="bar-row"><b>${r.ticker}</b><div class="bar"><i style="left:${r.nav_premium >= 0 ? 50 : 50 - 50 * Math.abs(r.nav_premium) / mx}%;width:${50 * Math.abs(r.nav_premium) / mx}%;background:${r.nav_premium >= 0 ? '#22d3ee' : '#fbbf24'}"></i></div><span class="mono">${pct(r.nav_premium)}</span></div>`).join('');
}
function brief() {
  const b = G.BR; if (!b) return; $('#briefTime').textContent = 'written ' + b.generated_at.slice(0, 16).replace('T', ' ') + ' ET';
  $('#briefBox').innerHTML = b.lines.map(l => `<p>${l}</p>`).join('');
  $('#listenBtn').onclick = () => {
    const btn = $('#listenBtn'); if (speechSynthesis.speaking) { speechSynthesis.cancel(); btn.classList.remove('playing'); btn.textContent = '▶ Hear the brief'; return; }
    const u = new SpeechSynthesisUtterance(b.lines.join(' ').replace(/−/g, 'minus ').replace(/\+/g, 'plus ')); u.rate = 1.02;
    u.onend = () => { btn.classList.remove('playing'); btn.textContent = '▶ Hear the brief'; }; speechSynthesis.speak(u); btn.classList.add('playing'); btn.textContent = '■ Stop';
  };
}

async function liveBlock() {
  try { const r = await fetch('https://mainnet.base.org', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'eth_blockNumber', params: [] }) }); const d = await r.json(); $('#block').textContent = '#' + parseInt(d.result, 16).toLocaleString(); }
  catch (e) { if (G.L.base_block) $('#block').textContent = '#' + G.L.base_block.toLocaleString(); }
}
async function livePrices() {
  if (G.L.phase === 'open') return;
  try {
    const addrs = G.rows.map(r => r.address);
    for (let i = 0; i < addrs.length; i += 30) {
      const d = await (await fetch('https://api.geckoterminal.com/api/v2/networks/base/tokens/multi/' + addrs.slice(i, i + 30).join(','))).json();
      for (const t of d.data || []) {
        const r = G.rows.find(x => x.address.toLowerCase() === t.attributes.address.toLowerCase()); const p = +t.attributes.price_usd;
        if (!r || !p || !r.dex_close || Math.abs(p / r.dex_price - 1) > 0.2) continue;
        const old = r.implied_gap; r.dex_price = p; r.implied_gap = p / r.dex_close - 1; if (r.last_close) r.implied_open = r.last_close * (1 + r.implied_gap);
        const el = document.querySelector(`.tile[data-sym="${r.symbol}"]`);
        if (el && Math.abs(r.implied_gap - old) > 1e-5) { const g = el.querySelector('[data-gap]'); g.className = 'gap ' + cls(r.implied_gap); g.innerHTML = pct(r.implied_gap) + '<small>implied gap · live</small>'; el.querySelector('[data-open]').textContent = px(r.implied_open); el.classList.remove('flash-up', 'flash-dn'); void el.offsetWidth; el.classList.add(r.implied_gap > old ? 'flash-up' : 'flash-dn'); }
      }
    }
    const mm = marketMove(); const big = $('#hcBig'); big.textContent = pct(mm); big.className = 'hc-big ' + cls(mm); tape();
    $('#boardNote').textContent = `Live from Base · prices refreshed ${new Date().toLocaleTimeString('en-US', { ...ET, hour: 'numeric', minute: '2-digit', second: '2-digit' })} ET · agent run ${G.L.generated_at.slice(11, 16)} ET`;
  } catch (e) { /* keep the agent snapshot */ }
}
boot().catch(e => { $('#phaseText').textContent = 'Could not load data'; console.error(e); });
/* smooth scroll helper (also used by the demo recorder): G.scrollTo('#proof', 900) */
G.scrollTo = (sel, ms = 900, off = 96) => new Promise(res => {
  const y1 = sel === 0 ? 0 : document.querySelector(sel).getBoundingClientRect().top + scrollY - off, y0 = scrollY, t0 = performance.now();
  const e = k => k < .5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2;
  const f = t => { const k = Math.min(1, (t - t0) / ms); scrollTo(0, y0 + (y1 - y0) * e(k)); k < 1 ? requestAnimationFrame(f) : res(); }; requestAnimationFrame(f);
});
if (location.search.includes('video')) document.documentElement.classList.add('video');
