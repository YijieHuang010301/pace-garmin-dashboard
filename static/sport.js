"use strict";

const paceSport = (() => {
  const raceDistances = {"5k":"5 公里","10k":"10 公里",half:"半程马拉松",marathon:"全程马拉松"};
  const stages = [
    ["deep","深睡","#6250c8"], ["light","浅睡","#8e78db"],
    ["rem","REM","#af9ceb"], ["awake","清醒","#e7a67e"],
  ];
  const runMetrics = {
    pace: ["配速","/公里","#6a51cb"], speed: ["速度","km/h","#6a51cb"], hr: ["心率","bpm","#c25d83"],
    cadence: ["步频","步/分","#278670"], elevation: ["海拔","m","#4778b5"], power: ["功率","W","#bc782e"],
  };
  const healthMetrics = {
    sleepSeconds: ["睡眠时长","","#7058d2"], sleepScore: ["睡眠评分","分","#7058d2"],
    restingHR: ["静息心率","bpm","#b75480"], hrv: ["夜间 HRV","ms","#5e59c6"],
    battery: ["身体电量","/ 100","#2a8d73"], stress: ["全天压力","/ 100","#bc782e"],
    nightHR: ["睡眠心率","bpm","#b75480"], nightBreath: ["睡眠呼吸率","次/分","#4778b5"],
    nightSpO2: ["睡眠血氧","%","#278670"], steps: ["步数","步","#7058d2"],
  };
  let source;
  let history, historyError, historyLoading;
  let historyMore = true;
  let historyOffset = 0;
  let activeMetric = "pace";
  let activeHealth = "hrv";
  let healthRange = 28;
  let sleepDay;
  let selectedWeek;
  let selectedSplit = "splits";
  let charts = new Map();
  const reviews = new Map(), plans = new Map(), pending = new Set(), errors = new Map();

  function isRun(row) {
    return row && /running|^track_run$|^ultra_run$|^run$/.test(row.type);
  }

  function runningTime(seconds) {
    if (!has(seconds)) return "—";
    const whole = Math.round(seconds);
    const hours = Math.floor(whole / 3600);
    const minutes = Math.floor(whole / 60) % 60;
    const tail = String(whole % 60).padStart(2, "0");
    return hours ? `${hours}:${String(minutes).padStart(2,"0")}:${tail}` : `${minutes}:${tail}`;
  }

  function sleepTime(seconds) {
    if (!has(seconds)) return "—";
    const minutes = Math.round(seconds / 60);
    const hour = Math.floor(minutes / 60);
    return hour ? `${hour} 小时 ${minutes % 60} 分` : `${minutes} 分钟`;
  }

  function value(key, raw) {
    if (!has(raw)) return "—";
    if (key === "pace") return runningTime(raw);
    if (key === "sleepSeconds") return sleepTime(raw);
    return raw.toLocaleString("zh-CN", {maximumFractionDigits: 1});
  }

  function paceText(range) {
    if (!range?.length) return "";
    return range[0] === range[1] ? `${runningTime(range[0])}/公里` :
      `${runningTime(range[0])}–${runningTime(range[1])}/公里`;
  }

  function km(meters) {
    return has(meters) ? (meters/1000).toFixed(2) : "—";
  }

  function stat(label, text, unit = "", detail = "") {
    return `<div class="card sport-stat"><span>${label}</span><strong>${text}<small>${unit}</small></strong>
      ${detail ? `<span class="stat-detail">${detail}</span>` : ""}</div>`;
  }

  function header(title, right = "", caption = "") {
    return `<div class="card-heading"><div><h2>${title}</h2>${caption ? `<p class="subhead">${caption}</p>` : ""}</div>${right}</div>`;
  }

  function toggle(options, current, attr) {
    return `<div class="sport-tabs">${options.map(([key,label]) =>
      `<button type="button" data-${attr}="${key}" aria-pressed="${key===current}">${label}</button>`).join("")}</div>`;
  }

  function empty(message) {
    return `<p class="empty-state">${escapeHtml(message)}</p>`;
  }

  function beforeRender() {
    charts = new Map();
    const key = `${data.connected}/${data.region}/${data.lastSync}`;
    if (key !== source) {
      source = key;
      history = undefined;
      historyError = undefined;
      historyOffset = 0;
      historyMore = true;
      historyLoading = false;
      reviews.clear();
      plans.clear();
      pending.clear();
      errors.clear();
    }
  }

  function currentId() {
    return location.hash.match(/^#runs\/(\d+)$/)?.[1];
  }

  function activityHref(item) {
    return isRun(item) && /^\d+$/.test(item.id) ? `#runs/${item.id}` : "";
  }

  function listRow(item) {
    const pace = has(item.seconds) && item.meters > 0 ? runningTime(1000*item.seconds/item.meters) : "—";
    return `<a class="run-list-row" href="${activityHref(item) || "#runs"}">
      ${planIcon("easy")}
      <span><strong>${escapeHtml(item.name)}</strong><small>${short(item.date)} · ${runningTime(item.seconds)}</small></span>
      <span class="run-list-stat">${km(item.meters)} <small>公里</small></span>
      <span class="run-list-stat">${pace} <small>/公里</small></span>${icon("right")}</a>`;
  }

  function recent() {
    const rows = data.activities.filter(isRun).slice(0,3);
    if (!rows.length) return "";
    return `<section class="card sport-card sport-recent">${header("近期跑步",
      `<a class="link-button" href="#runs">全部跑步 ${icon("right")}</a>`)}
      ${rows.map(listRow).join("")}</section>`;
  }

  function listPage() {
    const rows = history || data.activities.filter(isRun).slice(0, 8);
    return `<section class="card sport-card">
      ${header("跑步记录", "", data.connected ? "Garmin 跑步历史" : "示例跑步记录")}
      ${rows.map(listRow).join("")}
      ${!rows.length && history ? empty("Garmin 暂无跑步记录。") : ""}
      ${historyError ? `<p class="form-error">${escapeHtml(historyError)}</p>` : ""}
      ${historyLoading || !history && !historyError ? '<p class="empty-state" role="status">正在载入跑步历史…</p>' : ""}
      ${(history && historyMore && !historyLoading) || historyError ?
        '<div class="sport-actions"><button class="button" data-sport="more-runs">加载更多跑步</button></div>' : ""}
    </section>`;
  }

  async function fetchHistory() {
    if (historyLoading || !historyMore) return;
    const previous = source;
    historyLoading = true;
    try {
      const page = await api(`/api/runs?offset=${historyOffset}`);
      if (source !== previous) return;
      const old = history || [];
      const ids = new Set(old.map(x => x.id));
      history = [...old, ...page.runs.filter(x => !ids.has(x.id))];
      historyOffset = page.nextOffset;
      historyMore = page.more;
      historyError = undefined;
    } catch (error) {
      if (source === previous) historyError = error.message;
    } finally {
      if (source === previous) {
        historyLoading = false;
        if (currentView() === "runs" && !currentId()) render();
      }
    }
  }

  function lineChart(id, points, metric, labels, options = {}) {
    const available = points.filter(row => has(row.y));
    if (!available.length) return empty("这个时段没有此指标的测量记录。");
    charts.set(id, {points, metric, color:labels[2], options});
    const end = available.at(-1);
    return `<div class="line-chart" data-chart="${id}">
      <p class="sport-readout" aria-live="polite">${end.label} · ${value(metric,end.y)} ${labels[1]}</p>
      <canvas aria-label="${labels[0]}趋势" role="img"></canvas>
      <input class="sport-scrubber" type="range" min="0" max="${points.length - 1}" value="${points.indexOf(end)}"
        aria-label="查看图表各时间点">
      <div class="line-chart-dates"><span>${points[0].label}</span><span>${points.at(-1).label}</span></div>
    </div>`;
  }

  function paint() {
    document.querySelectorAll("[data-chart]").forEach(wrapper => {
      const chart = charts.get(wrapper.dataset.chart);
      if (!chart) return;
      const canvas = wrapper.querySelector("canvas");
      const slider = wrapper.querySelector("input");
      function draw(index, updateLabel = false) {
        const width = canvas.clientWidth, height = canvas.clientHeight;
        if (!width || !height) return;
        const dpr = Math.min(window.devicePixelRatio || 1, 2);
        canvas.width = width*dpr; canvas.height = height*dpr;
        const ctx = canvas.getContext("2d");
        ctx.scale(dpr,dpr);
        const {points, color, options} = chart;
        const measured = points.filter(point => has(point.y));
        const values = measured.map(point => point.y);
        if (has(options.baseline)) values.push(options.baseline);
        let min = Math.min(...values), max = Math.max(...values);
        const pad = Math.max((max-min)*.1, chart.metric === "sleepSeconds" ? 600 : 1);
        min = Math.max(0,min-pad);
        max += pad;
        const from = points[0].x, to = points.at(-1).x;
        const left = width < 440 ? 49 : 68, right = width-9, top = 12, bottom = height-14;
        const x = at => left+(at-from)/Math.max(1,to-from)*(right-left);
        const y = reading => options.invert ? top+(reading-min)/(max-min)*(bottom-top) :
          bottom-(reading-min)/(max-min)*(bottom-top);
        ctx.font = "10px system-ui, sans-serif";
        ctx.textAlign = "right";
        ctx.textBaseline = "middle";
        for (let tick=0; tick<=3; tick++) {
          const reading = min+(max-min)/3*tick;
          const yy = y(reading);
          ctx.strokeStyle = "#eeebf4";
          ctx.beginPath(); ctx.moveTo(left,yy); ctx.lineTo(right,yy); ctx.stroke();
          ctx.fillStyle = "#777389";
          const label = chart.metric === "sleepSeconds" ? `${(reading/3600).toFixed(1)}h` :
            value(chart.metric,Math.round(reading));
          ctx.fillText(label,left-5,yy);
        }
        if (has(options.baseline)) {
          ctx.setLineDash([4,4]); ctx.strokeStyle="#aaa2c0";
          ctx.beginPath(); ctx.moveTo(left,y(options.baseline)); ctx.lineTo(right,y(options.baseline)); ctx.stroke();
          ctx.setLineDash([]);
        }
        ctx.strokeStyle=color; ctx.lineWidth=2;
        ctx.beginPath();
        let prior;
        for (const point of points) {
          if (!has(point.y)) { prior=undefined; continue; }
          if (prior && (!options.gap || point.x-prior.x <= options.gap)) ctx.lineTo(x(point.x),y(point.y));
          else ctx.moveTo(x(point.x),y(point.y));
          prior=point;
        }
        ctx.stroke();
        if (points.length < 40) {
          ctx.fillStyle = color;
          for (const point of measured) {
            ctx.beginPath(); ctx.arc(x(point.x),y(point.y),2.3,0,Math.PI*2); ctx.fill();
          }
        }
        const focus = points[index];
        if (focus && has(focus.y)) {
          ctx.strokeStyle="#d9d2e8"; ctx.lineWidth=1;
          ctx.beginPath(); ctx.moveTo(x(focus.x),top); ctx.lineTo(x(focus.x),bottom); ctx.stroke();
          ctx.fillStyle=color; ctx.beginPath();ctx.arc(x(focus.x),y(focus.y),4,0,Math.PI*2);ctx.fill();
        }
        if (updateLabel && focus) {
          const labels = options.labels;
          const measuredText = has(focus.y) ? `${value(chart.metric,focus.y)} ${labels[1]}` : "暂无记录";
          wrapper.querySelector(".sport-readout").textContent = `${focus.label} · ${measuredText}`;
          slider.setAttribute("aria-valuetext", `${focus.label}，${measuredText}`);
        }
      }
      draw(Number(slider.value));
      slider.oninput = () => draw(Number(slider.value), true);
      canvas.onpointerdown = event => {
        const bounds = canvas.getBoundingClientRect();
        const left = bounds.width < 440 ? 49 : 68;
        const fraction = Math.min(1,Math.max(0,(event.clientX-bounds.left-left)/(bounds.width-left-9)));
        const time = chart.points[0].x + fraction*(chart.points.at(-1).x-chart.points[0].x);
        let best = 0;
        chart.points.forEach((point,index) => {if(Math.abs(point.x-time)<Math.abs(chart.points[best].x-time))best=index;});
        slider.value = best; draw(best,true);
      };
    });
  }

  function runChart(record) {
    const sample = (row, metric) => metric === "speed" ? (row.pace ? 3600 / row.pace : null) : row[metric];
    const available = Object.entries(runMetrics).filter(([metric]) => record.series.some(row => has(sample(row,metric))));
    if (!available.length) return `<section class="card sport-card">${header("逐点曲线")}
      ${empty("Garmin 未提供可读的 FIT 曲线，此页仍会显示可用的活动摘要。")}</section>`;
    if (!available.some(([metric]) => metric === activeMetric)) activeMetric = available[0][0];
    const labels = runMetrics[activeMetric];
    const points = record.series.map(row => ({x:row.t,y:sample(row,activeMetric),label:runningTime(row.t)}));
    return `<section class="card sport-card">
      ${header("逐点曲线", "", "FIT 时间轴按时间抽样，包含暂停区间")}
      ${toggle(available.map(([key,cfg]) => [key,cfg[0]]),activeMetric,"run-metric")}
      ${lineChart("run",points,activeMetric,labels,{labels,invert:activeMetric==="pace",gap:Math.max(15,record.series.at(-1).t/48)})}
    </section>`;
  }

  function splitTable(record) {
    const choices = [["splits","每公里"],["laps","设备计圈"]].filter(([key]) => record[key].length);
    if (!choices.length) return "";
    if (!choices.some(([key])=>key===selectedSplit)) selectedSplit=choices[0][0];
    const rows = record[selectedSplit];
    return `<section class="card sport-card">${header("分段复盘", "", selectedSplit==="splits" ?
      "按累计距离和活动计时估算分段" : "Garmin FIT 记录的设备计圈")}
      ${choices.length>1?toggle(choices,selectedSplit,"split-view"):""}
      <div class="sport-table-wrap"><table class="sport-table">
      <thead><tr><th>分段</th><th>距离</th><th>用时</th><th>配速</th><th>心率</th><th>步频</th></tr></thead>
      <tbody>${rows.map((row,index)=>`<tr><th scope="row">${index+1}</th><td>${km(row.meters)} km</td>
      <td>${runningTime(row.seconds)}</td><td>${runningTime(row.pace)}</td>
      <td>${value("hr",row.hr)}</td><td>${value("cadence",row.cadence)}</td></tr>`).join("")}</tbody></table></div>
    </section>`;
  }

  function zonesCard(record) {
    if (!record.zones.length) return "";
    const total = record.zones.reduce((sum,z)=>sum+z.seconds,0);
    return `<section class="card sport-card">${header("心率区间", "", "以 Garmin 当前区间设置和本次采样计算")}
      <div class="zone-list">${record.zones.map((z,index)=>`<div class="zone-row">
      <strong>${z.name}</strong><small>${z.floor === null ? `≤${z.ceil}` : z.ceil === null ? `≥${z.floor}` : `${z.floor}–${z.ceil}`} bpm</small>
      <span class="zone-track"><span style="width:${total?100*z.seconds/total:0}%;--zone-color:${["#a3acc2","#91abc9","#69b4a7","#a495e6","#d88aa7","#e39b73"][index]}"></span></span>
      <span>${runningTime(z.seconds)}</span></div>`).join("")}</div></section>`;
  }

  function runDetail(id) {
    const back = `<a class="link-button sport-back" href="#runs">← 全部跑步记录</a>`;
    if (!reviews.has(id)) {
      const error = errors.get("run:"+id);
      return `${back}<section class="card sport-card">${header("跑步复盘")}
        ${empty(error || "正在读取跑步摘要和 FIT 曲线…")}
        ${error?'<button class="button" data-sport="retry-run">重试</button>':""}</section>`;
    }
    const run = reviews.get(id);
    const metrics = [
      ["距离",km(run.meters),"公里",""], ["计时用时",runningTime(run.seconds),"",""],
      ["平均配速",runningTime(run.pace),"/公里",""],
      ["平均心率",value("hr",run.avgHR),"bpm",has(run.maxHR)?`最高 ${run.maxHR} bpm`:""],
      ["平均步频",value("cadence",run.cadence),"步/分",""],
      ["累计爬升",value("elevation",run.elevation),"m",""],
    ];
    const extras = [["有氧训练效果",run.effect," / 5"],["无氧训练效果",run.anaerobic," / 5"],
      ["Garmin 训练负荷",run.load,""],["平均跑步功率",run.power,"W"],
      ["步幅",run.stride,"cm"],["触地时间",run.contact,"ms"],["垂直振幅",run.oscillation,"cm"]].filter(x=>has(x[1]));
    return `${back}
      <div class="sport-title"><div class="brand-icon detail-run-icon">${svg("run")}</div><div>
      <h2>${escapeHtml(run.name)}</h2><p>${run.date?short(run.date):"Garmin 记录"} · 跑步复盘</p></div></div>
      <section class="sport-stat-grid" aria-label="跑步摘要">${metrics.map(x=>stat(...x)).join("")}</section>
      <section class="card sport-card sport-insight">${header("本次训练总结")}<ul>${run.notes.map(note=>`<li>${escapeHtml(note)}</li>`).join("")}</ul></section>
      ${runChart(run)}${splitTable(run)}${zonesCard(run)}
      ${extras.length?`<section class="card sport-card">${header("训练效果与跑姿")}
      <dl class="sport-data-list">${extras.map(([label,reading,unit])=>`<div><dt>${label}</dt><dd>${value("",reading)} <small>${unit}</small></dd></div>`).join("")}</dl></section>`:""}`;
  }

  function healthCompare(analysis, metric) {
    const measure = analysis.metrics[metric];
    const labels = healthMetrics[metric];
    if (!measure) return "";
    const current = value(metric,measure.recent);
    return `<p class="small-print">近 7 天中位数 ${current}${measure.recent!==null&&labels[1]?` ${labels[1]}`:""}
      · 此前 21 天个人中位数 ${value(metric,measure.baseline)}${measure.baseline!==null&&labels[1]?` ${labels[1]}`:""}
      · 基线 ${measure.referenceCount} 天</p>`;
  }

  function sleepCard(rows) {
    const defined = rows.filter(row => stages.some(([key])=>has(row[key])));
    if (!defined.length) return `<section class="card sport-card">${header("睡眠阶段")}
      ${empty("这个时段没有已同步的睡眠阶段记录。")}</section>`;
    const current = defined.find(row=>row.date===sleepDay) || defined.at(-1);
    const duration = row => stages.reduce((sum,[key]) => sum+(row[key] || 0),0);
    const max = Math.max(3600,...rows.map(duration));
    return `<section class="card sport-card">${header("睡眠阶段", "", "点击某一晚，查看 Garmin 估算的阶段时长")}
      <div class="sleep-stage-chart" style="--stage-count:${rows.length}">${rows.map(row => {
        const selected = current.date === row.date;
        return `<button class="stage-day${selected?" selected":""}" data-sleep-date="${row.date}" aria-pressed="${selected}" aria-label="${short(row.date)}${duration(row)? `，${sleepTime(row.sleepSeconds)}`:"，暂无阶段数据"}">
          ${stages.slice().reverse().map(([key,,color]) => has(row[key])?
             `<span style="height:${100*row[key]/max}%;--stage-color:${color}"></span>`:"").join("")}
        </button>`;
      }).join("")}</div>
      <div class="line-chart-dates"><span>${short(rows[0].date)}</span><span>${short(rows.at(-1).date)}</span></div>
      <p class="sleep-stage-title"><strong>${short(current.date)}</strong> · 睡着 ${sleepTime(current.sleepSeconds)}${has(current.sleepScore)?` · 评分 ${current.sleepScore}`:""}</p>
      <div class="stage-key">${stages.map(([key,label,color])=>`<div><span><i style="--stage-color:${color}"></i>${label}</span><strong>${sleepTime(current[key])}</strong></div>`).join("")}</div>
    </section>`;
  }

  function healthPage() {
    const rows = data.timeline.slice(-healthRange);
    const analysis = data.healthTrends[healthRange];
    const metric = activeHealth;
    const labels = healthMetrics[metric];
    const lines = rows.map((row,index)=>({x:index,y:row[metric],label:short(row.date)}));
    const quick = ["restingHR","hrv","sleepSeconds"].map(key=>{
      const info = analysis.metrics[key];
      const cfg = healthMetrics[key];
      return stat(cfg[0],value(key,info.median),info.median!==null?cfg[1]:"",
        info.count ? `${info.count} 天有记录 · 中位数` : "暂无测量");
    });
    return `<div class="sport-heading"><div><h2>个人恢复趋势</h2><p>根据佩戴和设备能力显示可用记录</p></div>
      ${toggle([[7,"7 天"],[28,"28 天"]],healthRange,"health-range")}</div>
      <div class="sport-stat-grid health-quick">${quick.join("")}</div>
      <section class="card sport-card sport-insight">${header(escapeHtml(analysis.context))}
      <ul>${analysis.signals.map(x=>`<li>${escapeHtml(x)}</li>`).join("")}</ul></section>
      <section class="card sport-card">${header(labels[0] + "趋势")}
      ${toggle(Object.entries(healthMetrics).map(([key,l])=>[key,l[0]]),metric,"health-metric")}
      ${lineChart("health",lines,metric,labels,{labels,baseline:analysis.metrics[metric]?.baseline})}
      ${healthCompare(analysis,metric)}</section>
      ${sleepCard(rows)}`;
  }

  function paceBlocks(item) {
    return `<ol class="workout-blocks">${(item.blocks || []).map(block =>
      `<li><span><strong>${block.reps ? `${block.reps} × ` : ""}${block.minutes} 分钟</strong> · ${escapeHtml(block.label)}
       <small>${paceText(block.pace) || escapeHtml(block.effort || "")}
        ${block.recovery ? ` · 组间慢跑 ${block.recovery} 分钟` : ""}</small></span></li>`).join("")}</ol>`;
  }

  function workoutDetail(item) {
    const parts = [short(item.date), weekday(item.date)];
    if (item.minutes) parts.push(`约 ${item.minutes} 分钟`);
    if (item.km) parts.push(`约 ${item.km} 公里`);
    const pace = paceText(item.pace);
    openDialog(escapeHtml(item.name), `<p>${parts.join(" · ")}</p>
      ${pace?`<p>目标配速 ${pace}</p>`:""}
      <p>${escapeHtml(item.detail)}</p>${paceBlocks(item)}
      ${has(item.actualKm)?`<p>已同步跑步 ${item.actualKm} 公里</p>`:""}`);
  }

  function raceTarget(goal) {
    const paces = Object.entries(goal.paces);
    const names = {easy:"轻松跑",long:"长距离",threshold:"阈值",interval:"间歇",specific:"专项"};
    const origin = goal.benchmark?.source === "manual" ? "使用填写的近期比赛或测试成绩" :
      goal.benchmark?.source === "recent" ? `使用 Garmin ${short(goal.benchmark.date)} 活动内的最快 5 公里分段作为估算参考` :
      "还没有可用的近期成绩，训练先用体感强度。可在编辑目标时补填最近成绩。";
    return `<section class="card sport-card race-target">
      ${header(goal.label, '<button class="button" data-sport="goal-edit">编辑目标</button>',
       `${short(goal.raceDate)} · 每周 ${goal.frequency} 跑 · 当前周跑量 ${goal.baseKm} 公里`)}
      <div class="race-numbers"><div><span>目标完赛</span><strong>${runningTime(goal.finishSeconds)}</strong></div>
      <div><span>比赛目标配速</span><strong>${runningTime(goal.goalPace)}<small> /公里</small></strong></div>
      ${goal.equivalentSeconds?`<div><span>当前参考推算</span><strong>${runningTime(goal.equivalentSeconds)}</strong></div>`:""}</div>
      <p class="small-print">${origin}</p>
      ${goal.aheadOfReference?'<p class="race-note">目标配速快于当前参考推算，日常课表先按当前能力配速执行。</p>':""}
      ${paces.length?`<dl class="sport-data-list pace-guide">${paces.map(([key,range])=>`<div><dt>${names[key]}</dt><dd>${paceText(range)}</dd></div>`).join("")}</dl>`:""}
    </section>`;
  }

  function planPage() {
    const goal = data.raceGoal;
    if (!goal) return `<section class="card sport-card target-empty">
      ${header("设定跑步目标", '<button class="button primary" data-sport="goal-edit">设定目标</button>')}
      <p>选择比赛距离、日期和目标完赛时间。填入近期比赛或测验成绩，课表会给出热身、主训练、组间恢复和放松的配速。</p>
      </section>${hero()}<div class="secondary-grid">${planCard(true)}${goalCard()}</div>`;
    const key = String(selectedWeek ?? "current");
    const payload = plans.get(key);
    if (!payload?.week) {
      const problem = errors.get("week:"+key);
      return `${raceTarget(goal)}<section class="card sport-card">${header("周期课表")}
        ${empty(problem || "正在载入周期课表…")}
        ${problem?'<button class="button" data-sport="retry-week">重试</button>':""}
      </section>`;
    }
    const week = payload.week;
    const offset = week.index;
    return `${raceTarget(goal)}<section class="card sport-card">
      <div class="card-heading"><div><h2>第 ${offset+1} 周 · ${week.phase}</h2><p class="subhead">${short(week.start)} 开始 · 计划跑量 ${week.plannedKm} 公里${week.phase==="比赛周"?"（赛前）":""}</p></div>
      <div class="week-controls">
        <button class="button" data-week="${offset-1}" ${offset===0?"disabled":""} aria-label="上一周">‹</button>
        <select id="plan-week" aria-label="选择训练周">${payload.weeks.map(x=>
          `<option value="${x.index}" ${x.index===offset?"selected":""}>第 ${x.index+1} 周 · ${x.phase}</option>`).join("")}</select>
        <button class="button" data-week="${offset+1}" ${offset===payload.weeks.length-1?"disabled":""} aria-label="下一周">›</button>
      </div></div>
      <div class="workout-list">${week.days.map(item=>`<details class="workout-day"${item.date===data.date?" open":""}>
        <summary>${planIcon(item.kind)}<span class="workout-label"><strong>${weekday(item.date)} · ${escapeHtml(item.name)}</strong>
        <small>${short(item.date)}${item.km?` · ${item.km} 公里`:""}${item.minutes?` · 约 ${item.minutes} 分钟`:""}
        ${has(item.actualKm)?` · 已跑 ${item.actualKm} 公里`:""}</small></span>
        <span class="workout-pace">${paceText(item.pace) || escapeHtml(item.tag)}</span>${icon("right")}</summary>
        <div class="workout-detail"><p>${escapeHtml(item.detail)}</p>
        ${item.date===data.date && data.plan[0]?.adjustedToday ? `<p class="race-note">今日恢复建议：${escapeHtml(data.plan[0].detail)}</p>` : ""}
        ${paceBlocks(item)}</div></details>`).join("")}</div>
      <p class="small-print">训练时长为估算。RPE 用 1–10 分表示主观用力程度。</p>
    </section>`;
  }

  function raceDialog() {
    const goal = data.raceGoal;
    const base = goal?.weeklyKm ?? "";
    const tomorrow = new Date(dateObj(data.date).getTime() + 70*86400000).toISOString().slice(0,10);
    const options = current => Object.entries(raceDistances).map(([key,label]) =>
      `<option value="${key}" ${key===current?"selected":""}>${label}</option>`).join("");
    const timeField = (key,title,seconds,required) => `<label><span>${title}</span>
      <input name="${key}" inputmode="text" placeholder="例如 1:35:00 或 42:30" value="${has(seconds)?runningTime(seconds):""}" ${required?"required":""}></label>`;
    openDialog(goal ? "编辑跑步目标" : "设定跑步目标", `<form class="form" data-sport-form="race">
      <div class="form-row"><label><span>目标距离</span><select name="distance">${options(goal?.distance || "half")}</select></label>
      <label><span>比赛日期</span><input name="raceDate" type="date" required min="${data.date}" value="${goal?.raceDate || tomorrow}"></label></div>
      ${timeField("finish","目标完赛时间",goal?.finishSeconds,true)}
      <div class="form-row"><label><span>每周跑步天数</span><select name="frequency">${[3,4,5,6,7].map(x=>
        `<option value="${x}" ${x===(goal?.frequency || 4)?"selected":""}>${x} 天</option>`).join("")}</select></label>
      <label><span>当前周跑量（公里）</span><input name="weeklyKm" type="number" inputmode="decimal" min="0" max="220"
      step="0.1" value="${base}" placeholder="默认用 Garmin 近 4 周"></label></div>
      <div class="form-row"><label><span>近期成绩距离</span><select name="benchmarkDistance">${options(goal?.benchmarkDistance || "5k")}</select></label>
      ${timeField("benchmark","近期比赛或测试成绩",goal?.benchmarkSeconds,false)}</div>
      <p class="small-print">近期成绩用于锚定训练配速。留空时会尝试用 Garmin 最快 5 公里分段估算。</p>
      <p class="form-error" id="form-error" role="alert" hidden></p>
      <div class="form-actions"><button class="button primary" type="submit">生成课表</button>
       ${goal?'<button class="button danger" type="button" data-sport="goal-remove">清除目标</button>':""}</div>
    </form>`);
  }

  function parseTime(text) {
    const input = text.trim();
    if (!/^\d{1,3}:\d{2}(?::\d{2})?$/.test(input)) return null;
    const digits = input.split(":").map(Number);
    if (digits.slice(1).some(n=>n>=60)) return null;
    return digits.reduce((acc,n)=>acc*60+n,0);
  }

  async function saveGoal(payload, button) {
    button.disabled = true;
    try {
      formError("");
      await api("/api/race-goal",payload);
      plans.clear(); errors.clear();
      selectedWeek = undefined;
      await refresh(true);
      closeDialog();
      if (location.hash !== "#plan") location.hash = "plan";
      showToast(payload.clear ? "已清除跑步目标" : "跑步课表已生成");
    } catch (error) {
      formError(error.message);
    } finally {
      if (button.isConnected) button.disabled = false;
    }
  }

  async function loadItem(key, url, destination, mode, visible) {
    if (pending.has(key)) return;
    const priorSource = source;
    pending.add(key);
    try {
      const result = await api(url);
      if (source !== priorSource) return;
      destination.set(mode,result);
      errors.delete(key);
    } catch (error) {
      if (source === priorSource) errors.set(key,error.message);
    } finally {
      if (source === priorSource) {
        pending.delete(key);
        if (visible()) render();
      }
    }
  }

  function afterRender(page) {
    if (page === "runs") {
      const id = currentId();
      if (!id && !history && !historyError) fetchHistory();
      if (id && !reviews.has(id) && !errors.has("run:"+id)) {
        loadItem("run:"+id,`/api/runs/${encodeURIComponent(id)}`,reviews,id,()=>currentId()===id);
      }
    }
    if (page === "plan" && data.raceGoal) {
      const key = String(selectedWeek ?? "current");
      if (!plans.has(key) && !errors.has("week:"+key)) {
        loadItem("week:"+key,`/api/race-plan${key==="current"?"":"?week="+key}`,plans,key,
          ()=>currentView()==="plan" && String(selectedWeek ?? "current")===key);
      }
    }
    paint();
  }

  document.addEventListener("click", event => {
    const target = event.target.closest("[data-sport],[data-run-metric],[data-health-metric],[data-health-range],[data-sleep-date],[data-split-view],[data-week]");
    if (!target || !data) return;
    const item = target.dataset;
    if (item.sport === "goal-edit") return raceDialog();
    if (item.sport === "goal-remove") {
      return openDialog("清除跑步目标？",
        '<p>清除后会恢复通用训练建议。</p><div class="form-actions"><button class="button danger" data-sport="goal-clear">确认清除</button><button class="button" data-action="close">取消</button></div><p class="form-error" id="form-error" role="alert" hidden></p>');
    }
    if (item.sport === "goal-clear") return saveGoal({clear:true},target);
    if (item.sport === "more-runs") { fetchHistory(); render(); return; }
    if (item.sport === "retry-run") errors.delete("run:"+currentId());
    if (item.sport === "retry-week") errors.delete("week:"+String(selectedWeek ?? "current"));
    if (item.runMetric) activeMetric = item.runMetric;
    if (item.healthMetric) activeHealth = item.healthMetric;
    if (item.healthRange) healthRange = Number(item.healthRange);
    if (item.sleepDate) sleepDay = item.sleepDate;
    if (item.splitView) selectedSplit = item.splitView;
    if (item.week) selectedWeek = Number(item.week);
    render();
    for (const attr of ["runMetric","healthMetric","healthRange","sleepDate","splitView"]) {
      if (item[attr]) {
        const selector = attr.replace(/[A-Z]/g, letter=>"-"+letter.toLowerCase());
        document.querySelector(`[data-${selector}="${CSS.escape(item[attr])}"]`)?.focus({preventScroll:true});
      }
    }
  });

  document.addEventListener("change", event => {
    if (event.target.id !== "plan-week") return;
    selectedWeek = Number(event.target.value);
    render();
  });

  document.addEventListener("submit", event => {
    if (event.target.dataset.sportForm !== "race") return;
    event.preventDefault();
    const values = new FormData(event.target);
    const finish = parseTime(values.get("finish"));
    const reference = values.get("benchmark").trim();
    const referenceTime = reference ? parseTime(reference) : null;
    if (!finish || reference && !referenceTime) return formError("完赛时间请输入分:秒或小时:分:秒。");
    saveGoal({distance:values.get("distance"),raceDate:values.get("raceDate"),
      finishSeconds:finish,frequency:Number(values.get("frequency")),
      weeklyKm:values.get("weeklyKm")===""?null:Number(values.get("weeklyKm")),
      benchmarkDistance:values.get("benchmarkDistance"),benchmarkSeconds:referenceTime},
      event.submitter || event.target.querySelector("[type=submit]"));
  });

  return {beforeRender,afterRender,paint,recent,healthPage,planPage,isRun,activityHref,workoutDetail,
    runs:()=>currentId()?runDetail(currentId()):listPage()};
})();
