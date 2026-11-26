const { reportBody, accountClosurePending } = require("../../utils/client");
const { loadSession, origin, request } = require("../../utils/net");

function ownerOf(session) {
  return session.user && session.user.forumUserId ? String(session.user.forumUserId) : null;
}

function validSaved(saved, topicId, postNumber) {
  return saved && typeof saved === "object" && !Array.isArray(saved) &&
    typeof saved.intentId === "string" && saved.intentId.length > 0 &&
    ["abuse", "spam", "unverified-batch"].includes(saved.ruleCode) &&
    typeof saved.note === "string" && saved.note.trim().length > 0 &&
    saved.topicId === Number(topicId) && saved.postNumber === Number(postNumber);
}

function readStored(key) {
  const value = wx.getStorageSync(key);
  if (value === "" || value === null || value === undefined) {
    const info = typeof wx.getStorageInfoSync === "function" ? wx.getStorageInfoSync() : { keys: [] };
    return { value, present: info.keys.includes(key) };
  }
  return { value, present: true };
}

Page({
  data: {
    topicId: "", postNumber: "", ruleCode: "", note: "", message: "", ok: false,
    submitting: false, submissionPending: false, storageCorrupt: false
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
    const server = origin();
    if (owner === this.owner && session.token === this.ownerToken &&
        session.generation === this.ownerGeneration && server === this.ownerServer && this.ownerLoaded) return;
    this.owner = owner;
    this.ownerToken = session.token;
    this.ownerGeneration = session.generation;
    this.ownerServer = server;
    this.ownerLoaded = true;
    this.storageKey = owner && `community.report.pending.${encodeURIComponent(server)}.${encodeURIComponent(owner)}.${encodeURIComponent(this.data.topicId)}.${encodeURIComponent(this.data.postNumber)}`;
    let saved;
    let present = false;
    try {
      if (this.storageKey) {
        const stored = readStored(this.storageKey);
        saved = stored.value;
        present = stored.present;
      }
      this.storageError = false;
    } catch (_) {
      this.storageError = true;
    }
    const corrupt = present && !validSaved(saved, this.data.topicId, this.data.postNumber);
    this.pendingBody = validSaved(saved, this.data.topicId, this.data.postNumber) ? saved : null;
    this.setData({
      ruleCode: this.pendingBody ? this.pendingBody.ruleCode : "",
      note: this.pendingBody ? this.pendingBody.note : "",
      submissionPending: Boolean(this.pendingBody), storageCorrupt: corrupt, submitting: false, ok: false,
      message: this.storageError ? "无法读取本地举报记录，请检查存储后重试。"
        : corrupt ? "本机举报记录已损坏，无法确认上次结果。"
        : this.pendingBody ? "上次举报结果未确认，继续前将先查询。" : ""
    });
  },
  choose(event) {
    if (!this.data.submitting && !this.data.submissionPending && !this.data.storageCorrupt && !this.data.ok) {
      this.setData({ ruleCode: event.currentTarget.dataset.code });
    }
  },
  edit(event) {
    if (!this.data.submitting && !this.data.submissionPending && !this.data.storageCorrupt && !this.data.ok) {
      this.setData({ note: event.detail.value });
    }
  },
  clearStored(intentId) {
    const saved = wx.getStorageSync(this.storageKey);
    if (saved && saved.intentId === intentId) wx.removeStorageSync(this.storageKey);
  },
  discard() {
    if (this.data.submitting || (!this.data.submissionPending && !this.data.storageCorrupt)) return;
    const session = loadSession();
    if (!this.active || !this.owner || ownerOf(session) !== this.owner ||
        session.token !== this.ownerToken || session.generation !== this.ownerGeneration) {
      this.loadOwner();
      return;
    }
    const key = this.storageKey;
    const server = origin();
    let snapshot;
    try { snapshot = JSON.stringify(wx.getStorageSync(key)); }
    catch (_) { this.setData({ message: "无法读取本地举报记录，请稍后重试。" }); return; }
    wx.showModal({
      title: "清除本机举报记录？",
      content: "这不会撤回可能已受理的举报。清除后无法继续确认原结果，再次提交可能产生重复举报。",
      confirmText: "清除记录",
      success: (answer) => {
        if (!answer.confirm || !this.active) return;
        const now = loadSession();
        if (ownerOf(now) !== this.owner || now.token !== session.token ||
            now.generation !== session.generation || origin() !== server || this.storageKey !== key) {
          this.loadOwner();
          return;
        }
        try {
          if (JSON.stringify(wx.getStorageSync(key)) !== snapshot) {
            this.ownerLoaded = false;
            this.loadOwner();
            this.setData({ message: "记录已变化，请重新确认。" });
            return;
          }
          wx.removeStorageSync(key);
          this.pendingBody = null;
          this.setData({ ruleCode: "", note: "", submissionPending: false, storageCorrupt: false,
            ok: false, message: "本机记录已清除。请确认原举报情况后再提交。" });
        } catch (_) { this.setData({ message: "本机记录未能清除，请检查存储后重试。" }); }
      }
    });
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
    if (accountClosurePending(origin(), owner)) {
      this.setData({ message: "账号注销处理中或已注销，请确认账号状态后再操作。" });
      return;
    }
    if (this.storageError || this.data.storageCorrupt) {
      this.setData({ message: "无法读取本地举报记录，请检查存储后重试。" });
      return;
    }
    if (!this.pendingBody) {
      try {
        const stored = readStored(this.storageKey);
        const saved = stored.value;
        if (stored.present && !validSaved(saved, this.data.topicId, this.data.postNumber)) {
          this.setData({ storageCorrupt: true, message: "本机举报记录已损坏，无法确认上次结果。" });
          return;
        }
        if (validSaved(saved, this.data.topicId, this.data.postNumber)) {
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
    const server = origin();
    const current = () => {
      const now = loadSession();
      const valid = this.active && ownerOf(now) === owner && now.token === token && now.generation === generation && origin() === server;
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
    if (!result && accountClosurePending(server, owner)) {
      this.setData({ submitting: false, message: "账号注销处理中或已注销，请确认账号状态后再操作。" });
      return;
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
