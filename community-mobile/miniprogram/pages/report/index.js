const { reportBody } = require("../../utils/client");
const { loadSession, request } = require("../../utils/net");

Page({
  data: { topicId: "", postNumber: "", ruleCode: "", note: "", message: "", ok: false },
  onLoad(query) {
    this.intentId = `report-${Date.now().toString(36)}`;
    this.setData({ topicId: query.topicId || "", postNumber: query.postNumber || "" });
  },
  choose(event) {
    this.setData({ ruleCode: event.currentTarget.dataset.code });
  },
  edit(event) {
    this.setData({ note: event.detail.value });
  },
  async submit() {
    const session = loadSession();
    if (!session.user) {
      wx.navigateTo({ url: "/pages/auth/index" });
      return;
    }
    const result = await request("/api/v1/reports", {
      method: "POST",
      json: reportBody({
        topicId: this.data.topicId,
        postNumber: this.data.postNumber,
        ruleCode: this.data.ruleCode,
        note: this.data.note,
        intentId: this.intentId
      })
    });
    if (!result.ok) {
      this.setData({ ok: false, message: (result.error && result.error.message) || "举报没有提交。" });
      return;
    }
    this.setData({ ok: true, message: `已受理 ${result.body.reportId}。风评没有因此变化。` });
  }
});
