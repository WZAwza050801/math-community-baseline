const test = require("node:test");
const assert = require("node:assert/strict");
const {
  createSession,
  loginSession,
  logoutSession,
  expireSession,
  rememberDraft,
  readDraft,
  isCurrent,
  shareCard,
  publicUserView,
  memberRoutes,
  proofBody,
  questionBody,
  newsSubmissionBody
} = require("../utils/client");

test("expired drafts return only to the same account and server", () => {
  const a = loginSession(createSession(), { token: "a", user: { forumUserId: "a" } });
  const withDraft = rememberDraft(a, "proof", { title: "A private draft" });
  const expired = expireSession(withDraft, "http://127.0.0.1:8000");
  assert.equal(expired.token, null);
  assert.deepEqual(expired.drafts, {});
  const same = loginSession(expired, { token: "new", user: { forumUserId: "a" } }, "http://127.0.0.1:8000");
  assert.equal(readDraft(same, "proof").title, "A private draft");
  const other = loginSession(expired, { token: "b", user: { forumUserId: "b" } }, "http://127.0.0.1:8000");
  assert.equal(readDraft(other, "proof"), undefined);
  const bDraft = rememberDraft(other, "proof", { title: "B private draft" });
  const bothExpired = expireSession(bDraft, "http://127.0.0.1:8000");
  const aAgain = loginSession(bothExpired, { token: "a2", user: { forumUserId: "a" } }, "http://127.0.0.1:8000");
  assert.equal(readDraft(aAgain, "proof").title, "A private draft");
  const bAgain = loginSession(logoutSession(aAgain), { token: "b2", user: { forumUserId: "b" } }, "http://127.0.0.1:8000");
  assert.equal(readDraft(bAgain, "proof").title, "B private draft");
  const server = loginSession(expired, { token: "new", user: { forumUserId: "a" } }, "http://127.0.0.1:8001");
  assert.equal(readDraft(server, "proof"), undefined);
});

test("switching accounts drops the previous draft", () => {
  let session = loginSession(createSession(), {
    token: "a",
    user: { forumUserId: "user-a", handle: "lin-an", emailVerified: true }
  });
  session = rememberDraft(session, "composer", { title: "我的证明" });
  const other = loginSession(session, {
    token: "b",
    user: { forumUserId: "user-b", handle: "qiao-bei", emailVerified: true }
  });
  assert.equal(readDraft(other, "composer"), undefined);
  assert.equal(isCurrent(session.generation, other), false);
  const again = loginSession(other, {
    token: "a2",
    user: { forumUserId: "user-a", handle: "lin-an", emailVerified: true }
  });
  assert.equal(readDraft(again, "composer"), undefined);
  assert.equal(logoutSession(again).token, null);
});

test("share cards stay on public ids", () => {
  assert.equal(shareCard({ kind: "reputation", id: "user-a" }), null);
  assert.equal(shareCard({ kind: "draft", id: "x" }), null);
  assert.equal(
    shareCard({ kind: "discussion", topicId: 102, postNumber: 3 }).path,
    "/pages/discussion/detail?topicId=102&postNumber=3"
  );
  assert.equal(memberRoutes().question(102, 3), "/pages/composer/index?mode=question&topicId=102&postNumber=3");
  assert.deepEqual(shareCard({ kind: "problem", problemUid: "Q-A" }), {
    path: "/pages/problems/detail?uid=Q-A"
  });
});

test("public profile omits private ledger fields", () => {
  const view = publicUserView({
    handle: "qiao-bei",
    nickname: "乔",
    publicTrustLevel: "基础",
    contributions: [],
    entries: [{ reason: "测试扣分理由-风评" }],
    netPoints: 7
  });
  assert.equal(JSON.stringify(view).includes("测试扣分理由-风评"), false);
  assert.equal(JSON.stringify(view).includes("netPoints"), false);
});

test("proof and question bodies keep stable ids", () => {
  assert.equal(proofBody({
    communityId: "number-theory",
    title: "讲解",
    sourceMarkdown: "正文",
    problemUid: "Q-A",
    intentId: "proof-1"
  }).problemUid, "Q-A");
  assert.equal(questionBody({
    topicId: "102",
    postNumber: "3",
    excerpt: "仍需紧性假设",
    sourceMarkdown: "这里是否用了紧性？",
    intentId: "q-1"
  }).quoteRef.postNumber, 3);
  assert.equal(newsSubmissionBody({
    title: "投稿",
    summary: "摘要",
    body: "正文",
    sourceName: "会员",
    sourceUrl: "https://example.test/lead",
    intentId: "news-1"
  }).sourceUrl, "https://example.test/lead");
  assert.equal(memberRoutes().news, "/pages/news/submit");
});
