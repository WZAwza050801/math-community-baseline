const { demo } = require("../../utils/logic");
const { request } = require("../../utils/net");

function fixtureMode() {
  const app = getApp();
  return Boolean(app && app.globalData && app.globalData.useFixture);
}

Page({
  data: { items: [], state: "loading", message: "" },
  onLoad() {
    this.reload();
  },
  async reload() {
    if (fixtureMode()) {
      this.setData({
        items: [
          { problemUid: "Q-A", title: demo.problemQA.title },
          { problemUid: "Q-B", title: "Q-A 的特例" }
        ],
        state: "ok",
        message: ""
      });
      return;
    }
    const result = await request("/api/v1/problems");
    if (!result.ok) {
      this.setData({ items: [], state: "error", message: (result.error && result.error.message) || "问题列表暂时不能读取。" });
      return;
    }
    const items = result.body.items || [];
    this.setData({ items, state: items.length ? "ok" : "empty", message: "" });
  },
  open(event) {
    wx.navigateTo({ url: `/pages/problems/detail/index?uid=${event.currentTarget.dataset.uid}` });
  }
});
