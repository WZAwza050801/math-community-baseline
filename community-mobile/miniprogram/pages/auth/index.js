const { loginSession } = require("../../utils/client");
const { loadSession, saveSession, request } = require("../../utils/net");

Page({
  data: { email: "", password: "", message: "", next: "" },
  onLoad(query) {
    this.setData({ next: query.next || "" });
  },
  edit(event) {
    this.setData({ [event.currentTarget.dataset.field]: event.detail.value });
  },
  async submit() {
    const result = await request("/api/v1/auth/login", {
      method: "POST",
      json: { email: this.data.email, password: this.data.password }
    });
    if (!result.ok) {
      this.setData({ message: (result.error && result.error.message) || "登录没有完成。" });
      return;
    }
    saveSession(loginSession(loadSession(), result.body));
    if (this.data.next) {
      wx.redirectTo({ url: decodeURIComponent(this.data.next) });
      return;
    }
    wx.switchTab({ url: "/pages/me/index" });
  },
  goRegister() {
    wx.navigateTo({ url: "/pages/auth/register" });
  },
  goVerify() {
    wx.navigateTo({ url: "/pages/auth/verify" });
  },
  cancel() {
    wx.navigateBack({ delta: 1 });
  }
});
