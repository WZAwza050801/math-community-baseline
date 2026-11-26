const assert = require("node:assert/strict");
const test = require("node:test");

function mount(draft = {}, handler = () => {}) {
  let definition;
  let stored = { token: "token-a", server: "http://127.0.0.1:8000", generation: 1,
    user: { forumUserId: "a", emailVerified: true }, drafts: { news: draft } };
  let server = "http://127.0.0.1:8000";
  const requests = [];
  global.Page = (value) => { definition = value; };
  global.getApp = () => ({ globalData: { apiBase: server } });
  global.wx = {
    getStorageSync: () => JSON.stringify(stored),
    setStorageSync: (_, value) => { stored = JSON.parse(value); },
    request: (options) => { requests.push(options); handler(options); },
    navigateTo: () => {}
  };
  const modulePath = require.resolve("../pages/news/submit");
  delete require.cache[modulePath];
  require(modulePath);
  function page() {
    const value = Object.assign({}, definition, {
      data: { ...definition.data }, setData(next) { Object.assign(this.data, next); }
    });
    value.onLoad();
    return value;
  }
  return { page, requests, get stored() { return stored; }, set stored(value) { stored = value; }, set server(value) { server = value; } };
}

const edit = (page, field, value) => page.edit({ currentTarget: { dataset: { field } }, detail: { value } });
const ok = (request, body) => request.success({ statusCode: 200, data: body });

test("a lost response is checked after reopening without creating a second submission", async () => {
  const m = mount();
  const page = m.page();
  edit(page, "title", "合成投稿");
  edit(page, "body", "合成正文");
  const first = page.submit();
  await page.submit();
  assert.equal(m.requests.length, 1);
  const intent = m.requests[0].data.intentId;
  m.requests[0].fail({ errMsg: "response lost" });
  await first;
  assert.equal(m.stored.drafts.news.submissionPending, true);
  edit(page, "body", "不应覆盖待确认正文");
  assert.equal(page.data.body, "合成正文");
  const reopened = m.page();
  const recovery = reopened.submit();
  assert.match(m.requests[1].url, new RegExp(`/api/v1/me/submissions/news/${intent}$`));
  ok(m.requests[1], { found: true, kind: "news", newsId: "news-123" });
  await recovery;
  assert.equal(m.requests.length, 2);
  assert.equal(reopened.data.ok, true);
  assert.match(reopened.data.message, /news-123/);
  assert.deepEqual(m.stored.drafts.news, {});
  await reopened.submit();
  assert.equal(m.requests.length, 2);
});

test("an absent status replays exactly the original content and request id", async () => {
  const draft = { title: "投稿", summary: "", body: "正文", sourceName: "来源", sourceUrl: "https://example.test/a",
    intentId: "news-recovery-123", submissionPending: true };
  const m = mount(draft);
  const page = m.page();
  const pending = page.submit();
  ok(m.requests[0], { found: false });
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(m.requests[1].data.intentId, draft.intentId);
  assert.equal(m.requests[1].data.body, draft.body);
  ok(m.requests[1], { newsId: "news-124" });
  await pending;
  assert.equal(page.data.ok, true);
});

test("changed account or service cannot receive the old draft or a delayed response", async () => {
  for (const changed of ["account", "server"]) {
    const m = mount();
    const page = m.page();
    edit(page, "body", "A 私人正文");
    const pending = page.submit();
    if (changed === "account") m.stored = { token: "token-b", server: "http://127.0.0.1:8000",
      generation: 2, user: { forumUserId: "b", emailVerified: true }, drafts: {} };
    else m.server = "http://127.0.0.1:8001";
    page.onShow();
    ok(m.requests[0], { newsId: "old-news" });
    await pending;
    assert.equal(page.data.ok, false);
    assert.equal(page.data.body, "");
    assert.notEqual(m.stored.drafts.news?.body, "A 私人正文");
  }
});

test("unrecognized successful responses remain pending instead of claiming success", async () => {
  const m = mount();
  const page = m.page();
  edit(page, "body", "正文");
  const pending = page.submit();
  ok(m.requests[0], {});
  await pending;
  assert.equal(page.data.ok, false);
  assert.equal(m.stored.drafts.news.submissionPending, true);
});

test("an older server or a failed status check never replays an unknown submission", async () => {
  const m = mount({ title: "投稿", body: "正文", intentId: "news-old-server-71", submissionPending: true });
  const page = m.page();
  const pending = page.submit();
  m.requests[0].success({ statusCode: 422, data: { error: { message: "不支持" } } });
  await pending;
  assert.equal(m.requests.length, 1);
  assert.equal(page.data.submissionPending, true);
  assert.equal(page.data.body, "正文");
});

test("expired login preserves the pending submission for same-account reauthentication", async () => {
  const draft = { title: "投稿", body: "未确认正文", intentId: "news-expired-71", submissionPending: true };
  const m = mount(draft);
  const page = m.page();
  const pending = page.submit();
  m.requests[0].success({ statusCode: 401, data: {} });
  await pending;
  assert.equal(page.data.signedIn, false);
  assert.equal(m.stored.token, null);
  assert.equal(m.stored.suspendedDrafts[0].drafts.news.body, "未确认正文");
  assert.equal(m.stored.suspendedDrafts[0].drafts.news.submissionPending, true);
  assert.match(page.data.message, /登录已失效/);
});

test("local storage failure prevents a request without losing the visible text", async () => {
  const m = mount();
  const page = m.page();
  edit(page, "body", "仍可复制的正文");
  global.wx.setStorageSync = () => { throw new Error("storage full"); };
  await page.submit();
  assert.equal(m.requests.length, 0);
  assert.equal(page.data.body, "仍可复制的正文");
  assert.match(page.data.message, /尚未发送/);
});

test("a definite validation error allows correction and a new intent after success", async () => {
  const m = mount();
  const page = m.page();
  edit(page, "body", "正文");
  const first = page.submit();
  const firstId = m.requests[0].data.intentId;
  m.requests[0].success({ statusCode: 422, data: { error: { message: "缺少标题" } } });
  await first;
  assert.equal(page.data.submissionPending, false);
  edit(page, "title", "补上标题");
  const second = page.submit();
  assert.equal(m.requests[1].data.title, "补上标题");
  ok(m.requests[1], { newsId: "news-125" });
  await second;
  assert.equal(page.data.ok, true);
  edit(page, "title", "新的投稿");
  const third = page.submit();
  assert.notEqual(m.requests[2].data.intentId, firstId);
  ok(m.requests[2], { newsId: "news-126" });
  await third;
});

test("a response after leaving the page cannot update it or discard pending recovery", async () => {
  const m = mount();
  const page = m.page();
  edit(page, "body", "正文");
  const pending = page.submit();
  page.onHide();
  ok(m.requests[0], { newsId: "news-late" });
  await pending;
  assert.equal(page.data.ok, false);
  assert.equal(m.stored.drafts.news.submissionPending, true);
  page.onShow();
  const retry = page.submit();
  ok(m.requests[1], { found: true, kind: "news", newsId: "news-late" });
  await retry;
  assert.equal(page.data.ok, true);
});
