const { request } = require("../../utils/net");
const { shareCard } = require("../../utils/client");
const { problemView } = require("../../utils/read_model");
const { demo } = require("../../utils/logic");
const { readLifecycle } = require("../../utils/read_lifecycle");

function fixtureMode() {
  const app = getApp();
  return Boolean(app && app.globalData && app.globalData.useFixture);
}

Page({
  data: { item: null, message: "", sourceId: "", floorTopic: null, floorPost: null, showNewsFallback: false },
  ...readLifecycle(
    { item: null, message: "正在核查问题…", sourceId: "", floorTopic: null, floorPost: null },
    problemView(null, "数据来源已变化，请重试。")
  ),
  onLoad(query) {
    this.initRead();
    this.uid = typeof query.uid === "string" ? query.uid.trim() : "";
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
    const ticket = this.beginRead();
    if (!this.uid) {
      this.setData({ ...problemView(null, "问题链接不完整，请从列表重新打开。"), readLoading: false });
      return;
    }
    if (fixtureMode()) {
      this.setData({ ...problemView(this.uid === "Q-A" ? demo.problemQA : null), readLoading: false });
      return;
    }
    const result = await request(`/api/v1/problems/${encodeURIComponent(this.uid)}`);
    if (!this.acceptRead(ticket)) return;
    this.setData({ ...problemView(result.ok ? result.body : null, result.error && result.error.message), readLoading: false });
  },
  openSource() {
    if (!this.data.sourceId) return;
    const returnPath = this.data.floorTopic && this.data.floorPost
      ? `&topicId=${this.data.floorTopic}&postNumber=${this.data.floorPost}`
      : "";
    wx.navigateTo({ url: `/pages/source/index?id=${this.data.sourceId}${returnPath}` });
  },
  openEventSource(event) {
    const id = event.currentTarget.dataset.id;
    const entry = this.data.item && (this.data.item.events || []).find((item) => item.id === id);
    if (entry && entry.sourceTarget) wx.navigateTo({ url: entry.sourceTarget });
  },
  openFloor() {
    if (!this.data.floorTopic) return;
    wx.navigateTo({ url: `/pages/discussion/detail?topicId=${this.data.floorTopic}&postNumber=${this.data.floorPost}` });
  }
});
