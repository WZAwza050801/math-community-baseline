const { demo } = require("../../utils/logic");
const { request } = require("../../utils/net");
const { sourceView } = require("../../utils/read_model");

function fixtureMode() {
  const app = getApp();
  return Boolean(app && app.globalData && app.globalData.useFixture);
}

Page({
  data: { source: null, state: "loading", message: "" },
  onLoad(query) {
    this.id = query.id || "source-01";
    this.returnTopicId = Number(query.topicId) || null;
    this.returnPostNumber = Number(query.postNumber) || null;
    this.setData({ returnPostNumber: this.returnPostNumber });
    return this.reload();
  },
  async reload() {
    if (fixtureMode()) {
      const source = (demo.problemQA.sources || []).find((item) => item.id === this.id);
      this.setData(sourceView(source ? {
        ...source,
        note: "这是可分发的合成来源，不是正式文献。",
        problemUid: "Q-A"
      } : null));
      return;
    }
    this.setData({ source: null, state: "loading", message: "" });
    const result = await request(`/api/v1/sources/${encodeURIComponent(this.id)}`);
    this.setData(sourceView(result.ok ? result.body : null, result.error && result.error.message));
  },
  back() {
    const pages = getCurrentPages();
    if (this.returnTopicId && this.returnPostNumber) {
      let targetIndex = -1;
      for (let index = pages.length - 2; index >= 0; index -= 1) {
        const page = pages[index];
        const query = page.query || {};
        if (page.route === "pages/discussion/detail/index"
          && Number(page.topicId || query.topicId) === this.returnTopicId
          && Number(query.postNumber) === this.returnPostNumber) {
          targetIndex = index;
          break;
        }
      }
      if (targetIndex >= 0) {
        wx.navigateBack({ delta: pages.length - 1 - targetIndex });
        return;
      }
      if (pages.length === 1) {
        wx.redirectTo({ url: `/pages/discussion/detail/index?topicId=${this.returnTopicId}&postNumber=${this.returnPostNumber}` });
        return;
      }
    }
    if (pages.length > 1) {
      wx.navigateBack({ delta: 1 });
    } else {
      wx.switchTab({ url: "/pages/news/index" });
    }
  }
});
