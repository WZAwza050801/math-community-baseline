const { demo } = require("../../utils/logic");
const { request } = require("../../utils/net");
const { newsDetailView } = require("../../utils/read_model");

function fixtureMode() {
  const app = getApp();
  return Boolean(app && app.globalData && app.globalData.useFixture);
}

Page({
  data: { missing: false, item: null, problemUid: "", floorTopic: null, floorPost: null, message: "" },
  onLoad(query) {
    this.slug = query.slug || "";
    this.reload();
  },
  async reload() {
    if (fixtureMode()) {
      const item = demo.home.news.find((row) => row.slug === this.slug) || null;
      const view = newsDetailView(item ? {
        ...item,
        problemUids: this.slug === "news-demo-01" ? ["Q-A"] : [],
        discussion: this.slug === "news-demo-01" ? { topicId: 102, postNumber: 3 } : null
      } : null);
      this.setData(view);
      return;
    }
    const result = await request(`/api/v1/news/${this.slug}`);
    this.setData(newsDetailView(result.ok ? result.body : null, result.error && result.error.message));
  },
  openProblem() {
    wx.navigateTo({ url: `/pages/problems/detail/index?uid=${this.data.problemUid}` });
  },
  openFloor() {
    wx.navigateTo({ url: `/pages/discussion/detail/index?topicId=${this.data.floorTopic}&postNumber=${this.data.floorPost}` });
  }
});
