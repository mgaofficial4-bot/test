/* Flat-Top Hammer Desk PRO — Bright Mode Technical Terminal, Charts, Alerts & Paper Journal */

function makeChartView(defaultBars = 55) {
  return {
    defaultBars,
    viewOffset: -8,
    visibleBars: defaultBars,
    priceOffset: 0,
    priceZoom: 1,
    lastPriceSpan: 20,
    hoverIndex: null,
    hoverY: null,
    dragMode: null,
    dragStartX: 0,
    dragStartY: 0,
    dragStartOffset: -8,
  };
}

function resetChartView(view) {
  view.viewOffset = -8;
  view.visibleBars = view.defaultBars;
  view.priceOffset = 0;
  view.priceZoom = 1;
}

const state = {
  snapshot: null,
  soundEnabled: true,
  audioCtx: null,
  activeTab: "daily",
  selectedDate: "",
  analyticsScope: "day",
  analyticsFilter: "all",
  analyticsData: null,
  charts: {
    CE: makeChartView(55),
    PE: makeChartView(55),
  },
};

const el = {
  connBadge: document.getElementById("conn-badge"),
  brandRangeTag: document.getElementById("brand-range-tag"),
  statusText: document.getElementById("status-text"),
  spotPrice: document.getElementById("spot-price"),
  spotChange: document.getElementById("spot-change"),
  expirySelect: document.getElementById("expiry-select"),
  tfGroup: document.getElementById("tf-group"),
  sourceSelect: document.getElementById("source-select"),
  soundToggleBtn: document.getElementById("sound-toggle-btn"),
  testSoundBtn: document.getElementById("test-sound-btn"),
  popupPermBtn: document.getElementById("popup-perm-btn"),
  refreshBtn: document.getElementById("refresh-btn"),
  fyersBtn: document.getElementById("fyers-btn"),

  inpMinPremium: document.getElementById("inp-min-premium"),
  inpMaxPremium: document.getElementById("inp-max-premium"),
  inpBuffer: document.getElementById("inp-buffer"),
  inpTarget: document.getElementById("inp-target"),
  inpSl: document.getElementById("inp-sl"),
  inpLots: document.getElementById("inp-lots"),
  qtyBadge: document.getElementById("qty-badge"),
  inpFee: document.getElementById("inp-fee"),
  inpCooldown: document.getElementById("inp-cooldown"),
  inpDailyTarget: document.getElementById("inp-daily-target"),
  inpDailyLoss: document.getElementById("inp-daily-loss"),
  chkDailyLock: document.getElementById("chk-daily-lock"),
  dailyLockToggleWrap: document.getElementById("daily-lock-toggle-wrap"),
  dailyLockBanner: document.getElementById("daily-lock-banner"),
  inpCutoff: document.getElementById("inp-cutoff"),
  windowStatusPill: document.getElementById("window-status-pill"),
  cooldownStatusPill: document.getElementById("cooldown-status-pill"),
  chkAutoPaper: document.getElementById("chk-auto-paper"),

  CE: {
    card: document.getElementById("card-CE"),
    title: document.getElementById("ce-strike-title"),
    modeBadge: document.getElementById("ce-mode-badge"),
    ltp: document.getElementById("ce-ltp"),
    chg: document.getElementById("ce-chg"),
    search: document.getElementById("ce-strike-search"),
    list: document.getElementById("ce-strike-list"),
    applyBtn: document.getElementById("ce-apply-btn"),
    autoBtn: document.getElementById("ce-auto-btn"),
    demoSigBtn: document.getElementById("ce-demo-sig-btn"),
    fitBtn: document.getElementById("ce-fit-btn"),
    activeBar: document.getElementById("ce-active-trade-bar"),
    ohlc: document.getElementById("ce-ohlc-readout"),
    wrap: document.getElementById("ce-canvas-wrap"),
    canvas: document.getElementById("ce-chart"),
  },
  PE: {
    card: document.getElementById("card-PE"),
    title: document.getElementById("pe-strike-title"),
    modeBadge: document.getElementById("pe-mode-badge"),
    ltp: document.getElementById("pe-ltp"),
    chg: document.getElementById("pe-chg"),
    search: document.getElementById("pe-strike-search"),
    list: document.getElementById("pe-strike-list"),
    applyBtn: document.getElementById("pe-apply-btn"),
    autoBtn: document.getElementById("pe-auto-btn"),
    demoSigBtn: document.getElementById("pe-demo-sig-btn"),
    fitBtn: document.getElementById("pe-fit-btn"),
    activeBar: document.getElementById("pe-active-trade-bar"),
    ohlc: document.getElementById("pe-ohlc-readout"),
    wrap: document.getElementById("pe-canvas-wrap"),
    canvas: document.getElementById("pe-chart"),
  },

  kpiAccuracy: document.getElementById("kpi-accuracy"),
  kpiWl: document.getElementById("kpi-wl"),
  kpiPoints: document.getElementById("kpi-points"),
  kpiOpen: document.getElementById("kpi-open"),
  kpiGross: document.getElementById("kpi-gross"),
  kpiFees: document.getElementById("kpi-fees"),
  kpiNet: document.getElementById("kpi-net"),
  kpiNetCard: document.getElementById("kpi-net-card"),
  kpiNetLabel: document.getElementById("kpi-net-label"),
  kpiModeTag: document.getElementById("kpi-mode-tag"),

  thDailyTarget: document.getElementById("th-daily-target"),
  thDailySl: document.getElementById("th-daily-sl"),
  thDailyFee: document.getElementById("th-daily-fee"),
  thReplayTarget: document.getElementById("th-replay-target"),
  thReplaySl: document.getElementById("th-replay-sl"),
  thReplayFee: document.getElementById("th-replay-fee"),

  journalDateInput: document.getElementById("journal-date-input"),
  dailyDateWrap: document.getElementById("daily-date-wrap"),
  syncReplayBtn: document.getElementById("sync-replay-btn"),
  clearDemoBtn: document.getElementById("clear-demo-btn"),
  dailyTbody: document.getElementById("daily-tbody"),
  weeklyTbody: document.getElementById("weekly-tbody"),
  monthlyTbody: document.getElementById("monthly-tbody"),
  replayTbody: document.getElementById("replay-tbody"),
  analyticsScopeGroup: document.getElementById("analytics-scope-group"),
  analyticsFilterGroup: document.getElementById("analytics-filter-group"),
  analyticsRefreshBtn: document.getElementById("analytics-refresh-btn"),
  analyticsMetaBadge: document.getElementById("analytics-meta-badge"),
  analyticsSuggestions: document.getElementById("analytics-suggestions"),
  analyticsKpiGrid: document.getElementById("analytics-kpi-grid"),
  analyticsLadderSub: document.getElementById("analytics-ladder-sub"),
  analyticsLadderTbody: document.getElementById("analytics-ladder-tbody"),
  analyticsRangeTbody: document.getElementById("analytics-range-tbody"),
  analyticsSideStrip: document.getElementById("analytics-side-strip"),
  analyticsListCount: document.getElementById("analytics-list-count"),
  analyticsTradesTbody: document.getElementById("analytics-trades-tbody"),
  popupStack: document.getElementById("popup-stack"),

  fyersModal: document.getElementById("fyers-modal"),
  closeModalBtn: document.getElementById("close-modal-btn"),
  syncTokenBtn: document.getElementById("sync-token-btn"),
  openLoginBtn: document.getElementById("open-login-btn"),
  exchangeForm: document.getElementById("exchange-form"),
  authCodeInput: document.getElementById("auth-code-input"),
  modalFeedback: document.getElementById("modal-feedback"),
};

/* ---------- Formatting Helpers ---------- */
function fmtNum(val, digits = 2) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return "--";
  return Number(val).toLocaleString("en-IN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

function fmtSignedInr(val) {
  const n = Number(val || 0);
  const sign = n > 0 ? "+" : n < 0 ? "-" : "";
  return `${sign}₹${fmtNum(Math.abs(n), 2)}`;
}

function fmtSignedPts(val) {
  const n = Number(val || 0);
  const sign = n > 0 ? "+" : "";
  return `${sign}${n.toFixed(2)} pts`;
}

function fmtEpochTime(epochSec) {
  const d = new Date(Number(epochSec) * 1000);
  return d.toLocaleTimeString("en-IN", {
    timeZone: "Asia/Kolkata",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

/* ---------- Audio Beep & Clickable Pop-up Engine ---------- */
function ensureAudioCtx() {
  if (!state.audioCtx) {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (AudioCtx) {
      state.audioCtx = new AudioCtx();
    }
  }
  if (state.audioCtx && state.audioCtx.state === "suspended") {
    state.audioCtx.resume().catch(() => {});
  }
  return state.audioCtx;
}

function playTone(ctx, freq, startOffset, duration, type = "sine", gainVal = 0.22) {
  const osc = ctx.createOscillator();
  const gain = ctx.createGain();
  const t0 = ctx.currentTime + startOffset;
  osc.type = type;
  osc.frequency.setValueAtTime(freq, t0);
  gain.gain.setValueAtTime(0.001, t0);
  gain.gain.exponentialRampToValueAtTime(gainVal, t0 + 0.015);
  gain.gain.exponentialRampToValueAtTime(0.001, t0 + duration);
  osc.connect(gain);
  gain.connect(ctx.destination);
  osc.start(t0);
  osc.stop(t0 + duration + 0.02);
}

function playTradeBeep(eventType) {
  if (!state.soundEnabled) return;
  const ctx = ensureAudioCtx();
  if (!ctx) return;

  if (eventType === "TARGET") {
    playTone(ctx, 1046.5, 0.0, 0.14, "triangle", 0.26);
    playTone(ctx, 1318.5, 0.12, 0.14, "triangle", 0.26);
    playTone(ctx, 1568.0, 0.24, 0.26, "triangle", 0.3);
  } else if (eventType === "SL HIT") {
    playTone(ctx, 520, 0.0, 0.18, "sawtooth", 0.16);
    playTone(ctx, 370, 0.18, 0.28, "sawtooth", 0.18);
  } else {
    // ENTRY
    playTone(ctx, 880, 0.0, 0.14, "sine", 0.26);
    playTone(ctx, 1174.6, 0.13, 0.22, "sine", 0.28);
  }
}

function focusStrikeCard(side) {
  window.focus();
  const card = el[side]?.card;
  if (!card) return;
  card.scrollIntoView({ behavior: "smooth", block: "center" });
  card.classList.remove("highlight-flash");
  void card.offsetWidth;
  card.classList.add("highlight-flash");
  setTimeout(() => card.classList.remove("highlight-flash"), 2600);
}

function showClickablePopup({ eventType, side, strike, title, body }) {
  // 1. In-app clickable toast
  const toast = document.createElement("div");
  const cls = eventType === "TARGET" ? "target" : eventType === "SL HIT" ? "sl" : "";
  toast.className = `popup-toast ${cls}`;
  toast.innerHTML = `
    <div class="popup-toast-head">
      <span>${title}</span>
      <span class="mono">${side} ${strike || ""}</span>
    </div>
    <div class="popup-toast-body">${body}</div>
    <div class="popup-toast-cta">Click to jump directly to ${side} chart →</div>
  `;
  toast.addEventListener("click", () => {
    focusStrikeCard(side);
    toast.remove();
  });
  el.popupStack.prepend(toast);
  setTimeout(() => toast.remove(), 12000);

  // 2. Browser Desktop Notification (works even in background tab/app!)
  if ("Notification" in window && Notification.permission === "granted") {
    try {
      const notif = new Notification(title, {
        body: `${body}\nClick to open ${strike} ${side} chart`,
        tag: `hammer-${side}-${Date.now()}`,
        requireInteraction: false,
      });
      notif.onclick = () => {
        window.focus();
        focusStrikeCard(side);
        notif.close();
      };
    } catch (_) {}
  }
}

function updatePopupPermBtn() {
  if (!("Notification" in window)) {
    el.popupPermBtn.textContent = "Popup N/A";
    el.popupPermBtn.disabled = true;
    return;
  }
  if (Notification.permission === "granted") {
    el.popupPermBtn.textContent = "🔔 Popup: ON";
    el.popupPermBtn.classList.add("btn-soft", "active");
  } else if (Notification.permission === "denied") {
    el.popupPermBtn.textContent = "Popup Blocked";
  } else {
    el.popupPermBtn.textContent = "Enable Popup";
  }
}

function handleTradeEvent(payload) {
  const evt = payload.event || "ENTRY";
  const side = payload.side === "PE" ? "PE" : "CE";
  const strike = payload.strike || payload.trade?.strike || "";
  const t = payload.trade || {};

  const tgtPts = Number(state.snapshot?.settings?.target_pts ?? 3);
  const slPts = Number(state.snapshot?.settings?.sl_pts ?? 3);
  let title = "⚡ NEW BUY ENTRY";
  let body = `NIFTY ${strike} ${side} @ ₹${fmtNum(t.entry_price)} | TGT ₹${fmtNum(t.target_price)} | SL ₹${fmtNum(t.sl_price)}`;
  if (evt === "TARGET") {
    title = `🎯 TARGET HIT (+${tgtPts} PTS)`;
    body = `NIFTY ${strike} ${side} Exited @ ₹${fmtNum(t.exit_price)} | Net: ${fmtSignedInr(t.net_pnl)} (after ₹${fmtNum(t.fee, 0)} fee)`;
  } else if (evt === "SL HIT") {
    title = `🛑 STOP LOSS HIT (-${slPts} PTS)`;
    body = `NIFTY ${strike} ${side} Exited @ ₹${fmtNum(t.exit_price)} | Net: ${fmtSignedInr(t.net_pnl)} (after ₹${fmtNum(t.fee, 0)} fee)`;
  }

  playTradeBeep(evt);
  showClickablePopup({ eventType: evt, side, strike, title, body });
}

/* ---------- API Calls ---------- */
async function apiPost(url, body = {}) {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return res.json();
}

async function apiGet(url) {
  const res = await fetch(url);
  return res.json();
}

async function applySettings(patch) {
  try {
    const payload = { ...patch };
    if (state.selectedDate) {
      payload.trade_date = state.selectedDate;
    }
    const snap = await apiPost("/api/settings", payload);
    applySnapshot(snap);
    if (state.selectedDate && snap?.journal?.daily?.date && state.selectedDate !== snap.journal.daily.date) {
      await fetchJournalForDate(state.selectedDate);
    }
    if (state.activeTab === "analytics") {
      await fetchDayEndAnalytics();
    }
  } catch (err) {
    console.error("Settings update failed", err);
  }
}

async function fetchJournalForDate(dateStr) {
  if (!state.snapshot) return;
  const mode = state.snapshot.source_mode || "LIVE";
  const data = await apiGet(`/api/journal/daily?trade_date=${encodeURIComponent(dateStr)}&source_mode=${mode}`);
  state.snapshot.journal.daily = data;
  renderJournal();
  if (state.activeTab === "analytics" && state.analyticsScope === "day") {
    await fetchDayEndAnalytics();
  }
}

async function fetchDayEndAnalytics() {
  if (!state.snapshot) return;
  const mode = state.snapshot.source_mode || "LIVE";
  const dateParam = state.selectedDate || state.snapshot?.journal?.daily?.date || "";
  if (el.analyticsMetaBadge) el.analyticsMetaBadge.textContent = "Calculating...";
  try {
    const qs = new URLSearchParams({
      scope: state.analyticsScope,
      source_mode: mode,
    });
    if (dateParam) qs.set("trade_date", dateParam);
    const data = await apiGet(`/api/journal/analytics?${qs.toString()}`);
    state.analyticsData = data;
    renderDayEndAnalytics();
  } catch (err) {
    console.error("Analytics fetch failed", err);
    if (el.analyticsMetaBadge) el.analyticsMetaBadge.textContent = "Error loading analytics";
  }
}

function renderDayEndAnalytics() {
  const data = state.analyticsData;
  if (!data || !el.analyticsKpiGrid) return;

  const exc = data.excursion_summary || {};
  const sug = data.suggestions || {};
  const ladder = data.target_ladder || [];
  const ranges = data.premium_ranges || [];
  const sides = data.side_breakdown || [];
  const allTrades = data.trades || [];
  const cfg = data.settings || {};

  if (el.analyticsMetaBadge) {
    const scopeLbl = data.scope === "all" ? "ALL DAYS" : (data.date || "TODAY");
    el.analyticsMetaBadge.textContent = `${scopeLbl} · ${exc.closed_trades || 0} Closed (${exc.target_count || 0}W / ${exc.sl_count || 0}L)`;
  }
  if (el.analyticsLadderSub) {
    el.analyticsLadderSub.textContent = `SL -${cfg.sl_pts ?? 3} pts · ${cfg.lots ?? 2} Lots · Fee ₹${cfg.fee_per_trade ?? 50}`;
  }

  // 1. Smart Suggestions Banner
  if (el.analyticsSuggestions) {
    const notes = sug.headline_notes || [];
    if (!exc.closed_trades) {
      el.analyticsSuggestions.innerHTML = `<div class="sug-empty">No closed trades available in this scope yet. Switch to <strong>All Days Combined</strong> or pick a trading date.</div>`;
    } else {
      const bp = sug.best_profit_target;
      const ba = sug.best_accuracy_target;
      const br = sug.best_premium_range;
      el.analyticsSuggestions.innerHTML = `
        <div class="sug-chips-row">
          <div class="sug-chip profit">
            <span class="sug-lbl">BEST PROFIT TARGET</span>
            <strong class="mono">${bp ? `+${bp.target_pts} pts` : "--"}</strong>
            <span class="sug-sub mono">${bp ? `${bp.accuracy_pct}% acc · ${fmtSignedInr(bp.net_pnl)}` : ""}</span>
          </div>
          <div class="sug-chip acc">
            <span class="sug-lbl">HIGHEST ACCURACY TARGET</span>
            <strong class="mono">${ba ? `+${ba.target_pts} pts` : "--"}</strong>
            <span class="sug-sub mono">${ba ? `${ba.accuracy_pct}% acc · ${fmtSignedInr(ba.net_pnl)}` : ""}</span>
          </div>
          <div class="sug-chip sl">
            <span class="sug-lbl">SUGGESTED SL (80% WIN DIP)</span>
            <strong class="mono">-${sug.suggested_sl_pts ?? cfg.sl_pts ?? 3} pts</strong>
            <span class="sug-sub mono">Win avg dip -${Number(exc.win_avg_mae_pts || 0).toFixed(2)} pts</span>
          </div>
          <div class="sug-chip range">
            <span class="sug-lbl">BEST OPTION PRICE RANGE</span>
            <strong class="mono">${br ? br.range_label : "--"}</strong>
            <span class="sug-sub mono">${br ? `${br.accuracy_pct}% acc · ${fmtSignedInr(br.net_pnl)} (${br.total_trades}T)` : ""}</span>
          </div>
        </div>
        <ul class="sug-notes">
          ${notes.map((n) => `<li>${n}</li>`).join("")}
        </ul>
      `;
    }
  }

  // 2. Excursion KPI Cards
  el.analyticsKpiGrid.innerHTML = `
    <div class="analytics-kpi sl-focus">
      <span class="kpi-label">SL TRADES · AVG UPSIDE BEFORE SL</span>
      <strong class="kpi-val mono pos">+${Number(exc.sl_avg_mfe_pts || 0).toFixed(2)} pts</strong>
      <span class="kpi-sub mono">Median +${Number(exc.sl_median_mfe_pts || 0).toFixed(2)} · Max +${Number(exc.sl_max_mfe_pts || 0).toFixed(2)} (${exc.sl_count || 0} SL)</span>
    </div>
    <div class="analytics-kpi">
      <span class="kpi-label">ALL TRADES · AVG UPSIDE (MFE)</span>
      <strong class="kpi-val mono pos">+${Number(exc.all_avg_mfe_pts || 0).toFixed(2)} pts</strong>
      <span class="kpi-sub mono">Median +${Number(exc.all_median_mfe_pts || 0).toFixed(2)} pts (${exc.closed_trades || 0} trades)</span>
    </div>
    <div class="analytics-kpi">
      <span class="kpi-label">WIN TRADES · AVG DIP BEFORE TARGET</span>
      <strong class="kpi-val mono neg">-${Number(exc.win_avg_mae_pts || 0).toFixed(2)} pts</strong>
      <span class="kpi-sub mono">80% wins dipped ≤ -${Number(exc.win_p80_mae_pts || 0).toFixed(2)} pts (${exc.target_count || 0}W)</span>
    </div>
    <div class="analytics-kpi">
      <span class="kpi-label">ALL TRADES · AVG SL DIP (MAE)</span>
      <strong class="kpi-val mono neg">-${Number(exc.all_avg_mae_pts || 0).toFixed(2)} pts</strong>
      <span class="kpi-sub mono">SL trades avg dip -${Number(exc.sl_avg_mae_pts || 0).toFixed(2)} pts</span>
    </div>
  `;

  // 3. Target-Points Accuracy Ladder
  if (!ladder.length || !exc.closed_trades) {
    el.analyticsLadderTbody.innerHTML = `<tr><td colspan="7" class="empty-cell">No closed trades to simulate target levels.</td></tr>`;
  } else {
    el.analyticsLadderTbody.innerHTML = ladder
      .map((row) => {
        const netCls = row.net_pnl >= 0 ? "pos" : "neg";
        const tags = [];
        if (row.is_best_profit) tags.push(`<span class="tag-pill profit">BEST PROFIT</span>`);
        if (row.is_best_accuracy) tags.push(`<span class="tag-pill acc">HIGH ACC</span>`);
        if (row.is_current) tags.push(`<span class="tag-pill cur">CURRENT</span>`);
        const rowCls = row.is_best_profit ? "highlight-row" : "";
        return `
          <tr class="${rowCls}">
            <td class="mono"><strong>+${Number(row.target_pts).toFixed(1)} pts</strong></td>
            <td class="mono"><span class="pos">${row.wins}W</span> / <span class="neg">${row.losses}L</span></td>
            <td class="mono"><strong>${Number(row.accuracy_pct).toFixed(1)}%</strong></td>
            <td class="mono">${Number(row.reached_pct).toFixed(1)}%</td>
            <td class="mono ${netCls}"><strong>${fmtSignedInr(row.net_pnl)}</strong></td>
            <td class="mono ${netCls}">${fmtSignedInr(row.avg_net_per_trade)}</td>
            <td>${tags.join(" ") || "—"}</td>
          </tr>
        `;
      })
      .join("");
  }

  // 4. Premium Price Range Table
  if (!ranges.length || !exc.closed_trades) {
    el.analyticsRangeTbody.innerHTML = `<tr><td colspan="7" class="empty-cell">No trades in premium bands yet.</td></tr>`;
  } else {
    el.analyticsRangeTbody.innerHTML = ranges
      .map((b) => {
        const netCls = b.net_pnl >= 0 ? "pos" : "neg";
        const rowCls = b.is_best_range ? "highlight-row" : "";
        const badge = b.is_best_range ? ` <span class="tag-pill profit">BEST</span>` : "";
        return `
          <tr class="${rowCls}">
            <td class="mono"><strong>${b.range_label}</strong>${badge}</td>
            <td class="mono">${b.total_trades}</td>
            <td class="mono"><span class="pos">${b.wins}W</span> / <span class="neg">${b.losses}L</span></td>
            <td class="mono"><strong>${Number(b.accuracy_pct).toFixed(1)}%</strong></td>
            <td class="mono pos">+${Number(b.avg_mfe_pts).toFixed(2)}</td>
            <td class="mono neg">-${Number(b.avg_mae_pts).toFixed(2)}</td>
            <td class="mono ${netCls}"><strong>${fmtSignedInr(b.net_pnl)}</strong></td>
          </tr>
        `;
      })
      .join("");
  }

  // CE vs PE Strip
  if (el.analyticsSideStrip) {
    el.analyticsSideStrip.innerHTML = sides
      .map((s) => {
        const cls = s.net_pnl >= 0 ? "pos" : "neg";
        return `
          <div class="side-stat-pill">
            <span class="side-pill ${s.side.toLowerCase()}">${s.side}</span>
            <span class="mono">${s.total_trades}T (${s.wins}W/${s.losses}L · ${Number(s.accuracy_pct).toFixed(1)}%)</span>
            <span class="mono pos">Avg Up +${Number(s.avg_mfe_pts).toFixed(2)}</span>
            <strong class="mono ${cls}">${fmtSignedInr(s.net_pnl)}</strong>
          </div>
        `;
      })
      .join("");
  }

  // 5. Trade-by-Trade Excursion List
  const filtered = allTrades.filter((t) => {
    const st = String(t.status || "").toUpperCase();
    if (state.analyticsFilter === "sl") return st === "SL HIT";
    if (state.analyticsFilter === "win") return st === "TARGET";
    return true;
  });
  if (el.analyticsListCount) {
    el.analyticsListCount.textContent = `${filtered.length} of ${allTrades.length} trades`;
  }
  if (!filtered.length) {
    el.analyticsTradesTbody.innerHTML = `<tr><td colspan="9" class="empty-cell">No trades match this filter.</td></tr>`;
  } else {
    el.analyticsTradesTbody.innerHTML = filtered
      .map((t, idx) => {
        const stCls = t.status === "TARGET" ? "target" : t.status === "SL HIT" ? "sl" : t.status === "OPEN" ? "open" : "flat";
        const netCls = Number(t.net_pnl) >= 0 ? "pos" : "neg";
        return `
          <tr>
            <td class="mono">#${filtered.length - idx}</td>
            <td class="mono">${t.trade_date} · ${t.entry_time}${t.exit_time ? " → " + t.exit_time : ""}</td>
            <td><strong>${t.strike} ${t.side}</strong></td>
            <td class="mono">₹${fmtNum(t.entry_price)}</td>
            <td class="mono pos">₹${fmtNum(t.max_high_price)} <strong>(+${Number(t.mfe_pts || 0).toFixed(2)} pts)</strong></td>
            <td class="mono neg">₹${fmtNum(t.min_low_price)} <strong>(-${Number(t.mae_pts || 0).toFixed(2)} pts)</strong></td>
            <td class="mono">${t.exit_price !== null && t.exit_price !== undefined ? "₹" + fmtNum(t.exit_price) : "Running"}</td>
            <td class="mono ${netCls}"><strong>${fmtSignedInr(t.net_pnl)}</strong></td>
            <td><span class="status-tag ${stCls}">${t.status}</span></td>
          </tr>
        `;
      })
      .join("");
  }
}

/* ---------- Render UI ---------- */
function applySnapshot(snap) {
  if (!snap) return;
  state.snapshot = snap;
  renderHeaderAndControls();
  renderStrikeOptions();
  renderOptionSide("CE");
  renderOptionSide("PE");
  renderJournal();
  renderReplayTable();
}

function renderHeaderAndControls() {
  const snap = state.snapshot;
  if (!snap) return;

  el.statusText.textContent = snap.status_message || "Ready";
  if (snap.data_source === "demo") {
    el.connBadge.textContent = "Demo Sim";
    el.connBadge.className = "badge badge-warn";
  } else if (snap.fyers_connected) {
    el.connBadge.textContent = "Fyers Live";
    el.connBadge.className = "badge badge-live";
  } else if (snap.login_required) {
    el.connBadge.textContent = "Auth Needed";
    el.connBadge.className = "badge badge-warn";
  } else {
    el.connBadge.textContent = "Connecting";
    el.connBadge.className = "badge badge-muted";
  }

  el.spotPrice.textContent = snap.spot_price > 0 ? fmtNum(snap.spot_price) : "--";
  const chg = Number(snap.spot_change || 0);
  const pct = Number(snap.spot_change_pct || 0);
  el.spotChange.textContent = snap.spot_price > 0 ? `${chg >= 0 ? "+" : ""}${fmtNum(chg)} (${pct >= 0 ? "+" : ""}${pct.toFixed(2)}%)` : "--";
  el.spotChange.className = `spot-chg mono ${chg >= 0 ? "pos" : "neg"}`;

  // Expiries
  const expSel = el.expirySelect;
  const curExp = snap.selected_expiry || "";
  if (snap.expiries && snap.expiries.length > 0) {
    const sig = snap.expiries.map((e) => e.expiry).join("|");
    if (expSel.dataset.sig !== sig) {
      expSel.innerHTML = "";
      snap.expiries.forEach((e) => {
        const opt = document.createElement("option");
        opt.value = e.expiry;
        opt.textContent = e.date;
        expSel.appendChild(opt);
      });
      expSel.dataset.sig = sig;
    }
    if (curExp) expSel.value = curExp;
  }

  // Timeframe buttons
  el.tfGroup.querySelectorAll(".tf-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tf === snap.timeframe);
  });
  el.sourceSelect.value = snap.data_source || "fyers";

  const s = snap.settings || {};
  const minP = Number(s.min_premium ?? 240);
  const maxP = Number(s.max_premium ?? 280);
  if (el.inpMinPremium && document.activeElement !== el.inpMinPremium) el.inpMinPremium.value = minP;
  if (el.inpMaxPremium && document.activeElement !== el.inpMaxPremium) el.inpMaxPremium.value = maxP;
  if (el.brandRangeTag) el.brandRangeTag.textContent = `PRO · ${minP}–${maxP}`;
  if (el.CE.autoBtn) el.CE.autoBtn.textContent = `Auto ${minP}–${maxP}`;
  if (el.PE.autoBtn) el.PE.autoBtn.textContent = `Auto ${minP}–${maxP}`;
  if (document.activeElement !== el.inpBuffer) el.inpBuffer.value = s.buffer_pts ?? 1;
  if (document.activeElement !== el.inpTarget) el.inpTarget.value = s.target_pts ?? 3;
  if (document.activeElement !== el.inpSl) el.inpSl.value = s.sl_pts ?? 3;
  if (document.activeElement !== el.inpLots) el.inpLots.value = s.lots ?? 2;
  if (document.activeElement !== el.inpFee) el.inpFee.value = s.fee_per_trade ?? 50;
  if (el.inpCooldown && document.activeElement !== el.inpCooldown) el.inpCooldown.value = s.signal_cooldown_mins ?? 3;
  if (el.inpDailyTarget && document.activeElement !== el.inpDailyTarget) el.inpDailyTarget.value = s.daily_profit_target ?? 1600;
  if (el.inpDailyLoss && document.activeElement !== el.inpDailyLoss) el.inpDailyLoss.value = s.daily_loss_limit ?? 1500;
  if (el.chkDailyLock) el.chkDailyLock.checked = Boolean(s.daily_lock_enabled);
  if (el.dailyLockToggleWrap) {
    el.dailyLockToggleWrap.classList.toggle("active", Boolean(s.daily_lock_enabled));
    el.dailyLockToggleWrap.title = `Lock trading & filter history once Profit Lock (+₹${fmtNum(s.daily_profit_target ?? 1600, 0)}) or Loss Lock (-₹${fmtNum(s.daily_loss_limit ?? 1500, 0)}) is reached`;
  }
  if (document.activeElement !== el.inpCutoff) el.inpCutoff.value = s.cutoff_time || "15:15";
  el.chkAutoPaper.checked = s.auto_paper_trade !== false;
  el.qtyBadge.textContent = `${s.qty || 130} (${s.lots || 2}×${s.lot_size || 65})`;

  const tgtTxt = s.target_pts ?? 3;
  const slTxt = s.sl_pts ?? 3;
  const feeTxt = s.fee_per_trade ?? 50;
  if (el.kpiNetLabel) el.kpiNetLabel.textContent = `FINAL NET P&L (AFTER ₹${feeTxt}/TRADE)`;
  if (el.thDailyTarget) el.thDailyTarget.textContent = `Target (+${tgtTxt})`;
  if (el.thDailySl) el.thDailySl.textContent = `SL (-${slTxt})`;
  if (el.thDailyFee) el.thDailyFee.textContent = `Fee (-₹${feeTxt})`;
  if (el.thReplayTarget) el.thReplayTarget.textContent = `Target (+${tgtTxt})`;
  if (el.thReplaySl) el.thReplaySl.textContent = `SL (-${slTxt})`;
  if (el.thReplayFee) el.thReplayFee.textContent = `Fee (-₹${feeTxt})`;

  const todayLock = s.daily_lock;
  if (todayLock && todayLock.enabled && todayLock.locked) {
    if (todayLock.reason === "TARGET_REACHED") {
      el.windowStatusPill.textContent = `🎯 TODAY TARGET REACHED`;
      el.windowStatusPill.className = "window-badge locked-profit";
    } else {
      el.windowStatusPill.textContent = `🛑 TODAY MAX LOSS REACHED`;
      el.windowStatusPill.className = "window-badge locked-loss";
    }
  } else if (s.entry_window_open) {
    el.windowStatusPill.textContent = `WINDOW OPEN (${s.now_ist_hhmm} IST)`;
    el.windowStatusPill.className = "window-badge open";
  } else {
    el.windowStatusPill.textContent = `NO ENTRY (${s.now_ist_hhmm} IST)`;
    el.windowStatusPill.className = "window-badge closed";
  }

  if (el.cooldownStatusPill) {
    const cd = s.cooldown;
    if (cd && cd.active && Number(cd.remaining_sec) > 0) {
      const rem = Math.max(0, Math.round(Number(cd.remaining_sec)));
      const mins = Math.floor(rem / 60);
      const secs = rem % 60;
      const timerTxt = mins > 0 ? `${mins}m ${String(secs).padStart(2, "0")}s` : `${secs}s`;
      el.cooldownStatusPill.textContent = `⏳ COOLDOWN ${timerTxt}`;
      el.cooldownStatusPill.className = "window-badge cooldown";
      el.cooldownStatusPill.title = `Next signal blocked for ${cd.cooldown_mins}m cooldown after last signal`;
    } else {
      el.cooldownStatusPill.className = "window-badge cooldown hidden";
    }
  }

  const isDemo = snap.data_source === "demo";
  el.CE.demoSigBtn.classList.toggle("hidden", !isDemo);
  el.PE.demoSigBtn.classList.toggle("hidden", !isDemo);
  el.clearDemoBtn.classList.toggle("hidden", !isDemo);
}

function renderStrikeOptions() {
  const chain = state.snapshot?.option_chain || [];
  const minP = Number(state.snapshot?.settings?.min_premium ?? 240);
  const maxP = Number(state.snapshot?.settings?.max_premium ?? 280);
  for (const side of ["CE", "PE"]) {
    const dl = el[side].list;
    const ltpKey = side === "CE" ? "ce_ltp" : "pe_ltp";
    dl.innerHTML = "";
    chain.forEach((row) => {
      const ltp = Number(row[ltpKey] || 0);
      if (ltp <= 0) return;
      const opt = document.createElement("option");
      const inBand = ltp >= minP && ltp <= maxP ? ` ★ [${minP}-${maxP}]` : "";
      opt.value = `${row.strike} (₹${ltp.toFixed(2)})${inBand}`;
      dl.appendChild(opt);
    });
  }
}

function renderOptionSide(side) {
  const chartData = state.snapshot?.option_charts?.[side];
  const refs = el[side];
  if (!chartData) return;

  refs.title.textContent = chartData.strike > 0 ? `${chartData.strike} ${side}` : `-- ${side}`;
  refs.ltp.textContent = chartData.ltp > 0 ? `₹${fmtNum(chartData.ltp)}` : "--";
  const chg = Number(chartData.change || 0);
  const chgp = Number(chartData.change_pct || 0);
  refs.chg.textContent = chartData.ltp > 0 ? `${chg >= 0 ? "+" : ""}${fmtNum(chg)} (${chgp >= 0 ? "+" : ""}${chgp.toFixed(2)}%)` : "--";
  refs.chg.className = `chg mono ${chg >= 0 ? "pos" : "neg"}`;

  const minP = Number(state.snapshot?.settings?.min_premium ?? 240);
  const maxP = Number(state.snapshot?.settings?.max_premium ?? 280);
  if (chartData.mode === "manual") {
    refs.modeBadge.textContent = "VIEW ONLY (NO TRADES)";
    refs.modeBadge.className = "range-badge manual";
  } else if (chartData.in_target_range) {
    refs.modeBadge.textContent = `₹${minP}–${maxP} IN RANGE`;
    refs.modeBadge.className = "range-badge in-band";
  } else {
    refs.modeBadge.textContent = "AUTO NEAREST";
    refs.modeBadge.className = "range-badge";
  }

  // Active live trade banner or Pending High+1pt breakout banner
  const active = chartData.active_trade;
  const pending = chartData.pending_setup;
  if (active && active.status === "OPEN") {
    const netCls = Number(active.net_pnl) >= 0 ? "pos" : "neg";
    refs.activeBar.className = "active-trade-banner";
    refs.activeBar.innerHTML = `
      <div>
        <strong>LIVE PAPER OPEN</strong> · Entry <span class="mono">₹${fmtNum(active.entry_price)}</span>
        · TGT <span class="mono pos">₹${fmtNum(active.target_price)}</span>
        · SL <span class="mono neg">₹${fmtNum(active.sl_price)}</span>
      </div>
      <div style="display:flex;align-items:center;gap:8px;">
        <span class="mono ${netCls}">
          ${fmtSignedPts(active.points)} | Gross ${fmtSignedInr(active.gross_pnl)} | Fee -₹${fmtNum(active.fee, 0)} | <strong>Net ${fmtSignedInr(active.net_pnl)}</strong>
        </span>
        <button class="btn btn-xs btn-danger-outline" onclick="squareOffTrade(${active.id})">Exit</button>
      </div>
    `;
  } else if (pending) {
    refs.activeBar.className = "active-trade-banner pending";
    refs.activeBar.innerHTML = `
      <div>
        <strong>⏳ BREAKOUT ARMED (${pending.signal_hhmm} Hammer)</strong> · Trigger above <span class="mono">₹${fmtNum(pending.trigger_price)}</span> (High ${fmtNum(pending.signal_high)} + Buffer)
      </div>
      <div class="mono">Immediate candle only · TGT ₹${fmtNum(pending.target_price)} / SL ₹${fmtNum(pending.sl_price)}</div>
    `;
  } else {
    refs.activeBar.className = "active-trade-banner hidden";
    refs.activeBar.innerHTML = "";
  }

  drawCandlestickChart(side);
}

window.squareOffTrade = async function (tradeId) {
  const res = await apiPost(`/api/journal/square-off/${tradeId}`);
  if (res?.ok) {
    const snap = await apiGet("/api/state");
    applySnapshot(snap);
  }
};

function renderJournal() {
  const j = state.snapshot?.journal;
  if (!j) return;
  const daily = j.daily || { trades: [], summary: {} };
  const s = daily.summary || {};

  if (!state.selectedDate && daily.date) {
    state.selectedDate = daily.date;
    el.journalDateInput.value = daily.date;
  }

  // KPI cards
  el.kpiAccuracy.textContent = `${Number(s.accuracy_pct || 0).toFixed(1)}%`;
  el.kpiWl.textContent = `${s.total_trades || 0}T · ${s.target_hits || 0}W / ${s.sl_hits || 0}L`;
  const pts = Number(s.total_points || 0);
  el.kpiPoints.textContent = fmtSignedPts(pts);
  el.kpiPoints.className = `kpi-val mono ${pts >= 0 ? "pos" : "neg"}`;
  el.kpiOpen.textContent = `${s.open_trades || 0} Open`;

  const gross = Number(s.gross_pnl || 0);
  const fees = Number(s.total_fees || 0);
  const net = Number(s.net_pnl || 0);
  el.kpiGross.textContent = fmtSignedInr(gross);
  el.kpiGross.className = `kpi-val mono ${gross >= 0 ? "pos" : "neg"}`;
  el.kpiFees.textContent = `Fees: -₹${fmtNum(fees, 2)}`;
  el.kpiNet.textContent = fmtSignedInr(net);
  el.kpiNet.className = `kpi-val mono ${net >= 0 ? "pos" : "neg"}`;
  el.kpiNetCard.className = `kpi-card kpi-net-card ${net > 0 ? "profit" : net < 0 ? "loss" : ""}`;
  el.kpiModeTag.textContent = `${state.snapshot.source_mode || "LIVE"} PAPER`;

  const trades = daily.trades || [];

  // Daily Profit/Loss Lock Banner
  const lock = daily.daily_lock;
  if (el.dailyLockBanner) {
    if (lock && lock.enabled && lock.locked) {
      const isProfit = lock.reason === "TARGET_REACHED";
      const icon = isProfit ? "🎯" : "🛑";
      const headline = isProfit ? "TODAY TARGET REACHED" : "TODAY MAX LOSS REACHED";
      const limitStr = isProfit
        ? `Target +₹${fmtNum(lock.profit_target, 0)}`
        : `Max Loss -₹${fmtNum(lock.loss_limit, 0)}`;
      const atStr = lock.locked_at ? ` at ${lock.locked_at}` : "";
      el.dailyLockBanner.className = `daily-lock-banner ${isProfit ? "target-hit" : "loss-hit"}`;
      el.dailyLockBanner.innerHTML = `
        <div class="lock-banner-main">
          <strong>${icon} ${headline}</strong>
          <span>Net P&amp;L <strong class="mono">${fmtSignedInr(lock.locked_net_pnl ?? net)}</strong> (${limitStr}${atStr}) — No More Trades</span>
        </div>
        <span class="lock-banner-pill mono">LOCKED · ${trades.length} Trades Shown</span>
      `;
    } else if (lock && lock.enabled) {
      el.dailyLockBanner.className = "daily-lock-banner armed";
      el.dailyLockBanner.innerHTML = `
        <div class="lock-banner-main">
          <strong>🔒 DAILY LOCK ACTIVE</strong>
          <span>Auto-stops at Target <strong class="mono pos">+₹${fmtNum(lock.profit_target, 0)}</strong> or Max Loss <strong class="mono neg">-₹${fmtNum(lock.loss_limit, 0)}</strong> (whichever hits first)</span>
        </div>
        <span class="lock-banner-pill mono">MONITORING</span>
      `;
    } else {
      el.dailyLockBanner.className = "daily-lock-banner hidden";
      el.dailyLockBanner.innerHTML = "";
    }
  }

  // Daily table
  if (!trades.length) {
    el.dailyTbody.innerHTML = `<tr><td colspan="13" class="empty-cell">No paper trades recorded on ${daily.date || "selected date"}.</td></tr>`;
  } else {
    el.dailyTbody.innerHTML = trades
      .map((t, idx) => {
        const stCls = t.status === "TARGET" ? "target" : t.status === "SL HIT" ? "sl" : t.status === "OPEN" ? "open" : "flat";
        const ptCls = Number(t.points) >= 0 ? "pos" : "neg";
        const grCls = Number(t.gross_pnl) >= 0 ? "pos" : "neg";
        const netCls = Number(t.net_pnl) >= 0 ? "pos" : "neg";
        return `
          <tr>
            <td class="mono">#${trades.length - idx}</td>
            <td class="mono">${t.signal_time} → ${t.entry_time}${t.exit_time ? " → " + t.exit_time : ""}</td>
            <td><strong>${t.strike} ${t.side}</strong></td>
            <td class="mono">₹${fmtNum(t.entry_price)}</td>
            <td class="mono pos">₹${fmtNum(t.target_price)}</td>
            <td class="mono neg">₹${fmtNum(t.sl_price)}</td>
            <td class="mono">${t.exit_price !== null && t.exit_price !== undefined ? "₹" + fmtNum(t.exit_price) : "Running"}</td>
            <td class="mono">${t.qty} (${t.lots}×${t.lot_size})</td>
            <td class="mono ${ptCls}"><strong>${fmtSignedPts(t.points)}</strong></td>
            <td class="mono ${grCls}">${fmtSignedInr(t.gross_pnl)}</td>
            <td class="mono neg">-₹${fmtNum(t.fee, 2)}</td>
            <td class="mono ${netCls}"><strong>${fmtSignedInr(t.net_pnl)}</strong></td>
            <td><span class="status-tag ${stCls}">${t.status}</span></td>
          </tr>
        `;
      })
      .join("");
  }

  // Weekly table
  const weeks = j.weekly || [];
  if (!weeks.length) {
    el.weeklyTbody.innerHTML = `<tr><td colspan="9" class="empty-cell">Weekly results will accumulate as trades execute.</td></tr>`;
  } else {
    el.weeklyTbody.innerHTML = weeks
      .map((w) => {
        const netCls = w.net_pnl >= 0 ? "pos" : "neg";
        const ptCls = w.total_points >= 0 ? "pos" : "neg";
        return `
          <tr>
            <td><strong>${w.week_label}</strong> <span class="mono" style="color:var(--muted)">(${w.week_key})</span></td>
            <td class="mono">${w.trading_days}</td>
            <td class="mono">${w.total_trades}</td>
            <td class="mono"><span class="pos">${w.target_hits}W</span> / <span class="neg">${w.sl_hits}L</span></td>
            <td>
              <div class="acc-bar-wrap">
                <div class="acc-track"><div class="acc-fill" style="width:${w.accuracy_pct}%"></div></div>
                <strong class="mono">${Number(w.accuracy_pct).toFixed(1)}%</strong>
              </div>
            </td>
            <td class="mono ${ptCls}">${fmtSignedPts(w.total_points)}</td>
            <td class="mono ${w.gross_pnl >= 0 ? "pos" : "neg"}">${fmtSignedInr(w.gross_pnl)}</td>
            <td class="mono neg">-₹${fmtNum(w.total_fees, 2)}</td>
            <td class="mono ${netCls}"><strong>${fmtSignedInr(w.net_pnl)}</strong></td>
          </tr>
        `;
      })
      .join("");
  }

  // Monthly table
  const months = j.monthly || [];
  if (!months.length) {
    el.monthlyTbody.innerHTML = `<tr><td colspan="9" class="empty-cell">Monthly results will accumulate as trades execute.</td></tr>`;
  } else {
    el.monthlyTbody.innerHTML = months
      .map((m) => {
        const netCls = m.net_pnl >= 0 ? "pos" : "neg";
        const ptCls = m.total_points >= 0 ? "pos" : "neg";
        return `
          <tr>
            <td><strong>${m.month_label}</strong></td>
            <td class="mono">${m.trading_days}</td>
            <td class="mono">${m.total_trades}</td>
            <td class="mono"><span class="pos">${m.target_hits}W</span> / <span class="neg">${m.sl_hits}L</span></td>
            <td>
              <div class="acc-bar-wrap">
                <div class="acc-track"><div class="acc-fill" style="width:${m.accuracy_pct}%"></div></div>
                <strong class="mono">${Number(m.accuracy_pct).toFixed(1)}%</strong>
              </div>
            </td>
            <td class="mono ${ptCls}">${fmtSignedPts(m.total_points)}</td>
            <td class="mono ${m.gross_pnl >= 0 ? "pos" : "neg"}">${fmtSignedInr(m.gross_pnl)}</td>
            <td class="mono neg">-₹${fmtNum(m.total_fees, 2)}</td>
            <td class="mono ${netCls}"><strong>${fmtSignedInr(m.net_pnl)}</strong></td>
          </tr>
        `;
      })
      .join("");
  }
}

function renderReplayTable() {
  const snap = state.snapshot;
  if (!snap) return;
  const rows = [];
  for (const side of ["CE", "PE"]) {
    const ch = snap.option_charts?.[side];
    const trades = ch?.analysis?.trades || [];
    trades.forEach((t) => rows.push({ side, strike: ch.strike, ...t }));
  }
  if (!rows.length) {
    el.replayTbody.innerHTML = `<tr><td colspan="13" class="empty-cell">No Flat-Top Hammer signals detected in today's loaded candles for active strikes.</td></tr>`;
    return;
  }
  el.replayTbody.innerHTML = rows
    .map((t) => {
      const stCls = t.status === "TARGET" ? "target" : t.status === "SL HIT" ? "sl" : "open";
      const netCls = t.net_pnl >= 0 ? "pos" : "neg";
      return `
        <tr>
          <td><span class="side-pill ${t.side.toLowerCase()}">${t.side}</span></td>
          <td class="mono"><strong>${t.strike}</strong></td>
          <td class="mono">${t.signal_time}</td>
          <td class="mono">${t.entry_time}</td>
          <td class="mono">₹${fmtNum(t.entry_price)}</td>
          <td class="mono pos">₹${fmtNum(t.target_price)}</td>
          <td class="mono neg">₹${fmtNum(t.sl_price)}</td>
          <td class="mono">${t.exit_price !== null ? "₹" + fmtNum(t.exit_price) : "Running"}</td>
          <td class="mono ${t.points >= 0 ? "pos" : "neg"}"><strong>${fmtSignedPts(t.points)}</strong></td>
          <td class="mono ${t.gross_pnl >= 0 ? "pos" : "neg"}">${fmtSignedInr(t.gross_pnl)}</td>
          <td class="mono neg">-₹${fmtNum(t.fee, 2)}</td>
          <td class="mono ${netCls}"><strong>${fmtSignedInr(t.net_pnl)}</strong></td>
          <td><span class="status-tag ${stCls}">${t.status}</span></td>
        </tr>
      `;
    })
    .join("");
}

/* ---------- HTML5 Candlestick Chart Engine (Bright Mode) ---------- */
function drawCandlestickChart(side) {
  const refs = el[side];
  const view = state.charts[side];
  const chartData = state.snapshot?.option_charts?.[side];
  const canvas = refs.canvas;
  const wrap = refs.wrap;
  if (!canvas || !wrap) return;

  const rect = wrap.getBoundingClientRect();
  const width = Math.max(320, Math.floor(rect.width));
  const height = Math.max(240, Math.floor(rect.height));
  const dpr = window.devicePixelRatio || 1;
  if (canvas.width !== width * dpr || canvas.height !== height * dpr) {
    canvas.width = width * dpr;
    canvas.height = height * dpr;
  }

  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);

  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, width, height);

  const candles = chartData?.candles || [];
  if (!candles.length) {
    ctx.fillStyle = "#64748b";
    ctx.font = "600 13px 'Plus Jakarta Sans', sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(`Waiting for ${side} option candles...`, width / 2, height / 2);
    return;
  }

  const padLeft = 14;
  const padRight = 72;
  const padTop = 18;
  const padBottom = 28;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;

  const visibleCount = Math.max(15, Math.min(200, view.visibleBars));
  const endFloat = candles.length - 1 - view.viewOffset;
  const startIdx = Math.max(0, Math.floor(endFloat - visibleCount + 1));
  const endIdx = Math.min(candles.length - 1, Math.ceil(endFloat));

  let minP = Infinity;
  let maxP = -Infinity;
  for (let i = startIdx; i <= endIdx; i++) {
    minP = Math.min(minP, candles[i].low);
    maxP = Math.max(maxP, candles[i].high);
  }

  // Include active, pending trigger, or latest trade target/SL in scale
  const replayTrades = chartData.analysis?.trades || [];
  const activeTrade = chartData.active_trade;
  const pendingSetup = chartData.pending_setup;
  const focusTrade = activeTrade
    || (pendingSetup ? {
      entry_price: pendingSetup.trigger_price,
      target_price: pendingSetup.target_price,
      sl_price: pendingSetup.sl_price,
      isPending: true,
    } : null)
    || (replayTrades.length ? replayTrades[replayTrades.length - 1] : null);
  if (focusTrade) {
    minP = Math.min(minP, focusTrade.sl_price);
    maxP = Math.max(maxP, focusTrade.target_price);
  }

  if (!Number.isFinite(minP) || !Number.isFinite(maxP)) return;
  let span = Math.max(2.0, maxP - minP);
  const mid = 0.5 * (maxP + minP) + view.priceOffset;
  span = (span * 1.18) / Math.max(0.25, view.priceZoom);
  view.lastPriceSpan = span;
  const yMin = mid - span * 0.5;
  const yMax = mid + span * 0.5;

  const yToPx = (p) => padTop + ((yMax - p) / (yMax - yMin)) * plotH;
  const barStep = plotW / visibleCount;
  const idxToX = (idx) => padLeft + (idx - (endFloat - visibleCount + 0.5)) * barStep;

  // Grid Lines
  ctx.strokeStyle = "#f1f5f9";
  ctx.lineWidth = 1;
  ctx.font = "500 11px 'JetBrains Mono', monospace";
  ctx.fillStyle = "#64748b";
  ctx.textAlign = "left";

  const gridRows = 5;
  for (let g = 0; g <= gridRows; g++) {
    const p = yMin + ((yMax - yMin) * g) / gridRows;
    const y = Math.round(yToPx(p)) + 0.5;
    ctx.beginPath();
    ctx.moveTo(padLeft, y);
    ctx.lineTo(width - padRight, y);
    ctx.stroke();
    ctx.fillText(p.toFixed(2), width - padRight + 6, y + 4);
  }

  // Clip plot area
  ctx.save();
  ctx.beginPath();
  ctx.rect(padLeft, padTop, plotW, plotH);
  ctx.clip();

  // Draw Trade Level Lines (Entry, Target, SL) for latest/active trade
  if (focusTrade) {
    const levels = [
      { price: focusTrade.target_price, color: "#0284c7", label: `TGT ${focusTrade.target_price.toFixed(2)}`, dash: [5, 4] },
      { price: focusTrade.entry_price, color: "#059669", label: `ENTRY ${focusTrade.entry_price.toFixed(2)}`, dash: [] },
      { price: focusTrade.sl_price, color: "#e11d48", label: `SL ${focusTrade.sl_price.toFixed(2)}`, dash: [4, 4] },
    ];
    levels.forEach((lvl) => {
      const y = yToPx(lvl.price);
      ctx.strokeStyle = lvl.color;
      ctx.lineWidth = 1.4;
      ctx.setLineDash(lvl.dash);
      ctx.beginPath();
      ctx.moveTo(padLeft, y);
      ctx.lineTo(width - padRight, y);
      ctx.stroke();
    });
    ctx.setLineDash([]);
  }

  // Draw Candlesticks
  const candleW = Math.max(2, Math.min(14, barStep * 0.66));
  const signalMap = new Map((chartData.analysis?.signals || []).map((s) => [s.bar_idx, s]));

  for (let i = startIdx; i <= endIdx; i++) {
    const c = candles[i];
    const x = idxToX(i);
    const up = c.close >= c.open;
    const color = up ? "#059669" : "#e11d48";
    const yO = yToPx(c.open);
    const yC = yToPx(c.close);
    const yH = yToPx(c.high);
    const yL = yToPx(c.low);

    ctx.strokeStyle = color;
    ctx.lineWidth = 1.4;
    ctx.beginPath();
    ctx.moveTo(x, yH);
    ctx.lineTo(x, yL);
    ctx.stroke();

    const bodyTop = Math.min(yO, yC);
    const bodyH = Math.max(1.8, Math.abs(yC - yO));
    ctx.fillStyle = color;
    ctx.fillRect(x - candleW / 2, bodyTop, candleW, bodyH);

    // Highlight Strict Flat-Top Hammer signal
    if (signalMap.has(i)) {
      ctx.fillStyle = "#0284c7";
      ctx.beginPath();
      ctx.moveTo(x, yL + 6);
      ctx.lineTo(x - 4.5, yL + 13);
      ctx.lineTo(x + 4.5, yL + 13);
      ctx.closePath();
      ctx.fill();

      ctx.font = "700 9px 'JetBrains Mono', monospace";
      ctx.textAlign = "center";
      ctx.fillText("FTH", x, yL + 22);
    }
  }

  // Draw Exit Badges (TGT / SL) on replay trades
  replayTrades.forEach((tr) => {
    if (tr.exit_bar_idx !== null && tr.exit_bar_idx >= startIdx && tr.exit_bar_idx <= endIdx) {
      const x = idxToX(tr.exit_bar_idx);
      const isTgt = tr.status === "TARGET";
      const y = isTgt ? yToPx(tr.target_price) - 10 : yToPx(tr.sl_price) + 14;
      ctx.fillStyle = isTgt ? "#059669" : "#e11d48";
      ctx.font = "800 9.5px 'Plus Jakarta Sans', sans-serif";
      ctx.textAlign = "center";
      ctx.fillText(isTgt ? "🎯 TGT" : "🛑 SL", x, y);
    }
  });

  // Crosshair
  if (view.hoverIndex !== null && view.hoverIndex >= startIdx && view.hoverIndex <= endIdx) {
    const cx = idxToX(view.hoverIndex);
    ctx.strokeStyle = "rgba(15, 23, 42, 0.22)";
    ctx.lineWidth = 1;
    ctx.setLineDash([3, 3]);
    ctx.beginPath();
    ctx.moveTo(cx, padTop);
    ctx.lineTo(cx, height - padBottom);
    ctx.stroke();
    if (view.hoverY !== null) {
      ctx.beginPath();
      ctx.moveTo(padLeft, view.hoverY);
      ctx.lineTo(width - padRight, view.hoverY);
      ctx.stroke();
    }
    ctx.setLineDash([]);
  }

  ctx.restore();

  // Right-side LTP Pill & Level Tags
  if (focusTrade) {
    [
      { price: focusTrade.target_price, bg: "#0284c7", txt: `T ${focusTrade.target_price.toFixed(1)}` },
      { price: focusTrade.entry_price, bg: "#059669", txt: `E ${focusTrade.entry_price.toFixed(1)}` },
      { price: focusTrade.sl_price, bg: "#e11d48", txt: `S ${focusTrade.sl_price.toFixed(1)}` },
    ].forEach((tag) => {
      const y = Math.max(padTop + 8, Math.min(height - padBottom - 8, yToPx(tag.price)));
      ctx.fillStyle = tag.bg;
      ctx.fillRect(width - padRight + 2, y - 9, padRight - 4, 18);
      ctx.fillStyle = "#ffffff";
      ctx.font = "700 10px 'JetBrains Mono', monospace";
      ctx.textAlign = "left";
      ctx.fillText(tag.txt, width - padRight + 6, y + 3.5);
    });
  }

  const lastBar = candles[candles.length - 1];
  const ltpY = Math.max(padTop + 9, Math.min(height - padBottom - 9, yToPx(lastBar.close)));
  ctx.fillStyle = "#0f172a";
  ctx.fillRect(width - padRight + 2, ltpY - 10, padRight - 4, 20);
  ctx.fillStyle = "#ffffff";
  ctx.font = "700 10.5px 'JetBrains Mono', monospace";
  ctx.textAlign = "left";
  ctx.fillText(lastBar.close.toFixed(2), width - padRight + 6, ltpY + 4);

  // Time Axis Labels
  ctx.fillStyle = "#64748b";
  ctx.font = "500 10.5px 'JetBrains Mono', monospace";
  ctx.textAlign = "center";
  const stepTick = Math.max(4, Math.floor(visibleCount / 5));
  for (let i = startIdx; i <= endIdx; i += stepTick) {
    const x = idxToX(i);
    ctx.fillText(fmtEpochTime(candles[i].time), x, height - 9);
  }
}

function attachChartInteractions(side) {
  const refs = el[side];
  const view = state.charts[side];
  const canvas = refs.canvas;

  canvas.addEventListener("mousemove", (ev) => {
    const candles = state.snapshot?.option_charts?.[side]?.candles || [];
    if (!candles.length) return;
    const rect = canvas.getBoundingClientRect();
    const x = ev.clientX - rect.left;
    const y = ev.clientY - rect.top;
    const plotW = rect.width - 14 - 72;
    const barStep = plotW / view.visibleBars;

    if (view.dragMode === "pan") {
      const dx = ev.clientX - view.dragStartX;
      view.viewOffset = Math.max(-25, Math.min(candles.length - 5, view.dragStartOffset + dx / barStep));
      drawCandlestickChart(side);
      return;
    }

    const endFloat = candles.length - 1 - view.viewOffset;
    const idx = Math.round((x - 14) / barStep + (endFloat - view.visibleBars + 0.5));
    if (idx >= 0 && idx < candles.length) {
      view.hoverIndex = idx;
      view.hoverY = y;
      const b = candles[idx];
      const isFth = b.close > b.open && b.high.toFixed(2) === b.close.toFixed(2) && b.low < b.open;
      refs.ohlc.innerHTML = `${fmtEpochTime(b.time)} · O <strong>${b.open.toFixed(2)}</strong> H <strong>${b.high.toFixed(2)}</strong> L <strong>${b.low.toFixed(2)}</strong> C <strong>${b.close.toFixed(2)}</strong>${isFth ? ' · <strong style="color:#0284c7">▲ FLAT-TOP HAMMER</strong>' : ""}`;
    } else {
      view.hoverIndex = null;
      view.hoverY = null;
    }
    drawCandlestickChart(side);
  });

  canvas.addEventListener("mousedown", (ev) => {
    view.dragMode = "pan";
    view.dragStartX = ev.clientX;
    view.dragStartOffset = view.viewOffset;
  });

  window.addEventListener("mouseup", () => {
    view.dragMode = null;
  });

  canvas.addEventListener("mouseleave", () => {
    view.hoverIndex = null;
    view.hoverY = null;
    drawCandlestickChart(side);
  });

  canvas.addEventListener(
    "wheel",
    (ev) => {
      ev.preventDefault();
      const factor = ev.deltaY > 0 ? 1.12 : 0.88;
      view.visibleBars = Math.max(15, Math.min(180, Math.round(view.visibleBars * factor)));
      drawCandlestickChart(side);
    },
    { passive: false }
  );
}

/* ---------- Event Wiring ---------- */
function parseStrikeInput(raw) {
  const m = String(raw || "").match(/\d{4,6}/);
  return m ? Number(m[0]) : 0;
}

function wireEvents() {
  // Unlock Web Audio on first user interaction
  document.addEventListener("pointerdown", () => ensureAudioCtx(), { once: true });

  el.tfGroup.addEventListener("click", (ev) => {
    const btn = ev.target.closest(".tf-btn");
    if (!btn) return;
    applySettings({ timeframe: btn.dataset.tf });
  });

  el.expirySelect.addEventListener("change", () => applySettings({ expiry: el.expirySelect.value }));
  el.sourceSelect.addEventListener("change", () => applySettings({ data_source: el.sourceSelect.value }));
  el.refreshBtn.addEventListener("click", async () => {
    const snap = await apiPost("/api/refresh");
    applySnapshot(snap);
  });

  // Strategy Parameter Inputs (commit immediately on change or Enter)
  const commitOnEnter = (inputEl) => {
    inputEl.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        inputEl.blur();
      }
    });
  };
  const commitPremiumRange = () => {
    const lo = Number(el.inpMinPremium?.value);
    const hi = Number(el.inpMaxPremium?.value);
    if (Number.isFinite(lo) && Number.isFinite(hi) && lo >= 10 && hi > lo) {
      applySettings({ min_premium: lo, max_premium: hi });
    }
  };
  if (el.inpMinPremium && el.inpMaxPremium) {
    el.inpMinPremium.addEventListener("change", commitPremiumRange);
    el.inpMaxPremium.addEventListener("change", commitPremiumRange);
    commitOnEnter(el.inpMinPremium);
    commitOnEnter(el.inpMaxPremium);
  }
  el.inpBuffer.addEventListener("change", () => applySettings({ buffer_pts: Number(el.inpBuffer.value) }));
  el.inpTarget.addEventListener("change", () => applySettings({ target_pts: Number(el.inpTarget.value) }));
  el.inpSl.addEventListener("change", () => applySettings({ sl_pts: Number(el.inpSl.value) }));
  el.inpLots.addEventListener("change", () => applySettings({ lots: Number(el.inpLots.value) }));
  el.inpFee.addEventListener("change", () => applySettings({ fee_per_trade: Number(el.inpFee.value) }));
  if (el.inpCooldown) {
    el.inpCooldown.addEventListener("change", () => {
      const val = Math.max(0, Math.round(Number(el.inpCooldown.value) || 0));
      el.inpCooldown.value = val;
      applySettings({ signal_cooldown_mins: val });
    });
    commitOnEnter(el.inpCooldown);
  }
  const debounceSetting = (inputEl, key) => {
    let timer = null;
    const commit = () => {
      if (timer) clearTimeout(timer);
      const val = Number(inputEl.value);
      if (Number.isFinite(val) && val >= 0) {
        applySettings({ [key]: val });
      }
    };
    inputEl.addEventListener("input", () => {
      if (timer) clearTimeout(timer);
      timer = setTimeout(commit, 450);
    });
    inputEl.addEventListener("change", commit);
    commitOnEnter(inputEl);
  };
  if (el.inpDailyTarget) {
    debounceSetting(el.inpDailyTarget, "daily_profit_target");
  }
  if (el.inpDailyLoss) {
    debounceSetting(el.inpDailyLoss, "daily_loss_limit");
  }
  if (el.chkDailyLock) {
    el.chkDailyLock.addEventListener("change", () =>
      applySettings({
        daily_lock_enabled: el.chkDailyLock.checked,
        daily_profit_target: el.inpDailyTarget ? Number(el.inpDailyTarget.value) : 1600,
        daily_loss_limit: el.inpDailyLoss ? Number(el.inpDailyLoss.value) : 1500,
      })
    );
  }
  [el.inpBuffer, el.inpTarget, el.inpSl, el.inpLots, el.inpFee].forEach(commitOnEnter);
  el.inpCutoff.addEventListener("change", () => applySettings({ cutoff_time: el.inpCutoff.value }));
  el.chkAutoPaper.addEventListener("change", () => applySettings({ auto_paper_trade: el.chkAutoPaper.checked }));

  // Strike Search & Auto 240-280
  for (const side of ["CE", "PE"]) {
    const refs = el[side];
    const applyStrike = () => {
      const strike = parseStrikeInput(refs.search.value);
      if (strike > 0) {
        applySettings(side === "CE" ? { ce_strike: strike } : { pe_strike: strike });
      }
    };
    refs.applyBtn.addEventListener("click", applyStrike);
    refs.search.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        applyStrike();
      }
    });
    refs.search.addEventListener("change", () => {
      if (refs.search.value.includes("₹")) applyStrike();
    });
    refs.autoBtn.addEventListener("click", () => {
      refs.search.value = "";
      applySettings(side === "CE" ? { ce_strike: 0 } : { pe_strike: 0 });
    });
    refs.fitBtn.addEventListener("click", () => {
      resetChartView(state.charts[side]);
      drawCandlestickChart(side);
    });
    refs.demoSigBtn.addEventListener("click", async () => {
      const res = await apiPost(`/api/demo/signal/${side}`);
      if (!res?.ok && res?.error) {
        showClickablePopup({ eventType: "ENTRY", side, strike: "", title: "Demo Note", body: res.error });
      }
    });
    attachChartInteractions(side);
  }

  // Alerts
  el.soundToggleBtn.addEventListener("click", () => {
    state.soundEnabled = !state.soundEnabled;
    el.soundToggleBtn.classList.toggle("active", state.soundEnabled);
    el.soundToggleBtn.innerHTML = `<span>🔔 Beep: ${state.soundEnabled ? "ON" : "OFF"}</span>`;
  });

  el.testSoundBtn.addEventListener("click", () => {
    ensureAudioCtx();
    playTradeBeep("ENTRY");
    showClickablePopup({
      eventType: "ENTRY",
      side: "CE",
      strike: state.snapshot?.option_charts?.CE?.strike || "24600",
      title: "🔔 ALERT TEST (CLICKABLE)",
      body: "Beep sound & click-to-jump popup working cleanly!",
    });
  });

  el.popupPermBtn.addEventListener("click", async () => {
    if ("Notification" in window) {
      await Notification.requestPermission();
      updatePopupPermBtn();
    }
  });

  // Tabs & Journal
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.activeTab = btn.dataset.tab;
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b === btn));
      document.querySelectorAll(".tab-pane").forEach((p) => p.classList.toggle("active", p.id === `pane-${state.activeTab}`));
      el.dailyDateWrap.classList.toggle("hidden", state.activeTab !== "daily" && state.activeTab !== "analytics");
      if (state.activeTab === "analytics") {
        fetchDayEndAnalytics();
      }
    });
  });

  if (el.analyticsScopeGroup) {
    el.analyticsScopeGroup.addEventListener("click", (ev) => {
      const btn = ev.target.closest(".tf-btn");
      if (!btn) return;
      state.analyticsScope = btn.dataset.scope || "day";
      el.analyticsScopeGroup.querySelectorAll(".tf-btn").forEach((b) => b.classList.toggle("active", b === btn));
      fetchDayEndAnalytics();
    });
  }

  if (el.analyticsFilterGroup) {
    el.analyticsFilterGroup.addEventListener("click", (ev) => {
      const btn = ev.target.closest(".tf-btn");
      if (!btn) return;
      state.analyticsFilter = btn.dataset.filter || "all";
      el.analyticsFilterGroup.querySelectorAll(".tf-btn").forEach((b) => b.classList.toggle("active", b === btn));
      renderDayEndAnalytics();
    });
  }

  if (el.analyticsRefreshBtn) {
    el.analyticsRefreshBtn.addEventListener("click", () => fetchDayEndAnalytics());
  }

  el.journalDateInput.addEventListener("change", () => {
    state.selectedDate = el.journalDateInput.value;
    if (state.selectedDate) fetchJournalForDate(state.selectedDate);
  });

  el.clearDemoBtn.addEventListener("click", async () => {
    const res = await apiPost("/api/journal/clear-demo");
    if (res?.state) applySnapshot(res.state);
  });

  el.syncReplayBtn.addEventListener("click", async () => {
    const res = await apiPost("/api/journal/sync-replay");
    if (res?.state) applySnapshot(res.state);
  });

  // Fyers Modal
  el.fyersBtn.addEventListener("click", () => {
    el.modalFeedback.textContent = "";
    el.fyersModal.classList.remove("hidden");
  });
  el.closeModalBtn.addEventListener("click", () => el.fyersModal.classList.add("hidden"));
  el.syncTokenBtn.addEventListener("click", async () => {
    el.modalFeedback.textContent = "Syncing token from my-orderbook...";
    const res = await apiPost("/api/fyers/sync");
    if (res?.state) applySnapshot(res.state);
    el.modalFeedback.textContent = res?.ok ? "Connected to Fyers!" : res?.state?.status_message || "Token not valid.";
    if (res?.ok) setTimeout(() => el.fyersModal.classList.add("hidden"), 700);
  });
  el.openLoginBtn.addEventListener("click", async () => {
    const res = await apiGet("/api/fyers/login-url");
    if (res?.ok && res?.url) {
      window.open(res.url, "_blank");
      el.modalFeedback.textContent = "Login page opened. Paste redirected URL below after login.";
    } else {
      el.modalFeedback.textContent = res?.error || "Unable to generate login URL.";
    }
  });
  el.exchangeForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    el.modalFeedback.textContent = "Verifying auth code...";
    const res = await apiPost("/api/fyers/exchange", { auth_code_or_url: el.authCodeInput.value });
    if (res?.state) applySnapshot(res.state);
    el.modalFeedback.textContent = res?.ok ? "Fyers Connected!" : res?.error || "Auth exchange failed.";
    if (res?.ok) setTimeout(() => el.fyersModal.classList.add("hidden"), 700);
  });

  window.addEventListener("resize", () => {
    drawCandlestickChart("CE");
    drawCandlestickChart("PE");
  });
}

/* ---------- WebSocket Loop ---------- */
function connectWebSocket() {
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  const ws = new WebSocket(`${proto}//${location.host}/ws`);
  ws.onmessage = async (ev) => {
    try {
      const msg = JSON.parse(ev.data);
      if (msg.type === "snapshot") {
        applySnapshot(msg);
      } else if (msg.type === "tick") {
        if (!state.snapshot) return;
        state.snapshot.spot_price = msg.spot_price;
        state.snapshot.spot_change = msg.spot_change;
        state.snapshot.spot_change_pct = msg.spot_change_pct;
        state.snapshot.fyers_connected = msg.fyers_connected;
        if (state.snapshot.settings) {
          state.snapshot.settings.now_ist_hhmm = msg.now_ist_hhmm;
          state.snapshot.settings.entry_window_open = msg.entry_window_open;
          if (msg.cooldown !== undefined) {
            state.snapshot.settings.cooldown = msg.cooldown;
          }
        }
        for (const side of ["CE", "PE"]) {
          const tick = msg.option_ticks?.[side];
          const ch = state.snapshot.option_charts?.[side];
          if (tick && ch && tick.symbol === ch.symbol) {
            ch.ltp = tick.ltp;
            ch.change = tick.change;
            ch.change_pct = tick.change_pct;
            ch.in_target_range = tick.in_target_range;
            ch.active_trade = tick.active_trade;
            ch.pending_setup = tick.pending_setup;
            if (tick.last_candle) {
              const lc = tick.last_candle;
              if (!ch.candles.length || ch.candles[ch.candles.length - 1].time !== lc.time) {
                ch.candles.push(lc);
              } else {
                ch.candles[ch.candles.length - 1] = lc;
              }
            }
          }
        }
        renderHeaderAndControls();
        renderOptionSide("CE");
        renderOptionSide("PE");
      } else if (msg.type === "trade_event") {
        handleTradeEvent(msg);
        const snap = await apiGet("/api/state");
        applySnapshot(snap);
      }
    } catch (err) {
      console.error("WS error", err);
    }
  };
  ws.onclose = () => {
    setTimeout(connectWebSocket, 2000);
  };
}

(async function init() {
  wireEvents();
  updatePopupPermBtn();
  const snap = await apiGet("/api/state");
  applySnapshot(snap);
  connectWebSocket();
})();
