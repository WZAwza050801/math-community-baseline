const { demo } = require("../../utils/logic");
const { origin, request } = require("../../utils/net");
const { readLifecycle } = require("../../utils/read_lifecycle");

function fixtureMode() {
  const app = getApp();
  return Boolean(app && app.globalData && app.globalData.useFixture);
}

const blank = { groups: [], state: "loading", message: "" };
const changed = { groups: [], state: "error", message: "数据来源已变化，请刷新专题。" };
const validSlug = slug => typeof slug === "string" && /^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$/.test(slug);
function validGroups(groups) {
  return Array.isArray(groups) && groups.every(group => group && typeof group.name === "string" &&
    Array.isArray(group.communities) && group.communities.every(item => item &&
      typeof item.name === "string" && item.name.length > 0 && validSlug(item.slug)));
}

Page({
  data: { ...blank },
  ...readLifecycle(blank, changed),
  onLoad() {
    this.initRead();
    return this.reload();
  },
  async reload() {
    const ticket = this.beginRead();
    const result = ticket.fixture ? { ok: true, body: demo.communities } : await request("/api/v1/communities");
    if (!this.acceptRead(ticket)) return;
    if (!result.ok || !result.body || !validGroups(result.body.groups)) {
      this.setData({ groups: [], state: "error", message: (result.error && result.error.message) || "专题暂时不能读取。", readLoading: false });
      return;
    }
    const groups = result.body.groups.filter(group => group.communities.length);
    this.loadedServer = ticket.server;
    this.loadedFixture = ticket.fixture;
    this.setData({ groups, state: groups.length ? "ok" : "empty", message: "", readLoading: false });
  },
  open(event) {
    if (!this.readVisible || this.data.readLoading || this.data.state !== "ok") return;
    if (origin() !== this.loadedServer || fixtureMode() !== this.loadedFixture) {
      this.readEpoch++;
      this.setData({ ...changed, readLoading: false });
      return;
    }
    const slug = event.currentTarget.dataset.slug;
    if (!validSlug(slug) || !this.data.groups.some(group => group.communities.some(item => item.slug === slug))) return;
    wx.navigateTo({ url: `/pages/community/detail?slug=${encodeURIComponent(slug)}` });
  }
});
