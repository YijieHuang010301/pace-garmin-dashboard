const fmt = require("../../lib/format");
const intervals = require("../../lib/intervals.generated");
const app = getApp();
const tabs = ["概览", "训练", "身体", "我的"];
const periods = [{ days: 7, name: "7 天" }, { days: 30, name: "1 个月" },
  { days: 90, name: "3 个月" }, { days: 365, name: "1 年" }];
const distances = [
  { id: "5k", label: "5 公里" }, { id: "10k", label: "10 公里" },
  { id: "half", label: "半程马拉松" }, { id: "marathon", label: "全程马拉松" }
];
const healthMetrics = [
  { id: "sleepSeconds", name: "睡眠", format: fmt.duration },
  { id: "hrv", name: "夜间 HRV", format: (n) => fmt.number(n, " ms") },
  { id: "restingHR", name: "静息心率", format: (n) => fmt.number(n, " bpm") }
];
const readingSources = {
  manual: "手动录入", garmin_activity: "Garmin 活动", garmin_zone: "Garmin 心率区间",
  demo: "示例", rolling: "近期表现估算", garmin_old: "Garmin 历史记录", estimate_benchmark: "手填成绩估算"
};
const zoneMethods = {
  LACTATE_THRESHOLD: "乳酸阈值心率", HR_RESERVE: "储备心率", MAX_HEART_RATE: "最大心率"
};

function totals(values) {
  return Object.entries({ week: "本周", month: "本月", year: "本年" }).map(([key, label]) => {
    const value = values[key];
    const complete = value.coveredDays === value.days;
    return { key, label, value: complete ? fmt.distance(value.runMeters) : "待同步",
      note: complete ? fmt.number(value.runCount, " 次") : value.coveredDays + "/" + value.days + " 天" };
  });
}

function bars(rows, key, format, grouping) {
  const max = Math.max(1, ...rows.map((row) => row[key] || 0));
  return rows.map((row) => ({
    date: row.date,
    label: grouping === "month" ? row.date.slice(0, 7) : row.date.slice(5),
    value: format(row[key]),
    size: row[key] == null ? 0 : Math.max(row[key] > 0 ? 2 : 0, row[key] * 100 / max)
  })).reverse();
}

function zones(profile) {
  return (profile?.zones || []).map((zone) => ({
    name: zone.name, value: zone.ceil == null ? "≥ " + zone.floor : zone.floor + "–" + zone.ceil
  }));
}

function sessions(group, dashboard) {
  const reading = dashboard.trainingMetrics.readings.thresholdPace;
  const refs = intervals.preset({}, reading && reading.source !== "garmin_old" &&
    { ...reading, source: readingSources[reading.source] }, dashboard.raceGoal);
  return group.sessions.map((item) => {
    const result = intervals.workout(group, item, refs, dashboard.trainingMetrics.recentWeeklyKm);
    return {
      id: item.id, label: item.label, sets: fmt.range(result.rep.sets, String),
      pace: result.target?.pace ? fmt.range(result.target.pace) + " /km" : result.effort,
      time: result.steps ? "见各段" : fmt.range(result.time),
      rest: result.rest ? fmt.range(result.rest) + (result.recoveryMode ? " · " + result.recoveryMode : "") :
        [result.recovery, result.recoveryMode].filter(Boolean).join(" · ") || "轻松恢复",
      note: [result.rep.note, result.note].filter(Boolean).join(" "),
      steps: (result.steps || []).map((step, i) => ({
        i, label: step.meters ? step.meters + " m" : "快跑",
        time: fmt.range(step.time), rest: step.rest ? "慢跑 " + fmt.clock(step.rest) : "结束本轮"
      }))
    };
  });
}

Page({
  data: {
    tabs, periods, distances, healthMetrics: healthMetrics.map(({ id, name }) => ({ id, name })),
    intervalGroups: intervals.groups.map((group) => group.label),
    tab: 0, authBusy: false, authorized: false, enrollmentRequired: false, error: "",
    dashboard: null, section: "runs", period: 7, healthMetric: 0, trend: null, trendRows: [],
    runs: [], offset: 0, more: false, runsLoaded: false, runsBusy: false,
    race: null, editingGoal: false, goalDistance: 0, benchmarkDistance: 0, intervalGroup: 0,
    regions: ["中国区", "国际版"], region: 0, timezone: "Asia/Shanghai", key: ""
  },
  onShow() {
    this.active = true;
    if (app.token) this.refresh();
    if (this.data.authorized && (this.data.tab === 2 || this.data.section === "trend" && this.data.tab === 1)) {
      this.loadTrend(true);
    }
  },
  onHide() { this.pause(); },
  onUnload() { this.pause(); },
  pause() {
    this.active = false;
    this.trendVersion = (this.trendVersion || 0) + 1;
    clearTimeout(this.trendTimer);
    clearTimeout(this.syncTimer);
  },
  async login(event) {
    if (this.data.authBusy) return;
    this.setData({ authBusy: true, error: "" });
    try {
      await app.signIn((event.detail.value.enrollment || "").trim());
      this.setData({ authorized: true, enrollmentRequired: false });
      await this.refresh(true);
    } catch (error) {
      this.setData({ enrollmentRequired: error.enrollmentRequired || this.data.enrollmentRequired,
        error: error.message });
    } finally {
      this.setData({ authBusy: false });
    }
  },
  error(error) {
    if (error.expired) {
      this.pause();
      this.active = true;
      this.setData({ authorized: false, dashboard: null, runs: [], runsLoaded: false, race: null, trend: null, tab: 0 });
    }
    this.setData({ error: error.message });
  },
  async refresh(updateInputs = false) {
    clearTimeout(this.syncTimer);
    const token = app.token;
    try {
      const dashboard = await app.request("/api/dashboard?tz=Asia%2FShanghai");
      if (!this.active || !token || token !== app.token) return;
      const previous = this.data.dashboard;
      const readings = dashboard.trainingMetrics.readings;
      const estimate = dashboard.trainingMetrics.paceEstimate;
      const snapshot = {
        dashboard, totals: totals(dashboard.runningTotals),
        healthCards: healthMetrics.map((metric) => ({ ...this.data.healthMetrics.find((item) => item.id === metric.id),
          value: metric.format(dashboard.health[metric.id]) })),
        thresholdPace: readings.thresholdPace ? fmt.clock(readings.thresholdPace.value) + " /km" : "—",
        thresholdPaceSource: readingSources[readings.thresholdPace?.source] || "",
        paceEstimate: estimate?.source === "rolling" ?
          fmt.clock(estimate.value) + " /km · 近 " + dashboard.trainingMetrics.referenceDays + " 天有 " + estimate.efforts +
            " 天可用表现" + (estimate.trainingReady ? "" : " · 暂作参考") : "",
        thresholdHeart: fmt.number(readings.thresholdHR?.value, " bpm"),
        thresholdHeartSource: readingSources[readings.thresholdHR?.source] || "",
        zones: zones(dashboard.trainingMetrics.zones),
        zoneMethod: zoneMethods[dashboard.trainingMetrics.zones?.method] || "",
        intervalSessions: sessions(intervals.groups[this.data.intervalGroup], dashboard)
      };
      if (updateInputs || !previous) Object.assign(snapshot, {
        region: dashboard.region === "global" ? 1 : 0, timezone: dashboard.settings.timezone
      });
      this.setData(snapshot);
      if (dashboard.busy) this.syncTimer = setTimeout(() => this.refresh(), 2200);
      if (previous && (!previous.yearTrendCached && dashboard.yearTrendCached ||
          previous.lastSync !== dashboard.lastSync || previous.connected !== dashboard.connected)) {
        this.setData({ runsLoaded: false, runs: [], offset: 0, more: false });
        if (this.data.tab === 1 && this.data.section === "runs") this.loadRuns();
      }
    } catch (error) {
      if (this.active) this.error(error);
    }
  },
  chooseTab(event) {
    const tab = Number(event.currentTarget.dataset.index);
    if (tab === this.data.tab) return;
    this.trendVersion = (this.trendVersion || 0) + 1;
    clearTimeout(this.trendTimer);
    this.setData({ tab, error: "", trend: null, trendRows: [] });
    if (tab === 2) this.loadTrend();
    if (tab === 1) this.loadSection();
    if (tab === 0 || tab === 3) this.refresh();
  },
  chooseSection(event) {
    this.trendVersion = (this.trendVersion || 0) + 1;
    clearTimeout(this.trendTimer);
    this.setData({ section: event.currentTarget.dataset.section, trend: null, trendRows: [], error: "" });
    this.loadSection();
  },
  loadSection() {
    if (this.data.section === "runs" && !this.data.runsLoaded) this.loadRuns();
    if (this.data.section === "plan") this.loadPlan();
    if (this.data.section === "trend") this.loadTrend();
  },
  choosePeriod(event) {
    this.setData({ period: Number(event.currentTarget.dataset.days), trend: null, trendRows: [], error: "" });
    this.loadTrend();
  },
  selectHealthMetric(event) {
    this.setData({ healthMetric: Number(event.detail.value) });
    this.renderTrend(this.data.trend);
  },
  async loadTrend(keep = false) {
    clearTimeout(this.trendTimer);
    const version = this.trendVersion = (this.trendVersion || 0) + 1;
    if (!keep) this.setData({ trendLoading: true });
    try {
      const trend = await app.request("/api/trends?period=" + this.data.period);
      if (!this.active || version !== this.trendVersion) return;
      this.setData({ trend, trendLoading: false });
      this.renderTrend(trend);
      if (trend.pending) this.trendTimer = setTimeout(() => this.loadTrend(true), 5000);
      if (trend.ready && this.data.period === 365 && !this.data.dashboard?.yearTrendCached) this.refresh();
    } catch (error) {
      if (this.active && version === this.trendVersion) {
        this.setData({ trendLoading: false });
        this.error(error);
      }
    }
  },
  renderTrend(trend) {
    if (!trend?.ready) return this.setData({ trendRows: [], stageRows: [] });
    const health = this.data.tab === 2;
    const metric = healthMetrics[this.data.healthMetric];
    const stages = [["deep", "深睡"], ["light", "浅睡"], ["rem", "快速眼动"], ["awake", "清醒"]];
    const stage = health && metric.id === "sleepSeconds" &&
      trend.rows.slice().reverse().find((row) => stages.some(([key]) => row[key] != null));
    const stageRows = stage ?
      stages.map(([key, label]) => ({
        label, value: fmt.duration(stage[key])
      })) : [];
    this.setData({
      trendRows: bars(trend.rows, health ? metric.id : "runMeters", health ? metric.format : fmt.distance, trend.grouping),
      stageRows, stageDate: stage ? stage.date : "", stageGrouping: trend.grouping
    });
  },
  async loadRuns(event) {
    if (this.data.runsBusy || event && !this.data.more) return;
    const offset = event ? this.data.offset : 0;
    const stamp = this.data.dashboard?.lastSync;
    this.setData({ runsBusy: true, error: "" });
    try {
      const data = await app.request("/api/runs?offset=" + offset);
      if (stamp !== this.data.dashboard?.lastSync) return;
      const page = data.runs.map((run) => ({
        id: String(run.id), name: run.name, date: run.date, distance: fmt.distance(run.meters),
        duration: fmt.duration(run.seconds)
      }));
      this.setData({ runs: offset ? this.data.runs.concat(page) : page, offset: data.nextOffset,
        more: data.more, runsLoaded: true });
    } catch (error) { this.error(error); }
    finally { this.setData({ runsBusy: false }); }
  },
  openYear() {
    this.setData({ tab: 1, section: "trend", period: 365, trend: null, trendRows: [], error: "" });
    this.loadTrend();
  },
  openRun(event) {
    const id = event.currentTarget.dataset.id;
    if (/^\d+$/.test(id)) wx.navigateTo({ url: "/pages/run/index?id=" + id });
  },
  async loadPlan(event) {
    const week = event?.currentTarget.dataset.week;
    const version = this.planVersion = (this.planVersion || 0) + 1;
    this.setData({ planLoading: true, error: "" });
    try {
      const race = await app.request("/api/race-plan" + (week == null ? "" : "?week=" + week));
      if (version !== this.planVersion) return;
      if (race.goal) {
        race.goal.paceLabel = fmt.clock(race.goal.goalPace) + " /km";
        race.week.days = race.week.days.map((day) => ({
          ...day, duration: day.minutes ? day.minutes + " 分钟" : "",
          paceLabel: day.pace ? fmt.range(day.pace) + " /km" : "",
          blocks: (day.blocks || []).map((block, i) => ({ ...block, i,
            paceLabel: block.pace ? fmt.range(block.pace) + " /km" : "",
            recoveryLabel: block.recovery ? "组间慢跑 " + block.recovery + " 分钟" : "" }))
        }));
      }
      this.setData({ race });
    } catch (error) { this.error(error); }
    finally { if (version === this.planVersion) this.setData({ planLoading: false }); }
  },
  editGoal() {
    const goal = this.data.race?.goal;
    this.setData({ editingGoal: true, goalDate: goal?.raceDate || this.data.dashboard.date,
      goalDistance: Math.max(0, distances.findIndex((item) => item.id === goal?.distance)),
      benchmarkDistance: Math.max(0, distances.findIndex((item) => item.id === goal?.benchmarkDistance)),
      goalTime: goal ? fmt.clock(goal.finishSeconds) : "",
      benchmarkTime: goal?.benchmarkSeconds ? fmt.clock(goal.benchmarkSeconds) : "" });
  },
  selectGoalDate(event) { this.setData({ goalDate: event.detail.value }); },
  selectGoalDistance(event) { this.setData({ goalDistance: Number(event.detail.value) }); },
  selectBenchmarkDistance(event) { this.setData({ benchmarkDistance: Number(event.detail.value) }); },
  selectInterval(event) {
    const intervalGroup = Number(event.detail.value);
    this.setData({ intervalGroup, intervalSessions: sessions(intervals.groups[intervalGroup], this.data.dashboard) });
  },
  selectRegion(event) { this.setData({ region: Number(event.detail.value) }); },
  selectSyncTime(event) { this.setData({ syncTime: event.detail.value }); },
  inputKey(event) { this.setData({ key: event.detail.value }); },
  async saveGoal(event) {
    const form = event.detail.value;
    const finishSeconds = fmt.parseTime(form.finish.trim());
    const benchmarkSeconds = form.benchmark.trim() ? fmt.parseTime(form.benchmark.trim()) : null;
    if (!finishSeconds || form.benchmark.trim() && !benchmarkSeconds) {
      return this.setData({ error: "成绩请填写为 分:秒 或 时:分:秒。" });
    }
    if (await this.write("/api/race-goal", { raceDate: this.data.goalDate, distance: distances[this.data.goalDistance].id,
      finishSeconds, frequency: Number(form.frequency), weeklyKm: form.volume.trim() ? Number(form.volume) : null,
      benchmarkDistance: distances[this.data.benchmarkDistance].id, benchmarkSeconds })) {
      this.setData({ editingGoal: false });
      this.refresh();
      this.loadPlan();
    }
  },
  async connect(event) {
    const key = event.detail.value.key.trim();
    if (!key) return this.setData({ error: "请输入 Garmin 个人 API 密钥。" });
    const consent = await new Promise((resolve) => wx.showModal({
      title: "连接 Garmin",
      content: "Pace 将读取你的训练、心率、HRV 和睡眠数据，用于趋势、跑步分析和训练计划。你可以在这里断开连接并删除已同步记录。",
      confirmText: "同意连接", success: (reply) => resolve(reply.confirm), fail: () => resolve(false)
    }));
    if (consent && await this.write("/api/connect", { key,
      region: this.data.region === 0 ? "china" : "global", timezone: event.detail.value.zone.trim() })) {
      this.setData({ key: "" });
      this.refresh(true);
    }
  },
  async sync() {
    if (await this.write("/api/sync", {})) this.refresh();
  },
  disconnect() {
    wx.showModal({ title: "断开 Garmin", content: "将清除连接和已同步的 Garmin 数据。",
      success: async (reply) => {
        if (reply.confirm && await this.write("/api/disconnect", {})) this.refresh(true);
      }
    });
  },
  async saveSettings(event) {
    const { auto, zone, goal } = event.detail.value;
    if (await this.write("/api/settings", { auto, timezone: zone.trim(), goal: Number(goal),
      focus: this.data.dashboard.settings.focus, time: this.data.syncTime || this.data.dashboard.settings.time })) {
      this.setData({ syncTime: "" });
      this.refresh(true);
      wx.showToast({ title: "已保存" });
    }
  },
  async write(path, payload) {
    if (this.data.saving) return false;
    this.setData({ saving: true, error: "" });
    try { await app.request(path, payload); return true; }
    catch (error) { this.error(error); return false; }
    finally { this.setData({ saving: false }); }
  }
});
