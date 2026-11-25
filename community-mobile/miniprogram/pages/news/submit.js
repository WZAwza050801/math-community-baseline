const { newsSubmissionBody } = require("../../utils/client");
const { loadSession, request } = require("../../utils/net");

Page({
  data: { title: "", summary: "", body: "", sourceName: "", sourceUrl: "", message: "", ok: false },
  onLoad() {
    this.intentId = `news-${Date.now().toString(36)}`;
  },
  edit(event) {
    this.setData({ [event.currentTarget.dataset.field]: event.detail.value });
  },
  async submit() {
    const session = loadSession();
    if (!session.user) {
      wx.navigateTo({ url: "/pages/auth/index?next=" + encodeURIComponent("/pages/news/submit/index") });
      return;
    }
    if (!session.user.emailVerified) {
      this.setData({ ok: false, message: "验证邮箱后才能投稿。" });
      return;
    }
    const result = await request("/api/v1/news/submissions", {
      method: "POST",
      json: newsSubmissionBody({
        title: this.data.title,
        summary: this.data.summary,
        body: this.data.body,
        sourceName: this.data.sourceName,
        sourceUrl: this.data.sourceUrl,
        intentId: this.intentId
      })
    });
    if (!result.ok) {
      this.setData({ ok: false, message: (result.error && result.error.message) || "投稿没有送出。" });
      return;
    }
    this.setData({
      ok: true,
      message: `已进入编辑草稿 ${result.body.newsId}。首页还看不到。`
    });
  }
});
