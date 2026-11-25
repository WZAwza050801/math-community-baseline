const { demo } = require("../../utils/logic");
const { request } = require("../../utils/net");
const { homeView } = require("../../utils/read_model");

function fixtureMode() {
  const app = getApp();
  return Boolean(app && app.globalData && app.globalData.useFixture);
}

Page({
  data: homeView(null, "", "loading"),
  onLoad() {
    this.reload();
  },
  async reload() {
    if (fixtureMode()) {
      this.setData(homeView(demo.home));
      return;
    }
    const result = await request("/api/v1/home");
    this.setData(result.ok ? homeView(result.body) : homeView(null, result.error && result.error.message));
  },
  openNews(event) {
    wx.navigateTo({ url: `/pages/news/detail/index?slug=${event.currentTarget.dataset.slug}` });
  },
  openTopic(event) {
    const id = event.currentTarget.dataset.id;
    wx.navigateTo({ url: `/pages/discussion/detail/index?topicId=${id}&postNumber=1` });
  },
  openCommunity(event) {
    wx.navigateTo({ url: `/pages/community/detail/index?slug=${event.currentTarget.dataset.slug}` });
  }
});
