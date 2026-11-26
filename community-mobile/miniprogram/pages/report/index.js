const { reportBody } = require("../../utils/client");
const { loadSession, origin, request } = require("../../utils/net");

function ownerOf(session) {
  return session.user && session.user.forumUserId ? String(session.user.forumUserId) : null;
}

Page({
  data: {
    topicId: "", postNumber: "", ruleCode: "", note: "", message: "", ok: false,
    submitting: false, submissionPending: false
  },
  onLoad(query) {
    this.active = true;
    this.owner = null;
    this.setData({ topicId: query.topicId || "", postNumber: query.postNumber || "" });
    this.loadOwner();
  },
  onShow() { this.loadOwner(); },
  onUnload() { this.active = false; },
  loadOwner() {
    const session = loadSession();
    const owner = ownerOf(session);
    if (owner === this.owner && session.token === this.ownerToken &&
        session.generation === this.ownerGeneration && this.ownerLoaded) return;
    this.owner = owner;
    this.ownerToken = session.token;
    this.ownerGeneration = session.generation;
    this.ownerLoaded = true;
    this.storageKey = owner && `community.report.pending.${encodeURIComponent(origin())}.${encodeURIComponent(owner)}.${encodeURIComponent(this.data.topicId)}.${encodeURIComponent(this.data.postNumber)}`;
    let saved;
    try {
      saved = this.storageKey && wx.getStorageSync(this.storageKey);
      this.storageError = false;
    } catch (_) {
      this.storageError = true;
    }
    this.pendingBody = saved && typeof saved === "object" && saved.intentId ? saved : null;
    this.setData({
      ruleCode: this.pendingBody ? this.pendingBody.ruleCode : "",
      note: this.pendingBody ? this.pendingBody.note : "",
      submissionPending: Boolean(this.pendingBody), submitting: false, ok: false,
      message: this.storageError ? "无法读取本地举报记录，请检查存储后重试。"
        : this.pendingBody ? "上次举报结果未确认，继续前将先查询。" : ""
    });
  },
  choose(event) {
    if (!this.data.submitting && !this.data.submissionPending && !this.data.ok) {
      this.setData({ ruleCode: event.currentTarget.dataset.code });
    }
  },
  edit(event) {
    if (!this.data.submitting && !this.data.submissionPending && !this.data.ok) {
      this.setData({ note: event.detail.value });
    }
  },
  clearStored(intentId) {
    const saved = wx.getStorageSync(this.storageKey);
    if (saved && saved.intentId === intentId) wx.removeStorageSync(this.storageKey);
  },
  async submit() {
    if (this.data.submitting || this.data.ok) return;
    this.loadOwner();
    const session = loadSession();
    const owner = ownerOf(session);
    if (!owner || !session.token) {
      wx.navigateTo({ url: "/pages/auth/index" });
      return;
    }
    if (this.storageError) {
      this.setData({ message: "无法读取本地举报记录，请检查存储后重试。" });
      return;
    }
    if (!this.pendingBody) {
      try {
        const saved = wx.getStorageSync(this.storageKey);
        if (saved && typeof saved === "object" && saved.intentId) {
          this.pendingBody = saved;
          this.setData({ ruleCode: saved.ruleCode, note: saved.note, submissionPending: true });
        }
      } catch (_) {
        this.setData({ message: "无法读取本地举报记录，请检查存储后重试。" });
        return;
      }
    }
    if (!this.pendingBody && (!this.data.ruleCode || !this.data.note.trim())) {
      this.setData({ message: "请选择举报原因并填写说明。" });
      return;
    }
    const token = session.token;
    const generation = session.generation;
    const current = () => {
      const now = loadSession();
      const valid = this.active && ownerOf(now) === owner && now.token === token && now.generation === generation;
      if (!valid && this.active) this.loadOwner();
      return valid;
    };
    const recovering = Boolean(this.pendingBody);
    if (!recovering) {
      const body = reportBody({
        topicId: this.data.topicId, postNumber: this.data.postNumber,
        ruleCode: this.data.ruleCode, note: this.data.note.trim(),
        intentId: `report-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`
      });
      try {
        wx.setStorageSync(this.storageKey, body);
      } catch (_) {
        this.setData({ message: "无法保存待确认记录，举报尚未发送。请检查存储后重试。" });
        return;
      }
      this.pendingBody = body;
    }
    this.setData({ submitting: true, submissionPending: true, message: "正在确认举报…" });
    let result;
    if (recovering) {
      result = await request(`/api/v1/me/submissions/report/${encodeURIComponent(this.pendingBody.intentId)}`, { method: "GET" });
      if (!current()) return;
      if (!result.ok || !result.body || (result.body.found !== true && result.body.found !== false)) {
        this.setData({ submitting: false, message: "暂时无法确认上次举报，请联网后重试。" });
        return;
      }
      if (result.body.found === false) result = null;
    }
    if (!result) result = await request("/api/v1/reports", { method: "POST", json: this.pendingBody });
    if (!current()) return;
    if (!result.ok) {
      if (!recovering && result.status >= 400 && result.status < 500 && result.status !== 409) {
        try { this.clearStored(this.pendingBody.intentId); this.pendingBody = null; } catch (_) { /* Keep the original request for safety. */ }
      }
      this.setData({ submitting: false, submissionPending: Boolean(this.pendingBody), ok: false,
        message: this.pendingBody ? "举报结果尚未确认，请保持内容并重试。" : (result.error && result.error.message) || "举报没有提交。" });
      return;
    }
    if (!result.body || !result.body.reportId) {
      this.setData({ submitting: false, message: "举报结果无法识别，请稍后重试。" });
      return;
    }
    try { this.clearStored(this.pendingBody.intentId); } catch (_) { /* A later query safely confirms receipt again. */ }
    this.pendingBody = null;
    this.setData({ submitting: false, submissionPending: false, ok: true, message: `已受理 ${result.body.reportId}。风评没有因此变化。` });
  }
});
