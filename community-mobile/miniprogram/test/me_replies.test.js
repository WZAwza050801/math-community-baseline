const assert = require("node:assert/strict");
const test = require("node:test");

let definition;
let openedUrl = "";
global.Page = (page) => { definition = page; };
global.wx = {
  getStorageSync() { return ""; },
  setStorageSync() {},
  navigateTo(options) { openedUrl = options.url; }
};
const modulePath = require.resolve("../pages/me/index");
delete require.cache[modulePath];
require(modulePath);
const page = Object.assign({}, definition, {
  data: { ...definition.data },
  setData(next) { Object.assign(this.data, next); }
});

test("my reply opens its original topic and floor", () => {
  definition.openReply.call(page, {
    currentTarget: { dataset: { topic: "102", post: "3" } }
  });
  assert.equal(openedUrl, "/pages/discussion/detail?topicId=102&postNumber=3");
});

test("my reply rejects an invalid floor target", () => {
  openedUrl = "";
  definition.openReply.call(page, {
    currentTarget: { dataset: { topic: "invalid", post: "3" } }
  });
  assert.equal(openedUrl, "");
  assert.equal(page.data.message, "这条回复暂时无法定位，请刷新本人发布列表。");
});
