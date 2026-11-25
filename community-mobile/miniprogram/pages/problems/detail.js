const { request } = require("../../utils/net");
const { shareCard } = require("../../utils/client");
const { problemView } = require("../../utils/read_model");
const { demo } = require("../../utils/logic");

function fixtureMode() {
  const app = getApp();
  return Boolean(app && app.globalData && app.globalData.useFixture);
}

Page({
  data: { item: null, message: "", sourceId: "", floorTopic: null, floorPost: null, showNewsFallback: false },
  onLoad(query) {
    this.uid = query.uid || "Q-A";
    this.setData({ showNewsFallback: getCurrentPages().length === 1 });
    return this.reload();
  },
  onShareAppMessage() {
    const card = shareCard({ kind: "problem", problemUid: this.uid });
    if (!card) return { title: "数学社区", path: "/pages/news/index" };
    const title = this.data.item && this.data.item.title
      ? `${this.data.item.problemUid} ${this.data.item.title}`
      : "数学社区开放问题";
    return { title, ...card };
  },
  goNews() {
    wx.switchTab({ url: "/pages/news/index" });
  },
  async reload() {
    if (fixtureMode()) {
      this.setData(problemView(this.uid === "Q-A" ? demo.problemQA : null));
      return;
    }
    const result = await request(`/api/v1/problems/${this.uid}`);
    this.setData(problemView(result.ok ? result.body : null, result.error && result.error.message));
  },
  openSource() {
    if (!this.data.sourceId) return;
    const returnPath = this.data.floorTopic && this.data.floorPost
      ? `&topicId=${this.data.floorTopic}&postNumber=${this.data.floorPost}`
      : "";
    wx.navigateTo({ url: `/pages/source/index?id=${this.data.sourceId}${returnPath}` });
  },
  openFloor() {
    if (!this.data.floorTopic) return;
    wx.navigateTo({ url: `/pages/discussion/detail?topicId=${this.data.floorTopic}&postNumber=${this.data.floorPost}` });
  }
});
