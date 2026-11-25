const { proofBody, questionBody, rememberDraft, readDraft } = require("../../utils/client");
const { loadSession, saveSession, request } = require("../../utils/net");

function newIntent(prefix) {
  return `${prefix}-${Date.now().toString(36)}`;
}

Page({
  data: {
    mode: "proof",
    heading: "发表证明",
    hint: "公开讲解自己的证明。专题先审时，提交后只在「我的」里显示待审。",
    communityId: "number-theory",
    problemUid: "",
    topicId: "",
    postNumber: "",
    excerpt: "",
    title: "",
    sourceMarkdown: "",
    message: "",
    ok: false,
    submitting: false
  },
  onLoad(query) {
    const mode = query.mode === "question" || query.mode === "revise" ? query.mode : "proof";
    const session = loadSession();
    const draft = readDraft(session, mode) || {};
    this.intentId = draft.intentId || newIntent(mode);
    this.setData({
      mode,
      heading: mode === "question" ? "提出质疑" : mode === "revise" ? "修订后退回稿" : "发表证明",
      hint: mode === "question"
        ? "引用原楼后写下质疑。重复提交使用同一个请求标识。"
        : mode === "revise"
          ? "保留退回理由可见。修订后重新进入审核，原主题编号不变。"
          : "公开讲解自己的证明。专题先审时，提交后只在「我的」里显示待审。",
      expectedVersion: query.expectedVersion || "",
      communityId: query.communityId || draft.communityId || "number-theory",
      problemUid: query.problemUid || draft.problemUid || "",
      topicId: query.topicId || "",
      postNumber: query.postNumber || "",
      excerpt: query.excerpt ? decodeURIComponent(query.excerpt) : draft.excerpt || "",
      title: draft.title || "",
      sourceMarkdown: draft.sourceMarkdown || ""
    });
  },
  edit(event) {
    const field = event.currentTarget.dataset.field;
    const value = event.detail.value;
    this.setData({ [field]: value });
    const session = rememberDraft(loadSession(), this.data.mode, {
      intentId: this.intentId,
      title: field === "title" ? value : this.data.title,
      sourceMarkdown: field === "sourceMarkdown" ? value : this.data.sourceMarkdown,
      problemUid: field === "problemUid" ? value : this.data.problemUid,
      communityId: this.data.communityId,
      excerpt: this.data.excerpt
    });
    saveSession(session);
  },
  async submit() {
    if (this.data.submitting) return;
    const session = loadSession();
    if (!session.user) {
      const next = encodeURIComponent(`/pages/composer/index?mode=${this.data.mode}&communityId=${this.data.communityId}&topicId=${this.data.topicId}&postNumber=${this.data.postNumber}`);
      wx.navigateTo({ url: `/pages/auth/index?next=${next}` });
      return;
    }
    if (!session.user.emailVerified) {
      this.setData({ ok: false, message: "验证邮箱后才能发表。" });
      return;
    }
    this.setData({ submitting: true, message: "" });
    let result;
    if (this.data.mode === "question") {
      result = await request(`/api/v1/discussions/${this.data.topicId}/replies`, {
        method: "POST",
        json: questionBody({
          topicId: this.data.topicId,
          postNumber: this.data.postNumber,
          excerpt: this.data.excerpt,
          sourceMarkdown: this.data.sourceMarkdown,
          intentId: this.intentId
        })
      });
    } else if (this.data.mode === "revise") {
      result = await request(`/api/v1/discussions/${this.data.topicId}/revisions`, {
        method: "POST",
        json: {
          sourceMarkdown: this.data.sourceMarkdown,
          expectedVersion: Number(this.data.expectedVersion),
          intentId: this.intentId
        }
      });
    } else {
      result = await request("/api/v1/discussions", {
        method: "POST",
        json: proofBody({
          communityId: this.data.communityId,
          title: this.data.title,
          sourceMarkdown: this.data.sourceMarkdown,
          problemUid: this.data.problemUid || null,
          intentId: this.intentId
        })
      });
    }
    this.setData({ submitting: false });
    if (!result.ok) {
      this.setData({ ok: false, message: (result.error && result.error.message) || "提交没有完成。可以再试一次。" });
      return;
    }
    const cleared = rememberDraft(loadSession(), this.data.mode, {});
    saveSession(cleared);
    const state = result.body.state === "published" ? "已公开" : result.body.state === "pending" ? "待审" : result.body.state;
    const floor = result.body.postNumber ? `，楼层 ${result.body.postNumber}` : "";
    this.setData({
      ok: true,
      message: `${state}。主题 ${result.body.topicId}${floor}。`
    });
  }
});
