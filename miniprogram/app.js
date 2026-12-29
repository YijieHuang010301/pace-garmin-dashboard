const { apiOrigin } = require("./config");

App({
  token: "",
  request(path, data, login = false) {
    if (!/^https:\/\/[a-z0-9.-]+(?::[0-9]+)?\/?$/i.test(apiOrigin)) {
      return Promise.reject(new Error("请先配置 Pace 后端的 HTTPS 地址。"));
    }
    if (!login && !this.token) {
      return Promise.reject(new Error("请先登录微信。"));
    }
    const token = this.token;
    const header = { "content-type": "application/json" };
    if (!login) header.Authorization = "Bearer " + token;
    return new Promise((resolve, reject) => wx.request({
      url: apiOrigin.replace(/\/$/, "") + path,
      method: data === undefined ? "GET" : "POST",
      data,
      header,
      timeout: 45000,
      success: (response) => {
        if (response.statusCode >= 200 && response.statusCode < 300) {
          resolve(response.data);
          return;
        }
        const error = new Error(response.data?.error || "看板暂时无法响应，请稍后再试。");
        error.enrollmentRequired = response.data?.enrollmentRequired === true;
        error.expired = !login && response.statusCode === 401 && this.token === token;
        if (error.expired) this.token = "";
        reject(error);
      },
      fail: () => reject(new Error("连接失败，请检查网络或稍后重试。"))
    }));
  },
  async signIn(enrollment) {
    const result = await new Promise((resolve, reject) => wx.login({
      success: (value) => value.code ? resolve(value) : reject(new Error("微信登录失败，请重试。")),
      fail: () => reject(new Error("微信登录失败，请重试。"))
    }));
    const session = await this.request("/api/wechat/login", { code: result.code, enrollment }, true);
    this.token = session.token;
  }
});
