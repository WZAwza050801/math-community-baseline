const { demo } = require("../../utils/logic");
const { request } = require("../../utils/net");
const { searchView } = require("../../utils/read_model");
const { readLifecycle } = require("../../utils/read_lifecycle");

function fixtureMode() {
  const app = getApp();
  return Boolean(app && app.globalData && app.globalData.useFixture);
}

function newsSlug(item) {
  if (typeof item.slug === "string" && item.slug && item.slug !== "." && item.slug !== ".." && !/[\/?#]/.test(item.slug)) return item.slug;
  const match = typeof item.publicUrl === "string" && /\/news\/([^/?#]+)$/.exec(item.publicUrl);
  if (!match) return "";
  try {
    const slug = decodeURIComponent(match[1]);
    return slug && slug !== "." && slug !== ".." && !/[\/?#]/.test(slug) ? slug : "";
  } catch (_) { return ""; }
}

const scopes = ["all", "problem", "news", "discussion"];
function searchPath(query, scope, cursor) {
  let path = "/api/v1/search?q=" + encodeURIComponent(query);
  if (scope !== "all") path += "&scope=" + encodeURIComponent(scope);
  if (cursor) path += "&cursor=" + encodeURIComponent(cursor);
  return path;
}
function validResponse(body, query, scope) {
  return body && Array.isArray(body.items) &&
    (body.query === undefined || body.query === query) &&
    (body.scope === undefined ? scope === "all" : body.scope === scope) &&
    (scope === "all" || body.items.every(item => item && item.kind === scope));
}

Page({
  data: { items: [], query: "", scope: "all", nextCursor: null, state: "empty", message: "请输入要查找的内容。" },
  ...readLifecycle(
    { items: [], nextCursor: null, state: "loading", message: "正在搜索…" },
    { items: [], nextCursor: null, state: "error", message: "数据来源已变化，请重新搜索。" }
  ),
  onLoad() {
    this.initRead();
    this.hasSearched = false;
    if (fixtureMode()) {
      this.hasSearched = true;
      this.setData(searchView(demo.searchShulun, demo.searchShulun.query));
    }
  },
  reload() {
    if (this.hasSearched) return this.submit();
  },
  edit(event) {
    this.readEpoch++;
    this.hasSearched = false;
    this.setData({ query: event.detail.value, items: [], nextCursor: null, state: "empty", message: "输入已变化，请重新搜索。", readLoading: false });
  },
  setScope(event) {
    const scope = event.currentTarget.dataset.scope;
    if (!this.readVisible || !scopes.includes(scope) || scope === this.data.scope) return;
    this.readEpoch++;
    this.setData({ scope, items: [], nextCursor: null, readLoading: false });
    if (this.hasSearched) return this.submit();
  },
  async submit() {
    const query = String(this.data.query || "").trim();
    const scope = this.data.scope;
    if (!query) {
      this.readEpoch++;
      this.hasSearched = false;
      this.setData({ ...searchView(null, ""), readLoading: false });
      return;
    }
    this.hasSearched = true;
    const ticket = this.beginRead();
    if (fixtureMode()) {
      const fixture = query === demo.searchShulun.query ? demo.searchShulun.items : [];
      this.setData({ ...searchView({ items: fixture.filter(item => scope === "all" || item.kind === scope) }, query), readLoading: false });
      return;
    }
    const result = await request(searchPath(query, scope));
    if (!this.acceptRead(ticket)) return;
    this.setData({ ...(result.ok && validResponse(result.body, query, scope) ? searchView(result.body, query) : searchView(null, query, (result.error && result.error.message) || "搜索暂时不能使用。")), readLoading: false });
  },
  async loadMore() {
    const cursor = this.data.nextCursor;
    const query = String(this.data.query || "").trim();
    const scope = this.data.scope;
    if (!cursor || !query || this.data.readLoading || !this.hasSearched || fixtureMode()) return;
    const previous = this.data.items;
    const ticket = this.beginRead();
    this.setData({ items: previous, nextCursor: cursor, state: "loadingMore", message: "正在加载…" });
    const result = await request(searchPath(query, scope, cursor));
    if (!this.acceptRead(ticket)) return;
    if (!result.ok || !validResponse(result.body, query, scope)) {
      this.setData({ items: previous, nextCursor: cursor, state: "ok", message: (result.error && result.error.message) || "加载失败，请重试。", readLoading: false });
      return;
    }
    const incoming = Array.isArray(result.body.items) ? result.body.items : [];
    const seen = new Set(previous.map((item) => `${item.kind}:${item.id}`));
    const items = previous.slice();
    for (const item of incoming) {
      const key = `${item.kind}:${item.id}`;
      if (!seen.has(key)) { seen.add(key); items.push(item); }
    }
    const next = typeof result.body.nextCursor === "string" ? result.body.nextCursor : null;
    this.setData({ items, nextCursor: next === cursor ? null : next, state: items.length ? "ok" : "empty",
      message: next === cursor ? "分页状态已变化，请重新搜索。" : items.length ? "" : next ? "本页没有公开结果，可继续加载。" : "没有找到公开内容。", readLoading: false });
  },
  open(event) {
    const index = Number(event.currentTarget.dataset.index);
    const item = Number.isInteger(index) && index >= 0 ? this.data.items[index] : null;
    if (!item) return;
    if (item.kind === "problem" && typeof item.id === "string" && /^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$/.test(item.id)) {
      wx.navigateTo({ url: `/pages/problems/detail?uid=${encodeURIComponent(item.id)}` });
    } else if (item.kind === "discussion" && /^\d+$/.test(String(item.id))) {
      const id = Number(item.id);
      if (Number.isSafeInteger(id) && id > 0) wx.navigateTo({ url: `/pages/discussion/detail?topicId=${id}&postNumber=1` });
    } else if (item.kind === "news") {
      const slug = newsSlug(item);
      if (slug) wx.navigateTo({ url: `/pages/news/detail?slug=${encodeURIComponent(slug)}` });
    }
  }
});
