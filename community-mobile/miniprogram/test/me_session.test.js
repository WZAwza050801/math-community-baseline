const assert = require("node:assert/strict");
const test = require("node:test");

function mount(respond) {
  let definition;
  let stored = { token: "session-a", generation: 1, user: { forumUserId: "a", handle: "alice", emailVerified: true }, drafts: {} };
  const requests = [];
  global.Page = (page) => { definition = page; };
  global.getApp = () => ({ globalData: { apiBase: "http://127.0.0.1:8000" } });
  global.wx = {
    getStorageSync() { return JSON.stringify(stored); },
    setStorageSync(key, value) { stored = JSON.parse(value); },
    request(options) {
      requests.push(options);
      Promise.resolve(respond(options)).then((data) => options.success({ statusCode: 200, data }));
    }
  };
  const path = require.resolve("../pages/me/index");
  delete require.cache[path];
  require(path);
  const page = Object.assign({}, definition, {
    data: { ...definition.data },
    setData(next) { Object.assign(this.data, next); }
  });
  return { page, requests, get stored() { return stored; }, set stored(value) { stored = value; } };
}

function sessionB() {
  return { token: "session-b", generation: 2, user: { forumUserId: "b", handle: "bob", emailVerified: true }, drafts: { proof: { title: "B draft" } } };
}

test("a delayed private response cannot replace the newer account page", async () => {
  let finishA;
  const mounted = mount((options) => {
    if (options.header.Authorization === "Bearer session-a") {
      return new Promise((resolve) => { finishA = resolve; });
    }
    if (options.url.endsWith("/me/posts")) return { topics: [{ title: "B topic" }], replies: [] };
    if (options.url.endsWith("/me/reputation")) return { entries: [{ reason: "B private", reviewReason: "B review", restrictionKind: "posting", restrictionActive: true, expiresAt: "2099-01-01T00:00:00Z" }], netPoints: 10 };
    if (options.url.endsWith("/me/notifications")) return { items: [] };
    if (options.url.endsWith("/me")) return { nickname: "Bob", researchAreas: [] };
    return { nickname: "Bob", publicTrustLevel: "normal" };
  });
  const first = mounted.page.refresh();
  mounted.stored = sessionB();
  const second = mounted.page.refresh();
  await second;
  finishA({ topics: [{ title: "A secret" }], replies: [] });
  await first;
  assert.equal(mounted.page.data.handle, "bob");
  assert.equal(mounted.page.data.topics[0].title, "B topic");
  assert.equal(mounted.page.data.entries[0].reason, "B private");
  assert.equal(mounted.page.data.entries[0].reviewReason, "B review");
  assert.equal(mounted.page.data.entries[0].restrictionActive, true);
  assert.equal(mounted.page.data.entries[0].expiresAt, "2099-01-01T00:00:00Z");
  assert.equal(mounted.requests.filter((r) => r.header.Authorization === "Bearer session-a").length, 1);
});

test("a delayed logout cannot erase the next account session", async () => {
  let finishLogout;
  const mounted = mount(() => new Promise((resolve) => { finishLogout = resolve; }));
  const logout = mounted.page.logout();
  mounted.stored = sessionB();
  finishLogout({ accountClosed: false });
  await logout;
  assert.equal(mounted.stored.token, "session-b");
  assert.equal(mounted.stored.drafts.proof.title, "B draft");
});

test("a delayed closure cannot erase the next account session", async () => {
  let finishClosure;
  const mounted = mount(() => new Promise((resolve) => { finishClosure = resolve; }));
  const closure = mounted.page.closeAccount();
  mounted.stored = sessionB();
  finishClosure({ closureId: "closure-a" });
  await closure;
  assert.equal(mounted.stored.token, "session-b");
  assert.equal(mounted.stored.drafts.proof.title, "B draft");
});
