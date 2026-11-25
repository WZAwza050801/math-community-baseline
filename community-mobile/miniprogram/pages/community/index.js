const { demo } = require("../../utils/logic");
const { request } = require("../../utils/net");

function fixtureMode() {
  const app = getApp();
  return Boolean(app && app.globalData && app.globalData.useFixture);
}

Page({
  data: { groups: [], state: "loading", message: "" },
  onLoad() {
    this.reload();
  },
  async reload() {
    if (fixtureMode()) {
      this.setData({ groups: demo.communities.groups, state: "ok", message: "" });
      return;
    }
    const result = await request("/api/v1/communities");
    if (!result.ok) {
      this.setData({ groups: [], state: "error", message: (result.error && result.error.message) || "专题暂时不能读取。" });
      return;
    }
    const groups = result.body.groups || [];
    this.setData({ groups, state: groups.length ? "ok" : "empty", message: "" });
  },
  open(event) {
    wx.navigateTo({ url: `/pages/community/detail/index?slug=${event.currentTarget.dataset.slug}` });
  }
});
