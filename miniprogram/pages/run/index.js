const fmt = require("../../lib/format");

Page({
  data: { loading: true, error: "", run: null },
  onLoad(query) {
    this.id = query.id;
    this.load();
  },
  async load() {
    if (!/^\d+$/.test(this.id || "")) {
      this.setData({ error: "活动编号无效。", loading: false });
      return;
    }
    try {
      this.setData({ loading: true, error: "", expired: false });
      const run = await getApp().request("/api/runs/" + this.id);
      const metrics = [
        ["距离", fmt.distance(run.meters)], ["运动时间", fmt.duration(run.seconds)],
        ["平均配速", run.pace == null ? "—" : fmt.clock(run.pace) + " /km"],
        ["平均心率", fmt.number(run.avgHR, " bpm")], ["最高心率", fmt.number(run.maxHR, " bpm")],
        ["平均步频", fmt.number(run.cadence, " spm")]
      ].map(([name, value]) => ({ name, value }));
      const splits = (run.splits || []).map((split, index) => ({
        index: index + 1, km: fmt.distance(split.meters), pace: fmt.clock(split.pace),
        hr: fmt.number(split.hr), cadence: fmt.number(split.cadence)
      }));
      this.setData({ run, metrics, splits });
    } catch (error) {
      this.setData({ error: error.message, expired: error.expired === true, run: null });
    } finally {
      this.setData({ loading: false });
    }
  },
  returnToLogin() { wx.reLaunch({ url: "/pages/dashboard/index" }); }
});
