const { newsSubmissionBody, rememberDraft, readDraft, expireSession } = require("../../utils/client");
const { loadSession, saveSession, request, origin } = require("../../utils/net");

function newIntent() {
  return `news-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
}

Page({
  data: {
    title: "", summary: "", body: "", sourceName: "", sourceUrl: "",
    message: "", ok: false, signedIn: false, submitting: false, submissionPending: false
  },
  onLoad() {
    const session = loadSession();
    const draft = session.user ? readDraft(session, "news") || {} : {};
    this.owner = session.user ? session.user.forumUserId : null;
    this.server = origin();
    this.epoch = 0;
    this.active = true;
    this.intentId = draft.intentId || newIntent();
    this.pending = Boolean(draft.submissionPending);
    this.setData({
      signedIn: Boolean(session.user), title: draft.title || "", summary: draft.summary || "",
      body: draft.body || "", sourceName: draft.sourceName || "", sourceUrl: draft.sourceUrl || "",
      submissionPending: this.pending,
      message: this.pending ? "上次投稿结果未确认，重试前会先查询。" : ""
    });
  },
  onShow() {
    this.active = true;
    this.syncOwner();
  },
  onHide() {
    this.active = false;
    this.epoch++;
    this.setData({ submitting: false });
  },
  onUnload() {
    this.active = false;
    this.epoch++;
  },
  syncOwner() {
    const session = loadSession();
    const owner = session.user ? session.user.forumUserId : null;
    const server = origin();
    if (owner === this.owner && server === this.server) return true;
    this.epoch++;
    this.owner = owner;
    this.server = server;
    this.pending = false;
    this.intentId = newIntent();
    this.setData({
      title: "", summary: "", body: "", sourceName: "", sourceUrl: "",
      signedIn: Boolean(owner), submitting: false, submissionPending: false, ok: false,
      message: "账号或服务已变化，请重新打开投稿页面。"
    });
    return false;
  },
  saveDraft(pending) {
    try {
      const session = loadSession();
      if (!session.user || session.user.forumUserId !== this.owner || origin() !== this.server) return false;
      saveSession(rememberDraft(session, "news", {
        title: this.data.title, summary: this.data.summary, body: this.data.body,
        sourceName: this.data.sourceName, sourceUrl: this.data.sourceUrl,
        intentId: this.intentId, submissionPending: pending
      }));
      return true;
    } catch (_) {
      return false;
    }
  },
  edit(event) {
    if (!this.syncOwner() || !this.owner || this.pending || this.data.submitting) return;
    if (this.data.ok) this.intentId = newIntent();
    this.setData({ [event.currentTarget.dataset.field]: event.detail.value, ok: false, message: "" });
    if (!this.saveDraft(false)) this.setData({ message: "无法保存本机草稿，请检查存储后再提交。" });
  },
  login() {
    wx.navigateTo({ url: "/pages/auth/index?next=" + encodeURIComponent("/pages/news/submit") });
  },
  async submit() {
    if (!this.active || this.data.submitting || this.data.ok || !this.syncOwner()) return;
    const session = loadSession();
    if (!session.user) { this.login(); return; }
    if (!session.user.emailVerified) {
      this.setData({ ok: false, message: "验证邮箱后才能投稿。" });
      return;
    }
    const owner = session.user.forumUserId;
    const token = session.token;
    const generation = session.generation;
    const server = origin();
    const epoch = ++this.epoch;
    const current = () => {
      const latest = loadSession();
      return this.active && this.epoch === epoch && origin() === server &&
        latest.token === token && latest.generation === generation &&
        latest.user && latest.user.forumUserId === owner;
    };
    const stopIfChanged = () => {
      if (current()) return false;
      if (this.active && this.epoch === epoch && this.syncOwner()) {
        this.setData({ submitting: false, message: "登录状态已变化，请重新确认上次投稿结果。" });
      }
      return true;
    };
    const expireIfUnauthorized = (result) => {
      if (result.status !== 401) return false;
      try {
        saveSession(expireSession(loadSession(), server));
        this.syncOwner();
        this.setData({ message: "登录已失效，请重新登录后确认上次投稿。" });
      } catch (_) {
        this.setData({ submitting: false, message: "登录已失效，请检查本机存储后重试。" });
      }
      return true;
    };
    const recovering = this.pending;
    if (!this.saveDraft(true)) {
      this.setData({ message: "无法保存本机投稿记录，尚未发送。请检查存储后重试。" });
      return;
    }
    this.pending = true;
    this.setData({ submitting: true, submissionPending: true, message: "" });
    let result;
    if (recovering) {
      const status = await request(`/api/v1/me/submissions/news/${encodeURIComponent(this.intentId)}`, { method: "GET" });
      if (stopIfChanged()) return;
      if (expireIfUnauthorized(status)) return;
      if (!status.ok || !status.body || (status.body.found !== true && status.body.found !== false)) {
        this.setData({ submitting: false, message: "暂时无法确认上次投稿结果，请稍后重试。" });
        return;
      }
      if (status.body.found === true) {
        if (status.body.kind !== "news" || typeof status.body.newsId !== "string" || !status.body.newsId) {
          this.setData({ submitting: false, message: "投稿回执无法识别，请稍后重试。" });
          return;
        }
        result = status;
      }
    }
    if (!result) {
      result = await request("/api/v1/news/submissions", {
        method: "POST",
        json: newsSubmissionBody({
          title: this.data.title, summary: this.data.summary, body: this.data.body,
          sourceName: this.data.sourceName, sourceUrl: this.data.sourceUrl, intentId: this.intentId
        })
      });
    }
    if (stopIfChanged()) return;
    if (expireIfUnauthorized(result)) return;
    if (!result.ok) {
      const unknown = result.status === 0 || result.status >= 500 || result.status === 409;
      if (!unknown && this.saveDraft(false)) this.pending = false;
      this.setData({ submitting: false, submissionPending: this.pending, ok: false,
        message: this.pending ? "投稿结果未确认，请稍后重试。" : ((result.error && result.error.message) || "投稿没有送出。") });
      return;
    }
    if (!result.body || typeof result.body.newsId !== "string" || !result.body.newsId) {
      this.setData({ submitting: false, message: "投稿回执无法识别，请稍后重试。" });
      return;
    }
    let cleared = false;
    try {
      saveSession(rememberDraft(loadSession(), "news", {}));
      cleared = true;
    } catch (_) { /* The pending record can be confirmed again later. */ }
    this.pending = !cleared;
    this.setData({ ok: true, submitting: false, submissionPending: this.pending,
      message: `已提交给编辑，稿件编号 ${result.body.newsId}。${cleared ? "" : "本机记录未清除，重新打开后可再次确认。"}` });
  }
});
