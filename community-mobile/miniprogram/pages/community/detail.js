const { demo } = require("../../utils/logic");

Page({
  data: { name: "", empty: false },
  onLoad(query) {
    if (query.slug === "empty-seminar") {
      this.setData({ name: demo.emptyCommunity.name, empty: true });
      return;
    }
    this.slug = query.slug || "number-theory";
    this.setData({ name: "数论", empty: false });
  },
  back() {
    wx.navigateBack({ delta: 1 });
  },
  compose() {
    wx.navigateTo({ url: `/pages/composer/index?mode=proof&communityId=${this.slug}` });
  }
});
