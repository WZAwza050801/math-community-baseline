const { demo } = require("../../utils/logic");
const { request } = require("../../utils/net");
const { sourceView } = require("../../utils/read_model");
const { readLifecycle } = require("../../utils/read_lifecycle");

function fixtureMode() {
  const app = getApp();
  return Boolean(app && app.globalData && app.globalData.useFixture);
}

Page({
  data: { source: null, state: "loading", message: "" },
  ...readLifecycle(
    { source: null, state: "loading", message: "" },
    sourceView(null, "数据来源已变化，请重试。")
  ),
  onLoad(query) {
    this.initRead();
    this.id = typeof query.id === "string" ? query.id.trim() : "";
    this.returnTopicId = Number(query.topicId) || null;
    this.returnPostNumber = Number(query.postNumber) || null;
    this.setData({ returnPostNumber: this.returnPostNumber });
    return this.reload();
  },
  async reload() {
    const ticket = this.beginRead();
    if (!this.id) {
      this.setData({ ...sourceView(null, "来源链接不完整，请从问题重新打开。"), readLoading: false });
      return;
    }
    if (fixtureMode()) {
      const source = (demo.problemQA.sources || []).find((item) => item.id === this.id);
      this.setData({ ...sourceView(source ? {
        ...source,
        note: "这是可分发的合成来源，不是正式文献。",
        problemUid: "Q-A"
      } : null), readLoading: false });
      return;
    }
    const result = await request(`/api/v1/sources/${encodeURIComponent(this.id)}`);
    if (!this.acceptRead(ticket)) return;
    this.setData({ ...sourceView(result.ok ? result.body : null, result.error && result.error.message), readLoading: false });
  },
  back() {
    const pages = getCurrentPages();
    if (this.returnTopicId && this.returnPostNumber) {
      let targetIndex = -1;
      for (let index = pages.length - 2; index >= 0; index -= 1) {
        const page = pages[index];
        const query = page.query || {};
        if (page.route === "pages/discussion/detail"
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
        wx.redirectTo({ url: `/pages/discussion/detail?topicId=${this.returnTopicId}&postNumber=${this.returnPostNumber}` });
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
