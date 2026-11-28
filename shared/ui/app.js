/* 共享前端：Windows 走本地 HTTP API，Android 走 JavaScript Bridge。零外部依赖。 */
const $ = (s) => document.querySelector(s);
const $$ = (s) => Array.from(document.querySelectorAll(s));
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
}[c]));

const Bridge = {
  android: typeof window.AndroidBridge !== "undefined",
  async get(endpoint, params = {}) {
    if (this.android) {
      const raw = window.AndroidBridge.getData(endpoint, JSON.stringify(params));
      return JSON.parse(raw);
    }
    const query = Object.keys(params).length ? "?" + new URLSearchParams(params) : "";
    const res = await fetch("/api/" + endpoint + query);
    if (!res.ok) throw new Error("请求失败 " + res.status);
    return res.json();
  },
  async post(endpoint, body = {}) {
    if (this.android) return JSON.parse(window.AndroidBridge.postData(endpoint, JSON.stringify(body)));
    const res = await fetch("/api/" + endpoint, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body)
    });
    if (!res.ok) throw new Error("请求失败 " + res.status);
    return res.json();
  }
};

const state = {
  tab: "timeline", today: "", settings: {}, range: {},
  timelineDate: "", appsRange: 7, trendDays: 30,
  calMonth: "", reportKind: "day", reportDate: ""
};

function fmtDur(sec) {
  sec = Math.max(0, Math.round(sec || 0));
  const h = Math.floor(sec / 3600), m = Math.floor(sec % 3600 / 60), s = sec % 60;
  if (h) return `${h} 小时 ${m} 分`;
  if (m) return `${m} 分钟 ${s} 秒`;
  return `${s} 秒`;
}
function fmtShort(sec) {
  sec = Math.max(0, Math.round(sec || 0));
  const h = Math.floor(sec / 3600), m = Math.floor(sec % 3600 / 60);
  if (h) return `${h}h ${m}m`;
  if (m) return `${m}m`;
  return `${sec}s`;
}
function fmtClock(ts) {
  const d = new Date(ts * 1000);
  return String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
}
function todayStr() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}
function shiftDay(day, delta) {
  const d = new Date(day + "T12:00:00");
  d.setDate(d.getDate() + delta);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}
function shiftMonth(month, delta) {
  const [y, m] = month.split("-").map(Number);
  const d = new Date(y, m - 1 + delta, 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}
function weekStart(day) {
  const d = new Date(day + "T12:00:00");
  d.setDate(d.getDate() - d.getDay());
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}
function svg(w, h, inner) {
  return `<svg viewBox="0 0 ${w} ${h}" xmlns="http://www.w3.org/2000/svg" role="img">${inner}</svg>`;
}
function empty(text) { return `<div class="empty">${esc(text)}</div>`; }
function toast(text) {
  const el = $("#toast");
  el.textContent = text;
  el.classList.add("show");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => el.classList.remove("show"), 2200);
}

/* ---------- 摘要卡 ---------- */
async function renderSummary() {
  const [today, apps, trend] = await Promise.all([
    Bridge.get("day", { date: state.today }),
    Bridge.get("apps", { start: state.today, end: state.today }),
    Bridge.get("trend", { days: 7 })
  ]);
  const weekTotal = trend.days.reduce((a, d) => a + d.total, 0);
  const top = apps.apps[0];
  $("#summary").innerHTML = `
    <div class="stat"><div class="label">今日总时长</div>
      <div class="value">${fmtDur(today.total)}</div>
      <div class="sub">${today.sessions.length} 段前台记录</div></div>
    <div class="stat"><div class="label">今日使用最多</div>
      <div class="value" style="font-size:20px">${esc(top ? top.label : "暂无数据")}</div>
      <div class="sub">${top ? fmtDur(top.total) : "记录后自动更新"}</div></div>
    <div class="stat"><div class="label">近 7 天总时长</div>
      <div class="value">${fmtDur(weekTotal)}</div>
      <div class="sub">日均 ${fmtDur(weekTotal / Math.max(1, trend.days.length))}</div></div>
    <div class="stat"><div class="label">数据覆盖</div>
      <div class="value">${trend.days.length}<small>天</small></div>
      <div class="sub">累计 ${state.range.first_day || "—"} 起</div></div>`;
}

/* ---------- 每日时间轴 ---------- */
function renderTimeline(d) {
  const host = $("#timelineView");
  if (!d.sessions.length) { host.innerHTML = empty("这一天没有记录。屏幕点亮并打开应用后会自动累计。"); renderTimelineApps(d); return; }
  const groups = new Map();
  d.sessions.forEach((s) => {
    if (!groups.has(s.app_key)) groups.set(s.app_key, { label: s.label, color: s.color, items: [], total: 0 });
    const g = groups.get(s.app_key);
    g.items.push(s);
    g.total += s.duration;
  });
  const rows = [...groups.values()].sort((a, b) => b.total - a.total);
  const W = 1000, left = 168, right = 16, plotW = W - left - right;
  const rowH = 30, gap = 8, top = 30;
  const H = top + rows.length * (rowH + gap) + 16;
  const dayStart = new Date(d.day + "T00:00:00").getTime() / 1000;
  const daySec = 86400;
  let out = "";
  for (let h = 0; h <= 24; h += 2) {
    const x = left + (h / 24) * plotW;
    out += `<line class="grid-line" x1="${x}" y1="${top - 6}" x2="${x}" y2="${H - 12}"/>`;
    out += `<text class="axis-label" x="${x}" y="${top - 12}" text-anchor="middle">${String(h).padStart(2, "0")}:00</text>`;
  }
  rows.forEach((g, i) => {
    const y = top + i * (rowH + gap);
    out += `<text class="axis-label" x="${left - 10}" y="${y + 20}" text-anchor="end">${esc(g.label.slice(0, 14))}</text>`;
    out += `<rect x="${left}" y="${y}" width="${plotW}" height="${rowH}" rx="6" fill="#f8fafc"/>`;
    g.items.forEach((s) => {
      const x = left + Math.max(0, (s.start - dayStart) / daySec) * plotW;
      const w = Math.max(2, Math.min(plotW, (s.duration / daySec) * plotW));
      out += `<rect class="bar" x="${x.toFixed(1)}" y="${y}" width="${w.toFixed(1)}" height="${rowH}" rx="5" fill="${g.color}"><title>${esc(s.label)} ${fmtClock(s.start)}–${fmtClock(s.end)} · ${fmtDur(s.duration)}</title></rect>`;
    });
    out += `<text class="axis-label" x="${left + plotW - 6}" y="${y + 20}" text-anchor="end" fill="#334155">${fmtShort(g.total)}</text>`;
  });
  host.innerHTML = svg(W, H, out);
  renderTimelineApps(d);
}
function renderTimelineApps(d) {
  const apps = d.apps.slice(0, 12);
  $("#timelineApps").innerHTML = apps.length
    ? apps.map((a) => `<span class="app-chip"><i class="dot" style="background:${a.color}"></i>${esc(a.label)} · ${fmtShort(a.total)}</span>`).join("")
    : `<span class="hint">暂无应用数据</span>`;
}

/* ---------- 应用排行与饼图 ---------- */
function renderApps(data) {
  const apps = data.apps.slice(0, 12);
  const barsHost = $("#appsBars"), pieHost = $("#appsPie");
  if (!apps.length) { barsHost.innerHTML = empty("该区间暂无数据"); pieHost.innerHTML = empty("该区间暂无数据"); return; }
  const max = Math.max(...apps.map((a) => a.total), 1);
  const W = 620, left = 150, plotW = 420, rowH = 26;
  const H = apps.length * (rowH + 8) + 24;
  let bars = "";
  apps.forEach((a, i) => {
    const y = 12 + i * (rowH + 8), w = Math.max(3, (a.total / max) * plotW);
    bars += `<text class="axis-label" x="${left - 8}" y="${y + 18}" text-anchor="end">${esc(a.label.slice(0, 12))}</text>`;
    bars += `<rect class="bar" x="${left}" y="${y}" width="${w.toFixed(1)}" height="${rowH}" rx="5" fill="${a.color}"><title>${esc(a.label)} · ${fmtDur(a.total)}</title></rect>`;
    bars += `<text class="axis-label" x="${left + w + 6}" y="${y + 18}">${fmtShort(a.total)}</text>`;
  });
  barsHost.innerHTML = svg(W, H, bars);

  const total = apps.reduce((a, b) => a + b.total, 0);
  const cx = 145, cy = 145, r = 108, ir = 62;
  let angle = -Math.PI / 2, paths = "";
  apps.forEach((a) => {
    const sweep = (a.total / total) * Math.PI * 2;
    if (sweep <= 0) return;
    const end = angle + sweep;
    const p = (rad, rr) => `${(cx + Math.cos(rad) * rr).toFixed(2)} ${(cy + Math.sin(rad) * rr).toFixed(2)}`;
    const large = sweep > Math.PI ? 1 : 0;
    paths += `<path class="bar" d="M ${p(angle, r)} A ${r} ${r} 0 ${large} 1 ${p(end, r)} L ${p(end, ir)} A ${ir} ${ir} 0 ${large} 0 ${p(angle, ir)} Z" fill="${a.color}"><title>${esc(a.label)} ${fmtDur(a.total)}</title></path>`;
    angle = end;
  });
  const legend = apps.slice(0, 8).map((a) =>
    `<span><i style="background:${a.color}"></i>${esc(a.label.slice(0, 10))} ${Math.round(a.total / total * 100)}%</span>`).join("");
  pieHost.innerHTML = svg(360, 300,
    paths + `<circle cx="${cx}" cy="${cy}" r="${ir - 2}" fill="#fff"/>` +
    `<text x="${cx}" y="${cy - 2}" text-anchor="middle" font-size="17" font-weight="700">${fmtShort(total)}</text>` +
    `<text x="${cx}" y="${cy + 18}" text-anchor="middle" font-size="11" fill="#64748b">总时长</text>`) +
    `<div class="legend">${legend}</div>`;
}

/* ---------- 趋势折线 ---------- */
function renderTrend(data) {
  const host = $("#trendView");
  const days = data.days;
  if (!days.length) { host.innerHTML = empty("暂无趋势数据"); return; }
  const W = 1000, H = 300, left = 58, right = 18, top = 22, bottom = 42;
  const plotW = W - left - right, plotH = H - top - bottom;
  const max = Math.max(...days.map((d) => d.total), 60);
  const x = (i) => left + (days.length === 1 ? plotW / 2 : (i / (days.length - 1)) * plotW);
  const y = (v) => top + plotH - (v / max) * plotH;
  const pts = days.map((d, i) => `${x(i).toFixed(1)},${y(d.total).toFixed(1)}`).join(" ");
  let out = "";
  for (let i = 0; i <= 3; i++) {
    const gy = top + (plotH / 3) * i;
    out += `<line class="grid-line" x1="${left}" y1="${gy}" x2="${W - right}" y2="${gy}"/>`;
    out += `<text class="axis-label" x="${left - 8}" y="${gy + 4}" text-anchor="end">${fmtShort(max * (1 - i / 3))}</text>`;
  }
  out += `<polygon points="${left},${top + plotH} ${pts} ${x(days.length - 1)},${top + plotH}" fill="rgba(37,99,235,.10)"/>`;
  out += `<polyline points="${pts}" fill="none" stroke="#2563eb" stroke-width="2.5" stroke-linejoin="round"/>`;
  const step = Math.max(1, Math.ceil(days.length / 8));
  days.forEach((d, i) => {
    out += `<circle cx="${x(i).toFixed(1)}" cy="${y(d.total).toFixed(1)}" r="3" fill="#2563eb"><title>${d.day} · ${fmtDur(d.total)}</title></circle>`;
    if (i % step === 0 || i === days.length - 1)
      out += `<text class="axis-label" x="${x(i).toFixed(1)}" y="${H - 14}" text-anchor="middle">${d.day.slice(5)}</text>`;
  });
  host.innerHTML = svg(W, H, out);
}

/* ---------- 月历热力图 ---------- */
function renderCalendar(data) {
  const host = $("#calendarView");
  $("#calMonth").textContent = data.month;
  const map = new Map(data.days.map((d) => [d.day, d.total]));
  const [year, month] = data.month.split("-").map(Number);
  const firstDow = (new Date(year, month - 1, 1).getDay() + 6) % 7;
  const totalDays = new Date(year, month, 0).getDate();
  const max = Math.max(...data.days.map((d) => d.total), 1);
  const cell = 94, gapX = 6, gapY = 6, left = 8, top = 30;
  const cols = 7, rows = Math.ceil((firstDow + totalDays) / cols);
  const W = left * 2 + cols * cell + (cols - 1) * gapX;
  const H = top + rows * (cell * 0.72 + gapY) + 20;
  const names = ["一", "二", "三", "四", "五", "六", "日"];
  let out = names.map((n, i) =>
    `<text class="axis-label" x="${left + i * (cell + gapX) + cell / 2}" y="${top - 10}" text-anchor="middle">周${n}</text>`).join("");
  for (let d = 1; d <= totalDays; d++) {
    const idx = firstDow + d - 1;
    const cx = left + (idx % cols) * (cell + gapX);
    const cy = top + Math.floor(idx / cols) * (cell * 0.72 + gapY);
    const day = `${data.month}-${String(d).padStart(2, "0")}`;
    const total = map.get(day) || 0;
    const alpha = total ? 0.14 + Math.min(1, total / max) * 0.8 : 0;
    out += `<g class="bar" data-day="${day}" style="cursor:pointer">` +
      `<rect x="${cx}" y="${cy}" width="${cell}" height="${cell * 0.72}" rx="9" fill="${total ? `rgba(37,99,235,${alpha.toFixed(2)})` : "#f1f5f9"}"/>` +
      `<text x="${cx + 10}" y="${cy + 20}" font-size="12" font-weight="600">${d}</text>` +
      `<text x="${cx + 10}" y="${cy + 41}" font-size="11" fill="#334155">${total ? fmtShort(total) : "—"}</text>` +
      `<title>${day} · ${fmtDur(total)}</title></g>`;
  }
  host.innerHTML = svg(W, H, out);
  $$("#calendarView g[data-day]").forEach((g) =>
    g.addEventListener("click", () => {
      state.timelineDate = g.dataset.day;
      $("#timelineDate").value = state.timelineDate;
      switchTab("timeline");
      loadTimeline();
    }));
}

/* ---------- 日报 / 周报 ---------- */
function renderReport(data, kind) {
  const host = $("#reportView");
  const delta = data.delta || 0;
  const positive = delta > 0;
  const title = kind === "day" ? `${data.day} 日报` : `${data.week_start} ~ ${data.week_end} 周报`;
  const apps = data.apps || [];
  const total = data.total || 0;
  const rows = apps.map((a) => `
    <tr>
      <td><span class="dot" style="display:inline-block;margin-right:8px;background:${a.color}"></span>${esc(a.label)}</td>
      <td class="num">${fmtDur(a.total)}</td>
      <td class="num">${total ? Math.round(a.total / total * 100) : 0}%</td>
      <td><div class="pct-bar"><i style="width:${total ? (a.total / total * 100).toFixed(1) : 0}%;background:${a.color}"></i></div></td>
    </tr>`).join("");
  host.innerHTML = `
    <div class="card">
      <div class="report-head">
        <div><div class="label" style="color:var(--muted);font-size:12px">${title}</div>
          <div class="big">${fmtDur(total)}</div></div>
        <div><div style="color:var(--muted);font-size:12px">对比上一周期</div>
          <div class="${positive ? "up" : "down"}" style="font-size:18px;font-weight:600">${positive ? "+" : ""}${fmtDur(delta)}</div></div>
        <div><div style="color:var(--muted);font-size:12px">上一周期</div>
          <div style="font-size:18px;font-weight:600">${fmtDur(data.prev_total)}</div></div>
        ${kind === "day" ? `<div><div style="color:var(--muted);font-size:12px">前台会话</div>
          <div style="font-size:18px;font-weight:600">${(data.sessions || []).length} 段</div></div>` : ""}
      </div>
      <table class="report-table">
        <thead><tr><th>应用</th><th class="num">时长</th><th class="num">占比</th><th style="width:180px">分布</th></tr></thead>
        <tbody>${rows || `<tr><td colspan="4" style="text-align:center;color:var(--muted)">该周期暂无数据</td></tr>`}</tbody>
      </table>
    </div>`;
}

/* ---------- 加载各视图 ---------- */
async function loadTimeline() {
  const d = await Bridge.get("day", { date: state.timelineDate });
  $("#timelineDate").value = state.timelineDate;
  renderTimeline(d);
}
async function loadApps() {
  const end = state.today;
  const start = shiftDay(end, -(state.appsRange - 1));
  renderApps(await Bridge.get("apps", { start, end }));
}
async function loadTrend() { renderTrend(await Bridge.get("trend", { days: state.trendDays })); }
async function loadCalendar() { renderCalendar(await Bridge.get("calendar", { month: state.calMonth })); }
async function loadReport() {
  const endpoint = state.reportKind === "day" ? "report/day" : "report/week";
  const params = state.reportKind === "day"
    ? { date: state.reportDate }
    : { start: weekStart(state.reportDate) };
  renderReport(await Bridge.get(endpoint, params), state.reportKind);
}

async function loadActive() {
  try {
    if (state.tab === "timeline") await loadTimeline();
    else if (state.tab === "apps") await loadApps();
    else if (state.tab === "trend") await loadTrend();
    else if (state.tab === "calendar") await loadCalendar();
    else if (state.tab === "report") await loadReport();
  } catch (e) { toast("加载失败：" + e.message); }
}

function switchTab(tab) {
  state.tab = tab;
  $$("#tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  $$(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === "panel-" + tab));
  if (location.hash !== "#" + tab) history.replaceState(null, "", "#" + tab);
  loadActive();
}

/* ---------- 设置 ---------- */
async function loadSettings() {
  $("#setRetention").value = state.settings.retention_days || "90";
  $("#setAutostart").checked = String(state.settings.autostart).toLowerCase() === "true";
  if (Bridge.android) $("#autostartRow").style.display = "none";
  const status = await Bridge.get("status");
  $("#setPause").textContent = status.paused ? "▶ 继续记录" : "⏸ 暂停记录";
}
async function saveSetting(payload, message) {
  try {
    const res = await Bridge.post("settings", payload);
    state.settings = res.settings;
    toast(message);
  } catch (e) { toast("保存失败：" + e.message); }
}

/* ---------- 事件绑定 ---------- */
function bindEvents() {
  $$("#tabs button").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.tab)));
  $("#timelinePrev").onclick = () => { state.timelineDate = shiftDay(state.timelineDate, -1); loadTimeline(); };
  $("#timelineNext").onclick = () => { state.timelineDate = shiftDay(state.timelineDate, 1); loadTimeline(); };
  $("#timelineToday").onclick = () => { state.timelineDate = state.today; loadTimeline(); };
  $("#timelineDate").onchange = (e) => { if (e.target.value) { state.timelineDate = e.target.value; loadTimeline(); } };

  $$(".range-btn").forEach((b) => b.onclick = () => {
    $$(".range-btn").forEach((x) => x.classList.remove("active"));
    b.classList.add("active");
    state.appsRange = Number(b.dataset.range);
    loadApps();
  });
  $$(".trend-btn").forEach((b) => b.onclick = () => {
    $$(".trend-btn").forEach((x) => x.classList.remove("active"));
    b.classList.add("active");
    state.trendDays = Number(b.dataset.days);
    loadTrend();
  });
  $("#calPrev").onclick = () => { state.calMonth = shiftMonth(state.calMonth, -1); loadCalendar(); };
  $("#calNext").onclick = () => { state.calMonth = shiftMonth(state.calMonth, 1); loadCalendar(); };

  $$(".report-btn").forEach((b) => b.onclick = () => {
    $$(".report-btn").forEach((x) => x.classList.remove("active"));
    b.classList.add("active");
    state.reportKind = b.dataset.kind;
    loadReport();
  });
  $("#reportDate").onchange = (e) => { if (e.target.value) { state.reportDate = e.target.value; loadReport(); } };
  $("#reportPrev").onclick = () => {
    state.reportDate = shiftDay(state.reportDate, state.reportKind === "week" ? -7 : -1);
    loadReport();
  };
  $("#reportNext").onclick = () => {
    state.reportDate = shiftDay(state.reportDate, state.reportKind === "week" ? 7 : 1);
    loadReport();
  };

  $("#setRetention").onchange = (e) => saveSetting({ retention_days: e.target.value }, "保留策略已更新");
  $("#setAutostart").onchange = (e) => saveSetting({ autostart: e.target.checked }, "开机自启已更新");
  $("#setPause").onclick = async () => {
    try {
      const res = await Bridge.post("pause", {});
      $("#setPause").textContent = res.paused ? "▶ 继续记录" : "⏸ 暂停记录";
      toast(res.paused ? "已暂停记录" : "已继续记录");
    } catch (e) { toast("操作失败：" + e.message); }
  };
  $("#setCleanup").onclick = async () => {
    try { const res = await Bridge.post("cleanup", {}); toast(`已清理 ${res.removed} 条记录`); }
    catch (e) { toast("清理失败：" + e.message); }
  };
}

/* ---------- 初始化 ---------- */
async function init() {
  bindEvents();
  try {
    const boot = await Bridge.get("bootstrap");
    state.today = boot.today;
    state.settings = boot.settings;
    state.range = boot.range;
    state.timelineDate = boot.today;
    state.calMonth = boot.today.slice(0, 7);
    state.reportDate = boot.today;
    $("#rangeLabel").textContent = boot.range.first_day
      ? `数据 ${boot.range.first_day} 起 · 本地存储`
      : "本地存储 · 仅本机可见";
    $("#timelineDate").value = state.timelineDate;
    $("#reportDate").value = state.reportDate;
    await renderSummary();
    await loadSettings();
    const hash = location.hash.replace("#", "");
    switchTab(["timeline", "apps", "trend", "calendar", "report", "settings"].includes(hash) ? hash : "timeline");
  } catch (e) {
    $("#summary").innerHTML = empty("初始化失败：" + e.message);
    toast("无法读取本地数据：" + e.message);
  }
}

init();
