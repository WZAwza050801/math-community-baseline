const assert = require("node:assert/strict");
const test = require("node:test");

test("revising a returned topic saves its original body and version for the composer", () => {
  let definition;
  let stored = {
    token: "session-a",
    user: { forumUserId: "user-a", handle: "lin-an", emailVerified: true },
    generation: 1,
    drafts: {}
  };
  let openedUrl = "";
  global.Page = (page) => { definition = page; };
  global.wx = {
    getStorageSync(key) {
      return key === "community.session" ? JSON.stringify(stored) : "";
    },
    setStorageSync(key, value) {
      if (key === "community.session") stored = JSON.parse(value);
    },
    navigateTo(options) {
      openedUrl = options.url;
    }
  };
  const modulePath = require.resolve("../pages/me/index");
  delete require.cache[modulePath];
  require(modulePath);
  const page = Object.assign({}, definition, {
    data: {
      ...definition.data,
      topics: [{
        topicId: 117,
        title: "退回的证明",
        state: "needs_revision",
        version: 2,
        sourceMarkdown: "原证明正文和公式 $x^2+y^2$。"
      }]
    },
    setData(next) {
      Object.assign(this.data, next);
    }
  });

  definition.revise.call(page, { currentTarget: { dataset: { id: "117", version: "2" } } });

  assert.equal(openedUrl, "/pages/composer/index?mode=revise&topicId=117&expectedVersion=2");
  assert.deepEqual(stored.drafts.revise, {
    topicId: 117,
    expectedVersion: 2,
    sourceMarkdown: "原证明正文和公式 $x^2+y^2$。",
    submissionPending: false
  });
});
