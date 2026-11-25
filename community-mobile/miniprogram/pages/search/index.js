const { demo } = require("../../utils/logic");
const { request } = require("../../utils/net");
const { searchView } = require("../../utils/read_model");

function fixtureMode() {
  const app = getApp();
  return Boolean(app && app.globalData && app.globalData.useFixture);
}

Page({
  data: { items: [], query: "", state: "empty", message: "请输入要查找的内容。" },
  onLoad() {
    if (fixtureMode()) this.setData(searchView(demo.searchShulun, demo.searchShulun.query));
  },
  edit(event) {
    this.setData({ query: event.detail.value });
  },
  async submit() {
    const query = this.data.query;
    if (fixtureMode()) {
      this.setData(searchView(query === demo.searchShulun.query ? demo.searchShulun : { items: [] }, query));
      return;
    }
    if (!String(query || "").trim()) {
      this.setData(searchView(null, ""));
      return;
    }
    const result = await request("/api/v1/search?q=" + encodeURIComponent(query));
    this.setData(result.ok ? searchView(result.body, query) : searchView(null, query, (result.error && result.error.message) || "搜索暂时不能使用。"));
  },
  open(event) {
    const kind = event.currentTarget.dataset.kind;
    const id = event.currentTarget.dataset.id;
    if (kind === "problem") wx.navigateTo({ url: `/pages/problems/detail/index?uid=${id}` });
    if (kind === "discussion") wx.navigateTo({ url: `/pages/discussion/detail/index?topicId=${id}&postNumber=1` });
    if (kind === "news") wx.navigateTo({ url: `/pages/news/detail/index?slug=${id}` });
  }
});
