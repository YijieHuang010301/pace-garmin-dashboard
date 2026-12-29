"use strict";

const shapes = {
  brand: '<path d="M2 12h5l3-6 4 12 3-6h5"/>',
  grid: '<rect x="3.5" y="3.5" width="6.5" height="6.5" rx="1.4"/><rect x="14" y="3.5" width="6.5" height="6.5" rx="1.4"/><rect x="3.5" y="14" width="6.5" height="6.5" rx="1.4"/><rect x="14" y="14" width="6.5" height="6.5" rx="1.4"/>',
  trend: '<path d="M3.5 4.5v15h17M7 14l4-4 3 2 5-6m-3 0h3v3"/>',
  calendar: '<rect x="3.5" y="5.5" width="17" height="15" rx="3"/><path d="M7.5 3.5v4m9-4v4m-13 3h17m-13 4h2m5 0h2"/>',
  watch: '<rect x="6" y="6" width="12" height="12" rx="3"/><path d="M9 6l1-3h4l1 3m-6 12 1 3h4l1-3m-4-7 1 2 2-1"/>',
  settings: '<path d="m10 3-.6 2.2-1.5.8-2.2-.6-2 3.3 1.6 1.6v2.1l-1.6 1.6 2 3.3 2.2-.6 1.5.9.6 2.2h4l.6-2.2 1.5-.9 2.2.6 2-3.3-1.6-1.6v-2.1l1.6-1.6-2-3.3-2.2.6-1.5-.8L14 3z"/><circle cx="12" cy="11.5" r="2.5"/>',
  refresh: '<path d="M20 11a8 8 0 0 0-13.6-5.7L4 8m0-4v4h4m-4 5A8 8 0 0 0 17.6 19L20 16m0 4v-4h-4"/>',
  right: '<path d="m9 6 6 6-6 6"/>',
  arrow: '<path d="M4 12h15m-6-6 6 6-6 6"/>',
  moon: '<path d="M20.5 15A8.5 8.5 0 0 1 9 3.5 8.6 8.6 0 1 0 20.5 15Z"/><path d="M17 3.5v4m-2-2h4"/>',
  heart: '<path d="M20.1 5.2a4.7 4.7 0 0 0-6.7 0L12 6.6l-1.4-1.4a4.7 4.7 0 0 0-6.7 6.7L12 20l8.1-8.1a4.7 4.7 0 0 0 0-6.7Z"/><path d="M4 12h4l2-3 2.4 5 2-2H19"/>',
  battery: '<rect x="3" y="7" width="17" height="10" rx="2"/><path d="M22 10v4m-9-6-3 4h3l-2 4"/>',
  bolt: '<path d="m13 2-8 12h6l-1 8 9-12h-6l1-8Z"/>',
  spark: '<path d="M12 2.5c0 6.1 3.4 9.5 9.5 9.5-6.1 0-9.5 3.4-9.5 9.5 0-6.1-3.4-9.5-9.5-9.5 6.1 0 9.5-3.4 9.5-9.5Z"/>',
  info: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5m0-8h.01"/>',
  run: '<circle cx="15.3" cy="4.5" r="2"/><path d="m7 11 2.5-3 3.8.7 2.5 3.3H20m-7-3.3-3 5 4 2v4.8M4 17h4l2-3"/>',
  leaf: '<path d="M20 4c1 9-2.5 14-9 14-4 0-5.7-3.5-5.2-6.5C6.5 6.5 12 5 20 4ZM4 21c2-4 6-7.5 11-10"/>',
  strength: '<path d="M3 9v6m18-6v6M6 7v10m12-10v10M6 12h12"/>',
  close: '<path d="m6 6 12 12M6 18 18 6"/>',
  check: '<path d="m5 12 5 5 9-10"/>',
};
const views = {overview: "今日概览", runs: "训练", trends: "训练", health: "身体趋势", plan: "训练计划"};
const hrvStatus = {BALANCED: "处于个人基线", UNBALANCED: "偏离个人基线", LOW: "低于个人基线", POOR: "水平偏低"};
const sports = {balanced: "通用体能", running: "跑步", cycling: "骑行"};
const zones = {
  "Asia/Shanghai": "北京时间", "America/Los_Angeles": "美国太平洋时间",
  "America/Denver": "美国山地时间", "America/Chicago": "美国中部时间",
  "America/New_York": "美国东部时间", "Asia/Tokyo": "日本时间",
  "Asia/Hong_Kong": "香港时间", "Asia/Singapore": "新加坡时间",
  "Europe/London": "英国时间", "Europe/Paris": "中欧时间", "Australia/Sydney": "悉尼时间", UTC: "UTC",
};
const regionLinks = {
  global: "https://connect.garmin.com/app/settings/personalApiToken",
  china: "https://connect.garmin.cn/app/settings/personalApiToken",
};
const $ = selector => document.querySelector(selector);
const view = $("#view");
const modal = $("#modal");
const toast = $("#toast");
const browserZone = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
let data;
let localeRange = 7;
let chartMetric = "runMeters";
let selectedBar;
let allActivitiesOpen = false;
let runningListScroll = 0;
const trendRanges = [[7,"7 天"],[30,"1 个月"],[90,"3 个月"],[365,"1 年"]];
const trendResponses = new Map();
const trendRequests = new Set();
let trendSource;
let trendPoll;
let pendingCheck;
let toastTimer;
let actionRunning = false;
let lastFocused;
let refreshIndex = 0;

const has = value => typeof value === "number" && Number.isFinite(value);
const dateObj = day => new Date(`${day}T12:00:00Z`);
const dayFmt = new Intl.DateTimeFormat("zh-CN", {month: "numeric", day: "numeric", timeZone: "UTC"});
const weekFmt = new Intl.DateTimeFormat("zh-CN", {weekday: "long", timeZone: "UTC"});
const short = day => dayFmt.format(dateObj(day));
const weekday = day => weekFmt.format(dateObj(day));
const currentView = () => {
  const section = location.hash.slice(1).split("/", 1)[0];
  return Object.hasOwn(views, section) ? section : "overview";
};
const escapeHtml = value => String(value ?? "").replace(/[&<>"']/g, char => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;",
})[char]);

function svg(name) {
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${shapes[name]}</svg>`;
}

function icon(name) {
  return `<span data-icon="${name}">${svg(name)}</span>`;
}

document.querySelectorAll("[data-icon]").forEach(node => {
  node.innerHTML = svg(node.dataset.icon);
});

async function api(url, payload) {
  const options = {cache: "no-store"};
  if (payload !== undefined) {
    options.method = "POST";
    options.headers = {"Content-Type": "application/json", "X-Pace-CSRF": data.csrf};
    options.body = JSON.stringify(payload);
  }
  const response = await fetch(url, options);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.error || "暂时无法访问看板，请稍后重试。");
  return body;
}

async function refresh(force = false) {
  const request = ++refreshIndex;
  const next = await api(`/api/dashboard?tz=${encodeURIComponent(browserZone)}`);
  if (request !== refreshIndex) return data;
  const changed = !data || data.settings.timezone !== next.settings.timezone ||
    ["date","connected","busy","lastSync","error","yearTrendCached"].some(key => data[key] !== next[key]) ||
    JSON.stringify(data.runningTotals) !== JSON.stringify(next.runningTotals) ||
    JSON.stringify(data.trainingMetrics) !== JSON.stringify(next.trainingMetrics);
  data = next;
  if (force || changed) render();
  scheduleRefresh();
  return data;
}

function scheduleRefresh() {
  clearTimeout(pendingCheck);
  pendingCheck = setTimeout(() => {
    refresh().catch(() => {
      if (data?.busy) showToast("同步状态暂时无法读取，稍后会重试。");
      scheduleRefresh();
    });
  }, data?.busy ? 1800 : 45000);
}

function syncTime(value) {
  if (!value) return "尚未同步";
  const options = {month:"numeric",day:"numeric",hour:"2-digit",minute:"2-digit",
    timeZone:data.settings.timezone,hour12:false};
  return new Intl.DateTimeFormat("zh-CN", options).format(new Date(value));
}

function showToast(message) {
  clearTimeout(toastTimer);
  toast.textContent = message;
  toast.hidden = false;
  toastTimer = setTimeout(() => { toast.hidden = true; }, 3500);
}

function render() {
  const active = currentView();
  const trendKey = `${data.connected}/${data.lastSync}/${data.date}/${data.settings.timezone}`;
  if (trendKey !== trendSource) {
    trendResponses.clear();
    trendRequests.clear();
    trendSource = trendKey;
  }
  paceSport.beforeRender();
  const reviewingRun = active === "runs" && /^#runs\/\d+$/.test(location.hash);
  $("#page-title").textContent = reviewingRun ? "跑步复盘" : views[active];
  $("#display-date").textContent = `${short(data.date)} · ${weekday(data.date)}`;
  $("#source-label").textContent = data.connected ? "Garmin 数据" : "示例数据";
  $("#source-badge").classList.toggle("live", data.connected);
  $("#side-state").textContent = data.connected ? "同步于 " + syncTime(data.lastSync) : "演示模式";
  $("#connection-dot").classList.toggle("live", data.connected);
  $(".connect-button").innerHTML = (data.connected ? "管理连接" : "连接 Garmin") + icon("right");
  $("#sync-label").textContent = data.busy ? "同步中" : "立即同步";
  $(".sync-button").classList.toggle("busy", data.busy);
  $(".sync-button").disabled = data.busy;
  const notice = $("#app-notice");
  notice.hidden = !data.error;
  notice.innerHTML = data.error ? `<span>${escapeHtml(data.error)}</span><button class="link-button" data-action="connection">连接设置${icon("right")}</button>` : "";
  document.querySelectorAll("nav [data-view]").forEach(link => {
    const isActive = (active === "runs" ? "trends" : active) === link.dataset.view;
    link.classList.toggle("active", isActive);
    if (isActive) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  const shown = {
    overview: () => `<div class="overview-lead">${hero()}${runningVolume(true)}</div>${healthCards()}${paceSport.recent()}`,
    runs: () => `${reviewingRun ? "" : trainingNav(active)}${paceSport.runs()}`,
    trends: () => `${trainingNav(active)}${runningVolume()}${chart()}${paceSport.trainingSection()}${activityCard()}`,
    health: paceSport.healthPage,
    plan: paceSport.planPage,
  };
  view.innerHTML = shown[active]();
  paintSparks();
  paceSport.afterRender(active);
  ensureTrend(activeTrendRange());
  if (active === "trends" && localeRange !== 365 && data.yearTrendCached && !trendResponses.has(365)) {
    loadTrend(365, true);
  }
}

function hero() {
  const first = data.plan[0];
  const duration = first.minutes ? `<span> · ${first.minutes} 分钟</span>` : "";
  return `<section class="hero" aria-labelledby="today-title">
    <span class="kicker">${icon("spark")}今日训练建议</span>
    <h2 id="today-title">${escapeHtml(first.name)}${duration}</h2>
    <p>${escapeHtml(first.detail)}</p>
    <button class="button hero-button" data-day="0">查看今日安排 ${icon("arrow")}</button>
  </section>`;
}

function healthCards() {
  const h = data.health;
  const total = Math.round((h.sleepSeconds || 0) / 60);
  const sleepTime = has(h.sleepSeconds) ? `${Math.floor(total/60)}<small>小时</small> ${total%60}<small>分</small>` : "—";
  const hrv = has(h.hrv) ? `${h.hrv}<small>ms</small>` : "—";
  const battery = has(h.battery) ? `${h.battery}<small> / 100</small>` : "—";
  const score = has(h.sleepScore) ? `睡眠评分 ${h.sleepScore}` : has(h.sleepSeconds) ? "最近一晚" : "等待睡眠数据";
  const variation = hrvStatus[h.hrvStatus] || (has(h.hrvWeekly) ? `7 天均值 ${h.hrvWeekly} ms` : "夜间平均值");
  const batteryNote = has(h.battery) ? (h.battery >= 60 ? "能量充足" : h.battery < 30 ? "能量较低" : "能量中等") : "等待设备数据";
  const spark = (metric, label) => `<canvas data-spark="${metric}" role="img" aria-label="${label}过去七天趋势"></canvas>`;
  const ring = has(h.battery) ? `<div class="metric-ring" style="--ring-progress:${h.battery}%">${svg("bolt")}</div>` : "";
  const cards = [
    ["lavender", "moon", "睡眠", sleepTime, score, spark("sleepSeconds", "睡眠")],
    ["pink", "heart", "心率变异性", hrv, variation, spark("hrv", "心率变异性")],
    ["mint", "battery", "身体电量", battery, batteryNote, ring],
  ];
  return `<section class="health-section" aria-labelledby="health-title">
    <div class="section-heading"><h2 id="health-title">身体状态</h2>
      <a class="link-button" href="#health">身体趋势 ${icon("right")}</a></div>
    <div class="metrics">${cards.map(([tone, glyph, title, value, note, graphic]) => `
      <article class="card metric ${tone}"><h3 class="metric-label"><span class="metric-icon">${svg(glyph)}</span>${title}</h3>
        <p class="metric-reading">${value}</p><p class="metric-foot">${escapeHtml(note)}</p>
        <div class="metric-graphics ${glyph === "battery" ? "ring-graphic" : ""}">${graphic}</div></article>`).join("")}
    </div></section>`;
}

function paintSparks() {
  document.querySelectorAll("canvas[data-spark]").forEach(canvas => {
    const width = canvas.clientWidth, height = canvas.clientHeight;
    if (!width || !height) return;
    const values = data.timeline.slice(-7).map(item => item[canvas.dataset.spark]);
    const recorded = values.filter(has);
    if (recorded.length < 2) return;
    const ratio = window.devicePixelRatio || 1;
    canvas.width = width * ratio;
    canvas.height = height * ratio;
    const ctx = canvas.getContext("2d");
    ctx.scale(ratio, ratio);
    const low = Math.min(...recorded);
    const high = Math.max(...recorded);
    const color = canvas.dataset.spark === "hrv" ? "#bf6896" : "#8871d8";
    const points = values.map((value, index) => has(value) ? [
      3 + index * (width - 6) / 6, high === low ? height/2 : 7 + (high-value)*(height-17)/(high-low),
    ] : null);
    ctx.strokeStyle = color;
    ctx.lineWidth = 1.8;
    ctx.lineJoin = "round";
    ctx.lineCap = "round";
    ctx.beginPath();
    points.forEach((point, i) => {
      if (!point) return;
      if (i && points[i-1]) ctx.lineTo(...point);
      else ctx.moveTo(...point);
    });
    ctx.stroke();
    const last = points[points.length - 1];
    if (last) {
      ctx.fillStyle = color;
      ctx.beginPath(); ctx.arc(last[0], last[1], 2.8, 0, 2*Math.PI); ctx.fill();
    }
  });
}

function trendWindow(range) {
  if (range !== 7) return trendResponses.get(range) || {ready:false};
  const rows = data.timeline.slice(-range);
  return {rows, grouping:"day", analysis:data.healthTrends[range],
    fromDate:rows[0]?.date, toDate:rows.at(-1)?.date, ready:true};
}

function trendNotice(window) {
  if (window.fromDate && window.toDate) {
    const grouping = {day:"按天",week:"按周",month:"按月"}[window.grouping];
    return `<p class="trend-coverage">${window.fromDate} 至 ${window.toDate} · ${grouping}</p>`;
  }
  return "";
}

function trendWaiting(range, period) {
  const label = trendRanges.find(([value])=>value===range)[1];
  const message = period.error || (period.pending
    ? `正在补同步 Garmin 历史，完成后会自动显示 ${label}趋势。`
    : `正在读取 ${label}趋势…`);
  return `<div class="trend-waiting" role="status"><p>${escapeHtml(message)}</p>
    ${period.error ? '<button class="link-button" data-action="retry-trend">重新读取</button>' : ""}</div>`;
}

function activeTrendRange() {
  const page = currentView();
  return page === "health" ? paceSport.healthPeriod() : page === "trends" ? localeRange : 7;
}

function ensureTrend(range, force = false) {
  clearTimeout(trendPoll);
  if (range === 7 || trendRequests.has(range)) return;
  const existing = trendResponses.get(range);
  if (existing && !force) {
    if (existing.pending) trendPoll = setTimeout(() => ensureTrend(range,true),3500);
    return;
  }
  loadTrend(range);
}

function loadTrend(range, prefetch = false) {
  if (trendRequests.has(range)) return;
  const existing = trendResponses.get(range);
  const source = trendSource;
  trendRequests.add(range);
  api(`/api/trends?period=${range}`).then(result => {
    if (source !== trendSource) return;
    trendResponses.set(range,result);
    if (result.ready && existing?.pending && data.connected) refresh().catch(scheduleRefresh);
  }).catch(error => {
    if (source === trendSource && !prefetch) trendResponses.set(range,{ready:false,error:error.message});
  }).finally(() => {
    if (source !== trendSource) return;
    trendRequests.delete(range);
    if (activeTrendRange() === range) render();
  });
}

function periodLabel(row) {
  if (row.start && row.start !== row.date) return `${short(row.start)}–${short(row.date)}`;
  return short(row.date);
}

function trainingNav(active) {
  return `<nav class="training-nav" aria-label="训练页面">
    <a href="#trends"${active==="trends"?' aria-current="page"':""}>统计</a>
    <a href="#runs"${active==="runs"?' aria-current="page"':""}>跑步记录</a>
  </nav>`;
}

function compactDuration(seconds) {
  if (!has(seconds)) return "—";
  const minutes = Math.round(seconds/60);
  const hours = Math.floor(minutes/60);
  return hours ? `${hours} 小时 ${minutes%60} 分` : `${minutes} 分钟`;
}

function runningVolume(compact = false) {
  const periods = [["week","本周"],["month","本月"],["year","本年"]];
  const rows = periods.slice(0, compact ? 2 : periods.length).map(([key,label]) => {
    const stat = data.runningTotals[key];
    const complete = stat.coveredDays === stat.days;
    const hasDistance = has(stat.runMeters);
    const countText = has(stat.runCount) ? `${stat.runCount} 次 · ${compactDuration(stat.runSeconds)}` : "等待同步";
    const meters = hasDistance ? (stat.runMeters/1000).toLocaleString("zh-CN", {
      minimumFractionDigits:1,maximumFractionDigits:1
    }) : "—";
    return `<div class="mileage-period" data-volume-period="${key}">
      <dt>${label}<span class="mileage-dates">${short(stat.fromDate)}–${short(stat.toDate)}</span></dt>
      <dd class="mileage-value">${meters}<small>公里</small></dd>
      <dd class="mileage-info">${countText}</dd>
      ${!complete && stat.coveredDays ? `<dd class="mileage-coverage">已同步 ${stat.coveredDays}/${stat.days} 天</dd>` : ""}
      ${stat.missingRunDistance ? `<dd class="mileage-coverage">${stat.missingRunDistance} 次缺距离</dd>` : ""}
    </div>`;
  });
  return `<section class="card mileage-card${compact?" compact":""}" aria-labelledby="mileage-title">
    <div class="card-heading"><h2 id="mileage-title">跑量统计</h2>
    ${compact?`<a class="link-button" href="#trends">查看趋势 ${icon("right")}</a>`:""}</div>
    <dl class="mileage-grid">${rows.join("")}</dl>
    ${compact?"":'<p class="small-print mileage-note">按自然周（周一开始）、自然月和自然年累计 Garmin 跑步活动。</p>'}
  </section>`;
}

const trendMetrics = {
  runMeters:{label:"跑量",title:"跑量趋势",unit:"公里",divisor:1000,count:"runCount",precision:1},
  runSeconds:{label:"跑步时长",title:"跑步时长趋势",unit:"分钟",divisor:60,count:"runCount",precision:0},
  minutes:{label:"总运动时长",title:"总运动时长趋势",unit:"分钟",divisor:1,count:"count",precision:0},
  load:{label:"训练负荷",title:"Garmin 负荷趋势",unit:"负荷",divisor:1,count:"count",precision:0},
};

function chartValue(row, metric) {
  return row.covered !== false && has(row[metric]) ? row[metric] / trendMetrics[metric].divisor : null;
}

function chartNumber(value, precision) {
  return value.toLocaleString("zh-CN", {maximumFractionDigits:precision});
}

function axisStep(highest, distanceMetric) {
  if (!distanceMetric) return Math.max(10, Math.ceil(highest / 30) * 10);
  const third = Math.max(.5,highest/3);
  const size = 10 ** Math.floor(Math.log10(third));
  return ([1,2,5,10].find(factor=>factor*size>=third) || 10) * size;
}

function chart() {
  const metric = chartMetric;
  const config = trendMetrics[metric];
  const period = trendWindow(localeRange);
  const header = `<section class="card chart-card expanded training-trend" aria-labelledby="chart-title">
      <div class="card-heading">
        <div><h2 id="chart-title">${config.title}</h2><p class="subhead">按所选时间窗口汇总</p></div>
        <div class="chart-controls" aria-label="趋势时间范围">${trendRanges.map(([n,label]) =>
          `<button data-range="${n}" aria-pressed="${localeRange===n}">${label}</button>`).join("")}</div>
      </div>
      <div class="training-metrics" role="group" aria-label="图表指标">
        ${Object.entries(trendMetrics).map(([key,item]) =>
         `<button data-metric="${key}" aria-pressed="${key===metric}">${item.label}</button>`).join("")}
      </div>`;
  if (!period.ready) return `${header}${trendWaiting(localeRange,period)}</section>`;
  const rows = period.rows;
  const values = rows.map(row => chartValue(row,metric));
  const total = values.reduce((a,b) => a+(b ?? 0),0);
  const step = axisStep(Math.max(...values.map(v => v ?? 0),1),metric==="runMeters");
  const max = step * 3;
  const partial = metric === "load" && rows.some(r=>r.partialLoad || (r.load===null && r.covered!==false));
  const missingDistance = metric === "runMeters" && rows.some(r=>r.missingRunDistance);
  const summary = values.every(val=>val===null) || ((partial || missingDistance) && !total) ? "—" : chartNumber(total,config.precision);
  const selected = rows.find(row => row.date === selectedBar);
  const count = rows.reduce((sum,row)=>sum+(row.covered===false?0:row[config.count]||0),0);
  const unit = config.unit;
  const totalCaption = metric === "load" ? "累计 Garmin 负荷" :
    `${unit} · ${count} ${config.count==="runCount"?"次跑步":"项活动"}`;
  const defaultDetail = partial ? "部分活动缺少 Garmin 负荷" :
    missingDistance ? "部分跑步缺距离，跑量按已记录距离累计" : "点击柱形查看该时段";
  return `${header}
      <p class="chart-summary"><strong>${summary}</strong><span>${totalCaption}</span></p>
      ${trendNotice(period)}
      <div class="chart">
        <div class="chart-scale" aria-hidden="true">${[0,1,2,3].map(i =>
          `<span style="top:${(3-i)*100/3}%">${chartNumber(step*i,1)}</span>`).join("")}</div>
        <div class="plot"><div class="bars ${rows.length>17?"dense":""}" style="--count:${rows.length}">${rows.map((row,i) => {
          const val = values[i];
          const now = row.date === data.date;
          const label = chartDetail(row,metric);
          return `<div class="bar-wrap"><button class="bar ${now?"now":""} ${val===null?"missing":""} ${row.date===selectedBar?"selected":""}"
          style="--height:${100*(val || 0)/max}%" data-bar="${row.date}" aria-label="${label}" title="${label}"></button></div>`;
        }).join("")}</div></div>
        <div class="chart-days" style="--count:${rows.length}" aria-hidden="true">${rows.map((row,i) => {
          const now = row.date === data.date;
          const display = localeRange === 7 || now || i % Math.max(1,Math.ceil(rows.length/6)) === 0;
          const label = period.grouping==="month" ? dateObj(row.date).getUTCMonth()+1+"月" : short(row.date);
          return `<span class="${now?"now":""}">${display ? (localeRange===7 && now ? "今天" : label) : ""}</span>`;
        }).join("")}</div>
      </div>
      <p class="chart-detail" id="chart-detail" aria-live="polite">${selected ? chartDetail(selected,metric) : defaultDetail}</p>
    </section>`;
}

function chartDetail(row, metric) {
  const reading = chartValue(row,metric);
  if (reading === null) return `${periodLabel(row)} · ${row.covered === false ? "暂无同步记录" : "暂无此指标"}`;
  const config = trendMetrics[metric];
  const count = row[config.count];
  const summaryUnit = config.count === "runCount" ? "次跑步" : "项活动";
  return `${periodLabel(row)} · ${chartNumber(reading,config.precision)} ${config.unit} · ${count} ${summaryUnit}`;
}


function planIcon(kind) {
  const [color, glyph] = {easy:["lavender","run"], rest:["mint","leaf"],
    strength:["orange","strength"], long:["lavender","trend"]}[kind] || ["lavender","calendar"];
  return `<span class="plan-icon ${color}">${svg(glyph)}</span>`;
}

function planCard() {
  return `<section class="card plan-card week-plan" aria-labelledby="plan-title">
    <div class="card-heading"><h2 id="plan-title">接下来 7 天</h2></div>
    <div class="plan-list">${data.plan.slice(0,7).map((item,i) =>
      `<button class="plan-row" data-day="${i}">${planIcon(item.kind)}
      <span><span class="plan-name">${escapeHtml(item.name)}</span><span class="plan-date">
        ${i===0?"今天":i===1?"明天":weekday(item.date)} · ${short(item.date)}</span></span>
      <span class="plan-duration">${item.minutes ? `${item.minutes} 分钟` : "休息"}</span>${icon("right")}</button>`).join("")}</div>
    </section>`;
}

function goalCard() {
  const goal = data.settings.goal;
  const elapsed = data.timeline.slice(-7).reduce((sum,row) => sum + row.minutes, 0);
  const width = Math.min(100, 100*elapsed/goal);
  return `<section class="card goal-card"><div class="card-heading"><h2>运动时长目标</h2>
    <button class="link-button" data-action="settings">编辑</button></div>
    <p class="goal-value">${elapsed}<small> / ${goal} 分钟</small></p>
    <div class="goal-track" role="progressbar" aria-label="最近 7 天训练目标" aria-valuemin="0" aria-valuemax="${goal}"
     aria-valuenow="${Math.min(elapsed,goal)}"><span style="--goal-width:${width}%"></span></div>
    <p class="goal-meta">最近 7 天 · ${sports[data.settings.focus]}</p></section>`;
}

function activityCard() {
  return `<details class="card activity-card all-activities" id="all-activities"${allActivitiesOpen?" open":""}>
    <summary>最近全部运动 ${icon("right")}</summary>
    ${data.activities.length ? data.activities.slice(0,7).map(item => {
      const href = paceSport.activityHref(item);
      return `<${href ? `a class="activity-row" href="${href}"` : 'div class="activity-row"'}>
      <div><span class="plan-name">${escapeHtml(item.name)}</span><span class="plan-date">${short(item.date)}</span></div>
      <span class="plan-duration">${has(item.seconds) ? Math.round(item.seconds/60) + " 分钟" : "—"}
      ${has(item.meters) && item.meters > 0 ? " · " + (item.meters/1000).toFixed(1) + " 公里" : ""}</span>
    </${href ? "a" : "div"}>`;
    }).join("") : '<p class="empty-state">过去 28 天还没有同步到活动。</p>'}</details>`;
}

function openDialog(title, content) {
  if (!modal.open) lastFocused = document.activeElement;
  $("#modal-content").innerHTML = `<div class="dialog-head"><h2 id="modal-title">${title}</h2>
    <button type="button" class="icon-button" data-action="close" aria-label="关闭">${icon("close")}</button></div>
    <div class="dialog-body">${content}</div>`;
  if (!modal.open) modal.showModal();
}

function closeDialog() {
  modal.close();
}

modal.addEventListener("close", () => {
  $("#modal-content").replaceChildren();
  if (lastFocused?.isConnected) lastFocused.focus();
});

modal.addEventListener("click", event => {
  if (event.target === modal) closeDialog();
});

function connectionDialog(editing = false) {
  const region = data.region || (["Asia/Shanghai","Asia/Chongqing","PRC"].includes(browserZone) ? "china" : "global");
  if (data.connected && !editing) {
    const server = data.region === "china" ? "中国区" : "国际版";
    const scheduled = data.settings.auto ? `每天 ${data.settings.time} · ${zones[data.settings.timezone] || data.settings.timezone}` : "已暂停";
    openDialog("Garmin Connect", `<p>已连接 ${server}账户。最近同步于 ${syncTime(data.lastSync)}。</p>
      <p>自动同步：${escapeHtml(scheduled)}。</p>
      <div class="form-actions">
        <button class="button primary" data-action="sync" ${data.busy?"disabled":""}>立即同步</button>
        <button class="button" data-action="reconnect">更新密钥</button>
        <button class="button danger" data-action="confirm-disconnect">断开连接</button>
      </div><p class="form-error" id="form-error" role="alert" hidden></p>`);
    return;
  }
  openDialog(editing ? "更新 Garmin 密钥" : "连接 Garmin", `
    <p>在 Garmin Connect 网页创建个人 API 密钥，然后粘贴到这里。</p>
    <form class="form" data-form="connect">
      <label><span>账户地区</span><select name="region" id="region">
        <option value="global" ${region==="global"?"selected":""}>国际版 · garmin.com</option>
        <option value="china" ${region==="china"?"selected":""}>中国区 · garmin.cn</option>
      </select></label>
      <a href="${regionLinks[region]}" id="garmin-key-link" target="_blank" rel="noopener noreferrer">打开 Garmin 个人 API 密钥设置 ↗</a>
      <label><span>个人 API 密钥</span><input name="key" type="password" required minlength="12" maxlength="2048" autocomplete="off" spellcheck="false" autocapitalize="off" placeholder="粘贴在 Garmin 生成的密钥"></label>
      <p class="small-print">密钥加密保存在看板的服务器。首次连接会同步最近 28 天的数据。</p>
      <p class="form-error" id="form-error" role="alert" hidden></p>
      <div class="form-actions"><button class="button primary" type="submit" ${data.busy?"disabled":""}>连接并同步</button></div>
    </form>`);
}

function settingsDialog() {
  const s = data.settings;
  const options = {...zones};
  options[browserZone] ??= browserZone;
  options[s.timezone] ??= s.timezone;
  openDialog("看板设置", `<form class="form" data-form="settings">
    <div class="form-row">
      <label><span>训练方向</span><select name="focus">${Object.entries(sports).map(([key,label]) =>
        `<option value="${key}" ${key===s.focus?"selected":""}>${label}</option>`).join("")}</select></label>
      <label><span>每周目标（分钟）</span><input name="goal" type="number" inputmode="numeric" min="60" max="600" required value="${s.goal}"></label>
    </div>
    <label class="check-label"><input type="checkbox" name="auto" ${s.auto?"checked":""}><span>每日自动同步</span></label>
    <div class="form-row" id="sync-settings">
      <label><span>时区</span><select name="timezone">${Object.entries(options).map(([key,label]) =>
        `<option value="${escapeHtml(key)}" ${key===s.timezone?"selected":""}>${escapeHtml(label)}</option>`).join("")}</select></label>
      <label><span>每日同步时间</span><input type="time" name="time" required value="${s.time}"></label>
    </div>
    <p class="small-print">服务运行期间会按时同步，手机可以关闭页面。时区也用于划分每日数据。</p>
    <p class="form-error" id="form-error" role="alert" hidden></p>
    <div class="form-actions"><button class="button primary" type="submit">保存设置</button>
      <button type="button" class="button" data-action="connection">Garmin 连接</button></div>
  </form>`);
}

function metricDialog() {
  const heart = data.health.restingHR;
  const heartText = has(heart) ? `今天的静息心率为 ${heart} bpm。` : "今天暂无静息心率数据。";
  openDialog("身体状态指标", `<p>数值来自今天已同步的 Garmin 记录。设备支持和佩戴情况会影响数据是否可用。</p>
    <dl class="detail-list">
      <div><dt>睡眠</dt><dd>Garmin 记录的夜间睡眠时长和评分，时长不含小睡。</dd></div>
      <div><dt>心率变异性（HRV）</dt><dd>显示昨晚平均 HRV。状态使用 Garmin 根据个人基线得出的结果。</dd></div>
      <div><dt>身体电量</dt><dd>显示 Garmin 最新记录的 Body Battery，范围为 0 至 100。</dd></div>
      <div><dt>静息心率</dt><dd>${heartText} 有至少 7 天历史测量时，看板会参考近期个人水平。</dd></div>
      <div><dt>训练建议</dt><dd>看板参考恢复指标、近期训练和所选运动来给出建议。身体不适时可休息并按体感调整。</dd></div>
    </dl>`);
}

function planDialog(index) {
  const item = data.plan[index];
  if (!item) return;
  if (item.workoutType) return paceSport.workoutDetail(item);
  openDialog(escapeHtml(item.name), `<p>${short(item.date)} · ${weekday(item.date)} · ${item.minutes} 分钟</p>
    <p>${escapeHtml(item.detail)}</p>${index ? '<p class="small-print">计划会随之后的恢复和训练记录调整。</p>' : ""}`);
}

function formError(message) {
  const field = $("#form-error");
  if (field) {
    field.textContent = message;
    field.hidden = !message;
  } else {
    showToast(message);
  }
}

async function watchJob(action) {
  for (let attempt = 0; attempt < 100; attempt++) {
    await new Promise(resolve => setTimeout(resolve, attempt ? 1800 : 250));
    await refresh();
    if (!data.busy) {
      if (data.error) throw new Error(data.error);
      if (action === "connect" && !data.connected) throw new Error("连接未完成，请重试。");
      return true;
    }
  }
  showToast("Garmin 仍在同步，完成后页面会更新。");
  return false;
}

async function runAction(action, payload, control) {
  if (actionRunning) return;
  actionRunning = true;
  if (control) control.disabled = true;
  try {
    formError("");
    await api("/api/" + action, payload);
    if (action === "connect" || action === "sync") {
      if (action === "connect" && control?.form?.elements.key) control.form.elements.key.value = "";
      const finished = await watchJob(action);
      if (!finished) return;
    } else {
      await refresh(true);
    }
    closeDialog();
    const message = {sync:"已同步 Garmin 数据",connect:"Garmin 已连接并完成同步",settings:"设置已保存",disconnect:"Garmin 已断开"};
    showToast(message[action]);
  } catch (error) {
    formError(error.message);
  } finally {
    actionRunning = false;
    if (control?.isConnected) control.disabled = data?.busy && (action === "sync" || action === "connect");
  }
}

document.addEventListener("click", event => {
  const control = event.target.closest("[data-action], [data-day], [data-range], [data-metric], [data-bar]");
  if (!control || !data) return;
  if ("day" in control.dataset) return planDialog(Number(control.dataset.day));
  if ("range" in control.dataset || "metric" in control.dataset) {
    if ("range" in control.dataset) localeRange = Number(control.dataset.range);
    else chartMetric = control.dataset.metric;
    selectedBar = undefined;
    render();
    const selector = "range" in control.dataset ? `[data-range="${localeRange}"]` : `[data-metric="${chartMetric}"]`;
    $(selector)?.focus({preventScroll: true});
    return;
  }
  if ("bar" in control.dataset) {
    selectedBar = control.dataset.bar;
    $(".bar.selected")?.classList.remove("selected");
    control.classList.add("selected");
    const row = trendWindow(localeRange).rows.find(item => item.date === selectedBar);
    $("#chart-detail").textContent = chartDetail(row,chartMetric);
    return;
  }
  switch (control.dataset.action) {
    case "retry-trend": trendResponses.delete(activeTrendRange()); render(); break;
    case "close": closeDialog(); break;
    case "info": metricDialog(); break;
    case "settings": settingsDialog(); break;
    case "connection": connectionDialog(); break;
    case "reconnect": connectionDialog(true); break;
    case "sync":
      if (data.connected) runAction("sync",{},control);
      else connectionDialog();
      break;
    case "confirm-disconnect":
      openDialog("断开 Garmin？", `<p>断开后会移除看板中的密钥和已缓存的健康记录，并恢复示例模式。</p>
        <p class="form-error" id="form-error" role="alert" hidden></p>
        <div class="form-actions"><button class="button danger" data-action="disconnect">确认断开</button>
        <button class="button" data-action="close">取消</button></div>`);
      break;
    case "disconnect": runAction("disconnect",{},control); break;
  }
});

document.addEventListener("change", event => {
  if (event.target.id === "region") $("#garmin-key-link").href = regionLinks[event.target.value];
});

document.addEventListener("submit", event => {
  const form = event.target;
  if (!form.dataset.form || !data) return;
  event.preventDefault();
  const submit = event.submitter || form.querySelector('[type="submit"]');
  const values = new FormData(form);
  if (form.dataset.form === "connect") {
    const timezone = data.followsBrowserZone ? browserZone : data.settings.timezone;
    runAction("connect", {key: values.get("key"), region: values.get("region"), timezone}, submit);
  } else {
    runAction("settings", {
      focus:values.get("focus"), goal:Number(values.get("goal")), auto:values.has("auto"),
      timezone:values.get("timezone"), time:values.get("time"),
    }, submit);
  }
});

document.addEventListener("toggle", event => {
  if (event.target.id === "all-activities" && event.target.isConnected) allActivitiesOpen = event.target.open;
}, true);

window.addEventListener("hashchange", event => {
  if (!data) return;
  const previous = new URL(event.oldURL).hash;
  const next = location.hash;
  if (previous === "#runs" && /^#runs\/\d+$/.test(next)) runningListScroll = window.scrollY;
  selectedBar = undefined;
  render();
  const returning = /^#runs\/\d+$/.test(previous) && next === "#runs";
  window.scrollTo(0, returning ? runningListScroll : 0);
});
window.addEventListener("resize", () => { if (data) { paintSparks(); paceSport.paint(); } });
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) refresh().catch(scheduleRefresh);
});
function startDashboard() {
  const bootstrap = $("#pace-bootstrap");
  if (bootstrap) {
    try {
      data = JSON.parse(bootstrap.textContent);
    } catch (error) {
      console.warn("Could not read dashboard bootstrap", error.name);
    }
    bootstrap.remove();
  }
  if (data) {
    render();
    if (data.followsBrowserZone && data.settings.timezone !== browserZone) {
      refresh().catch(scheduleRefresh);
    } else {
      scheduleRefresh();
    }
    return;
  }
  refresh().catch(error => {
    view.innerHTML = `<p class="initial-loading">${escapeHtml(error.message)}</p>`;
    scheduleRefresh();
  });
}

startDashboard();
