const { demo } = require("../../utils/logic");
const { shareCard } = require("../../utils/client");
const { request } = require("../../utils/net");
const { newsDetailView } = require("../../utils/read_model");

function fixtureMode() {
  const app = getApp();
  return Boolean(app && app.globalData && app.globalData.useFixture);
}

Page({
  data: { missing: false, item: null, problemUid: "", floorTopic: null, floorPost: null, message: "", showNewsFallback: false },
  onLoad(query) {
    this.slug = query.slug || "";
    this.setData({ showNewsFallback: getCurrentPages().length === 1 });
    return this.reload();
  },
  onShareAppMessage() {
    const card = shareCard({ kind: "news", slug: this.slug });
    if (!card) return { title: "数学社区", path: "/pages/news/index" };
    const title = !this.data.missing && this.data.item && this.data.item.title
      ? this.data.item.title
      : "数学社区新闻";
    return { title, ...card };
  },
  goNews() {
    wx.switchTab({ url: "/pages/news/index" });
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
    wx.navigateTo({ url: `/pages/problems/detail?uid=${this.data.problemUid}` });
  },
  openFloor() {
    wx.navigateTo({ url: `/pages/discussion/detail?topicId=${this.data.floorTopic}&postNumber=${this.data.floorPost}` });
  }
});
