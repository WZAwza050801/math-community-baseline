const { demo, findFloor } = require("../../utils/logic");
const { shareCard } = require("../../utils/client");
const { loadSession, origin, request } = require("../../utils/net");
const { discussionView } = require("../../utils/read_model");
const { readLifecycle } = require("../../utils/read_lifecycle");
const { contentLink } = require("../../utils/content_links");
const { publicAttachments } = require("../../utils/attachments");

function fixtureMode() {
  const app = getApp();
  return Boolean(app && app.globalData && app.globalData.useFixture);
}

function positiveId(value) {
  if (!/^\d+$/.test(String(value || ""))) return null;
  const number = Number(value);
  return Number.isSafeInteger(number) && number > 0 ? number : null;
}

Page({
  data: { ...discussionView(null), showNewsFallback: false, attachmentBusy: false, likeBusy: false, likeStatus: 'idle' },
  ...readLifecycle(
    (page) => {
      page.attachmentSequence = (page.attachmentSequence || 0) + 1;
      page.attachmentInFlight = false;
      page.likeStatusSequence = (page.likeStatusSequence || 0) + 1;
      return { title: "", topicKindLabel: "", posts: [], targetState: "loading", targetPostNumber: page.postNumber, problemUid: "", problemUids: [], message: "", notice: "", attachmentBusy: false, likeBusy: Boolean(page.likeInFlight), likeStatus: 'idle' };
    },
    { ...discussionView(null, "数据来源已变化，请重试。"), notice: "" }
  ),
  onLoad(query) {
    this.initRead();
    this.topicId = positiveId(query.topicId);
    this.postNumber = positiveId(query.postNumber);
    this.setData({ showNewsFallback: getCurrentPages().length === 1 });
    return this.reload();
  },
  onShareAppMessage() {
    const card = shareCard({ kind: "discussion", topicId: this.topicId, postNumber: this.postNumber });
    if (!card) return { title: "数学社区", path: "/pages/news/index" };
    const visible = this.data.targetState === "visible"
      && (this.data.posts || []).some((post) => Number(post.postNumber) === this.postNumber);
    return {
      title: visible && this.data.title ? `${this.data.title} · 第 ${this.postNumber} 楼` : "数学社区讨论",
      ...card
    };
  },
  goNews() {
    wx.switchTab({ url: "/pages/news/index" });
  },
  async reload() {
    const ticket = this.beginRead();
    const topicId = this.topicId;
    const postNumber = this.postNumber;
    if (!topicId || !postNumber) {
      this.setData({ ...discussionView(null, "讨论链接不完整，请从首页重新打开。"), readLoading: false });
      return;
    }
    if (fixtureMode()) {
      if (topicId !== 102) {
        this.setData({ title: "", posts: [], targetState: "missing", targetPostNumber: postNumber, message: "这个讨论已经撤下或不存在。", readLoading: false });
        return;
      }
      const floor = findFloor(topicId, postNumber);
      const view = discussionView({ ...demo.discussion102, targetPostNumber: postNumber, targetState: floor ? "visible" : "missing" });
      this.showDiscussion(view, ticket);
      return;
    }
    const result = await request(`/api/v1/discussions/${topicId}?postNumber=${postNumber}`);
    if (!this.acceptRead(ticket)) return;
    this.showDiscussion(discussionView(result.ok ? result.body : null, result.error && result.error.message), ticket);
  },
  showDiscussion(view, ticket) {
    let handle = '';
    try { const session = loadSession(); handle = session.token && session.user && session.user.handle || ''; } catch (_) {}
    const posts = (view.posts || []).map((post) => ({ ...post, canCorrect: Boolean(handle && post.author &&
      post.author.handle === handle && Number.isSafeInteger(post.version) && post.version > 0) }));
    this.setData({ ...view, posts, readLoading: false }, () => {
      if (this.acceptRead(ticket) && view.targetState === "visible" &&
          view.posts.some((post) => Number(post.postNumber) === this.postNumber) &&
          typeof wx.pageScrollTo === "function") {
        wx.pageScrollTo({ selector: `#post-${this.postNumber}`, duration: 0 });
      }
    });
    void this.refreshMyLikes();
  },
  async refreshMyLikes() {
    const sequence = this.likeStatusSequence = (this.likeStatusSequence || 0) + 1;
    const epoch = this.readEpoch;
    const server = origin();
    const clear = () => (this.data.posts || []).map(({ myLiked, ...post }) => post);
    this.setData({ posts: clear(), likeStatus: 'idle' });
    if (!this.readVisible || this.data.readLoading || fixtureMode() || !this.topicId || !(this.data.posts || []).length) return;
    if (this.likeInFlight) { this.setData({ likeStatus: 'unavailable' }); return; }
    let session;
    try { session = loadSession(); } catch (_) { this.setData({ likeStatus: 'unavailable' }); return; }
    if (!session?.token || !session.user?.forumUserId) return;
    const current = () => {
      try {
        if (!this.readVisible || this.readEpoch !== epoch || this.likeStatusSequence !== sequence || origin() !== server) return false;
        const next = loadSession();
        return next?.token === session.token && next.generation === session.generation && next.user?.forumUserId === session.user.forumUserId;
      } catch (_) { return false; }
    };
    this.setData({ likeStatus: 'loading' });
    try {
      const result = await request(`/api/v1/me/discussions/${this.topicId}/likes`);
      if (!current()) {
        if (this.readVisible && this.readEpoch === epoch && this.likeStatusSequence === sequence) this.setData({ likeStatus: 'unavailable' });
        return;
      }
      const ids = result.body?.likedPostNumbers;
      if (!result.ok || result.body?.topicId !== this.topicId || !Array.isArray(ids) ||
          ids.some(id => !Number.isSafeInteger(id) || id < 1) || new Set(ids).size !== ids.length) {
        this.setData({ likeStatus: 'unavailable' });
        return;
      }
      const liked = new Set(ids);
      this.setData({ posts: (this.data.posts || []).map(post => ({ ...post, myLiked: liked.has(Number(post.postNumber)) })), likeStatus: 'ready' });
    } catch (_) { if (current()) this.setData({ likeStatus: 'unavailable' }); }
  },
  openProblem(event) {
    const uid = event.currentTarget.dataset.uid;
    const visible = this.data.targetState === "visible" &&
      (this.data.posts || []).some((post) => Number(post.postNumber) === this.postNumber);
    if (!visible || !(this.data.problemUids || []).includes(uid)) return;
    wx.navigateTo({ url: `/pages/problems/detail?uid=${encodeURIComponent(uid)}&topicId=${this.topicId}&postNumber=${this.postNumber}` });
  },
  openAuthor(event) {
    if (!this.readVisible || this.data.readLoading || this.data.targetState !== "visible") return;
    const number = positiveId(event.currentTarget.dataset.number);
    const post = (this.data.posts || []).find((item) => Number(item.postNumber) === number);
    const handle = post && post.author && post.author.handle;
    if (typeof handle !== "string" || !/^[a-z0-9-]{3,32}$/.test(handle)) return;
    wx.navigateTo({ url: `/pages/user/index?handle=${encodeURIComponent(handle)}` });
  },
  question(event) {
    const number = event.currentTarget.dataset.number;
    const excerpt = encodeURIComponent(event.currentTarget.dataset.excerpt || "");
    wx.navigateTo({
      url: `/pages/composer/index?mode=question&topicId=${this.topicId}&postNumber=${number}&excerpt=${excerpt}`
    });
  },
  correctFloor(event) {
    if (!this.readVisible || this.data.readLoading || this.data.targetState !== 'visible') return;
    const number = positiveId(event.currentTarget.dataset.number);
    const post = (this.data.posts || []).find((item) => Number(item.postNumber) === number);
    let session;
    try { session = loadSession(); } catch (_) { return; }
    if (!session.user || !session.token || !post || !post.author || post.author.handle !== session.user.handle ||
        !Number.isSafeInteger(post.version) || post.version < 1) return;
    wx.navigateTo({ url: `/pages/correction/index?topicId=${this.topicId}&postNumber=${number}` });
  },
  openQuote(event) {
    if (!this.readVisible || this.data.readLoading) return;
    const number = positiveId(event.currentTarget.dataset.number);
    const post = (this.data.posts || []).find((item) => Number(item.postNumber) === number);
    const quote = post && post.quoteRef;
    if (!quote || quote.state !== 'visible' || !positiveId(quote.topicId) || !positiveId(quote.postNumber)) return;
    wx.navigateTo({ url: `/pages/discussion/detail?topicId=${quote.topicId}&postNumber=${quote.postNumber}` });
  },
  copyFloorSource(event) {
    if (!this.readVisible || this.data.readLoading) return;
    const number = positiveId(event.currentTarget.dataset.number);
    const post = (this.data.posts || []).find((item) => Number(item.postNumber) === number);
    if (!post || typeof post.sourceMarkdown !== 'string') return;
    wx.setClipboardData({ data: post.sourceMarkdown });
  },
  async openAttachment(event) {
    if (!this.readVisible || this.data.readLoading || this.attachmentInFlight) return;
    const number = positiveId(event.currentTarget.dataset.number);
    const id = event.currentTarget.dataset.id;
    const post = (this.data.posts || []).find((item) => Number(item.postNumber) === number);
    const attachment = post && publicAttachments(post.attachments).find((item) => item.id === id);
    if (!attachment) return;
    if (fixtureMode()) {
      this.setData({ notice: '离线演示不含附件文件，请连接网站后查看。' });
      return;
    }
    const operation = ++this.attachmentSequence;
    const epoch = this.readEpoch;
    const server = origin();
    const current = () => this.readVisible && this.readEpoch === epoch &&
      this.attachmentSequence === operation && origin() === server && !fixtureMode();
    this.attachmentInFlight = true;
    this.setData({ attachmentBusy: true, notice: '正在核对附件…' });
    try {
      const result = await request(`/api/v1/discussions/${this.topicId}?postNumber=${number}`);
      if (!current()) return;
      const fresh = result.ok && result.body;
      if (!fresh || !fresh.topic || Number(fresh.topic.id) !== this.topicId || fresh.targetState !== 'visible' ||
          Number(fresh.targetPostNumber) !== number || !Array.isArray(fresh.posts)) {
        this.setData({ notice: '附件不可用或无法核对，请刷新后重试。' });
        return;
      }
      const currentPost = fresh.posts.find((item) => Number(item.topicId) === this.topicId && Number(item.postNumber) === number);
      const currentAttachment = currentPost && publicAttachments(currentPost.attachments)
        .find((item) => item.id === id && item.mediaType === attachment.mediaType);
      if (!currentAttachment) {
        this.setData({ notice: '附件已撤下或不可用，请刷新后重试。' });
        return;
      }
      const downloaded = await new Promise((resolve, reject) => wx.downloadFile({
        url: `${server.replace(/\/+$/, '')}${currentAttachment.contentPath}`,
        timeout: 15000, success: resolve, fail: reject
      }));
      if (!current()) return;
      if (!downloaded || downloaded.statusCode !== 200 || typeof downloaded.tempFilePath !== 'string' || !downloaded.tempFilePath) {
        this.setData({ notice: '附件已撤下或下载失败，请刷新后重试。' });
        return;
      }
      const fail = () => { if (current()) this.setData({ notice: '附件暂时无法打开，请返回后重试。' }); };
      this.setData({ notice: '' });
      if (currentAttachment.mediaType === 'image/png') {
        wx.previewImage({ urls: [downloaded.tempFilePath], showmenu: false, fail });
      } else {
        wx.openDocument({ filePath: downloaded.tempFilePath, fileType: 'pdf', showMenu: false, fail });
      }
    } catch (_) {
      if (current()) this.setData({ notice: '附件下载或预览失败，请检查网络后重试。' });
    } finally {
      if (this.attachmentSequence === operation) {
        this.attachmentInFlight = false;
        if (current()) this.setData({ attachmentBusy: false });
        else if (this.readVisible && this.readEpoch === epoch && (origin() !== server || fixtureMode())) {
          this.setData({ ...discussionView(null, '数据来源已变化，请重试。'), attachmentBusy: false, notice: '' });
        }
      }
    }
  },
  openContentLink(event) {
    if (!this.readVisible || this.data.readLoading) return;
    const number = positiveId(event.currentTarget.dataset.number);
    const blockIndex = Number(event.currentTarget.dataset.block);
    const linkIndex = Number(event.currentTarget.dataset.link);
    if (!Number.isInteger(blockIndex) || !Number.isInteger(linkIndex) || blockIndex < 0 || linkIndex < 0) return;
    const post = (this.data.posts || []).find((item) => Number(item.postNumber) === number);
    const block = post && (post.contentBlocks || [])[blockIndex];
    const item = block && (block.links || [])[linkIndex];
    const target = item && contentLink(item.href);
    if (!target) return;
    const epoch = this.readEpoch;
    if (target.kind === 'copy') {
      wx.setClipboardData({ data: target.href, fail: () => {
        if (this.readVisible && this.readEpoch === epoch) this.setData({ notice: '复制链接失败，请重试。' });
      } });
      return;
    }
    let url;
    if (target.kind === 'problem') url = `/pages/problems/detail?uid=${target.id}&topicId=${this.topicId}&postNumber=${number}`;
    if (target.kind === 'source') url = `/pages/source/index?id=${target.id}&topicId=${this.topicId}&postNumber=${number}`;
    if (target.kind === 'news') url = `/pages/news/detail?slug=${target.id}`;
    if (target.kind === 'discussion') url = `/pages/discussion/detail?topicId=${target.topicId}&postNumber=${target.postNumber}`;
    if (url) wx.navigateTo({ url, fail: () => {
      if (this.readVisible && this.readEpoch === epoch) this.setData({ notice: '链接暂时无法打开，请返回后重试。' });
    } });
  },
  report(event) {
    wx.navigateTo({
      url: `/pages/report/index?topicId=${this.topicId}&postNumber=${event.currentTarget.dataset.number}`
    });
  },
  async likeFloor(event) {
    if (!this.readVisible || this.data.readLoading || this.likeInFlight) return;
    const postNumber = positiveId(event.currentTarget.dataset.number);
    const action = String(event.currentTarget.dataset.desired);
    if (!postNumber || !['0', '1'].includes(action) || !(this.data.posts || []).some(post => Number(post.postNumber) === postNumber)) return;
    const desired = action === '1';
    const epoch = this.readEpoch;
    let session;
    try { session = loadSession(); } catch (_) {
      this.setData({ notice: '本机登录状态暂时无法读取，请重试。' });
      return;
    }
    if (!session || !session.user || !session.token) {
      wx.navigateTo({ url: "/pages/auth/index" });
      return;
    }
    const server = origin();
    const operation = this.likeSequence = (this.likeSequence || 0) + 1;
    this.likeStatusSequence = (this.likeStatusSequence || 0) + 1;
    let refreshStatus = false;
    const current = () => {
      try {
        if (!this.readVisible || epoch !== this.readEpoch || this.likeSequence !== operation || origin() !== server) return false;
        const next = loadSession();
        return next && next.token === session.token && next.generation === session.generation &&
          next.user?.forumUserId === session.user.forumUserId;
      } catch (_) { return false; }
    };
    this.likeInFlight = true;
    this.setData({ likeBusy: true, likeStatus: 'loading', notice: '' });
    try {
      const result = await request(`/api/v1/discussions/${this.topicId}/posts/${postNumber}/like`, {
        method: "POST", json: { desired }
      });
      if (!current()) return;
      if (!result.ok) {
        this.setData({ likeStatus: 'unavailable', notice: result.status === 0 || result.status >= 500
          ? '操作结果未确认，请重试相同操作。'
          : (result.error && result.error.message) || '操作未完成，请重试。' });
        return;
      }
      if (result.body?.liked !== desired || !Number.isSafeInteger(result.body?.likeCount) || result.body.likeCount < 0) {
        this.setData({ likeStatus: 'unavailable', notice: '操作结果无法核对，请重试相同操作。' });
        return;
      }
      const posts = (this.data.posts || []).map((post) => Number(post.postNumber) === postNumber
        ? { ...post, likeCount: result.body.likeCount } : post);
      this.setData({ posts, notice: `${desired ? '已赞同' : '已取消赞同'}第 ${postNumber} 楼，当前赞同 ${result.body.likeCount}。` });
      refreshStatus = true;
    } catch (_) {
      if (current()) this.setData({ likeStatus: 'unavailable', notice: '操作结果未确认，请重试相同操作。' });
    } finally {
      if (this.likeSequence === operation) {
        this.likeInFlight = false;
        if (this.readVisible) {
          this.setData({ likeBusy: false });
          if (refreshStatus && current()) void this.refreshMyLikes();
        }
      }
    }
  },
  async blockAuthor(event) {
    const handle = event.currentTarget.dataset.handle;
    const epoch = this.readEpoch;
    if (!loadSession().user) {
      wx.navigateTo({ url: "/pages/auth/index" });
      return;
    }
    const result = await request(`/api/v1/me/blocks/${handle}`, { method: "PUT" });
    if (!this.readVisible || epoch !== this.readEpoch) return;
    this.setData({
      notice: result.ok
        ? `已屏蔽 ${handle}。公开讨论仍可阅读，对方风评没有变化。`
        : ((result.error && result.error.message) || "没有屏蔽。")
    });
  }
});
