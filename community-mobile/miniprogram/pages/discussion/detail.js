const { demo, findFloor } = require("../../utils/logic");
const { loadSession, request } = require("../../utils/net");
const { discussionView } = require("../../utils/read_model");

function fixtureMode() {
  const app = getApp();
  return Boolean(app && app.globalData && app.globalData.useFixture);
}

Page({
  data: discussionView(null),
  onLoad(query) {
    this.query = query;
    this.reload();
  },
  async reload() {
    const topicId = Number(this.query.topicId || 102);
    const postNumber = Number(this.query.postNumber || 3);
    this.topicId = topicId;
    if (fixtureMode()) {
      if (topicId !== 102) {
        this.setData({ title: "", posts: [], targetState: "missing", targetPostNumber: postNumber, message: "这个讨论已经撤下或不存在。" });
        return;
      }
      const floor = findFloor(topicId, postNumber);
      const view = discussionView({ ...demo.discussion102, targetPostNumber: postNumber, targetState: floor ? "visible" : "missing" });
      this.setData(view);
      return;
    }
    const result = await request(`/api/v1/discussions/${topicId}?postNumber=${postNumber}`);
    this.setData(discussionView(result.ok ? result.body : null, result.error && result.error.message));
  },
  question(event) {
    const number = event.currentTarget.dataset.number;
    const excerpt = encodeURIComponent(event.currentTarget.dataset.excerpt || "");
    wx.navigateTo({
      url: `/pages/composer/index?mode=question&topicId=${this.topicId}&postNumber=${number}&excerpt=${excerpt}`
    });
  },
  report(event) {
    wx.navigateTo({
      url: `/pages/report/index?topicId=${this.topicId}&postNumber=${event.currentTarget.dataset.number}`
    });
  },
  async likeFloor(event) {
    const postNumber = Number(event.currentTarget.dataset.number);
    if (!loadSession().user) {
      wx.navigateTo({ url: "/pages/auth/index" });
      return;
    }
    const result = await request(`/api/v1/discussions/${this.topicId}/posts/${postNumber}/like`, {
      method: "POST",
      json: { desired: true }
    });
    if (!result.ok) {
      this.setData({ notice: (result.error && result.error.message) || "没有赞同。" });
      return;
    }
    const posts = (this.data.posts || []).map((post) =>
      Number(post.postNumber) === postNumber
        ? { ...post, likeCount: result.body.likeCount }
        : post
    );
    this.setData({
      posts,
      notice: `第 ${postNumber} 楼赞同 ${result.body.likeCount}`
    });
  },
  async blockAuthor(event) {
    const handle = event.currentTarget.dataset.handle;
    if (!loadSession().user) {
      wx.navigateTo({ url: "/pages/auth/index" });
      return;
    }
    const result = await request(`/api/v1/me/blocks/${handle}`, { method: "PUT" });
    this.setData({
      notice: result.ok
        ? `已屏蔽 ${handle}。公开讨论仍可阅读，对方风评没有变化。`
        : ((result.error && result.error.message) || "没有屏蔽。")
    });
  }
});
