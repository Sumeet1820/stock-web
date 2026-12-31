/* ══════════════════════════════════════════════
   Stock Analyzer Pro — Frontend JavaScript
   Handles all UI, API calls, rendering
══════════════════════════════════════════════ */

// ── State ──────────────────────────────────────
let currentData   = null;
let currentSym    = null;
let currentUrl    = null;
let currentPriceChart = null;
let searchTimer   = null;
let rpIndicesLoaded = false;
let ipoAllData    = [];
let activeHome = 'broad';
let homeVersion = 0;
let tileView = false;

// ── User ID — identifies this user across devices ──
let _userId = localStorage.getItem('user_id_v1') || '';

function getUserId() { return _userId; }

function setUserId(id) {
  _userId = id.trim();
  localStorage.setItem('user_id_v1', _userId);
}

// Add user ID to all fetch calls automatically
const _origFetch = window.fetch;
window.fetch = function(url, opts = {}) {
  const uid = getUserId();
  if (uid && typeof url === 'string' && url.startsWith('/api/')) {
    opts.headers = { ...(opts.headers || {}), 'X-User-ID': uid };
  }
  return _origFetch(url, opts);
};

// ── Init ───────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
  // Check login status first
  setupAuth((homeTab = 'broad') => {
    updateClock();
    setInterval(updateClock, 60000);
    loadIndices();
    migrateServerDataToLocal().then(() => refreshOpenTrades());
    switchHomeTab(homeTab);
    try { loadRpIndices(); } catch(e) { console.error('loadRpIndices error:', e); }
  });
});

// ── Auth Setup ─────────────────────────────────
async function setupAuth(callback) {
  try {
    const res  = await fetch('/api/me');
    const data = await res.json();
    if (data.logged_in) {
      setUserId(data.email);
      showUserBadge(data.name, data.email);

      // Restore last visited page/tab/stock from URL hash
      const hash = window.location.hash.replace('#', '');
      const validPages = ['home','market','screener','watchlist','etf','ipo','intraday'];
      const homeTabs   = ['tradelog','broad','sectoral','thematic','strategy'];
      const marketTabs   = ['gainers','losers','volume','active','52high','52low'];
      const etfTabs      = ['list','screener','rsi','scanner'];
      const scrTabs      = ['myScreens','explore','chartink'];
      const scrMyTabs    = ['swing','positional','longterm'];
      const intradayTabs = ['signals','optionchain','pcr','alerts'];

      if (hash.startsWith('stock-sym-')) {
        const sym = decodeURIComponent(hash.replace('stock-sym-', ''));
        callback();
        setTimeout(() => loadStockBySymbol(sym), 100);
        return;
      } else if (hash.startsWith('stock-url-')) {
        const url = decodeURIComponent(hash.replace('stock-url-', ''));
        callback();
        setTimeout(() => loadStockByUrl(url, ''), 100);
        return;
      } else if (hash.startsWith('home-')) {
        const tab = hash.replace('home-', '');
        if (homeTabs.includes(tab)) {
          callback(tab);
          return;
        }
      } else if (hash.startsWith('market-')) {
        const tab = hash.replace('market-', '');
        if (marketTabs.includes(tab)) {
          callback();
          setTimeout(() => { showPageOnly('market'); loadMarket(tab); }, 50);
          return;
        }
      } else if (hash.startsWith('etf-')) {
        const tab = hash.replace('etf-', '');
        if (etfTabs.includes(tab)) {
          callback();
          setTimeout(() => { showPageOnly('etf'); loadEtf(tab); }, 50);
          return;
        }
      } else if (hash.startsWith('screener-my-')) {
        const myTab = hash.replace('screener-my-', '');
        if (scrMyTabs.includes(myTab)) {
          callback();
          setTimeout(() => { showPageOnly('screener'); switchScreenerTab('myScreens'); loadMyScreen(myTab); }, 50);
          return;
        }
      } else if (hash.startsWith('screener-')) {
        const tab = hash.replace('screener-', '');
        if (scrTabs.includes(tab)) {
          callback();
          setTimeout(() => { showPageOnly('screener'); switchScreenerTab(tab); }, 50);
          return;
        }
      } else if (hash === 'ipo') {
        callback();
        setTimeout(() => showPage('ipo'), 50);
        return;
      } else if (hash.startsWith('intraday-')) {
        const tab = hash.replace('intraday-', '');
        if (intradayTabs.includes(tab)) {
          callback();
          setTimeout(() => { showPageOnly('intraday'); switchIntradayTab(tab); }, 50);
          return;
        }
      } else if (hash && validPages.includes(hash) && hash !== 'home') {
        callback();
        setTimeout(() => showPage(hash), 50);
        return;
      }

      callback();
    } else {
      window.location.href = '/login';
    }
  } catch(e) {
    callback();
  }
}

function setupUserId(callback) { callback(); } // kept for compat

function showUserBadge(name, email) {
  const topbar = document.querySelector('.topbar-right');
  if (!topbar) return;
  let badge = document.getElementById('user-badge');
  if (!badge) {
    badge = document.createElement('div');
    badge.id = 'user-badge';
    badge.style.cssText = 'display:flex;align-items:center;gap:8px;margin-right:8px';
    topbar.insertBefore(badge, topbar.firstChild);
  }
  badge.innerHTML = `
    <span style="font-size:12px;color:#8B92B8;padding:4px 8px;border-radius:4px;border:1px solid #1C2240">
      👤 ${escHTML(name || email || 'User')}
    </span>
    <a href="/logout" style="font-size:11px;color:#FF3D5C;text-decoration:none;padding:4px 8px;border:1px solid rgba(255,61,92,0.3);border-radius:4px"
       onclick="return confirm('Logout karna chahte ho?')">
      Logout
    </a>`;
}

// ── One-time migration from server → localStorage ──
async function migrateServerDataToLocal() {
  // Load fresh data from server on every startup (for cross-device sync)
  await loadFromServer();
}

// ── Clock ──────────────────────────────────────
function updateClock() {
  const now = new Date();
  const ist = new Date(now.toLocaleString('en-US', {timeZone: 'Asia/Kolkata'}));
  const h = ist.getHours(), m = ist.getMinutes();
  const timeStr = `${h.toString().padStart(2,'0')}:${m.toString().padStart(2,'0')} IST`;
  document.getElementById('market-clock').textContent = `🕐 ${timeStr}`;

  const isWeekday = ist.getDay() > 0 && ist.getDay() < 6;
  const isOpen    = isWeekday && (h > 9 || (h === 9 && m >= 15)) && (h < 15 || (h === 15 && m < 30));
  const badge     = document.getElementById('market-status');
  if (badge) {
    badge.textContent = isOpen ? '● Regular hours' : 'Outside regular hours';
    badge.style.color = isOpen ? 'var(--green)' : 'var(--red)';
    badge.style.background = isOpen ? 'rgba(0,230,168,0.1)' : 'rgba(255,61,92,0.1)';
  }
}

// ── Page Navigation ────────────────────────────
function showPage(page) {
  document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.nav-btn').forEach(b => b.classList.remove('active'));
  document.getElementById('page-' + page).classList.add('active');
  document.getElementById('nav-' + page).classList.add('active');

  history.replaceState(null, '', '#' + page);
  sessionStorage.setItem('prev_hash', page);

  if (window.innerWidth <= 900) {
    document.getElementById('sidebar').classList.remove('open');
    const ov = document.getElementById('sidebar-overlay');
    if (ov) ov.classList.remove('show');
  }

  if (page === 'home')      switchHomeTab(activeHome);
  if (page === 'market')    loadMarket('gainers');
  if (page === 'screener')  initScreenerPage();
  if (page === 'watchlist') loadWatchlist();
  if (page === 'etf')       loadEtf('list');
  if (page === 'ipo')       loadIpo();
  if (page === 'intraday')  initIntradayPage();
}

// showPageOnly — sirf page switch karo, content load mat karo (restore ke liye)
function showPageOnly(page) {
  document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.nav-btn').forEach(b => b.classList.remove('active'));
  document.getElementById('page-' + page).classList.add('active');
  document.getElementById('nav-' + page).classList.add('active');
  if (window.innerWidth <= 900) {
    document.getElementById('sidebar').classList.remove('open');
    const ov = document.getElementById('sidebar-overlay');
    if (ov) ov.classList.remove('show');
  }
}

function switchHomeTab(tab) {
  activeHome = tab;
  ++homeVersion;
  document.querySelectorAll('#home-tabs .atab').forEach(b => {
    const selected = b.dataset.tab === tab;
    b.classList.toggle('active', selected);
    b.setAttribute('aria-pressed', String(selected));
  });
  history.replaceState(null, '', '#home-' + tab);
  sessionStorage.setItem('prev_hash', 'home-' + tab); // for closeAnalysis restore

  if (tab === 'tradelog') renderTradeLog();
  else loadHeatmap(tab);
}

function toggleSidebar() {
  const sidebar = document.getElementById('sidebar');
  sidebar.classList.toggle('open');
  // Show/hide overlay
  let overlay = document.getElementById('sidebar-overlay');
  if (!overlay) {
    overlay = document.createElement('div');
    overlay.id = 'sidebar-overlay';
    overlay.className = 'sidebar-overlay';
    overlay.onclick = () => {
      sidebar.classList.remove('open');
      overlay.classList.remove('show');
    };
    document.body.appendChild(overlay);
  }
  overlay.classList.toggle('show', sidebar.classList.contains('open'));
}

// ── Indices Strip ──────────────────────────────
async function loadIndices() {
  try {
    // Use /api/indices which returns proper index data with categories
    const rows = await indicesSnapshot();
    const strip = document.getElementById('indices-strip');
    if (!rows || rows.error || !rows.length) {
      strip.innerHTML = '<div class="loading-strip">⚠️ Indices unavailable</div>';
      return;
    }

    // Show key indices in strip
    const mainNames = ['NIFTY 50','NIFTY BANK','NIFTY IT','NIFTY MIDCAP 100','NIFTY NEXT 50','INDIA VIX','NIFTY FMCG','NIFTY AUTO'];
    let display = rows.filter(r => mainNames.includes(r.name));
    if (display.length < 3) display = rows.filter(r => r.cat === 'broad');
    if (display.length < 3) display = rows;
    display = display.slice(0, 8);

    strip.innerHTML = display.map(r => {
      const c = changeNumber(r);
      return `<button class="index-card" data-index="${escHTML(r.name)}">
        <span class="idx-name">${escHTML(r.name)}</span>
        <strong class="idx-val">${r.last ? fmtNum(r.last) : '—'}</strong>
        <span class="idx-chg ${c>0?'rise':c<0?'fall':''}">${c === null ? '—' : (c>0?'+':'')+c.toFixed(2)+'%'}</span>
      </button>`;
    }).join('');
    strip.querySelectorAll('button').forEach(b => b.onclick = () => loadIndexStocksFromRp(b.dataset.index));
    document.getElementById('snapshot-time').textContent = 'Fetched ' +
      new Date().toLocaleTimeString('en-GB',{timeZone:'Asia/Kolkata', hour:'2-digit',minute:'2-digit'}) + ' IST';
  } catch(e) {
    document.getElementById('snapshot-time').textContent = 'Unavailable';
    document.getElementById('indices-strip').innerHTML = '<div class="loading-strip">⚠️ Index data load nahi hua</div>';
  }
}

// ── Search ─────────────────────────────────────
function onSearchInput() {
  clearTimeout(searchTimer);
  const q = document.getElementById('search-input').value.trim();
  if (q.length < 2) { closeDropdown(); return; }
  // Pass query as-is — backend handles case-insensitive search
  searchTimer = setTimeout(() => fetchSuggestions(q), 300);
}

async function fetchSuggestions(q) {
  try {
    const res = await fetch(`/api/search?q=${encodeURIComponent(q)}`);
    const data = await res.json();
    showDropdown(Array.isArray(data) ? data : []);
  } catch { closeDropdown(); }
}

function showDropdown(results) {
  const dd = document.getElementById('search-dropdown');
  if (!results || !results.length) { closeDropdown(); return; }
  dd.innerHTML = results.map(r => {
    let sym = r.symbol || '';
    if (!sym && r.url) {
      const m = r.url.match(/\/company\/([^/]+)\//i);
      if (m) sym = m[1].toUpperCase();
    }
    if (!sym) sym = (r.name || '').split(' ')[0].toUpperCase();
    const displayName = r.name && r.name !== sym ? r.name : '';
    const fnoBadge = r.is_fno ? `<span style="font-size:10px;background:rgba(0,230,168,0.15);color:var(--green);border:1px solid var(--green);border-radius:3px;padding:1px 5px;margin-left:4px">F&O</span>` : '';
    // For local FNO results, load by symbol directly (no screener URL needed)
    const onclick = r._local
      ? `loadStockBySymbol('${escHTML(sym)}')`
      : `loadFromSearch('${escHTML(r.url)}','${escHTML(r.name || sym)}')`;
    return `<div class="dd-item" onclick="${onclick}">
      <span class="sym">${escHTML(sym)}${fnoBadge}</span>
      <span class="name">${escHTML(displayName)}</span>
    </div>`;
  }).join('');
  dd.classList.add('open');
}

function closeDropdown() {
  document.getElementById('search-dropdown').classList.remove('open');
}

function onSearchKey(e) {
  if (e.key === 'Enter') {
    const q = document.getElementById('search-input').value.trim().toUpperCase();
    if (q) { closeDropdown(); loadStockBySymbol(q); }
  }
  if (e.key === 'Escape') closeDropdown();
}

function loadFromSearch(url, name) {
  closeDropdown();
  document.getElementById('search-input').value = '';
  // If it's a relative /company/SYM/ URL, load by symbol directly
  if (url && url.startsWith('/company/')) {
    const m = url.match(/\/company\/([^/]+)\//i);
    if (m) { loadStockBySymbol(m[1].toUpperCase()); return; }
  }
  loadStockByUrl(url, name);
}

// ── Quick Load ─────────────────────────────────
function quickLoad(sym) {
  loadStockBySymbol(sym);
}

// ── Load Stock by Symbol ───────────────────────
async function loadStockBySymbol(sym) {
  openAnalysisPanel(sym);
  currentSym = sym.toUpperCase();
  currentUrl = null;
  // Save in hash so refresh restores this stock
  history.replaceState(null, '', '#stock-sym-' + encodeURIComponent(currentSym));
  try {
    const res = await fetch(`/api/analyze?sym=${encodeURIComponent(sym)}`);
    const data = await res.json();
    if (data.error) { showPanelError(data.error); return; }
    currentData = data;
    renderAnalysis(data);
  } catch(e) {
    showPanelError('Network error: ' + e.message);
  }
}

async function loadStockByUrl(url, name) {
  openAnalysisPanel(name);
  currentUrl = url;
  // Save in hash so refresh restores this stock
  history.replaceState(null, '', '#stock-url-' + encodeURIComponent(url));
  try {
    const res = await fetch(`/api/analyze?url=${encodeURIComponent(url)}`);
    const data = await res.json();
    if (data.error) { showPanelError(data.error); return; }
    currentData = data;
    currentSym  = data.nse_symbol || '';
    renderAnalysis(data);
  } catch(e) {
    showPanelError('Network error: ' + e.message);
  }
}

// ── Analysis Panel ────────────────────────────
// (defined later with full rpanel support)

function showPanelError(msg) {
  document.getElementById('panel-body').innerHTML = `
    <div class="loading-full" style="color:var(--red)">
      <div style="font-size:40px">❌</div>
      <div>${escHTML(msg)}</div>
    </div>`;
}

// ── Render Full Analysis ───────────────────────
function renderAnalysis(data) {
  const sym  = data.nse_symbol || '';
  const name = data.name || sym;
  const nse  = data.nse || {};

  document.getElementById('panel-title').textContent = `${name} (${sym})`;

  // Watchlist button
  const wlBtn = document.getElementById('wl-btn');
  if (wlBtn) checkWatchlistStatus(sym, wlBtn);

  // Consolidated button
  const consBtn = document.getElementById('cons-btn');
  if (consBtn) {
    consBtn.textContent = data.is_consolidated ? '✅ Consolidated' : '⚠️ Standalone';
    consBtn.style.background = data.is_consolidated ? 'rgba(0,230,168,0.1)' : 'rgba(255,149,0,0.1)';
    consBtn.style.borderColor = data.is_consolidated ? 'var(--green)' : 'var(--orange)';
    consBtn.style.color = data.is_consolidated ? 'var(--green)' : 'var(--orange)';
  }

  // Load news in right panel
  if (sym) loadRpNews(sym, name);

  let html = '';

  // ── Company Header
  const sector   = data.sector   || '';
  const industry = data.industry || '';
  html += `<div class="company-header">
    <div>
      <div class="company-name">${escHTML(name)}</div>
      <div class="company-meta">
        ${data.is_consolidated ? `<span class="badge badge-cons">✅ Consolidated</span>` : `<span class="badge badge-standalone">⚠️ Standalone</span>`}
        ${sym ? `<span class="badge" style="background:#1C2240;color:var(--accent)">NSE: ${escHTML(sym)}</span>` : ''}
        ${sector ? `<span class="badge badge-sector" title="Click to see sector on Screener.in"
            style="cursor:pointer"
            onclick="window.open('https://www.screener.in/screens/?query=Sector+%3D+${encodeURIComponent(sector)}','_blank')">
            🏭 ${escHTML(sector)}
          </span>` : ''}
        ${industry && industry !== sector ? `<span class="badge" style="background:#1A2A1A;color:#00CC88;cursor:pointer"
            title="Click to see industry on Screener.in"
            onclick="window.open('https://www.screener.in/screens/?query=Industry+%3D+${encodeURIComponent(industry)}','_blank')">
            🔧 ${escHTML(industry)}
          </span>` : ''}
      </div>
    </div>
  </div>`;

  // ── NSE Live
  if (nse && nse.ltp) {
    const chgPct = parseFloat(nse.change_pct) || 0;
    const chgCol = chgPct >= 0 ? 'var(--green)' : 'var(--red)';
    const delPct = nse.delivery_pct;
    const delCol = delPct >= 50 ? 'var(--green)' : delPct >= 35 ? 'var(--yellow)' : 'var(--red)';

    const liveItems = [
      ['LTP',          nse.ltp ? `₹${fmtNum(nse.ltp)}` : 'N/A',          chgCol],
      ['Change',       nse.change_pct !== undefined ? `${chgPct >= 0 ? '+' : ''}${chgPct.toFixed(2)}%` : 'N/A', chgCol],
      ['VWAP',         nse.vwap ? `₹${fmtNum(nse.vwap)}` : 'N/A',        'var(--yellow)'],
      ['Day High',     nse.high ? `₹${fmtNum(nse.high)}` : 'N/A',        'var(--yellow)'],
      ['Day Low',      nse.low ? `₹${fmtNum(nse.low)}` : 'N/A',          'var(--yellow)'],
      ['Delivery%',    delPct ? `${parseFloat(delPct).toFixed(1)}%` : 'N/A', delCol],
      ['52W High',     nse.week52_high ? `₹${fmtNum(nse.week52_high)}` : 'N/A', 'var(--green)'],
      ['52W Low',      nse.week52_low  ? `₹${fmtNum(nse.week52_low)}`  : 'N/A', 'var(--red)'],
      ['Upper Circuit',nse.upper_circuit ? `₹${fmtNum(nse.upper_circuit)}` : 'N/A', 'var(--green)'],
      ['Lower Circuit',nse.lower_circuit ? `₹${fmtNum(nse.lower_circuit)}` : 'N/A', 'var(--red)'],
    ];

    html += `<div class="live-strip">
      <div class="live-strip-title">📡 NSE LIVE</div>
      <div class="live-grid">
        ${liveItems.map(([l,v,c]) => `<div class="live-cell">
          <div class="lc-label">${l}</div>
          <div class="lc-val" style="color:${c}">${v}</div>
        </div>`).join('')}
      </div>
    </div>`;

    if (delPct && parseFloat(delPct) >= 60 && Math.abs(chgPct) >= 2) {
      html += `<div style="background:#1A0A00;border-radius:8px;padding:10px 16px;margin-bottom:12px;color:var(--orange);font-size:13px;font-weight:600">
        🔥 Operator/Institutional Activity — Delivery ${parseFloat(delPct).toFixed(0)}% + Move ${chgPct >= 0 ? '+' : ''}${chgPct.toFixed(1)}% → Strong confirmation!
      </div>`;
    }
  }

  // ── Returns Row
  const ret = data.returns || {};
  const retKeys = ['1D','1W','1M','YTD','1Y','3Y','5Y','MAX'];
  if (retKeys.some(k => ret[k] !== null && ret[k] !== undefined)) {
    html += `<div class="returns-strip">
      <div class="returns-strip-title">📈 Returns</div>
      <div class="returns-grid">
        ${retKeys.map(k => {
          const v = ret[k];
          const col = v === null || v === undefined ? 'var(--subtext)' : v >= 0 ? 'var(--green)' : 'var(--red)';
          const txt = v === null || v === undefined ? '—' : `${v >= 0 ? '+' : ''}${v.toFixed(1)}%`;
          return `<div class="ret-cell">
            <div class="ret-label">${k}</div>
            <div class="ret-val" style="color:${col}">${txt}</div>
          </div>`;
        }).join('')}
      </div>
    </div>`;
  }

  // ── Key Metrics
  const metrics = [
    ['Mkt Cap',    data.market_cap,      'Cr'],
    ['Price',      data.current_price,   '₹'],
    ['P/E',        data.pe,              ''],
    ['ROE',        data.roe,             '%'],
    ['ROCE',       data.roce,            '%'],
    ['D/E',        data.debt_to_equity,  ''],
    ['Int. Cover', data.interest_coverage,'x'],
    ['Promoter',   data.promoter_holding,'%'],
    ['Pledged',    data.pledged,         '%'],
    ['FII',        data.fii_holding,     '%'],
    ['DII',        data.dii_holding,     '%'],
  ];

  html += `<div class="metrics-grid">
    ${metrics.map(([l,v,u]) => {
      let vs = 'N/A', col = 'var(--subtext)';
      if (v !== null && v !== undefined) {
        const fv = parseFloat(v);
        col = 'var(--accent)';
        if (u === 'Cr')  vs = `${fmtNum(fv)}Cr`;
        else if (u === '₹') vs = `₹${fmtNum(fv)}`;
        else if (u === 'x') vs = `${fv.toFixed(1)}x`;
        else if (u === '%') vs = `${fv.toFixed(1)}%`;
        else vs = fv.toFixed(2);
        if (l === 'Pledged') col = fv > 20 ? 'var(--red)' : fv > 10 ? 'var(--yellow)' : 'var(--green)';
        if (l === 'ROE' || l === 'ROCE') col = fv >= 15 ? 'var(--green)' : fv >= 8 ? 'var(--yellow)' : 'var(--red)';
        if (l === 'D/E') col = fv < 0.5 ? 'var(--green)' : fv < 1 ? 'var(--yellow)' : 'var(--red)';
      }
      return `<div class="metric-card"><div class="mc-label">${l}</div><div class="mc-val" style="color:${col}">${vs}</div></div>`;
    }).join('')}
  </div>`;

  // ── Analysis Tabs
  html += `<div class="analysis-tabs">
    <button class="atab active" onclick="switchAtab('swing',this)">🔵 Swing</button>
    <button class="atab" onclick="switchAtab('positional',this)">🟡 Positional</button>
    <button class="atab" onclick="switchAtab('longterm',this)">🟢 Long Term</button>
    <button class="atab" onclick="switchAtab('technical',this)">📊 Technical</button>
    <button class="atab" onclick="switchAtab('notes',this)">📝 Notes</button>
  </div>
  <div id="atab-content"></div>`;

  document.getElementById('panel-body').innerHTML = html;
  renderChecklist(data, 'swing');
}

// ── Tab Switcher ───────────────────────────────
function switchAtab(tab, btn) {
  document.querySelectorAll('#panel-body .atab').forEach(b => b.classList.remove('active'));
  if (btn) btn.classList.add('active');

  if (tab === 'technical') {
    renderTechnical('day');   // default: Day timeframe
  } else if (tab === 'notes') {
    renderNotes();
  } else {
    renderChecklist(currentData, tab);
  }
}

// ── Checklist Render ───────────────────────────
function renderChecklist(data, tab) {
  const chk = data.checklist?.[tab];
  if (!chk) { document.getElementById('atab-content').innerHTML = '<div class="loading-box">⚠️ Data nahi mila</div>'; return; }

  const score = chk.score;
  const col = score >= 70 ? 'var(--green)' : score >= 50 ? 'var(--yellow)' : 'var(--red)';

  let html = `<div class="score-bar-wrap">
    <div class="score-num" style="color:${col}">${score}%</div>
    <div>
      <div style="font-weight:700;margin-bottom:6px">${chk.passed}/${chk.total} criteria pass</div>
      <div class="score-bar-bg"><div class="score-bar-fill" style="width:${score}%;background:${col}"></div></div>
    </div>
  </div>
  <div class="checklist-wrap">`;

  html += chk.items.map(item => {
    const cls = item.status === 'pass' ? 'chk-pass' :
                item.status === 'fail' ? 'chk-fail' :
                item.status === 'manual' ? 'chk-manual' : 'chk-nodata';
    return `<div class="chk-item ${cls}">
      <span class="chk-icon">${item.icon}</span>
      <span class="chk-name">${escHTML(item.name)}</span>
      <span class="chk-cond">${escHTML(item.condition)}</span>
      <span class="chk-val" style="color:${item.status === 'pass' ? 'var(--green)' : item.status === 'fail' ? 'var(--red)' : 'var(--subtext)'}">
        ${item.value !== null ? item.value : '–'}
      </span>
    </div>`;
  }).join('');

  html += '</div>';
  document.getElementById('atab-content').innerHTML = html;
}

// ── Technical Render ───────────────────────────
async function renderTechnical(mode) {
  // mode: 'day' | 'week' | 'month'
  if (!mode) mode = 'day';

  const modeConfig = {
    day:   { label: '📅 Daily (1 Year)',    backendMode: 'swing',      desc: 'Daily candles — 1 saal' },
    week:  { label: '📆 Weekly (2 Years)',  backendMode: 'positional', desc: 'Weekly candles — 2 saal' },
    month: { label: '🗓️ Monthly (5 Years)', backendMode: 'longterm',   desc: 'Monthly candles — 5 saal' },
  };
  const cfg = modeConfig[mode] || modeConfig.day;

  const sym = currentSym || (currentData && currentData.nse_symbol);
  if (!sym) {
    document.getElementById('atab-content').innerHTML = '<div class="loading-box">⚠️ Symbol nahi mila</div>';
    return;
  }

  const tfBtns = `
    <div style="display:flex;gap:8px;margin-bottom:14px;flex-wrap:wrap;align-items:center">
      <span style="font-size:12px;color:var(--subtext);margin-right:4px">Timeframe:</span>
      <button class="id-tf-btn${mode==='day'?' active':''}" onclick="renderTechnical('day')" style="padding:5px 14px;font-size:13px">📅 Day</button>
      <button class="id-tf-btn${mode==='week'?' active':''}" onclick="renderTechnical('week')" style="padding:5px 14px;font-size:13px">📆 Week</button>
      <button class="id-tf-btn${mode==='month'?' active':''}" onclick="renderTechnical('month')" style="padding:5px 14px;font-size:13px">🗓️ Month</button>
      <span style="font-size:11px;color:var(--subtext);margin-left:8px">${cfg.desc}</span>
    </div>`;

  document.getElementById('atab-content').innerHTML = tfBtns + `
    <div class="loading-full" style="min-height:120px">
      <div class="spinner"></div>
      <div>Technical analysis — ${cfg.label}</div>
    </div>`;

  try {
    const fd = currentData ? {
      pe:              currentData.pe,
      roe:             currentData.roe,
      roce:            currentData.roce,
      price_to_book:   currentData.price_to_book,
      profit_growth_3y:currentData.profit_growth_3y,
      net_profit:      currentData.net_profit,
      debt_to_equity:  currentData.debt_to_equity,
      promoter_holding:currentData.promoter_holding,
    } : {};
    const params = new URLSearchParams({ mode: cfg.backendMode });
    if (Object.keys(fd).length) params.set('fdata', JSON.stringify(fd));
    const res = await fetch(`/api/technical/${encodeURIComponent(sym)}?${params}`);
    const r   = await res.json();

    if (r.error) {
      document.getElementById('atab-content').innerHTML = tfBtns +
        `<div class="loading-box" style="color:var(--red)">❌ ${escHTML(r.error)}</div>`;
      return;
    }

    const vColors = {
      strong_buy: {bg:'#0A2A18', col:'var(--green)'},
      buy:        {bg:'#082015', col:'#00CC88'},
      wait:       {bg:'#1E1800', col:'var(--yellow)'},
      avoid:      {bg:'#200810', col:'var(--red)'},
    };
    const vc = vColors[r.verdict_type] || vColors.wait;
    const scCol = r.score >= 70 ? 'var(--green)' : r.score >= 50 ? 'var(--yellow)' : 'var(--red)';

    let html = tfBtns + `
    <div class="verdict-box" style="background:${vc.bg}">
      <div>
        <div class="verdict-text" style="color:${vc.col}">${escHTML(r.verdict)}</div>
        <div class="verdict-reason">Technical Score: ${r.score}/100</div>
        ${r.verdict_reason ? `<div class="verdict-reason" style="margin-top:4px;font-size:11px;line-height:1.4">${escHTML(r.verdict_reason)}</div>` : ''}
        ${r.price_note ? `<div class="verdict-reason" style="margin-top:3px;font-size:10px;opacity:.7">${escHTML(r.price_note)}</div>` : ''}
      </div>
    </div>`;

    html += `<div class="score-bar-wrap">
      <div class="score-num" style="color:${scCol}">${r.score}</div>
      <div style="flex:1">
        <div style="font-weight:700;margin-bottom:6px">Technical Score /100</div>
        <div class="score-bar-bg"><div class="score-bar-fill" style="width:${r.score}%;background:${scCol}"></div></div>
      </div>
    </div>`;

    // Key indicators
    html += `<div class="tech-grid">
      <div class="tech-card">
        <div class="tc-label">RSI (14)</div>
        <div class="tc-val" style="color:${r.rsi > 70 ? 'var(--red)' : r.rsi < 30 ? 'var(--green)' : 'var(--yellow)'}">${r.rsi}</div>
        <div class="tc-sub">${r.rsi > 70 ? 'Overbought' : r.rsi < 30 ? 'Oversold' : 'Normal Zone'}</div>
      </div>
      <div class="tech-card">
        <div class="tc-label">MACD</div>
        <div class="tc-val" style="color:${r.macd_cross === 'Bullish' ? 'var(--green)' : 'var(--red)'}">${r.macd}</div>
        <div class="tc-sub">Signal: ${r.signal} • ${r.macd_cross}</div>
      </div>
      <div class="tech-card">
        <div class="tc-label">EMA 20</div>
        <div class="tc-val" style="color:var(--accent)">₹${r.ema20}</div>
        <div class="tc-sub">Price ${r.cur > r.ema20 ? '▲ above' : '▼ below'} EMA20</div>
      </div>
      <div class="tech-card">
        <div class="tc-label">EMA 50</div>
        <div class="tc-val" style="color:var(--accent)">₹${r.ema50}</div>
        <div class="tc-sub">${r.ema_align ? '✅ EMA Aligned' : '⚠️ Not aligned'}</div>
      </div>
      ${r.ema200 ? `<div class="tech-card">
        <div class="tc-label">EMA 200</div>
        <div class="tc-val" style="color:var(--accent)">₹${r.ema200}</div>
        <div class="tc-sub">Long-term trend</div>
      </div>` : ''}
      <div class="tech-card">
        <div class="tc-label">Bollinger %B</div>
        <div class="tc-val" style="color:${r.bb_pct > 70 ? 'var(--orange)' : 'var(--accent)'}">${r.bb_pct}%</div>
        <div class="tc-sub">Upper: ₹${r.bb_upper} / Lower: ₹${r.bb_lower}</div>
      </div>
      <div class="tech-card">
        <div class="tc-label">ATR (14)</div>
        <div class="tc-val" style="color:var(--yellow)">₹${r.atr}</div>
        <div class="tc-sub">Volatility: ${r.atr_pct}%</div>
      </div>
      <div class="tech-card">
        <div class="tc-label">Volume</div>
        <div class="tc-val" style="color:${r.vol_surge ? 'var(--green)' : 'var(--subtext)'}">${r.vol_ratio}x</div>
        <div class="tc-sub">${r.vol_surge ? '🔥 Volume Surge!' : (r.vol_ratio < 0.7 ? 'Low volume' : 'Normal volume')}${r.vol_partial ? ' (adhoora period, prorated)' : ''}</div>
      </div>
    </div>`;

    // Support / Resistance
    html += `<div class="section-hdr">📍 Support & Resistance</div>
    <div class="sr-grid">
      <div class="sr-card"><div class="sr-label">R2</div><div class="sr-val" style="color:var(--red)">₹${r.r2}</div></div>
      <div class="sr-card"><div class="sr-label">R1</div><div class="sr-val" style="color:var(--orange)">₹${r.r1}</div></div>
      <div class="sr-card"><div class="sr-label">Pivot</div><div class="sr-val" style="color:var(--yellow)">₹${r.pivot}</div></div>
      <div class="sr-card"><div class="sr-label">S1</div><div class="sr-val" style="color:var(--accent)">₹${r.s1}</div></div>
      <div class="sr-card"><div class="sr-label">S2</div><div class="sr-val" style="color:var(--green)">₹${r.s2}</div></div>
      <div class="sr-card"><div class="sr-label">52W High</div><div class="sr-val" style="color:var(--green)">₹${r.high52}</div></div>
    </div>`;

    // Target & SL
    html += `<div class="section-hdr">🎯 Trade Plan (Structure-based)</div>
    <div class="tech-grid">
      <div class="tech-card">
        <div class="tc-label">${r.entry_type === 'breakout' ? 'Breakout Entry' : 'Entry (LTP)'}</div>
        <div class="tc-val" style="color:var(--accent)">₹${r.entry}</div>
        <div class="tc-sub">${r.entry_type === 'breakout' ? '52W high ke upar close/hold par' : 'Abhi ke price par'}</div>
      </div>
      <div class="tech-card">
        <div class="tc-label">Stop Loss</div>
        <div class="tc-val" style="color:var(--red)">₹${r.sl}</div>
        <div class="tc-sub">Swing low ke neeche · risk ${r.risk_pct}%</div>
      </div>
      <div class="tech-card">
        <div class="tc-label">Target 1</div>
        <div class="tc-val" style="color:var(--green)">₹${r.tgt1}</div>
        <div class="tc-sub">Nearest resistance (ya 2R)</div>
      </div>
      <div class="tech-card">
        <div class="tc-label">Target 2</div>
        <div class="tc-val" style="color:var(--green)">₹${r.tgt2}</div>
        <div class="tc-sub">3R / aage ka target</div>
      </div>
      <div class="tech-card">
        <div class="tc-label">R:R Ratio</div>
        <div class="tc-val" style="color:${r.rr >= 1.5 ? 'var(--green)' : 'var(--yellow)'}">${r.rr}:1</div>
        <div class="tc-sub">${r.rr >= 2 ? '✅ Good R:R' : r.rr >= 1.5 ? '🟡 OK R:R' : '⚠️ Low R:R — is entry par reward kam'}${r.rr_pb ? '<br>Pullback ~₹' + r.pb_entry + ' par R:R ' + r.rr_pb + ':1' : ''}</div>
      </div>
    </div>`;

    // Bull/Bear reasons
    html += `<div class="section-hdr">📋 Analysis Reasons</div>
    <div class="reasons-wrap">
      <div class="reason-col" style="border-left:3px solid var(--green)">
        <div class="reason-col-title" style="color:var(--green)">🟢 Bullish Signals</div>
        ${r.reasons_bull.map(x => `<div class="reason-item" style="color:var(--text)">${escHTML(x)}</div>`).join('') || '<div class="reason-item" style="color:var(--subtext)">Koi bullish signal nahi</div>'}
      </div>
      <div class="reason-col" style="border-left:3px solid var(--red)">
        <div class="reason-col-title" style="color:var(--red)">🔴 Bearish Signals</div>
        ${r.reasons_bear.map(x => `<div class="reason-item" style="color:var(--text)">${escHTML(x)}</div>`).join('') || '<div class="reason-item" style="color:var(--subtext)">Koi bearish signal nahi</div>'}
      </div>
    </div>`;

    // Candlestick Patterns
    html += `<div class="section-hdr">🕯️ Candlestick Patterns</div>
    ${r.patterns.map(p => `<div class="pattern-item" style="border-left:3px solid ${p.signal === 'bullish' ? 'var(--green)' : p.signal === 'bearish' ? 'var(--red)' : 'var(--border)'}">
      <span class="pi-icon">${p.icon}</span>
      <div><div class="pi-name">${escHTML(p.name)}</div><div class="pi-desc">${escHTML(p.desc)}</div></div>
    </div>`).join('')}`;

    // Chart Patterns
    html += `<div class="section-hdr">📈 Chart Patterns</div>
    ${r.chart_patterns.map(p => `<div class="pattern-item" style="border-left:3px solid ${p.signal === 'bullish' ? 'var(--green)' : p.signal === 'bearish' ? 'var(--red)' : 'var(--border)'}">
      <span class="pi-icon">${p.icon}</span>
      <div><div class="pi-name">${escHTML(p.name)}</div><div class="pi-desc">${escHTML(p.desc)}</div></div>
    </div>`).join('')}`;

    // Valuation Meter (fundamental data from currentData)
    // fd already declared above with fundamental data
    const valType = r.val_type || 'unknown';
    const valLabel = r.val_label || 'N/A';
    const valColors = {
      cheap:         { col: 'var(--green)',  bg: 'rgba(0,230,168,0.08)'  },
      fair:          { col: 'var(--yellow)', bg: 'rgba(255,215,0,0.08)'  },
      expensive:     { col: 'var(--orange)', bg: 'rgba(255,149,0,0.08)'  },
      very_expensive:{ col: 'var(--red)',    bg: 'rgba(255,61,92,0.08)'  },
      unknown:       { col: 'var(--subtext)',bg: 'rgba(139,146,184,0.06)'},
    };
    const vc2 = valColors[valType] || valColors.unknown;

    const valMetrics = [
      { label: 'P/E Ratio',       val: fd.pe,              fmt: v => v.toFixed(1),          col: v => v < 15 ? 'var(--green)' : v < 25 ? 'var(--yellow)' : v < 40 ? 'var(--orange)' : 'var(--red)' },
      { label: 'Price/Book',      val: fd.price_to_book,   fmt: v => v.toFixed(2) + 'x',    col: v => v < 3 ? 'var(--green)' : v < 6 ? 'var(--yellow)' : 'var(--red)' },
      { label: 'ROE',             val: fd.roe,              fmt: v => v.toFixed(1) + '%',    col: v => v >= 20 ? 'var(--green)' : v >= 12 ? 'var(--yellow)' : 'var(--red)' },
      { label: 'ROCE',            val: fd.roce,             fmt: v => v.toFixed(1) + '%',    col: v => v >= 20 ? 'var(--green)' : v >= 12 ? 'var(--yellow)' : 'var(--red)' },
      { label: 'Profit Growth 3Y',val: fd.profit_growth_3y, fmt: v => v.toFixed(1) + '%',   col: v => v >= 15 ? 'var(--green)' : v >= 8 ? 'var(--yellow)' : 'var(--red)' },
    ];

    html += `<div class="section-hdr">📊 Valuation Meter</div>
    <div class="valuation-meter" style="background:${vc2.bg};border:1px solid ${vc2.col}33;border-radius:12px;padding:16px 20px;margin-bottom:14px">
      <div style="display:flex;align-items:center;gap:12px;margin-bottom:14px">
        <div style="font-size:13px;color:var(--subtext);font-weight:600">Valuation</div>
        <div style="font-size:16px;font-weight:800;color:${vc2.col}">${escHTML(valLabel)}</div>
      </div>
      <div class="val-metrics-grid" style="display:grid;grid-template-columns:repeat(auto-fill,minmax(110px,1fr));gap:10px">
        ${valMetrics.map(m => {
          const hasVal = m.val !== null && m.val !== undefined;
          const dispVal = hasVal ? m.fmt(parseFloat(m.val)) : 'N/A';
          const dispCol = hasVal ? m.col(parseFloat(m.val)) : 'var(--subtext)';
          return `<div style="background:rgba(255,255,255,0.03);border-radius:8px;padding:10px 12px;text-align:center">
            <div style="font-size:11px;color:var(--subtext);margin-bottom:4px">${m.label}</div>
            <div style="font-size:15px;font-weight:700;color:${dispCol}">${dispVal}</div>
          </div>`;
        }).join('')}
      </div>
      <div style="margin-top:10px;font-size:11px;color:var(--subtext)">⚠️ Yeh analysis sirf educational purpose ke liye hai. Investment decision apni research aur risk tolerance ke basis pe lo.</div>
    </div>`;

    // Price Chart
    if (r.price_history && r.price_history.length > 0) {
      html += `<div class="section-hdr">📉 Price Chart (${r.chart_label || '60 days'})</div>
      <div class="chart-wrap">
        <canvas id="price-chart" height="200"></canvas>
      </div>`;
    }

    document.getElementById('atab-content').innerHTML = html;

    // Draw chart
    if (r.price_history && r.price_history.length > 0) {
      const ctx = document.getElementById('price-chart').getContext('2d');
      if (currentPriceChart) currentPriceChart.destroy();
      const prices = r.price_history.map(d => d.price);
      const startP = prices[0], endP = prices[prices.length - 1];
      const lineCol = endP >= startP ? '#00E6A8' : '#FF3D5C';
      currentPriceChart = new Chart(ctx, {
        type: 'line',
        data: {
          labels: r.price_history.map(d => d.date),
          datasets: [{
            data: prices,
            borderColor: lineCol,
            borderWidth: 2,
            fill: true,
            backgroundColor: lineCol + '15',
            pointRadius: 0,
            tension: 0.3,
          }]
        },
        options: {
          responsive: true,
          plugins: { legend: { display: false } },
          scales: {
            x: { ticks: { color: '#8B92B8', maxTicksLimit: 8 }, grid: { color: '#1C2240' } },
            y: { ticks: { color: '#8B92B8', callback: v => '₹' + fmtNum(v) }, grid: { color: '#1C2240' } }
          }
        }
      });
    }

  } catch(e) {
    document.getElementById('atab-content').innerHTML = `<div class="loading-box" style="color:var(--red)">❌ ${escHTML(e.message)}</div>`;
  }
}

// ── Notes Render ───────────────────────────────
// ══════════════════════════════════════════════
// LOCAL STORAGE HELPERS — Private data (watchlist, trades, notes)
// Data server pe User ID ke saath save hota hai.
// localStorage sirf cache ke liye — fast load ke liye.
// ══════════════════════════════════════════════

function lsGet(key, def) {
  try { const v = localStorage.getItem(key); return v ? JSON.parse(v) : def; }
  catch { return def; }
}
function lsSet(key, val) {
  try { localStorage.setItem(key, JSON.stringify(val)); } catch {}
}

// Cache key includes user ID so different users on same browser get different data
function _cacheKey(k) { return `${k}_${getUserId()}`; }

// Each tab has its own base and working copy. Browser caches from older versions
// are recovery copies only; they must never override a fresh server snapshot.
const _syncFields = ['watchlist', 'trades', 'notes'];
const _emptyPortfolio = () => ({watchlist:{}, trades:{}, notes:{}});
const _copy = value => JSON.parse(JSON.stringify(value));
function _asPortfolio(value) {
  const result = _emptyPortfolio();
  for (const key of _syncFields) {
    if (value?.[key] && typeof value[key] === 'object' && !Array.isArray(value[key]))
      result[key] = _copy(value[key]);
  }
  return result;
}
function _stable(value) {
  if (Array.isArray(value)) return '[' + value.map(_stable).join(',') + ']';
  if (value !== null && typeof value === 'object')
    return '{' + Object.keys(value).sort().map(k => JSON.stringify(k)+':'+_stable(value[k])).join(',') + '}';
  return JSON.stringify(value);
}
const _same = (a,b) => _stable(a) === _stable(b);
const _entry = (collection,sym) => Object.hasOwn(collection,sym) ? collection[sym] : null;
function _changesBetween(base, working) {
  const changes = [];
  for (const collection of _syncFields) {
    const symbols = new Set([...Object.keys(base[collection]), ...Object.keys(working[collection])]);
    for (const symbol of symbols) {
      const before = _entry(base[collection],symbol), after = _entry(working[collection],symbol);
      if (!_same(before,after)) changes.push({collection,symbol,before,after});
    }
  }
  return changes;
}
function _applyChanges(base, changes) {
  const result = _copy(base);
  for (const {collection,symbol,before,after} of changes) {
    const current = _entry(result[collection],symbol);
    if (!_same(current,before) && !_same(current,after)) return null;
    if (after === null) delete result[collection][symbol];
    else Object.defineProperty(result[collection],symbol,{value:_copy(after),enumerable:true,writable:true,configurable:true});
  }
  return result;
}
let _syncBase = null, _syncDraft = _emptyPortfolio(), _syncOwner = null;
let _syncTimer = null, _syncBusy = false, _syncBlocked = false, _syncLoading = false;
let _syncLegacy = null;
const _draftKey = () => _cacheKey('portfolio_sync_draft_v2');
function _legacyPortfolio() {
  return _asPortfolio({watchlist:lsGet(_cacheKey('wl_v1'),{}), trades:lsGet(_cacheKey('trades_v1'),{}),
                       notes:lsGet(_cacheKey('notes_v1'),{})});
}
function _rememberDraft() {
  const pending = _syncBase && _changesBetween(_syncBase,_syncDraft).length;
  try {
    if (pending || _syncBlocked) sessionStorage.setItem(_draftKey(), JSON.stringify({base:_syncBase,draft:_syncDraft,blocked:_syncBlocked}));
    else sessionStorage.removeItem(_draftKey());
  } catch (_) {
    if (pending) showToast('Local draft could not be stored. Download a backup before closing.', true);
  }
}
function _syncStatus(message = '') {
  let panel = document.getElementById('portfolio-sync-status');
  if (!panel) {
    panel = document.createElement('aside');
    panel.id = 'portfolio-sync-status';
    panel.setAttribute('role','status');
    panel.style.cssText = 'position:fixed;bottom:12px;left:12px;right:12px;max-width:520px;z-index:10000;background:var(--card);color:var(--text);border:1px solid var(--border);border-radius:8px;padding:10px;font-size:12px;display:none;flex-wrap:wrap;gap:8px;align-items:center;box-shadow:0 4px 20px #0006';
    document.body.appendChild(panel);
  }
  panel.replaceChildren();
  panel.style.display = message || _syncLegacy ? 'flex' : 'none';
  const label = document.createElement('span');
  label.textContent = message || 'An older browser copy differs from the server. It has not been uploaded.';
  panel.appendChild(label);
  function action(text, handler) {
    const button = document.createElement('button');
    button.className = 'dash-action'; button.textContent = text; button.onclick = handler;
    panel.appendChild(button);
  }
  if (message && _syncBase && _syncBlocked && !_syncBusy && !_syncLoading) {
    action('Download local copy', () => exportPortfolio());
    action('Retry sync', () => { _syncBlocked = false; _flushSync(); });
    action('Load server copy', async () => {
      if (!confirm('Replace the local working copy with the server copy? Download your local copy first if you need it.')) return;
      await loadFromServer(true);
    });
  } else if (message && !_syncBase && !_syncBusy && !_syncLoading) {
    action('Retry load', () => loadFromServer());
    if (!_syncBase) action('Download local copy', () => exportPortfolio());
  }
  if (_syncLegacy) {
    action('Download older copy', () => _downloadPortfolio(_syncLegacy,'StockPro-Older-Browser-Copy'));
    action('Dismiss older copy notice', () => { _syncLegacy = null; _syncStatus(message); });
  }
}
function _canEditPortfolio() {
  if (!_syncBase || _syncLoading) {
    showToast('Portfolio is not loaded yet. Retry load before editing.', true);
    return false;
  }
  if (_syncBlocked) {
    showToast('Sync paused. Download or reconcile the local copy before editing.', true);
    return false;
  }
  return true;
}
function _refreshPortfolioViews() {
  refreshOpenTrades();
  const count = document.getElementById('wl-count');
  if (count) count.textContent = Object.keys(wlGetAll()).length;
  if (document.getElementById('page-watchlist')?.classList.contains('active')) loadWatchlist();
  const btn = document.getElementById('wl-btn');
  if (btn && currentSym) checkWatchlistStatus(currentSym,btn);
}
function wlGetAll() { return _copy(_syncDraft.watchlist); }
function wlSave(wl) {
  if (!_canEditPortfolio()) return false;
  _syncDraft.watchlist = wl; _syncToServer(); return true;
}
function wlAdd(sym, info) { const wl = wlGetAll(); wl[sym] = {...info,sym,added:new Date().toLocaleDateString('en-IN')}; return wlSave(wl); }
function wlRemove(sym) { const wl = wlGetAll(); delete wl[sym]; return wlSave(wl); }
function wlHas(sym) { return Object.hasOwn(_syncDraft.watchlist,sym); }

function tradesGetAll() { return _copy(_syncDraft.trades); }
function tradesGet(sym) { return tradesGetAll()[sym] || []; }
function tradesAdd(sym,t) {
  if (!_canEditPortfolio()) return false;
  const all = tradesGetAll(); all[sym] = [t,...(all[sym]||[])];
  _syncDraft.trades = all; _syncToServer(); return true;
}
function tradesDel(sym,idx,expected) {
  if (!_canEditPortfolio()) return false;
  const all = tradesGetAll();
  if (!all[sym] || idx < 0 || idx >= all[sym].length || (expected && !_same(all[sym][idx],expected))) {
    showToast('Trade changed. Reopen the trade view and try again.', true); return false;
  }
  all[sym].splice(idx,1); if (!all[sym].length) delete all[sym];
  _syncDraft.trades = all; _syncToServer(); return true;
}
function tradesFlat() { const flat=[]; for(const [sym,ts] of Object.entries(tradesGetAll())) ts.forEach((t,sourceIndex)=>flat.push({...t,sym,sourceIndex})); return flat.sort((a,b)=>(b.logged||'').localeCompare(a.logged||'')); }
function notesGet(sym) { return _syncDraft.notes[sym] || ''; }
function notesSave(sym,txt) {
  if (!_canEditPortfolio()) return false;
  _syncDraft.notes[sym] = txt; _syncToServer(); return true;
}

function _syncToServer() {
  _rememberDraft();
  _syncStatus('Saving portfolio changes…');
  clearTimeout(_syncTimer);
  _syncTimer = setTimeout(_flushSync, 800);
}
async function _flushSync() {
  clearTimeout(_syncTimer); _syncTimer = null;
  if (_syncBusy || !_syncBase || _syncBlocked || _syncLoading) return;
  const sent = _copy(_syncDraft), changes = _changesBetween(_syncBase,sent);
  if (!changes.length) { _rememberDraft(); _syncStatus(); return; }
  _syncBusy = true; _syncStatus('Saving portfolio changes…');
  let success = false;
  try {
    const res = await fetch('/api/userdata', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({changes})});
    if (res.status === 409) {
      _syncBlocked = true;
      const conflict = await res.json().catch(() => ({}));
      if (conflict.code === 'account_changed') throw new Error('Account changed. Download your local copy before reloading or signing in.');
      throw new Error('Sync conflict. Your local edits are kept; download or reconcile before continuing.');
    }
    if (!res.ok) throw new Error('Sync unavailable. Your local edits are kept; retry when connected.');
    const result = await res.json();
    if (!result.ok || !result.portfolio) throw new Error('Sync not confirmed. Retry without losing your local edits.');
    const server = _asPortfolio(result.portfolio);
    // Edits made while this save was in flight must be rebased from the sent
    // snapshot, not from a newer server copy. Never silently overwrite a conflict.
    const pending = _changesBetween(sent,_syncDraft);
    const rebased = _applyChanges(server,pending);
    if (!rebased) {
      _syncBase = sent;
      _syncBlocked = true;
      throw new Error('A newer change conflicts with an edit still in this tab. Your local edits are kept.');
    }
    _syncBase = server; _syncDraft = rebased;
    success = true;
  } catch(e) {
    _syncBlocked = true; _syncBusy = false; _rememberDraft();
    _syncStatus(e.message || 'Sync unavailable. Your local edits are kept.');
    showToast('Portfolio sync paused. Local edits kept.',true);
  } finally {
    _syncBusy = false;
  }
  if (success) {
    _rememberDraft(); _refreshPortfolioViews();
    if (_changesBetween(_syncBase,_syncDraft).length) _syncToServer();
    else _syncStatus();
  }
}
async function loadFromServer(discardDraft = false) {
  if (_syncBusy || _syncLoading) return false;
  if (_syncOwner !== getUserId()) {
    _syncOwner = getUserId(); _syncBase = null; _syncDraft = _legacyPortfolio(); _syncBlocked = false;
    try {
      const saved = JSON.parse(sessionStorage.getItem(_draftKey()));
      if (saved?.base && saved?.draft) {
        _syncBase = _asPortfolio(saved.base); _syncDraft = _asPortfolio(saved.draft); _syncBlocked = true;
      }
    } catch (_) {}
  }
  // Never replace an unsaved working copy on an ordinary reload.
  if (!discardDraft && _syncBase && _changesBetween(_syncBase,_syncDraft).length) {
    _syncBlocked = true; _rememberDraft();
    _syncStatus('Unsynced local changes were recovered. Retry sync or download before loading the server copy.');
    return false;
  }
  clearTimeout(_syncTimer); _syncTimer = null;
  _syncLoading = true;
  try {
    const res = await fetch('/api/userdata',{cache:'no-store'});
    if (!res.ok) throw new Error('Account unavailable');
    const data = await res.json();
    if (!data || typeof data !== 'object' || Array.isArray(data)) throw new Error('Invalid account data');
    const server = _asPortfolio(data), legacy = _legacyPortfolio();
    if (_syncFields.some(key => Object.keys(legacy[key]).length) && !_same(legacy,server)) _syncLegacy = legacy;
    _syncBase = server; _syncDraft = _copy(server); _syncBlocked = false;
    _rememberDraft(); _syncStatus(); _refreshPortfolioViews(); return true;
  } catch(e) {
    _syncBlocked = true; _syncStatus('Could not load the latest portfolio. Your local copy is kept.');
    return false;
  } finally { _syncLoading = false; if (_syncBlocked) _syncStatus('Portfolio sync paused. Your local copy is kept.'); }
}
window.addEventListener('beforeunload', event => {
  if (_syncBase && _changesBetween(_syncBase,_syncDraft).length) { event.preventDefault(); event.returnValue = ''; }
});

// ── Notes Tab ──────────────────────────────────
let _renderedNoteValue = '', _renderedNoteTrades = [];
function renderNotes() {
  const sym = currentSym;
  if (!sym) return;

  const note   = notesGet(sym);
  const trades = tradesGet(sym);
  _renderedNoteValue = note; _renderedNoteTrades = trades;

  let html = `<div class="notes-area">
    <div class="section-hdr" style="margin-top:0">📝 My Notes — ${escHTML(sym)}</div>
    <textarea id="note-text" placeholder="Yahan notes likhho...">${escHTML(note)}</textarea>
    <button class="save-btn" onclick="saveNote()">💾 Save Note</button>
  </div>

  <div class="trade-form">
    <div class="section-hdr" style="margin-top:0">💼 Trade Tracker</div>
    <div class="trade-row">
      <input type="date" id="trade-date" value="${tradeDateIST()}">
      <select id="trade-type">
        <option value="BUY">BUY</option>
        <option value="SELL">SELL</option>
      </select>
      <input type="number" id="trade-qty"   placeholder="Qty" min="1">
      <input type="number" id="trade-price" placeholder="Price" step="0.01">
      <button class="add-btn" onclick="addTrade()">+ Add Trade</button>
    </div>
  </div>`;

  if (trades.length > 0) {
    html += `<div class="section-hdr">📊 Trade History</div>
    <table class="wl-table">
      <thead><tr><th>Date</th><th>Type</th><th>Qty</th><th>Price</th><th></th></tr></thead>
      <tbody>
        ${trades.map((t, i) => `<tr>
          <td>${escHTML(t.date || t.logged || '—')}</td>
          <td style="color:${t.type==='BUY'?'var(--green)':'var(--red)'};font-weight:700">${t.type}</td>
          <td>${t.qty}</td>
          <td>₹${t.price}</td>
          <td><button class="del-btn" onclick="deleteTrade(${i})">✕</button></td>
        </tr>`).join('')}
      </tbody>
    </table>`;
  }

  document.getElementById('atab-content').innerHTML = html;
}

function saveNote() {
  const sym  = currentSym;
  const note = document.getElementById('note-text').value;
  if (notesGet(sym) !== _renderedNoteValue) { showToast('Note changed. Copy your text and reopen Notes before saving.',true); return; }
  if (!notesSave(sym, note)) return;
  _renderedNoteValue = note;
  showToast('Note saved locally · syncing');
}

function tradeDateIST() {
  return new Date().toLocaleDateString('sv-SE',{timeZone:'Asia/Kolkata'});
}

function refreshOpenTrades() {
  if (activeHome === 'tradelog' && window._tlSubTab !== 'alerts' &&
      document.getElementById('tl-subtab-content')) renderTradeLog();
}

function addTrade() {
  const sym   = currentSym;
  const date  = document.getElementById('trade-date').value;
  const type  = document.getElementById('trade-type').value;
  const qty   = document.getElementById('trade-qty').value;
  const price = document.getElementById('trade-price').value;
  if (!date || date > tradeDateIST() || !Number.isSafeInteger(Number(qty)) || Number(qty) < 1 ||
      !Number.isFinite(Number(price)) || Number(price) <= 0) {
    showToast('Date check karo. Qty positive whole number aur price zero se zyada hona chahiye.', true);
    return;
  }
  if (!tradesAdd(sym, {
    date, type,
    qty:    Number(qty),
    price:  parseFloat(price),
    logged: new Date().toISOString()
  })) return;
  refreshOpenTrades();
  showToast('Trade added locally · syncing');
  renderNotes();
}

function deleteTrade(idx) {
  if (!confirm('Trade delete karein?')) return;
  if (!tradesDel(currentSym, idx, _renderedNoteTrades[idx])) return;
  refreshOpenTrades();
  renderNotes();
}

// ── Watchlist ──────────────────────────────────
function checkWatchlistStatus(sym, btn) {
  if (wlHas(sym)) { btn.textContent = '★ Saved'; btn.classList.add('saved'); }
  else            { btn.textContent = '⭐ Watchlist'; btn.classList.remove('saved'); }
}

function toggleWatchlist() {
  const sym  = currentSym;
  const data = currentData;
  if (!sym) return;
  const btn = document.getElementById('wl-btn');
  if (wlHas(sym)) {
    if (!wlRemove(sym)) return;
    btn.textContent = '⭐ Watchlist'; btn.classList.remove('saved');
    showToast('Watchlist se remove kiya');
  } else {
    if (!wlAdd(sym, {name: data?.name||sym, price: data?.current_price, sector: data?.sector||''})) return;
    btn.textContent = '★ Saved'; btn.classList.add('saved');
    showToast('⭐ Watchlist mein add kiya!');
  }
  // Update sidebar count
  const cnt = document.getElementById('wl-count');
  if (cnt) cnt.textContent = Object.keys(wlGetAll()).length;
}

async function loadWatchlist() {
  const cont = document.getElementById('watchlist-content');
  cont.innerHTML = '<div class="loading-box">⏳ Loading...</div>';
  const wl    = wlGetAll();
  const items = Object.values(wl);
  if (!items.length) {
    cont.innerHTML = '<div class="loading-box">⭐ Watchlist empty hai — stocks add karo analysis se</div>';
    return;
  }
  cont.innerHTML = `<div class="wl-table-wrap">
    <table class="wl-table">
      <thead><tr>
        <th>Symbol</th><th>Company</th><th>Sector</th><th>Added</th>
        <th>Entry ₹</th><th>Live ₹</th><th>Chg%</th><th>Sparkline</th><th></th>
      </tr></thead>
      <tbody>
        ${items.map(item => `<tr>
          <td class="wl-sym" onclick="quickLoad('${escHTML(item.sym)}')">${escHTML(item.sym)}</td>
          <td style="font-size:12px">${escHTML(item.name||'-')}</td>
          <td style="color:var(--subtext);font-size:11px">${escHTML(item.sector||'-')}</td>
          <td style="color:var(--subtext);font-size:12px">${escHTML(item.added||'-')}</td>
          <td>₹${item.price||'-'}</td>
          <td id="wl-live-${item.sym}" style="color:var(--subtext)">...</td>
          <td id="wl-pnl-${item.sym}"  style="color:var(--subtext)">...</td>
          <td><canvas id="wl-spark-${item.sym}" class="wl-spark"></canvas></td>
          <td><button class="del-btn" onclick="removeWatchlist('${escHTML(item.sym)}')">✕</button></td>
        </tr>`).join('')}
      </tbody>
    </table>
  </div>`;
  items.forEach(item => fetchWlLive(item));
}

async function fetchWlLive(item) {
  try {
    const res = await fetch(`/api/live/${item.sym}`);
    const nse = await res.json();
    const liveEl = document.getElementById('wl-live-' + item.sym);
    const pnlEl  = document.getElementById('wl-pnl-'  + item.sym);
    if (!liveEl) return;
    const ltp = nse.ltp, chg = nse.change_pct;
    if (ltp) {
      liveEl.textContent = `₹${fmtNum(ltp)}`;
      liveEl.style.color = (chg||0) >= 0 ? 'var(--green)' : 'var(--red)';
      if (item.price && pnlEl) {
        const pnl = ((ltp - item.price) / item.price * 100).toFixed(2);
        pnlEl.textContent = `${pnl >= 0 ? '+' : ''}${pnl}%`;
        pnlEl.style.color  = pnl >= 0 ? 'var(--green)' : 'var(--red)';
      }
    }
  } catch {}
  try {
    const res2 = await fetch(`/api/sparkline/${item.sym}`);
    const prices = await res2.json();
    if (prices && prices.length > 1) {
      const canvas = document.getElementById('wl-spark-' + item.sym);
      if (canvas) drawSparkline(canvas, prices);
    }
  } catch {}
}

function drawSparkline(canvas, prices) {
  const ctx = canvas.getContext('2d');
  const w = canvas.width, h = canvas.height;
  ctx.clearRect(0, 0, w, h);
  const mn = Math.min(...prices), mx = Math.max(...prices), rng = mx - mn || 1;
  const col = prices[prices.length-1] >= prices[0] ? '#00E6A8' : '#FF3D5C';
  ctx.strokeStyle = col; ctx.lineWidth = 1.5; ctx.beginPath();
  prices.forEach((p, i) => {
    const x = (i / (prices.length-1)) * w;
    const y = h - ((p - mn) / rng) * (h - 4) - 2;
    i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
  });
  ctx.stroke();
}

function removeWatchlist(sym) {
  if (!wlRemove(sym)) return;
  loadWatchlist();
  showToast('Watchlist se hataya');
}

function refreshWatchlist() { loadWatchlist(); }

// ── Trade Log (Home Tab) ───────────────────────
function exportPortfolio() {
  _downloadPortfolio(_syncDraft,'StockPro-Portfolio-Backup');
}
function _downloadPortfolio(snapshot, prefix) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(snapshot,null,2)], {type:'application/json'}));
  const a = document.createElement('a');
  a.href = url;
  a.download = prefix + '-' + tradeDateIST() + '.json';
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}

async function restorePortfolio(input) {
  const file = input.files[0];
  if (!file) return;
  input.value = '';
  if (!_canEditPortfolio() || _syncBusy || _changesBetween(_syncBase,_syncDraft).length) {
    showToast('Finish portfolio sync before restoring a backup.',true); return;
  }
  _syncLoading = true;
  try {
    const snapshot = JSON.parse(await file.text());
    if (Object.keys(snapshot).sort().join(',') !== 'notes,trades,watchlist') {
      throw new Error('StockPro portfolio backup select karo.');
    }
    const res = await fetch('/api/portfolio/restore', {
      method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(snapshot)
    });
    const result = await res.json();
    if (!res.ok || !result.ok) throw new Error(result.error || 'Restore failed');
    _syncLoading = false;
    const loaded = await loadFromServer(true);
    if (!loaded) throw new Error('Restore succeeded, but the server copy could not be loaded. Retry load.');
    refreshOpenTrades();
    showToast('Restored · ' + result.watchlist + ' watchlist items · ' + result.trades + ' trades');
  } catch(e) {
    showToast(e instanceof SyntaxError ? 'Valid JSON backup select karo.' : e.message, true);
  } finally { _syncLoading = false; }
}

function renderTradeLog() {
  const cont = document.getElementById('home-tab-content');
  if (!cont) return;

  // Trade Log has 2 sub-tabs: Trades | Alerts
  const activeSubTab = window._tlSubTab || 'trades';

  cont.innerHTML = `
    <div style="display:flex;gap:8px;margin-bottom:14px;border-bottom:1px solid var(--border);padding-bottom:10px">
      <button class="atab ${activeSubTab==='trades'?'active':''}" onclick="window._tlSubTab='trades';renderTradeLog()" style="font-size:13px;padding:6px 16px">📒 My Trades</button>
      <button class="atab ${activeSubTab==='alerts'?'active':''}" onclick="window._tlSubTab='alerts';renderTradeLog()" style="font-size:13px;padding:6px 16px">🔔 Trade Alerts</button>
    </div>
    <div class="backup-row"><span>Trades, watchlist aur notes ki copy rakho.</span>
      <button class="dash-action" onclick="exportPortfolio()">Download backup</button>
      <button class="dash-action" onclick="document.getElementById('restore-portfolio').click()">Restore backup</button>
      <input type="file" id="restore-portfolio" accept=".json,application/json" hidden onchange="restorePortfolio(this)">
    </div>
    <div id="tl-subtab-content"></div>`;

  if (activeSubTab === 'alerts') {
    renderTradeAlerts();
    return;
  }

  // ── Trades sub-tab ──────────────────────────────────────────────────────
  const subCont = document.getElementById('tl-subtab-content');
  const trades = tradesFlat();
  if (!trades.length) {
    subCont.innerHTML = `<div class="trade-log-empty">
      <h3>Apna pehla trade add karo</h3>
      <p>Stock search karo, phir Notes mein quantity aur price daalo.</p>
      <button class="dash-action" onclick="document.getElementById('search-input').focus()">Stock search karo →</button>
    </div>`;
    return;
  }

  const {positions, summary, rupees} = StockPortfolio;
  const books = positions(trades);
  const quotes = new Map();
  const symbols = books.filter(p => !p.issue && p.qty > 0).map(p => p.sym);
  const link = sym => `<button class="sym-link" data-symbol="${escHTML(sym)}">${escHTML(sym)}</button>`;
  subCont.innerHTML = `<div class="dash-head"><h3>Portfolio</h3>
    <button class="dash-action" onclick="renderTradeLog()">Refresh prices</button></div>
    <div class="book-results"></div>
    <details class="book-history" open><summary>Trade history · ${trades.length}</summary>
    <div class="table-scroll"><table class="trade-log-table">
    <thead><tr><th>Stock</th><th>Date</th><th>Side</th><th>Qty</th><th>Price</th><th>Value</th><th></th></tr></thead>
    <tbody>${trades.map((t,i) => `<tr><td>${link(t.sym)}</td><td>${escHTML(t.date || '—')}</td>
      <td class="${t.type === 'BUY' ? 'rise' : 'fall'}">${escHTML(t.type)}</td>
      <td>${escHTML(t.qty)}</td><td>${rupees(Number(t.price))}</td><td>${rupees(t.price*t.qty)}</td>
      <td><button class="del-btn" aria-label="Delete ${escHTML(t.sym)} trade" data-remove="${i}">✕</button></td></tr>`).join('')}
    </tbody></table></div></details>`;
  subCont.addEventListener('click', event => {
    const button = event.target.closest('button');
    if (!button) return;
    if (button.dataset.symbol) quickLoad(button.dataset.symbol);
    if (button.dataset.remove !== undefined) {
      const t = trades[Number(button.dataset.remove)];
      if (confirm(t.sym + ' · ' + t.type + ' ' + t.qty + ' — trade delete karein?')) {
        const {sym,sourceIndex,...expected} = t;
        if (tradesDel(sym,sourceIndex,expected)) renderTradeLog();
      }
    }
  });

  const results = subCont.querySelector('.book-results');
  const tone = n => n > 0 ? 'rise' : n < 0 ? 'fall' : '';
  const pnl = n => `<span class="${tone(n)}">${rupees(n,true)}</span>`;
  function labelCells(table) {
    const labels = [...table.querySelectorAll('th')].map(th => th.textContent);
    for (const row of table.tBodies[0].rows) {
      for (const cell of row.cells) cell.dataset.label = labels[cell.cellIndex];
    }
  }
  labelCells(subCont.querySelector('.book-history table'));
  function paint(pending) {
    const s = summary(books, quotes);
    const stats = [['Open cost',rupees(s.cost)],['Market value',rupees(s.value)],
      ['Realized',pnl(s.realized)],['Unrealized',pnl(s.unrealized)],['Total P&L',pnl(s.total)],['Day move',pnl(s.move)]];
    const warnings = s.issues.map(p => escHTML(p.sym) + ' · ' + p.issue);
    if (pending) warnings.push('Fetching prices…');
    else if (s.rows.some(p => p.move === null)) warnings.push('Some quotes or day changes unavailable. Incomplete totals show —.');
    results.innerHTML = `<div class="book-grid">${stats.map(([label,val]) =>
      `<div><small>${label}</small><strong>${val}</strong></div>`).join('')}</div>
      <p class="book-note" role="status">${warnings.join(' · ')}</p>
      ${s.rows.length ? `<div class="table-scroll"><table class="trade-log-table">
        <thead><tr><th>Open positions</th><th>Qty</th><th>Avg cost</th><th>Price</th><th>Value</th><th>Day move</th><th>Unrealized</th><th>Return</th></tr></thead>
        <tbody>${s.rows.map(p => `<tr><td>${link(p.sym)}</td><td>${p.qty}</td>
          <td>${rupees(p.cost/p.qty)}</td><td>${rupees(p.price)}${p.fallback?' (fallback)':''}</td>
          <td>${rupees(p.value)}</td><td>${pnl(p.move)}</td><td>${pnl(p.unrealized)}</td>
          <td class="${tone(p.unrealized)}">${p.unrealized === null ? '—' : (100*p.unrealized/p.cost).toFixed(2)+'%'}</td></tr>`).join('')}
        </tbody></table></div>` : ''}
      <p class="book-note">Long positions · Average cost · Before fees and taxes. Day move = current open qty × price change from previous close.</p>`;
    if (s.rows.length) labelCells(results.querySelector('table'));
  }
  paint(symbols.length > 0);
  // Limit concurrent requests. A detached tab must never overwrite the new view.
  const queue = [...symbols];
  async function worker() {
    while (queue.length && subCont.isConnected) {
      const sym = queue.shift();
      quotes.set(sym, await portfolioQuote(sym));
    }
  }
  if (symbols.length) Promise.all(Array.from({length:Math.min(5, symbols.length)}, worker))
    .then(() => { if (subCont.isConnected) paint(false); });
}

async function portfolioQuote(sym) {
  for (const source of ['live', 'price']) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 10000);
    try {
      const res = await fetch('/api/' + source + '/' + encodeURIComponent(sym), {signal:controller.signal});
      if (!res.ok) continue;
      const d = await res.json();
      const price = Number(source === 'live' ? d.ltp : d.price);
      if (!(price > 0 && Number.isFinite(price))) continue;
      const change = source === 'live' && String(d.change ?? '').trim() ? Number(d.change) : null;
      return {price, change, fallback:source !== 'live'};
    } catch { /* Try the existing fallback price endpoint. */ }
    finally { clearTimeout(timer); }
  }
  return null;
}

// ── Trade Alerts (server-side persistent) ─────────────────────────────────────
let _tradeAlerts = [];

async function renderTradeAlerts() {
  const subCont = document.getElementById('tl-subtab-content');
  if (!subCont) return;

  // Load from server
  try {
    const r = await fetch('/api/trade_alerts');
    _tradeAlerts = await r.json();
  } catch { _tradeAlerts = []; }

  const typeColors = { price: 'var(--accent)', target: 'var(--green)', stoploss: 'var(--red)' };
  const typeLabels = { price: '💰 Price', target: '🎯 Target', stoploss: '🛑 Stop Loss' };

  subCont.innerHTML = `
    <div style="background:var(--card);border:1px solid var(--border);border-radius:10px;padding:16px;margin-bottom:16px">
      <div style="font-weight:700;font-size:15px;margin-bottom:12px;color:var(--text)">🔔 New Trade Alert</div>
      <div style="display:flex;gap:10px;flex-wrap:wrap;align-items:flex-end">
        <div style="display:flex;flex-direction:column;gap:4px">
          <label style="font-size:11px;color:var(--subtext)">Symbol (FNO)</label>
          <input id="ta-sym" type="text" placeholder="e.g. RELIANCE" maxlength="20"
            style="background:var(--card2);border:1px solid var(--border);color:var(--text);padding:7px 10px;border-radius:6px;width:140px;text-transform:uppercase"
            oninput="this.value=this.value.toUpperCase();taSearchFno(this.value)"
            onkeydown="if(event.key==='Enter')addTradeAlert()">
          <div id="ta-fno-dropdown" style="position:absolute;z-index:999;background:var(--card2);border:1px solid var(--border);border-radius:6px;max-height:160px;overflow-y:auto;display:none;min-width:140px"></div>
        </div>
        <div style="display:flex;flex-direction:column;gap:4px">
          <label style="font-size:11px;color:var(--subtext)">Alert Type</label>
          <select id="ta-type" style="background:var(--card2);border:1px solid var(--border);color:var(--text);padding:7px 10px;border-radius:6px">
            <option value="price">💰 Price Alert</option>
            <option value="target">🎯 Target</option>
            <option value="stoploss">🛑 Stop Loss</option>
          </select>
        </div>
        <div style="display:flex;flex-direction:column;gap:4px">
          <label style="font-size:11px;color:var(--subtext)">Condition</label>
          <select id="ta-cond" style="background:var(--card2);border:1px solid var(--border);color:var(--text);padding:7px 10px;border-radius:6px">
            <option value="above">Price crosses ABOVE ↑</option>
            <option value="below">Price crosses BELOW ↓</option>
          </select>
        </div>
        <div style="display:flex;flex-direction:column;gap:4px">
          <label style="font-size:11px;color:var(--subtext)">Target Price (₹)</label>
          <input id="ta-price" type="number" placeholder="0.00" step="0.05"
            style="background:var(--card2);border:1px solid var(--border);color:var(--text);padding:7px 10px;border-radius:6px;width:120px"
            onkeydown="if(event.key==='Enter')addTradeAlert()">
        </div>
        <div style="display:flex;flex-direction:column;gap:4px">
          <label style="font-size:11px;color:var(--subtext)">Note (optional)</label>
          <input id="ta-note" type="text" placeholder="e.g. Breakout level"
            style="background:var(--card2);border:1px solid var(--border);color:var(--text);padding:7px 10px;border-radius:6px;width:160px"
            onkeydown="if(event.key==='Enter')addTradeAlert()">
        </div>
        <button class="btn-scan" onclick="addTradeAlert()" style="align-self:flex-end">+ Add Alert</button>
      </div>
    </div>

    ${_tradeAlerts.length === 0 ? `
      <div class="trade-log-empty">
        <div class="tl-icon">🔔</div>
        <div class="tl-title">Koi alert set nahi</div>
        <div style="color:var(--subtext)">Upar form se FNO stocks ke liye alerts set karo</div>
      </div>` : `
      <div style="overflow-x:auto">
        <table class="market-table" style="width:100%">
          <thead><tr>
            <th>Symbol</th><th>Type</th><th>Condition</th><th>Target Price</th>
            <th>Note</th><th>Status</th><th>Created</th><th></th>
          </tr></thead>
          <tbody>
            ${_tradeAlerts.map(a => {
              const tColor = typeColors[a.type] || 'var(--accent)';
              const tLabel = typeLabels[a.type] || a.type;
              const condLabel = a.cond === 'above' ? '↑ ABOVE' : '↓ BELOW';
              const condColor = a.cond === 'above' ? 'var(--green)' : 'var(--red)';
              const statusBadge = a.triggered
                ? `<span style="color:var(--green);font-weight:700">✅ TRIGGERED @ ₹${fmtNum(a.triggered_at||0)}</span>`
                : `<span style="color:var(--yellow)">⏳ Active</span>`;
              const fnoBadge = a.is_fno ? `<span style="font-size:10px;background:rgba(0,230,168,0.15);color:var(--green);border:1px solid var(--green);border-radius:3px;padding:1px 4px;margin-left:4px">F&O</span>` : '';
              const createdDate = a.created ? new Date(a.created).toLocaleDateString('en-IN',{day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit'}) : '—';
              return `<tr style="${a.triggered?'opacity:0.7':''}">
                <td><b style="color:var(--accent)">${escHTML(a.sym)}</b>${fnoBadge}</td>
                <td style="color:${tColor};font-weight:600">${tLabel}</td>
                <td style="color:${condColor};font-weight:600">${condLabel}</td>
                <td style="font-weight:700;color:var(--yellow)">₹${fmtNum(a.price)}</td>
                <td style="color:var(--subtext);font-size:12px">${escHTML(a.note||'—')}</td>
                <td>${statusBadge}</td>
                <td style="color:var(--subtext);font-size:11px">${createdDate}</td>
                <td style="display:flex;gap:6px">
                  ${a.triggered ? `<button class="btn-sm" onclick="resetTradeAlert('${a.id}')" style="font-size:11px;padding:3px 8px">↺ Reset</button>` : ''}
                  <button class="del-btn" onclick="deleteTradeAlert('${a.id}')">✕</button>
                </td>
              </tr>`;
            }).join('')}
          </tbody>
        </table>
      </div>
      <div style="padding:8px 12px;font-size:12px;color:var(--subtext);background:var(--card2);border-top:1px solid var(--border);border-radius:0 0 8px 8px">
        Total: <b style="color:var(--text)">${_tradeAlerts.length}</b> alerts |
        Active: <b style="color:var(--yellow)">${_tradeAlerts.filter(a=>!a.triggered).length}</b> |
        Triggered: <b style="color:var(--green)">${_tradeAlerts.filter(a=>a.triggered).length}</b>
      </div>`}`;

  // Start checking alerts in background
  startTradeAlertChecker();
}

let _taFnoTimer = null;
async function taSearchFno(q) {
  clearTimeout(_taFnoTimer);
  const dd = document.getElementById('ta-fno-dropdown');
  if (!dd) return;
  if (!q || q.length < 1) { dd.style.display = 'none'; return; }
  _taFnoTimer = setTimeout(async () => {
    try {
      const r = await fetch(`/api/fno_stocks?q=${encodeURIComponent(q)}`);
      const stocks = await r.json();
      if (!stocks.length) { dd.style.display = 'none'; return; }
      dd.innerHTML = stocks.slice(0,10).map(s =>
        `<div style="padding:6px 10px;cursor:pointer;font-size:13px;color:var(--text)"
          onmousedown="document.getElementById('ta-sym').value='${s}';document.getElementById('ta-fno-dropdown').style.display='none'"
          onmouseover="this.style.background='var(--card)'" onmouseout="this.style.background=''">${s}</div>`
      ).join('');
      dd.style.display = 'block';
      // Position below input
      const inp = document.getElementById('ta-sym');
      if (inp) {
        const rect = inp.getBoundingClientRect();
        dd.style.top = (rect.bottom + window.scrollY + 2) + 'px';
        dd.style.left = rect.left + 'px';
        dd.style.position = 'fixed';
        dd.style.top = '';
        dd.style.position = 'absolute';
      }
    } catch { dd.style.display = 'none'; }
  }, 200);
}

async function addTradeAlert() {
  const sym   = (document.getElementById('ta-sym')?.value || '').toUpperCase().trim();
  const price = parseFloat(document.getElementById('ta-price')?.value || '');
  const cond  = document.getElementById('ta-cond')?.value || 'above';
  const type  = document.getElementById('ta-type')?.value || 'price';
  const note  = document.getElementById('ta-note')?.value || '';

  if (!sym) { showToast('Symbol daalo'); return; }
  if (!price || isNaN(price)) { showToast('Price daalo'); return; }

  try {
    const r = await fetch('/api/trade_alerts', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sym, price, cond, type, note })
    });
    const d = await r.json();
    if (d.ok) {
      showToast(`✅ Alert set: ${sym} ${cond} ₹${price}`);
      document.getElementById('ta-sym').value = '';
      document.getElementById('ta-price').value = '';
      document.getElementById('ta-note').value = '';
      renderTradeAlerts();
    } else {
      showToast('Error: ' + (d.error || 'Unknown'));
    }
  } catch(e) { showToast('Error: ' + e.message); }
}

async function deleteTradeAlert(id) {
  try {
    await fetch(`/api/trade_alerts/${id}`, { method: 'DELETE' });
    showToast('Alert deleted');
    renderTradeAlerts();
  } catch(e) { showToast('Error: ' + e.message); }
}

async function resetTradeAlert(id) {
  try {
    await fetch(`/api/trade_alerts/${id}/reset`, { method: 'POST' });
    showToast('Alert reset — active ho gaya');
    renderTradeAlerts();
  } catch(e) { showToast('Error: ' + e.message); }
}

let _taCheckerTimer = null;
function startTradeAlertChecker() {
  if (_taCheckerTimer) return; // already running
  _taCheckerTimer = setInterval(checkTradeAlerts, 60000); // every 1 min
}

async function checkTradeAlerts() {
  if (!_tradeAlerts || !_tradeAlerts.length) return;
  const active = _tradeAlerts.filter(a => !a.triggered);
  if (!active.length) return;

  const syms = [...new Set(active.map(a => a.sym))];
  for (const sym of syms) {
    try {
      const r = await fetch(`/api/live/${sym}`);
      const d = await r.json();
      const ltp = parseFloat(d.ltp) || 0;
      if (!ltp) continue;

      for (const a of active.filter(x => x.sym === sym)) {
        const hit = (a.cond === 'above' && ltp >= a.price) || (a.cond === 'below' && ltp <= a.price);
        if (hit) {
          // Mark triggered on server
          try {
            await fetch(`/api/trade_alerts/${a.id}/trigger`, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ ltp })
            });
          } catch {}
          // Local notification
          const typeLabel = { price: 'Price Alert', target: 'Target Hit', stoploss: 'Stop Loss Hit' }[a.type] || 'Alert';
          showToast(`🔔 ${typeLabel}: ${a.sym} @ ₹${ltp} (${a.cond === 'above' ? 'ABOVE' : 'BELOW'} ₹${a.price})`, 8000);
          // Browser notification
          if ('Notification' in window && Notification.permission === 'granted') {
            new Notification(`StockPro — ${typeLabel}`, {
              body: `${a.sym} @ ₹${ltp} | ${a.note || ''}`,
              icon: '/static/favicon.ico'
            });
          }
          // Sound
          try {
            const ctx = new AudioContext();
            const osc = ctx.createOscillator();
            const gain = ctx.createGain();
            osc.connect(gain); gain.connect(ctx.destination);
            osc.frequency.value = 880; gain.gain.value = 0.3;
            osc.start(); osc.stop(ctx.currentTime + 0.5);
          } catch {}
        }
      }
    } catch {}
  }
  // Refresh display if on alerts tab
  if (activeHome === 'tradelog' && window._tlSubTab === 'alerts') renderTradeAlerts();
}

// ── Market ─────────────────────────────────────
async function loadMarket(type, btn) {
  // Highlight correct pill — works both on click (btn passed) and on restore (btn null)
  document.querySelectorAll('#market-tabs .pill').forEach(b => b.classList.remove('active'));
  if (btn) {
    btn.classList.add('active');
  } else {
    const typeMap = { gainers:0, losers:1, volume:2, active:3, '52high':4, '52low':5 };
    const pills = document.querySelectorAll('#market-tabs .pill');
    const idx = typeMap[type];
    if (idx !== undefined && pills[idx]) pills[idx].classList.add('active');
  }
  history.replaceState(null, '', '#market-' + type);
  sessionStorage.setItem('prev_hash', 'market-' + type);

  const cont = document.getElementById('market-content');
  cont.innerHTML = '<div class="loading-box">⏳ NSE se data fetch ho rahi hai... (10-15 sec)</div>';

  try {
    const controller = new AbortController();
    const tid = setTimeout(() => controller.abort(), 20000); // 20s timeout
    const res = await fetch(`/api/market/${type}`, { signal: controller.signal });
    clearTimeout(tid);
    const rows = await res.json();

    if (!rows || rows.error || !rows.length) {
      cont.innerHTML = `<div class="loading-box">
        ⚠️ Data available nahi — Market closed ho sakta hai ya NSE session expire hua<br>
        <button class="btn-sm" style="margin-top:12px" onclick="loadMarket('${type}')">🔄 Retry</button>
      </div>`;
      return;
    }

    cont.innerHTML = `<div style="overflow-x:auto">
      <table class="market-table">
        <thead><tr>
          <th>#</th><th>Symbol</th><th>Company</th>
          <th>Price</th><th>Change %</th><th>Volume</th>
        </tr></thead>
        <tbody>
          ${rows.map((r, i) => {
            const chg = parseFloat(r.change_pct) || 0;
            const cls = chg >= 0 ? 'up-col' : 'dn-col';
            const arrow = chg >= 0 ? '▲' : '▼';
            return `<tr onclick="quickLoad('${escHTML(r.symbol)}')">
              <td style="color:var(--subtext)">${i+1}</td>
              <td class="sym-col">${escHTML(r.symbol)}</td>
              <td style="color:var(--subtext);font-size:12px">${escHTML(r.company || '-')}</td>
              <td>₹${fmtNum(r.ltp)}</td>
              <td class="${cls}">${arrow} ${Math.abs(chg).toFixed(2)}%</td>
              <td style="color:var(--subtext)">${fmtVol(r.volume)}</td>
            </tr>`;
          }).join('')}
        </tbody>
      </table>
    </div>`;
  } catch(e) {
    const msg = e.name === 'AbortError' ? 'Timeout — NSE server slow hai, retry karo' : escHTML(e.message);
    cont.innerHTML = `<div class="loading-box" style="color:var(--orange)">
      ⚠️ ${msg}<br>
      <button class="btn-sm" style="margin-top:12px" onclick="loadMarket('${type}')">🔄 Retry</button>
    </div>`;
  }
}

// ── Screener ───────────────────────────────────
async function loadScreenerList() {
  const list = document.getElementById('screener-list');
  try {
    const res     = await fetch('/api/chartink-list');
    const scanners = await res.json();
    list.innerHTML = scanners.map(s =>
      `<div class="screener-card" onclick="runScreener('${s.slug}')">
        <div class="sc-label">${escHTML(s.label)}</div>
      </div>`
    ).join('');
  } catch(e) {
    list.innerHTML = `<div class="loading-box" style="color:var(--red)">❌ Error loading screeners</div>`;
  }
}

async function runScreener(slug) {
  const result = document.getElementById('screener-result');
  result.innerHTML = '<div class="loading-box">⏳ Screener run ho rahi hai...</div>';
  result.scrollIntoView({behavior:'smooth'});
  try {
    const res  = await fetch(`/api/chartink/${slug}`);
    const rows = await res.json();

    if (!rows || rows.error || !rows.length) {
      result.innerHTML = '<div class="loading-box">⚠️ Koi result nahi mila</div>';
      return;
    }

    // Default sort: % change high → low
    rows.sort((a, b) => {
      const ca = parseFloat(a.per_chg || a.change_pct || 0);
      const cb = parseFloat(b.per_chg || b.change_pct || 0);
      return cb - ca;
    });

    const renderTable = (data, sortKey = 'pct', sortDir = 'desc') => {
      const sorted = [...data].sort((a, b) => {
        let va, vb;
        if (sortKey === 'pct') {
          va = parseFloat(a.per_chg || a.change_pct || 0);
          vb = parseFloat(b.per_chg || b.change_pct || 0);
        } else if (sortKey === 'price') {
          va = parseFloat(a.ltp || a.close || 0);
          vb = parseFloat(b.ltp || b.close || 0);
        } else if (sortKey === 'vol') {
          va = parseFloat(a.volume || a.vol || 0);
          vb = parseFloat(b.volume || b.vol || 0);
        } else {
          va = (a.symbol || '').toLowerCase();
          vb = (b.symbol || '').toLowerCase();
          return sortDir === 'asc' ? va.localeCompare(vb) : vb.localeCompare(va);
        }
        return sortDir === 'asc' ? va - vb : vb - va;
      });

      const arrow = (key) => {
        if (sortKey !== key) return '<span style="color:#444">⇅</span>';
        return sortDir === 'desc' ? '▼' : '▲';
      };

      return `
        <div style="display:flex;align-items:center;gap:12px;margin-bottom:8px;flex-wrap:wrap">
          <div class="section-hdr" style="margin:0">${data.length} stocks found</div>
          <div style="font-size:12px;color:var(--subtext)">Sort by:</div>
          <button class="btn-sm ${sortKey==='pct'?'active':''}" onclick="runScreenerSort('${slug}','pct','${sortKey==='pct'&&sortDir==='desc'?'asc':'desc'}')">% Change ${arrow('pct')}</button>
          <button class="btn-sm ${sortKey==='price'?'active':''}" onclick="runScreenerSort('${slug}','price','${sortKey==='price'&&sortDir==='desc'?'asc':'desc'}')">Price ${arrow('price')}</button>
          <button class="btn-sm ${sortKey==='vol'?'active':''}" onclick="runScreenerSort('${slug}','vol','${sortKey==='vol'&&sortDir==='desc'?'asc':'desc'}')">Volume ${arrow('vol')}</button>
          <button class="btn-sm ${sortKey==='sym'?'active':''}" onclick="runScreenerSort('${slug}','sym','${sortKey==='sym'&&sortDir==='asc'?'desc':'asc'}')">A-Z ${arrow('sym')}</button>
        </div>
        <div style="overflow-x:auto">
          <table class="market-table">
            <thead><tr>
              <th>#</th><th>Symbol</th><th>Company</th><th>Price</th><th>Change %</th><th>Volume</th>
            </tr></thead>
            <tbody>
              ${sorted.map((r, i) => {
                const chg   = parseFloat(r.per_chg || r.change_pct || 0);
                const cls   = chg >= 0 ? 'up-col' : 'dn-col';
                const arrow2 = chg >= 0 ? '▲' : '▼';
                const co    = (r.company || r.name || '');
                return `<tr onclick="quickLoad('${escHTML(r.symbol)}')">
                  <td style="color:var(--subtext)">${i+1}</td>
                  <td class="sym-col">${escHTML(r.symbol)}</td>
                  <td class="co-ellipsis" title="${escHTML(co)}" style="color:var(--subtext);font-size:12px">${escHTML(co)}</td>
                  <td>₹${fmtNum(r.ltp || r.close || 0)}</td>
                  <td class="${cls}" style="font-weight:700">${arrow2} ${Math.abs(chg).toFixed(2)}%</td>
                  <td style="color:var(--subtext)">${fmtVol(r.volume || r.vol || 0)}</td>
                </tr>`;
              }).join('')}
            </tbody>
          </table>
        </div>`;
    };

    // Store data globally for re-sort
    window._screenerData = rows;
    window._screenerSlug = slug;
    result.innerHTML = renderTable(rows, 'pct', 'desc');

  } catch(e) {
    result.innerHTML = `<div class="loading-box" style="color:var(--red)">❌ ${escHTML(e.message)}</div>`;
  }
}

function runScreenerSort(slug, key, dir) {
  const result = document.getElementById('screener-result');
  if (!window._screenerData) return;
  const data = window._screenerData;
  const sorted = [...data].sort((a, b) => {
    let va, vb;
    if (key === 'pct') {
      va = parseFloat(a.per_chg || a.change_pct || 0);
      vb = parseFloat(b.per_chg || b.change_pct || 0);
    } else if (key === 'price') {
      va = parseFloat(a.ltp || a.close || 0);
      vb = parseFloat(b.ltp || b.close || 0);
    } else if (key === 'vol') {
      va = parseFloat(a.volume || a.vol || 0);
      vb = parseFloat(b.volume || b.vol || 0);
    } else {
      va = (a.symbol || '').toLowerCase();
      vb = (b.symbol || '').toLowerCase();
      return dir === 'asc' ? va.localeCompare(vb) : vb.localeCompare(va);
    }
    return dir === 'asc' ? va - vb : vb - va;
  });

  const arrow = (k) => {
    if (key !== k) return '<span style="color:#444">⇅</span>';
    return dir === 'desc' ? '▼' : '▲';
  };

  result.innerHTML = `
    <div style="display:flex;align-items:center;gap:12px;margin-bottom:8px;flex-wrap:wrap">
      <div class="section-hdr" style="margin:0">${data.length} stocks found</div>
      <div style="font-size:12px;color:var(--subtext)">Sort by:</div>
      <button class="btn-sm ${key==='pct'?'active':''}" onclick="runScreenerSort('${slug}','pct','${key==='pct'&&dir==='desc'?'asc':'desc'}')">% Change ${arrow('pct')}</button>
      <button class="btn-sm ${key==='price'?'active':''}" onclick="runScreenerSort('${slug}','price','${key==='price'&&dir==='desc'?'asc':'desc'}')">Price ${arrow('price')}</button>
      <button class="btn-sm ${key==='vol'?'active':''}" onclick="runScreenerSort('${slug}','vol','${key==='vol'&&dir==='desc'?'asc':'desc'}')">Volume ${arrow('vol')}</button>
      <button class="btn-sm ${key==='sym'?'active':''}" onclick="runScreenerSort('${slug}','sym','${key==='sym'&&dir==='asc'?'desc':'asc'}')">A-Z ${arrow('sym')}</button>
    </div>
    <div style="overflow-x:auto">
      <table class="market-table">
        <thead><tr>
          <th>#</th><th>Symbol</th><th>Company</th><th>Price</th><th>Change %</th><th>Volume</th>
        </tr></thead>
        <tbody>
          ${sorted.map((r, i) => {
            const chg    = parseFloat(r.per_chg || r.change_pct || 0);
            const cls    = chg >= 0 ? 'up-col' : 'dn-col';
            const arr2   = chg >= 0 ? '▲' : '▼';
            const co     = (r.company || r.name || '');
            return `<tr onclick="quickLoad('${escHTML(r.symbol)}')">
              <td style="color:var(--subtext)">${i+1}</td>
              <td class="sym-col">${escHTML(r.symbol)}</td>
              <td class="co-ellipsis" title="${escHTML(co)}" style="color:var(--subtext);font-size:12px">${escHTML(co)}</td>
              <td>₹${fmtNum(r.ltp || r.close || 0)}</td>
              <td class="${cls}" style="font-weight:700">${arr2} ${Math.abs(chg).toFixed(2)}%</td>
              <td style="color:var(--subtext)">${fmtVol(r.volume || r.vol || 0)}</td>
            </tr>`;
          }).join('')}
        </tbody>
      </table>
    </div>`;
}

// ── ETF ────────────────────────────────────────
async function loadEtf(type, btn) {
  // Highlight correct pill — works on click and on restore
  document.querySelectorAll('#page-etf .pill').forEach(b => b.classList.remove('active'));
  if (btn) {
    btn.classList.add('active');
  } else {
    const typeMap = { list:0, screener:1, rsi:2, scanner:3 };
    const pills = document.querySelectorAll('#page-etf .pill');
    const idx = typeMap[type];
    if (idx !== undefined && pills[idx]) pills[idx].classList.add('active');
  }
  history.replaceState(null, '', '#etf-' + type);
  sessionStorage.setItem('prev_hash', 'etf-' + type);

  const cont = document.getElementById('etf-content');

  // RSI Screener tab
  if (type === 'rsi' || type === 'scanner') {
    const isRsi = type === 'rsi';
    cont.innerHTML = `<div class="loading-box">⏳ Chartink se ${isRsi ? 'RSI 50 Crossover' : 'ETF Scanner'} data fetch ho raha hai...</div>`;
    try {
      const endpoint = isRsi ? '/api/etf/rsi-screener' : '/api/etf/scanner';
      const res  = await fetch(endpoint);
      const etfs = await res.json();

      if (!etfs || etfs.error) {
        cont.innerHTML = `<div class="loading-box" style="color:var(--red)">❌ ${escHTML(etfs?.error || 'Data nahi mila')}</div>`;
        return;
      }
      if (!etfs.length) {
        cont.innerHTML = `<div class="loading-box">
          📊 Aaj koi ETF ${isRsi ? 'RSI 50 cross nahi kiya' : 'scanner conditions pass nahi kiya'}<br>
          <span style="font-size:12px;color:var(--subtext)">Kal dobara check karo</span>
        </div>`;
        return;
      }

      // Get unique categories for dropdown
      const cats = [...new Set(etfs.map(e => e.index_cat || '').filter(Boolean))].sort();

      const headerInfo = isRsi
        ? `<b style="color:var(--green)">📈 RSI 50 Crossover</b>
           <span style="color:var(--subtext);font-size:12px;margin-left:8px">Yeh ETFs aaj RSI 50 ke upar aaye — bullish momentum signal</span>`
        : `<b style="color:var(--accent)">🔭 ETF Scanner</b>
           <span style="color:var(--subtext);font-size:12px;margin-left:8px">Vol>100K + Close>EMA50 + RSI>55 + Breakout</span>`;

      cont.innerHTML = `
        <div style="background:rgba(0,230,168,0.06);border:1px solid rgba(0,230,168,0.2);border-radius:10px;padding:10px 16px;margin-bottom:12px">
          ${headerInfo}
        </div>

        <!-- Category Filter -->
        <div style="display:flex;align-items:center;gap:10px;margin-bottom:12px;flex-wrap:wrap">
          <span style="font-size:12px;color:var(--subtext);font-weight:600">Filter by Category:</span>
          <select id="etf-rsi-cat-filter" onchange="filterEtfRsiTable()"
            style="background:var(--card2);border:1px solid var(--border);color:var(--text);
                   padding:6px 12px;border-radius:6px;font-size:13px;outline:none;cursor:pointer">
            <option value="">All Categories</option>
            ${cats.map(c => `<option value="${escHTML(c)}">${escHTML(c)}</option>`).join('')}
          </select>
          <span id="etf-rsi-count" style="font-size:12px;color:var(--subtext)">${etfs.length} ETFs</span>
        </div>

        <div class="etf-table-wrap">
          <table class="market-table" id="etf-rsi-table">
            <thead><tr>
              <th>#</th><th>Symbol</th><th>Name</th><th>Index/Category</th>
              <th>Price</th><th>Change %</th>
              <th>Signal</th>
            </tr></thead>
            <tbody id="etf-rsi-tbody">
              ${etfs.map((e, i) => {
                const chg = parseFloat(e.chg) || 0;
                const cls = chg >= 0 ? 'up-col' : 'dn-col';
                const cat = e.index_cat || '';
                const catCol = etfCatColor(cat);
                return `<tr data-cat="${escHTML(cat)}" onclick="quickLoad('${escHTML(e.symbol)}')">
                  <td class="etf-rsi-num" style="color:var(--subtext)">${i+1}</td>
                  <td class="sym-col">${escHTML(e.symbol)}</td>
                  <td style="color:var(--subtext);font-size:12px">${escHTML((e.name||'').substring(0,30))}</td>
                  <td><span style="background:${catCol}22;color:${catCol};padding:2px 8px;border-radius:4px;font-size:11px;font-weight:600">${escHTML(cat||'—')}</span></td>
                  <td>₹${fmtNum(e.ltp)}</td>
                  <td class="${cls}">${chg >= 0 ? '▲' : '▼'} ${Math.abs(chg).toFixed(2)}%</td>
                  <td style="color:var(--green);font-size:11px">${escHTML(e.signal||'')}</td>
                </tr>`;
              }).join('')}
            </tbody>
          </table>
        </div>`;
    } catch(e) {
      cont.innerHTML = `<div class="loading-box" style="color:var(--red)">❌ ${escHTML(e.message)}</div>`;
    }
    return;
  }

  cont.innerHTML = '<div class="loading-box">⏳ ETF data load ho rahi hai...</div>';
  try {
    const endpoint = type === 'screener' ? '/api/etf/screener' : '/api/etf/list';
    const res  = await fetch(endpoint);
    const etfs = await res.json();

    if (!etfs || etfs.error || !etfs.length) {
      cont.innerHTML = '<div class="loading-box">⚠️ ETF data available nahi</div>';
      return;
    }

    const isScreener = type === 'screener';
    // Get unique categories for filter dropdown
    const cats = [...new Set(etfs.map(e => e.index_cat || _guessEtfCat(e.symbol, e.name)).filter(Boolean))].sort();

    cont.innerHTML = `
      ${isScreener ? `<div style="background:rgba(77,142,255,0.06);border:1px solid rgba(77,142,255,0.2);border-radius:10px;padding:10px 16px;margin-bottom:12px;font-size:12px;color:var(--subtext)">
        🔍 <b style="color:var(--accent)">ETF Screener</b> — Volume > 10K + Change > -5% + Sorted by % change
      </div>` : ''}

      <!-- Category Filter -->
      <div style="display:flex;align-items:center;gap:10px;margin-bottom:12px;flex-wrap:wrap">
        <span style="font-size:12px;color:var(--subtext);font-weight:600">Filter by Category:</span>
        <select id="etf-cat-filter" onchange="filterEtfTable()"
          style="background:var(--card2);border:1px solid var(--border);color:var(--text);
                 padding:6px 12px;border-radius:6px;font-size:13px;outline:none;cursor:pointer">
          <option value="">All Categories</option>
          ${cats.map(c => `<option value="${escHTML(c)}">${escHTML(c)}</option>`).join('')}
        </select>
        <span id="etf-count" style="font-size:12px;color:var(--subtext)">${etfs.length} ETFs</span>
      </div>

      <div class="etf-table-wrap">
        <table class="market-table" id="etf-main-table">
          <thead><tr>
            <th>#</th><th>Symbol</th><th>Name</th><th>Index/Category</th>
            <th>Price</th><th>Change %</th><th>Volume</th>
          </tr></thead>
          <tbody id="etf-tbody">
            ${etfs.map((e, i) => {
              const chg = parseFloat(e.chg) || 0;
              const cls = chg >= 0 ? 'up-col' : 'dn-col';
              const cat = e.index_cat || _guessEtfCat(e.symbol, e.name);
              const catCol = etfCatColor(cat);
              return `<tr data-cat="${escHTML(cat)}" onclick="quickLoad('${escHTML(e.symbol)}')">
                <td class="etf-row-num" style="color:var(--subtext)">${i+1}</td>
                <td class="sym-col">${escHTML(e.symbol)}</td>
                <td style="color:var(--subtext);font-size:12px">${escHTML((e.name||'').substring(0,30))}</td>
                <td><span style="background:${catCol}22;color:${catCol};padding:2px 8px;border-radius:4px;font-size:11px;font-weight:600">${escHTML(cat||'—')}</span></td>
                <td>₹${fmtNum(e.ltp)}</td>
                <td class="${cls}">${chg >= 0 ? '▲' : '▼'} ${Math.abs(chg).toFixed(2)}%</td>
                <td style="color:var(--subtext)">${fmtVol(e.vol)}</td>
              </tr>`;
            }).join('')}
          </tbody>
        </table>
      </div>`;
  } catch(e) {
    cont.innerHTML = `<div class="loading-box" style="color:var(--red)">❌ ${escHTML(e.message)}</div>`;
  }
}

// ETF RSI/Scanner table filter
function filterEtfRsiTable() {
  const sel = document.getElementById('etf-rsi-cat-filter');
  const cnt = document.getElementById('etf-rsi-count');
  if (!sel) return;
  const val = sel.value;
  const rows = document.querySelectorAll('#etf-rsi-tbody tr');
  let visible = 0;
  rows.forEach(row => {
    const cat = row.getAttribute('data-cat') || '';
    const show = !val || cat === val;
    row.style.display = show ? '' : 'none';
    if (show) {
      visible++;
      const numCell = row.querySelector('.etf-rsi-num');
      if (numCell) numCell.textContent = visible;
    }
  });
  if (cnt) cnt.textContent = `${visible} ETFs${val ? ' in ' + val : ''}`;
}

// ETF category filter — no server call, pure JS
function filterEtfTable() {
  const sel = document.getElementById('etf-cat-filter');
  const cnt = document.getElementById('etf-count');
  if (!sel) return;
  const val = sel.value;
  const rows = document.querySelectorAll('#etf-tbody tr');
  let visible = 0;
  rows.forEach((row, i) => {
    const cat = row.getAttribute('data-cat') || '';
    const show = !val || cat === val;
    row.style.display = show ? '' : 'none';
    if (show) {
      visible++;
      // Re-number visible rows
      const numCell = row.querySelector('.etf-row-num');
      if (numCell) numCell.textContent = visible;
    }
  });
  if (cnt) cnt.textContent = `${visible} ETFs${val ? ' in ' + val : ''}`;
}

// ETF category color coding
function etfCatColor(cat) {
  const map = {
    'NIFTY 50':'#4D8EFF','NIFTY NEXT 50':'#7B6FE8','BANK':'#FF9500',
    'IT':'#00E6A8','MIDCAP':'#FFD700','SMALLCAP':'#FF6B6B',
    'PHARMA':'#00CC88','FMCG':'#FF8C42','AUTO':'#4FC3F7',
    'INFRA':'#A8E063','METAL':'#B0BEC5','ENERGY':'#FFB347',
    'REALTY':'#CE93D8','GOLD':'#FFD700','SILVER':'#B0BEC5',
    'LIQUID':'#80CBC4','DEBT':'#90CAF9','INTL':'#F48FB1',
    'PSU':'#FFCC02','DIVIDEND':'#A5D6A7','FACTOR':'#9B6FE8',
    'OTHER':'#8B92B8',
  };
  return map[cat] || '#8B92B8';
}

// Client-side ETF category guess (fallback when server doesn't provide)
function _guessEtfCat(symbol, name) {
  const s = ((symbol||'') + ' ' + (name||'')).toUpperCase();
  if (/NIFTY50|NIFTY 50|N50|NIFTYBEES|JUNIORBEES/.test(s)) return 'NIFTY 50';
  if (/BANK|BANKBEES/.test(s)) return 'BANK';
  if (/ITBEES|NIFTYIT|\bIT\b/.test(s)) return 'IT';
  if (/MIDCAP|MID150/.test(s)) return 'MIDCAP';
  if (/SMALLCAP|SMALL/.test(s)) return 'SMALLCAP';
  if (/PHARMA|HEALTH/.test(s)) return 'PHARMA';
  if (/GOLD|GOLDBEES/.test(s)) return 'GOLD';
  if (/SILVER/.test(s)) return 'SILVER';
  if (/LIQUID|OVERNIGHT/.test(s)) return 'LIQUID';
  if (/DEBT|BOND|GILT/.test(s)) return 'DEBT';
  if (/NASDAQ|US|WORLD|GLOBAL/.test(s)) return 'INTL';
  return 'OTHER';
}

// ── IPO Page (loaded via nav if added) ────────
async function loadIpo() {
  const cont = document.getElementById('ipo-content');
  if (!cont) return;
  cont.innerHTML = '<div class="loading-box">⏳ IPO data load ho rahi hai...</div>';
  try {
    const res  = await fetch('/api/ipo');
    const ipos = await res.json();
    if (ipos && ipos.loading) {
      cont.innerHTML = '<div class="loading-box">⏳ IPO data fetch ho raha hai (pehli baar 30-60 sec lagte hain)... apne aap retry hoga</div>';
      setTimeout(loadIpo, 8000); return;
    }
    if (!ipos || ipos.error || !ipos.length) {
      const why = ipos && ipos.error ? escHTML(ipos.error) : 'khali list';
      cont.innerHTML = '<div class="loading-box">⚠️ IPO data nahi mila<br><small style="opacity:.7">' + why + '</small></div>';
      return;
    }
    cont.innerHTML = ipos.map(ipo => {
      const statusCol = ipo.status === 'Open' ? 'var(--green)' : ipo.status === 'Upcoming' ? 'var(--yellow)' : 'var(--subtext)';
      const scoreCol  = ipo.score >= 5 ? 'var(--green)' : ipo.score >= 3 ? 'var(--yellow)' : 'var(--red)';
      const gmpCol    = ipo.gmp > 0 ? 'var(--green)' : ipo.gmp < 0 ? 'var(--red)' : 'var(--subtext)';
      return `<div class="ipo-card" style="background:var(--card);border-radius:12px;padding:16px;margin-bottom:12px;border:1px solid var(--border)">
        <div style="display:flex;justify-content:space-between;align-items:flex-start;flex-wrap:wrap;gap:8px">
          <div>
            <div style="font-size:16px;font-weight:700">${escHTML(ipo.company)}</div>
            <div style="font-size:12px;color:var(--subtext);margin-top:4px">
              ${escHTML(ipo.category)} • ${escHTML(ipo.open_date)} → ${escHTML(ipo.close_date)}
            </div>
          </div>
          <div style="text-align:right">
            <div style="font-size:13px;font-weight:700;color:${statusCol}">${escHTML(ipo.status)}</div>
            <div style="font-size:20px;font-weight:800;color:${scoreCol}">${ipo.score}/10</div>
          </div>
        </div>
        <div style="display:flex;gap:16px;flex-wrap:wrap;margin-top:12px;font-size:13px">
          <div><span style="color:var(--subtext)">Price: </span><b>${escHTML(ipo.price_band || 'N/A')}</b></div>
          <div><span style="color:var(--subtext)">Size: </span><b>₹${ipo.issue_size || 'N/A'}Cr</b></div>
          <div><span style="color:var(--subtext)">GMP: </span><b style="color:${gmpCol}">${ipo.gmp !== null ? '₹'+ipo.gmp : 'N/A'}</b></div>
          <div><span style="color:var(--subtext)">Subscribed: </span><b>${ipo.subscription ? ipo.subscription.toFixed(1)+'x' : 'N/A'}</b></div>
        </div>
        <div style="margin-top:10px;font-size:11px;color:var(--subtext)">
          ${(ipo.score_reasons || []).join(' &nbsp;|&nbsp; ')}
        </div>
      </div>`;
    }).join('');
  } catch(e) {
    cont.innerHTML = `<div class="loading-box" style="color:var(--red)">❌ ${escHTML(e.message)}</div>`;
  }
}

// ── News & Docs (right panel) ──────────────────
async function loadNews(sym) {
  if (!sym) return;
  try {
    const res  = await fetch(`/api/news/${sym}`);
    const data = await res.json();
    const news = data.news || [];
    const docs = data.docs || [];

    let html = '';
    if (news.length) {
      html += `<div class="section-hdr" style="margin-top:8px">📰 Announcements</div>`;
      html += news.map(n => `<div style="padding:8px 4px;border-bottom:1px solid var(--border)">
        <a href="${escHTML(n.link)}" target="_blank" style="color:var(--text);text-decoration:none;font-size:12px;line-height:1.4">${escHTML(n.title)}</a>
        <div style="font-size:10px;color:var(--subtext);margin-top:3px">${escHTML(n.date)}</div>
      </div>`).join('');
    }
    if (docs.length) {
      html += `<div class="section-hdr" style="margin-top:12px">📄 Annual Reports</div>`;
      html += docs.map(d => `<div style="padding:8px 4px;border-bottom:1px solid var(--border)">
        <a href="${escHTML(d.link)}" target="_blank" style="color:var(--accent);text-decoration:none;font-size:12px">📥 ${escHTML(d.title)}</a>
      </div>`).join('');
    }
    if (!html) html = '<div style="padding:12px 4px;color:var(--subtext);font-size:12px">Koi news/docs nahi mili</div>';

    // Inject into panel body if news section exists
    const newsEl = document.getElementById('news-section');
    if (newsEl) newsEl.innerHTML = html;
  } catch {}
}

// ══════════════════════════════════════════════
// HEATMAP — Index categories + Stock heatmap
// ══════════════════════════════════════════════

// Share a single in-flight request across the strip, category and side panel.
let pendingIndices;
function indicesSnapshot() {
  if (!pendingIndices) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 20000);
    pendingIndices = fetch('/api/indices', {signal:controller.signal})
      .then(r => r.json()).then(rows => {
        if (!Array.isArray(rows) || !rows.length) throw new Error('Index data unavailable');
        return rows;
      }).finally(() => { clearTimeout(timer); pendingIndices = null; });
  }
  return pendingIndices;
}

function changeNumber(row) {
  const value = String(row.chg ?? '').trim().replace(/%$/, '');
  return value && Number.isFinite(Number(value)) ? Number(value) : null;
}

function refreshOverview() {
  loadIndices();
  rpIndicesLoaded = false;
  loadRpIndices();
  if (activeHome !== 'tradelog') switchHomeTab(activeHome);
  else if (window._tlSubTab !== 'alerts') renderTradeLog();
}

async function loadHeatmap(cat) {
  const cont = document.getElementById('home-tab-content');
  const version = homeVersion;
  cont.innerHTML = '<div class="loading-box">Indices load ho rahe hain…</div>';
  try {
    const rows = await indicesSnapshot();
    if (version !== homeVersion) return;
    const filtered = rows.filter(r => r.cat === cat);
    if (!filtered.length) throw new Error('Empty category');
    renderIndexHeatmap(cat, filtered, cont);
  } catch {
    if (version === homeVersion) cont.innerHTML = '<div class="loading-box">Index data nahi mila. <button class="dash-action" onclick="refreshOverview()">Retry</button></div>';
  }
}

function renderIndexHeatmap(cat, rows, cont) {
  const names = {broad:'Broad market',sectoral:'Sectoral',thematic:'Thematic',strategy:'Strategy'};
  const sorted = rows.map(r => ({...r, delta:changeNumber(r)}))
    .sort((a,b) => (b.delta ?? -Infinity) - (a.delta ?? -Infinity));
  const up = sorted.filter(r => r.delta > 0).length;
  const down = sorted.filter(r => r.delta < 0).length;
  const flat = sorted.filter(r => r.delta === 0).length;
  const missing = rows.length - up - down - flat;
  const scale = Math.max(0.01, ...sorted.map(r => Math.abs(r.delta)));
  cont.innerHTML = `
    <section class="map-card">
      <div class="map-head"><div><h3>${names[cat]} indices</h3>
        <p>Index select karo aur uske stocks dekho.</p></div>
        <div class="breadth">
          <div><span class="rise">↗ ${up} up</span><span>${flat} flat</span><span class="fall">↘ ${down} down</span>${missing ? '<span>'+missing+' N/A</span>':''}</div>
          <div class="breadth-bar"><i style="width:${100*up/rows.length}%"></i><i style="width:${100*down/rows.length}%"></i></div>
        </div>
        <button class="dash-action" id="map-mode">${tileView ? 'List view' : 'Heatmap'}</button>
      </div>
      <div class="map-items${tileView ? ' as-tiles' : ''}">
      <div class="map-line map-label"><span>Index</span><span>Last price</span><span class="bar-space">Relative move</span><span>Change</span></div>
      ${sorted.map(r => {
        const c = r.delta;
        const tone = c > 0 ? 'rise' : c < 0 ? 'fall' : '';
        return `<button class="map-line" data-index="${escHTML(r.name)}" style="--tile:${c ? heatmapColor(c) : 'var(--card2)'}">
          <strong>${escHTML(r.name)}</strong><span>${r.last ? fmtNum(r.last) : '—'}</span>
          <span class="bar-space ${tone}"><i style="width:${Math.abs(c)*50/scale}%;${c<0?'right':'left'}:50%"></i></span>
          <strong class="${tone}">${c === null ? '—' : (c>0?'+':'')+c.toFixed(2)+'%'}</strong></button>`;
      }).join('')}
      </div>
    </section>`;
  cont.querySelector('#map-mode').onclick = event => {
    tileView = !tileView;
    cont.querySelector('.map-items').classList.toggle('as-tiles', tileView);
    event.currentTarget.textContent = tileView ? 'List view' : 'Heatmap';
  };
  cont.querySelectorAll('[data-index]').forEach(btn =>
    btn.onclick = () => loadIndexStocks(btn.dataset.index));
}

async function loadIndexStocks(indexName) {
  const cont = document.getElementById('home-tab-content');
  const version = ++homeVersion;

  cont.innerHTML = `<div class="loading-box">⏳ ${escHTML(indexName)} ke stocks load ho rahe hain...</div>`;

  try {
    const res  = await fetch(`/api/index-stocks?index=${encodeURIComponent(indexName)}`);
    const rows = await res.json();
    if (version !== homeVersion) return;

    if (!rows || rows.error || !rows.length) {
      cont.innerHTML = `<div class="loading-box"><button class="dash-action" onclick="heatmapGoBack()">← Back</button> ${escHTML(indexName)} ke stocks nahi mile</div>`;
      return;
    }

    const sorted = [...rows].sort((a,b) => b.chg - a.chg);

    cont.innerHTML = `
      <div class="heatmap-section-hdr">
        <button class="heatmap-back-btn" onclick="heatmapGoBack()">◀ Back</button>
        <div style="font-size:14px;font-weight:700">📊 ${escHTML(indexName)} <span style="color:var(--subtext);font-size:12px">(${rows.length} stocks)</span></div>
        <div style="font-size:11px;color:var(--subtext)">Stock click → Analyze</div>
      </div>
      <div class="stock-heatmap-grid">
        ${sorted.map(r => {
          const chg = parseFloat(r.chg) || 0;
          const bg  = heatmapColor(chg);
          return `<div class="stock-heatmap-tile" style="background:${bg}" onclick="quickLoad('${escHTML(r.symbol)}')">
            <div class="sht-sym">${escHTML(r.symbol)}</div>
            <div class="sht-ltp">${r.ltp ? '₹'+fmtNum(r.ltp) : ''}</div>
            <div class="sht-chg">${chg >= 0 ? '+' : ''}${chg.toFixed(2)}%</div>
          </div>`;
        }).join('')}
      </div>`;
  } catch(e) {
    if (version !== homeVersion) return;
    cont.innerHTML = `<div class="loading-box" style="color:var(--red)">❌ ${escHTML(e.message)}</div>`;
  }
}

function heatmapGoBack() {
  switchHomeTab(activeHome);
}

function heatmapColor(chg) {
  if (chg >=  3) return '#005000';
  if (chg >=  1) return '#1B5E20';
  if (chg >=  0) return '#2E7D32';
  if (chg >= -1) return '#7B1A1A';
  if (chg >= -3) return '#B71C1C';
  return '#4A0000';
}

// ══════════════════════════════════════════════
// IPO HUB — Left list + Right detail
// ══════════════════════════════════════════════
let ipoSelected = null;

async function loadIpo() {
  const cont = document.getElementById('ipo-content');
  if (!cont) return;

  cont.innerHTML = `
    <div class="ipo-layout">
      <div class="ipo-left">
        <div style="background:#130D1A;padding:8px 10px;font-size:12px;font-weight:700;color:#C678FF;border-bottom:1px solid var(--border)">
          🚀 IPO List
        </div>
        <div class="ipo-filter-row" id="ipo-filters">
          <button class="ipo-filter-btn active" onclick="ipoFilter('All',this)">All</button>
          <button class="ipo-filter-btn" onclick="ipoFilter('Open',this)" style="color:var(--green)">🟢 Open</button>
          <button class="ipo-filter-btn" onclick="ipoFilter('Upcoming',this)" style="color:var(--yellow)">🟡 Next</button>
          <button class="ipo-filter-btn" onclick="ipoFilter('Closed',this)" style="color:#888">⬛ Done</button>
        </div>
        <div class="ipo-list-scroll" id="ipo-list-scroll">
          <div class="loading-box">⏳ Loading IPOs...</div>
        </div>
      </div>
      <div class="ipo-right" id="ipo-right">
        <div style="display:flex;flex-direction:column;align-items:center;justify-content:center;height:100%;color:var(--subtext);padding:40px">
          <div style="font-size:48px;margin-bottom:12px">🚀</div>
          <div style="font-size:16px;font-weight:600;color:var(--text);margin-bottom:8px">Koi IPO select karo</div>
          <div style="font-size:13px;text-align:center">Left panel se IPO pe click karo<br>Score + details yahan dikhenge</div>
        </div>
      </div>
    </div>`;

  try {
    const res  = await fetch('/api/ipo');
    ipoAllData = await res.json();
    if (ipoAllData && ipoAllData.loading) {
      document.getElementById('ipo-list-scroll').innerHTML = '<div class="loading-box">⏳ IPO data fetch ho raha hai (pehli baar 30-60 sec)...<br><small style="opacity:.7">apne aap retry hoga</small></div>';
      setTimeout(() => { if (document.getElementById('ipo-list-scroll')) loadIpo(); }, 8000); return;
    }
    if (!ipoAllData || ipoAllData.error || !Array.isArray(ipoAllData) || !ipoAllData.length) {
      const why = ipoAllData && ipoAllData.error ? escHTML(ipoAllData.error) : 'khali list';
      document.getElementById('ipo-list-scroll').innerHTML = '<div class="loading-box">⚠️ IPO data nahi mila<br><small style="opacity:.7">' + why + '</small></div>';
      return;
    }
    renderIpoList(ipoAllData);
    // Auto-select first IPO
    if (ipoAllData.length > 0) renderIpoDetail(ipoAllData[0]);
  } catch(e) {
    document.getElementById('ipo-list-scroll').innerHTML = `<div class="loading-box" style="color:var(--red)">❌ ${escHTML(e.message)}</div>`;
  }
}

function ipoFilter(status, btn) {
  document.querySelectorAll('.ipo-filter-btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  const filtered = status === 'All' ? ipoAllData : ipoAllData.filter(i => i.status === status);
  renderIpoList(filtered);
}

function renderIpoList(ipos) {
  const cont = document.getElementById('ipo-list-scroll');
  if (!ipos || !ipos.length) {
    cont.innerHTML = '<div class="loading-box" style="font-size:12px">Koi IPO nahi mila</div>';
    return;
  }

  let lastStatus = null;
  const statusNames = {Open:'Currently Open', Upcoming:'Upcoming', Closed:'Recently Closed'};
  const statusIcons = {Open:'🟢', Upcoming:'🟡', Closed:'⬛'};

  cont.innerHTML = ipos.map(ipo => {
    const status = ipo.status || 'Upcoming';
    const sc = status === 'Open' ? 'var(--green)' : status === 'Upcoming' ? 'var(--yellow)' : '#888';
    const score = ipo.score || 0;
    const scoreCol = score >= 7 ? 'var(--green)' : score >= 5 ? 'var(--yellow)' : score >= 3 ? 'var(--orange)' : 'var(--red)';
    const catCol = ipo.category === 'Mainboard' ? 'var(--accent)' : 'var(--orange)';
    const gmp = ipo.gmp;
    const pn  = ipo.price_num || 0;
    let gmpHtml = '';
    if (gmp !== null && gmp !== undefined && pn) {
      const gp = (gmp/pn)*100;
      const gc = gmp > 0 ? 'var(--green)' : 'var(--red)';
      gmpHtml = `<div class="ipo-row-gmp" style="color:${gc}">GMP ₹${gmp > 0 ? '+' : ''}${gmp} (${gp > 0 ? '+' : ''}${gp.toFixed(1)}%)</div>`;
    }

    let divider = '';
    if (status !== lastStatus) {
      lastStatus = status;
      divider = `<div style="background:#0D0D1A;padding:5px 10px;font-size:10px;font-weight:700;color:${sc}">${statusIcons[status]} ${statusNames[status] || status}</div>`;
    }

    return `${divider}<div class="ipo-row" id="ipo-row-${escHTML(ipo.company.replace(/\s/g,'_'))}" onclick="selectIpo(this,'${escHTML(ipo.company)}')">
      <div style="display:flex;justify-content:space-between;align-items:flex-start">
        <div style="flex:1;min-width:0">
          <span class="ipo-cat-badge" style="background:${catCol}">${escHTML(ipo.category || 'IPO')}</span>
          <div class="ipo-row-name">${escHTML(ipo.company)}</div>
          <div class="ipo-row-date">${escHTML(ipo.open_date || '')} ${ipo.close_date ? '→ '+ipo.close_date : ''}</div>
          ${gmpHtml}
        </div>
        <div class="ipo-score-badge" style="background:${scoreCol};margin-left:8px;flex-shrink:0">${score}/10</div>
      </div>
    </div>`;
  }).join('');
}

function selectIpo(el, company) {
  document.querySelectorAll('.ipo-row').forEach(r => r.classList.remove('selected'));
  el.classList.add('selected');
  const ipo = ipoAllData.find(i => i.company === company);
  if (ipo) renderIpoDetail(ipo);
}

function renderIpoDetail(ipo) {
  const cont = document.getElementById('ipo-right');
  if (!cont) return;

  const score = ipo.score || 0;
  const scoreCol = score >= 7 ? 'var(--green)' : score >= 5 ? 'var(--yellow)' : score >= 3 ? 'var(--orange)' : 'var(--red)';
  const verdict  = score >= 7 ? '✅ APPLY karo!' : score >= 5 ? '⚠️ Consider karo' : score >= 3 ? '⚠️ Risky hai' : '❌ Skip karo';
  const statusCol = ipo.status === 'Open' ? 'var(--green)' : ipo.status === 'Upcoming' ? 'var(--yellow)' : '#888';
  const catCol    = ipo.category === 'Mainboard' ? 'var(--accent)' : 'var(--orange)';

  const gmp = ipo.gmp;
  const pn  = ipo.price_num || 0;
  let gmpStr = 'N/A', gmpCol = 'var(--subtext)';
  if (gmp !== null && gmp !== undefined && pn) {
    const gp = (gmp/pn)*100;
    gmpStr = `₹${gmp > 0 ? '+' : ''}${gmp} (${gp > 0 ? '+' : ''}${gp.toFixed(1)}%)`;
    gmpCol = gmp > 0 ? 'var(--green)' : 'var(--red)';
  }

  const sub = ipo.subscription;
  const subStr = sub ? `${sub.toFixed(1)}x subscribed` : 'N/A';
  const subCol = sub ? (sub > 10 ? 'var(--green)' : sub > 2 ? 'var(--yellow)' : 'var(--red)') : 'var(--subtext)';

  const detailUrl = ipo.detail_url || `https://ipowatch.in/${ipo.company.toLowerCase().replace(/\s+/g,'-')}-ipo-date-review-price-allotment-details/`;

  const reasons = ipo.score_reasons || [];

  cont.innerHTML = `
    <div style="padding:12px">
      <!-- Top card -->
      <div class="ipo-detail-card" style="border-color:${scoreCol}">
        <div style="display:flex;justify-content:space-between;align-items:flex-start;flex-wrap:wrap;gap:12px">
          <div style="flex:1">
            <div style="display:flex;gap:6px;margin-bottom:6px;flex-wrap:wrap">
              <span class="ipo-cat-badge" style="background:${catCol}">${escHTML(ipo.category || 'IPO')}</span>
              <span style="font-size:11px;font-weight:700;color:${statusCol};background:rgba(0,0,0,0.3);padding:2px 8px;border-radius:4px">${escHTML(ipo.status)}</span>
            </div>
            <div style="font-size:20px;font-weight:800;margin-bottom:6px">${escHTML(ipo.company)}</div>
            ${ipo.price_band ? `<div style="font-size:14px;color:var(--accent)">💰 Price: ${escHTML(ipo.price_band)}</div>` : ''}
          </div>
          <div style="text-align:center;background:${scoreCol};padding:12px 18px;border-radius:10px;color:black">
            <div style="font-size:28px;font-weight:900">${score}</div>
            <div style="font-size:11px;font-weight:700">/ 10</div>
            <div style="font-size:11px;margin-top:4px;font-weight:700">${verdict}</div>
          </div>
        </div>
      </div>

      <!-- Dates -->
      <div style="background:var(--card2);border-radius:8px;padding:10px 14px;margin-bottom:8px;display:flex;gap:20px;flex-wrap:wrap">
        <div><span style="color:var(--subtext);font-size:11px">📅 Open: </span><b style="color:var(--green)">${escHTML(ipo.open_date || 'TBD')}</b></div>
        <div><span style="color:var(--subtext);font-size:11px">📅 Close: </span><b style="color:var(--red)">${escHTML(ipo.close_date || 'TBD')}</b></div>
        ${ipo.est_listing ? `<div><span style="color:var(--subtext);font-size:11px">🎯 Listing: </span><b style="color:var(--accent)">${escHTML(ipo.est_listing)}</b></div>` : ''}
      </div>

      <!-- Info grid -->
      <div class="ipo-info-grid">
        <div class="ipo-info-cell">
          <div class="ipo-info-label">📈 GMP (Grey Market)</div>
          <div class="ipo-info-val" style="color:${gmpCol}">${gmpStr}</div>
        </div>
        <div class="ipo-info-cell">
          <div class="ipo-info-label">📊 Subscription</div>
          <div class="ipo-info-val" style="color:${subCol}">${subStr}</div>
        </div>
        <div class="ipo-info-cell">
          <div class="ipo-info-label">🏢 Issue Size</div>
          <div class="ipo-info-val">${ipo.issue_size ? '₹'+ipo.issue_size.toFixed(0)+'Cr' : 'N/A'}</div>
        </div>
        <div class="ipo-info-cell">
          <div class="ipo-info-label">📦 Lot Size</div>
          <div class="ipo-info-val" style="color:var(--subtext)">${ipo.lot_size ? ipo.lot_size+' shares' : 'N/A'}</div>
        </div>
        <div class="ipo-info-cell">
          <div class="ipo-info-label">📋 Registrar</div>
          <div class="ipo-info-val" style="color:var(--subtext);font-size:12px">${escHTML(ipo.registrar || 'N/A')}</div>
        </div>
        <div class="ipo-info-cell">
          <div class="ipo-info-label">🏷️ Category</div>
          <div class="ipo-info-val" style="color:${catCol}">${escHTML(ipo.category || 'N/A')}</div>
        </div>
      </div>

      <!-- Score breakdown -->
      <div class="ipo-score-breakdown">
        <div style="font-size:12px;font-weight:700;color:#C678FF;margin-bottom:10px">📊 Score Breakdown</div>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:4px">
          ${reasons.map(r => {
            const col = r.startsWith('✅') ? 'var(--green)' : r.startsWith('❌') ? 'var(--red)' : r.startsWith('⚠️') ? 'var(--yellow)' : 'var(--subtext)';
            return `<div style="font-size:11px;color:${col};padding:3px 0">${escHTML(r)}</div>`;
          }).join('')}
        </div>
        <div style="font-size:10px;color:#444;margin-top:8px">
          Score logic: GMP>20%(+2) GMP>0%(+1) Sub>10x(+2) Sub>2x(+1) Price≤₹500(+1) Mainboard(+1) Size>500Cr(+1) Good Reg(+1)
        </div>
      </div>

      <!-- Action buttons -->
      <a href="${escHTML(detailUrl)}" target="_blank" class="ipo-action-btn" style="background:#0A1A35;color:#4FC3F7">
        📋 IPO Full Details → ipowatch.in
        <div style="font-size:11px;font-weight:400;color:var(--subtext);margin-top:3px">Review • Price • Allotment • GMP • Listing details</div>
      </a>
      <a href="https://www.nseindia.com/companies-listing/corporate-filings-annual-reports" target="_blank" class="ipo-action-btn" style="background:#0A200A;color:var(--green)">
        📊 NSE Annual Reports & Filings
        <div style="font-size:11px;font-weight:400;color:var(--subtext);margin-top:3px">NSE pe list hone ke baad Annual Reports milenge</div>
      </a>
      ${ipo.registrar ? `
      <div style="background:#0A0A18;border-radius:8px;padding:12px;margin-top:8px">
        <div style="font-size:11px;font-weight:700;color:var(--subtext);margin-bottom:6px">ℹ️ Registrar kya karta hai?</div>
        <div style="font-size:11px;color:#555">IPO allotment aur refund <b style="color:var(--subtext)">${escHTML(ipo.registrar)}</b> handle karta hai. Allotment status check karne ke liye inki website pe jao.</div>
        ${getRegistrarUrl(ipo.registrar) ? `<a href="${getRegistrarUrl(ipo.registrar)}" target="_blank" class="ipo-action-btn" style="background:#0A1A20;color:#4FC3F7;margin-top:8px;font-size:12px">🔗 Check Allotment Status — ${escHTML(ipo.registrar)}</a>` : ''}
      </div>` : ''}
    </div>`;
}

function getRegistrarUrl(reg) {
  if (!reg) return null;
  const r = reg.toLowerCase();
  if (r.includes('kfin'))       return 'https://ipostatus.kfintech.com/';
  if (r.includes('link intime')) return 'https://linkintime.co.in/MIPO/Ipoallotment.html';
  if (r.includes('bigshare'))   return 'https://www.bigshareonline.com/IPOStatus.aspx';
  if (r.includes('skyline'))    return 'https://www.skylinerta.com/ipo.php';
  if (r.includes('cameo'))      return 'https://www.cameoindia.com/ipo/';
  return null;
}

// ── NSE Live button ────────────────────────────
function openNSELive() {
  const sym = currentSym;
  if (sym) window.open(`https://www.nseindia.com/get-quotes/equity?symbol=${sym}`, '_blank');
}

function openScreenerIn() {
  const url = currentData?.page_url;
  if (url) window.open(url.startsWith('http') ? url : 'https://www.screener.in' + url, '_blank');
  else if (currentSym) window.open(`https://www.screener.in/company/${currentSym}/`, '_blank');
}

function openMoneyControl() {
  const sym = currentSym;
  const name = currentData?.name || '';
  if (sym) {
    // MoneyControl search by company name or symbol
    const q = encodeURIComponent(name || sym);
    window.open(`https://www.moneycontrol.com/stocks/company_info/stock_news.php?sc_did=${sym}`, '_blank');
  }
}

function toggleConsolidated() {
  if (!currentSym) return;
  const isCons = currentData?.is_consolidated;
  if (isCons) loadStockByUrl(`https://www.screener.in/company/${currentSym}/`, currentData?.name || currentSym);
  else loadStockByUrl(`https://www.screener.in/company/${currentSym}/consolidated/`, currentData?.name || currentSym);
}

// ── Analysis Panel ────────────────────────────
function openAnalysisPanel(title) {
  document.getElementById('analysis-panel').style.display = 'flex';
  document.getElementById('panel-title').textContent = title;
  document.getElementById('panel-body').innerHTML = `
    <div class="loading-full">
      <div class="spinner"></div>
      <div>Stock data fetch ho rahi hai — <b>${escHTML(title)}</b></div>
    </div>`;
  document.getElementById('rpanel-indices').style.display = 'block';
  document.getElementById('rpanel-news').style.display = 'none';
}

function closeAnalysis() {
  document.getElementById('analysis-panel').style.display = 'none';
  currentData = null; currentSym = null; currentUrl = null;
  if (currentPriceChart) { currentPriceChart.destroy(); currentPriceChart = null; }
  // Restore previous page hash
  const prev = sessionStorage.getItem('prev_hash') || 'home';
  history.replaceState(null, '', '#' + prev);
}

// ── Panel Search (search bar inside analysis panel) ──
let panelSearchTimer = null;

function onPanelSearchInput() {
  clearTimeout(panelSearchTimer);
  const q = document.getElementById('panel-search-input').value.trim();
  if (q.length < 2) { closePanelDropdown(); return; }
  panelSearchTimer = setTimeout(() => fetchPanelSuggestions(q), 300);
}

async function fetchPanelSuggestions(q) {
  try {
    const res = await fetch(`/api/search?q=${encodeURIComponent(q)}`);
    const data = await res.json();
    showPanelDropdown(data);
  } catch { closePanelDropdown(); }
}

function showPanelDropdown(results) {
  const dd = document.getElementById('panel-search-dropdown');
  if (!results || !results.length) { closePanelDropdown(); return; }
  dd.innerHTML = results.map(r => {
    let sym = r.symbol || '';
    if (!sym && r.url) { const m = r.url.match(/\/company\/([^/]+)\//i); if (m) sym = m[1].toUpperCase(); }
    if (!sym) sym = r.name.split(' ')[0].toUpperCase();
    return `<div class="dd-item" onclick="loadFromPanelSearch('${escHTML(r.url)}','${escHTML(r.name)}')">
      <span class="sym">${escHTML(sym)}</span>
      <span class="name">${escHTML(r.name)}</span>
    </div>`;
  }).join('');
  dd.classList.add('open');
}

function closePanelDropdown() {
  const dd = document.getElementById('panel-search-dropdown');
  if (dd) dd.classList.remove('open');
}

function onPanelSearchKey(e) {
  if (e.key === 'Enter') {
    const q = document.getElementById('panel-search-input').value.trim();
    if (q) { closePanelDropdown(); loadStockBySymbol(q.toUpperCase()); document.getElementById('panel-search-input').value = ''; }
  }
  if (e.key === 'Escape') closePanelDropdown();
}

function loadFromPanelSearch(url, name) {
  closePanelDropdown();
  document.getElementById('panel-search-input').value = '';
  loadStockByUrl(url, name);
}

// ══════════════════════════════════════════════
// RIGHT PANEL — Indices + News
// ══════════════════════════════════════════════
async function loadRpIndices() {
  if (rpIndicesLoaded) return;
  try {
    const rows = await indicesSnapshot();
    if (!rows || rows.error) return;

    const cats = {broad:'broad', sectoral:'sectoral', thematic:'thematic', strategy:'strategy'};
    for (const [cat, key] of Object.entries(cats)) {
      const filtered = rows.filter(r => r.cat === cat).sort((a,b) => b.chg - a.chg);
      const cntEl = document.getElementById(`rp-cnt-${cat}`);
      const rowsEl = document.getElementById(`rp-rows-${cat}`);
      if (cntEl) cntEl.textContent = filtered.length;
      if (rowsEl) {
        rowsEl.innerHTML = filtered.map(r => {
          const chg = parseFloat(r.chg) || 0;
          const col = chg >= 0 ? 'var(--green)' : 'var(--red)';
          const disp = r.name.replace(/^NIFTY\s*/i,'').replace(/\s*INDEX$/i,'').substring(0,20);
          return `<div class="rp-idx-row" onclick="loadIndexStocksFromRp('${escHTML(r.name)}')">
            <span class="rp-idx-name">${escHTML(disp)}</span>
            <span class="rp-idx-chg" style="color:${col}">${chg >= 0 ? '+' : ''}${chg.toFixed(2)}%</span>
          </div>`;
        }).join('');
      }
    }
    rpIndicesLoaded = true;
  } catch(e) { console.log('rpanel indices error:', e); }
}

function refreshRpanel() {
  rpIndicesLoaded = false;
  if (currentSym) {
    loadRpNews(currentSym, currentData?.name || currentSym);
  } else {
    loadRpIndices();
  }
}

function toggleRpSection(cat) {
  const rows = document.getElementById(`rp-rows-${cat}`);
  const arr  = document.getElementById(`rp-arr-${cat}`);
  if (!rows) return;
  const isOpen = rows.style.display !== 'none';
  rows.style.display = isOpen ? 'none' : 'block';
  if (arr) arr.textContent = isOpen ? '▸' : '▾';
}

async function loadRpNews(sym, companyName) {
  // Switch rpanel to news mode
  document.getElementById('rpanel-indices').style.display = 'none';
  document.getElementById('rpanel-news').style.display = 'block';
  const cont = document.getElementById('rpanel-news');
  cont.innerHTML = '<div style="padding:16px;color:var(--subtext);font-size:12px">⏳ Loading...</div>';

  try {
    const res  = await fetch(`/api/news/${sym}`);
    const data = await res.json();
    const news = data.news || [];
    const docs = data.docs || [];

    let html = '';

    // NSE Announcements
    html += `<div style="background:#0A1A35;padding:7px 10px;font-size:11px;font-weight:700;color:var(--accent);border-bottom:1px solid var(--border)">📢 NSE Announcements (Top 5)</div>`;
    if (news.length) {
      html += news.map(n => `<div class="rp-news-item">
        <a href="${escHTML(n.link)}" target="_blank">${escHTML(n.title)}</a>
        <div class="rp-news-date">NSE &nbsp;•&nbsp; ${escHTML(n.date)}</div>
      </div>`).join('');
    } else {
      html += '<div style="padding:10px;color:var(--subtext);font-size:11px">Announcements load nahi hui</div>';
    }

    // Annual Reports
    html += `<div style="background:#0A2A0A;padding:7px 10px;font-size:11px;font-weight:700;color:var(--green);border-bottom:1px solid var(--border);margin-top:4px">📋 Annual Reports (NSE)</div>`;
    if (docs.length) {
      html += docs.map(d => `<div class="rp-doc-item">
        <a href="${escHTML(d.link)}" target="_blank">📄 ${escHTML(d.title)}</a>
      </div>`).join('');
    } else {
      html += '<div style="padding:10px;color:var(--subtext);font-size:11px">Reports load nahi hui</div>';
    }

    // Quick links
    html += `<div style="padding:8px 0;border-top:1px solid var(--border);margin-top:6px">`;
    const encSym = encodeURIComponent(sym);
    const encCo  = encodeURIComponent(companyName || sym);
    html += `<a href="https://www.nseindia.com/companies-listing/corporate-filings-announcements?symbol=${encSym}" target="_blank" class="rp-link-btn" style="background:#1A2A4A;color:var(--accent)">🔗 NSE Corporate Filings</a>`;
    html += `<a href="https://www.bseindia.com/corporates/ann.html?scripcd=&company=${encCo}&Submit=Search" target="_blank" class="rp-link-btn" style="background:#2A1A00;color:var(--yellow)">🔗 BSE Announcements</a>`;
    html += `<a href="https://www.tradingview.com/chart/?symbol=NSE%3A${encSym}" target="_blank" class="rp-link-btn" style="background:#1A2A1A;color:var(--green)">📈 TradingView Chart</a>`;
    html += `</div>`;

    // Back to indices button
    html += `<div style="padding:6px 8px;border-top:1px solid var(--border)">
      <button class="btn-sm" style="width:100%;text-align:center" onclick="showRpIndices()">📊 Back to Indices</button>
    </div>`;

    cont.innerHTML = html;
  } catch(e) {
    cont.innerHTML = `<div style="padding:12px;color:var(--red);font-size:11px">❌ ${escHTML(e.message)}</div>`;
  }
}

function showRpIndices() {
  document.getElementById('rpanel-indices').style.display = 'block';
  document.getElementById('rpanel-news').style.display = 'none';
  loadRpIndices();
}

function loadIndexStocksFromRp(indexName) {
  if (document.getElementById('analysis-panel').style.display !== 'none') closeAnalysis();
  showPageOnly('home');
  if (activeHome === 'tradelog') activeHome = 'broad';
  history.replaceState(null, '', '#home-' + activeHome);
  sessionStorage.setItem('prev_hash', 'home-' + activeHome);
  document.querySelectorAll('#home-tabs .atab').forEach(b => {
    b.classList.remove('active');
    b.setAttribute('aria-pressed', 'false');
  });
  loadIndexStocks(indexName);
}

// ── Toast ──────────────────────────────────────
function showToast(msg, isError = false) {
  let toast = document.getElementById('toast');
  if (!toast) {
    toast = document.createElement('div');
    toast.id = 'toast';
    toast.style.cssText = `
      position:fixed;bottom:24px;right:24px;z-index:9999;
      background:var(--card);border:1px solid var(--border);
      color:var(--text);padding:12px 20px;border-radius:10px;
      font-size:13px;font-weight:600;
      box-shadow:0 4px 20px rgba(0,0,0,0.5);
      transition:opacity 0.3s;pointer-events:none;
    `;
    document.body.appendChild(toast);
  }
  toast.textContent = msg;
  toast.style.borderColor = isError ? 'var(--red)' : 'var(--green)';
  toast.style.opacity = '1';
  clearTimeout(toast._timer);
  toast._timer = setTimeout(() => { toast.style.opacity = '0'; }, 2500);
}

// ── Helpers ────────────────────────────────────
function fmtNum(v) {
  if (v === null || v === undefined || isNaN(v)) return '—';
  const n = parseFloat(v);
  if (n >= 1e7)  return (n/1e7).toFixed(2) + 'Cr';
  if (n >= 1e5)  return (n/1e5).toFixed(2) + 'L';
  if (n >= 1000) return n.toLocaleString('en-IN', {maximumFractionDigits:2});
  return n.toFixed(2);
}

function fmtVol(v) {
  if (!v) return '—';
  const n = parseFloat(v);
  if (n >= 1e7) return (n/1e7).toFixed(2) + 'Cr';
  if (n >= 1e5) return (n/1e5).toFixed(2) + 'L';
  if (n >= 1e3) return (n/1e3).toFixed(1) + 'K';
  return n.toString();
}

function escHTML(str) {
  if (str === null || str === undefined) return '';
  return String(str)
    .replace(/&/g,'&amp;')
    .replace(/</g,'&lt;')
    .replace(/>/g,'&gt;')
    .replace(/"/g,'&quot;')
    .replace(/'/g,'&#39;');
}

// Close dropdown when clicking outside
document.addEventListener('click', e => {
  if (!e.target.closest('.search-wrap')) closeDropdown();
});

// ══════════════════════════════════════════════════════════════════════════════
// SCREENER.IN — My Screens + Explore + ChartInk tabs
// ══════════════════════════════════════════════════════════════════════════════

let _activeScreenerTab = 'myScreens';
let _activeMyScreen    = 'swing';
let _screenerPollTimer = null;

function initScreenerPage() {
  switchScreenerTab('myScreens');
}

function switchScreenerTab(tab, btn) {
  _activeScreenerTab = tab;
  ['myScreens','explore','chartink'].forEach(t => {
    const el = document.getElementById('screener-tab-' + t);
    if (el) el.style.display = 'none';
  });
  const active = document.getElementById('screener-tab-' + tab);
  if (active) active.style.display = '';

  document.querySelectorAll('#screener-tabs .pill').forEach(p => p.classList.remove('active'));
  if (btn) btn.classList.add('active');
  else {
    const pills = document.querySelectorAll('#screener-tabs .pill');
    const idx = ['myScreens','explore','chartink'].indexOf(tab);
    if (idx >= 0 && pills[idx]) pills[idx].classList.add('active');
  }

  history.replaceState(null, '', '#screener-' + tab);
  sessionStorage.setItem('prev_hash', 'screener-' + tab);

  if (tab === 'myScreens') {
    loadMyScreen(_activeMyScreen);
    pollScreenerStatus();
  } else if (tab === 'explore') {
    loadExploreGrid();
  } else if (tab === 'chartink') {
    loadScreenerList();
  }
}

// ── My Screens (Swing / Positional / Long Term) ───────────────────────────────

async function loadMyScreen(type, btn) {
  _activeMyScreen = type;

  ['swing','positional','longterm'].forEach(t => {
    const b = document.getElementById('scol-' + t);
    if (b) b.classList.toggle('active', t === type);
  });

  history.replaceState(null, '', '#screener-my-' + type);
  sessionStorage.setItem('prev_hash', 'screener-my-' + type);

  const container = document.getElementById('my-screen-result');
  container.innerHTML = '<div class="loading-box">⏳ Loading results...</div>';

  try {
    const res  = await fetch('/api/screener/results');
    const data = await res.json();

    const stocks = data[type] || [];
    const ts     = data.timestamp;

    // Update status bar
    const tsEl = document.getElementById('screener-last-scan');
    if (tsEl && ts) {
      const d = new Date(ts);
      tsEl.textContent = `Last scan: ${d.toLocaleDateString('en-IN')} ${d.toLocaleTimeString('en-IN', {hour:'2-digit',minute:'2-digit'})}`;
    }

    if (!stocks.length) {
      container.innerHTML = `
        <div class="loading-box" style="flex-direction:column;gap:12px">
          <div>📭 Koi results nahi hain</div>
          <div style="color:var(--subtext);font-size:13px">Pehle "Refresh Scan" click karo — screener.in se data fetch hoga</div>
          <button class="btn-scan" onclick="startScreenerScan()">🔄 Start Scan</button>
        </div>`;
      return;
    }

    container.innerHTML = renderScreenerTable(stocks, type);
  } catch(e) {
    container.innerHTML = `<div class="loading-box" style="color:var(--red)">❌ ${escHTML(e.message)}</div>`;
  }
}

function renderScreenerTable(stocks, type) {
  const typeLabels = {
    swing:      { icon:'⚡', label:'Swing', color:'var(--accent)' },
    positional: { icon:'📈', label:'Positional', color:'var(--yellow)' },
    longterm:   { icon:'🏆', label:'Long Term', color:'var(--green)' },
  };
  const info = typeLabels[type] || { icon:'🔍', label:type, color:'var(--accent)' };

  // Detect which columns are available
  const sample = stocks[0] || {};
  const hasCols = {
    price:    sample.current_price != null,
    mcap:     sample.market_cap    != null,
    roe:      sample.roe           != null,
    roce:     sample.roce          != null,
    pe:       sample.pe            != null,
    de:       sample.debt_to_equity!= null,
    promo:    sample.promoter_holding != null,
    pg5y:     sample.profit_growth_5y != null,
  };

  const fmtVal = (v, suffix='') => v != null ? `${fmtNum(v)}${suffix}` : '<span style="color:#444">—</span>';
  const colorPct = (v) => {
    if (v == null) return '<span style="color:#444">—</span>';
    const cls = v >= 0 ? 'up-col' : 'dn-col';
    return `<span class="${cls}">${v >= 0 ? '+' : ''}${fmtNum(v)}%</span>`;
  };
  const colorRatio = (v, good, bad) => {
    if (v == null) return '<span style="color:#444">—</span>';
    const cls = v <= bad ? 'dn-col' : v <= good ? '' : 'up-col';
    return `<span class="${cls}">${fmtNum(v)}</span>`;
  };

  return `
    <div style="display:flex;align-items:center;gap:12px;margin-bottom:12px;flex-wrap:wrap">
      <div class="section-hdr" style="margin:0;color:${info.color}">${info.icon} ${info.label} — ${stocks.length} stocks</div>
      <div style="font-size:12px;color:var(--subtext)">Click on any stock to analyze</div>
    </div>
    <div style="overflow-x:auto">
      <table class="market-table screener-in-table">
        <thead><tr>
          <th>#</th>
          <th>Symbol</th>
          <th>Company</th>
          ${hasCols.price ? '<th>CMP ₹</th>' : ''}
          ${hasCols.mcap  ? '<th>Mkt Cap</th>' : ''}
          ${hasCols.roe   ? '<th>ROE %</th>' : ''}
          ${hasCols.roce  ? '<th>ROCE %</th>' : ''}
          ${hasCols.pe    ? '<th>P/E</th>' : ''}
          ${hasCols.de    ? '<th>D/E</th>' : ''}
          ${hasCols.promo ? '<th>Promo %</th>' : ''}
          ${hasCols.pg5y  ? '<th>Profit 5Y %</th>' : ''}
          <th>Action</th>
        </tr></thead>
        <tbody>
          ${stocks.map((s, i) => {
            const sym  = s.symbol || '';
            const name = (s.name || sym).substring(0, 28);
            return `<tr onclick="quickLoad('${escHTML(sym)}')" style="cursor:pointer">
              <td style="color:var(--subtext)">${i+1}</td>
              <td class="sym-col">${escHTML(sym)}</td>
              <td style="color:var(--subtext);font-size:12px" title="${escHTML(s.name||'')}">
                ${escHTML(name)}${(s.name||'').length > 28 ? '…' : ''}
              </td>
              ${hasCols.price ? `<td style="font-weight:600">₹${fmtVal(s.current_price)}</td>` : ''}
              ${hasCols.mcap  ? `<td style="color:var(--subtext)">${s.market_cap != null ? fmtCr(s.market_cap) : '—'}</td>` : ''}
              ${hasCols.roe   ? `<td>${colorPct(s.roe)}</td>` : ''}
              ${hasCols.roce  ? `<td>${colorPct(s.roce)}</td>` : ''}
              ${hasCols.pe    ? `<td>${fmtVal(s.pe)}</td>` : ''}
              ${hasCols.de    ? `<td>${colorRatio(s.debt_to_equity, 1, 2)}</td>` : ''}
              ${hasCols.promo ? `<td>${fmtVal(s.promoter_holding, '%')}</td>` : ''}
              ${hasCols.pg5y  ? `<td>${colorPct(s.profit_growth_5y)}</td>` : ''}
              <td>
                <button class="btn-sm" onclick="event.stopPropagation();quickLoad('${escHTML(sym)}')"
                  style="padding:3px 8px;font-size:11px">📊 Analyze</button>
              </td>
            </tr>`;
          }).join('')}
        </tbody>
      </table>
    </div>`;
}

function fmtCr(v) {
  if (v == null) return '—';
  if (v >= 100000) return `${(v/100000).toFixed(1)}L Cr`;
  if (v >= 1000)   return `${(v/1000).toFixed(1)}K Cr`;
  return `${fmtNum(v)} Cr`;
}

async function startScreenerScan() {
  const btn = document.getElementById('btn-start-scan');
  const statusText = document.getElementById('screener-status-text');
  if (btn) { btn.disabled = true; btn.textContent = '⏳ Starting...'; }

  try {
    const res  = await fetch('/api/screener/start', { method: 'POST' });
    const data = await res.json();
    if (data.ok) {
      if (statusText) statusText.textContent = '🔄 Scan started...';
      pollScreenerStatus();
    } else {
      if (statusText) statusText.textContent = '⚠️ ' + (data.message || 'Could not start');
      if (btn) { btn.disabled = false; btn.textContent = '🔄 Refresh Scan'; }
    }
  } catch(e) {
    if (statusText) statusText.textContent = '❌ Error: ' + e.message;
    if (btn) { btn.disabled = false; btn.textContent = '🔄 Refresh Scan'; }
  }
}

async function pollScreenerStatus() {
  clearTimeout(_screenerPollTimer);
  try {
    const res  = await fetch('/api/screener/status');
    const prog = await res.json();
    const statusText = document.getElementById('screener-status-text');
    const btn        = document.getElementById('btn-start-scan');

    if (prog.cookies_ok === false) {
      if (statusText) statusText.innerHTML = '❌ Screener.in cookies expired — <code>screener_scraper.py</code> mein update karo';
      if (btn) { btn.disabled = false; btn.textContent = '🔄 Refresh Scan'; }
      return;
    }

    if (prog.running) {
      const pct = prog.total > 0 ? Math.round(prog.done / prog.total * 100) : 0;
      if (statusText) statusText.textContent = `🔄 ${prog.message || 'Scanning...'} (${pct}%)`;
      if (btn) { btn.disabled = true; btn.textContent = '⏳ Scanning...'; }
      _screenerPollTimer = setTimeout(pollScreenerStatus, 2000);
    } else {
      if (prog.status === 'done') {
        if (statusText) statusText.textContent = '✅ ' + (prog.message || 'Scan complete');
        loadMyScreen(_activeMyScreen);
      } else if (prog.status === 'error') {
        if (statusText) statusText.textContent = '❌ ' + (prog.message || 'Error');
      } else {
        if (statusText) statusText.textContent = '💤 Idle — click Refresh Scan to fetch latest data';
      }
      if (btn) { btn.disabled = false; btn.textContent = '🔄 Refresh Scan'; }
    }
  } catch(e) {
    clearTimeout(_screenerPollTimer);
  }
}

// ── Explore Screens ───────────────────────────────────────────────────────────

const EXPLORE_ICONS = {
  piotroski:      '🏅', magic_formula:  '✨', coffee_can:     '☕',
  quarterly_grow: '📈', fii_buying:     '🏦', bull_cartel:    '🐂',
  darvas:         '📦', golden_cross:   '✝️', capacity_exp:   '🏗️',
  debt_reduction: '📉', new_high:       '🚀', rsi_oversold:   '📊',
  growth_nodilute:'🌱', price_volume:   '⚡', chatgpt_swing:  '🤖',
  chatgpt_pos:    '🤖', chatgpt_lt:     '🤖', claude_swing:   '🔵',
  claude_pos:     '🔵', claude_lt:      '🔵', fund_swing:     '💎',
  fund_lt:        '💎',
};

async function loadExploreGrid() {
  const grid = document.getElementById('explore-grid');
  grid.innerHTML = '<div class="loading-box">⏳ Loading explore screens...</div>';
  try {
    const res     = await fetch('/api/screener/explore');
    const screens = await res.json();
    grid.innerHTML = screens.map(s =>
      `<div class="explore-card" onclick="loadExploreScreen('${escHTML(s.key)}', this)">
        <div class="ec-icon">${EXPLORE_ICONS[s.key] || '🔍'}</div>
        <div class="ec-label">${escHTML(s.label)}</div>
      </div>`
    ).join('');
  } catch(e) {
    grid.innerHTML = `<div class="loading-box" style="color:var(--red)">❌ ${escHTML(e.message)}</div>`;
  }
}

async function loadExploreScreen(key, cardEl) {
  // Highlight selected card
  document.querySelectorAll('.explore-card').forEach(c => c.classList.remove('active'));
  if (cardEl) cardEl.classList.add('active');

  const result = document.getElementById('explore-result');
  result.innerHTML = '<div class="loading-box">⏳ Fetching from screener.in...</div>';
  result.scrollIntoView({ behavior: 'smooth', block: 'nearest' });

  try {
    const res  = await fetch(`/api/screener/explore/${encodeURIComponent(key)}`);
    const data = await res.json();

    if (data.error) {
      result.innerHTML = `<div class="loading-box" style="color:var(--red)">❌ ${escHTML(data.error)}</div>`;
      return;
    }

    const stocks = data.stocks || [];
    if (!stocks.length) {
      result.innerHTML = '<div class="loading-box">📭 Koi stocks nahi mile is screen mein</div>';
      return;
    }

    result.innerHTML = renderScreenerTable(stocks, 'explore_' + key);
    // Fix header label for explore
    const hdr = result.querySelector('.section-hdr');
    if (hdr) hdr.innerHTML = `${EXPLORE_ICONS[key] || '🔍'} ${escHTML(data.label)} — ${stocks.length} stocks`;

  } catch(e) {
    result.innerHTML = `<div class="loading-box" style="color:var(--red)">❌ ${escHTML(e.message)}</div>`;
  }
}
