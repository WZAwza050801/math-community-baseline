const assert = require("node:assert/strict");
const test = require("node:test");

function mountComposer({ mode = "proof", draft, respond }) {
  let definition;
  let stored = {
    token: "session-a", server: "http://127.0.0.1:8000",
    user: { forumUserId: "user-a", handle: "lin-an", emailVerified: true },
    generation: 1,
    drafts: { [mode]: draft }
  };
  const requests = [];
  global.Page = (page) => { definition = page; };
  global.getApp = () => ({ globalData: { useFixture: false, apiBase: "http://127.0.0.1:8000" } });
  global.wx = {
    getStorageSync(key) {
      return key === "community.session" ? JSON.stringify(stored) : "";
    },
    setStorageSync(key, value) {
      if (key === "community.session") stored = JSON.parse(value);
    },
    request(options) {
      requests.push(options);
      const result = respond(options);
      if (result && typeof result.then === "function") {
        result.then((value) => options.success({ statusCode: value.status, data: value.body }));
      } else {
        options.success({ statusCode: result.status, data: result.body });
      }
    }
  };
  const modulePath = require.resolve("../pages/composer/index");
  delete require.cache[modulePath];
  require(modulePath);
  const page = Object.assign({}, definition, {
    data: { ...definition.data },
    setData(next) { Object.assign(this.data, next); }
  });
  return { definition, page, requests, get stored() { return stored; }, set stored(value) { stored = value; } };
}

test("switching accounts during status lookup never replays or stores the old draft", async () => {
  let finishStatus;
  const mounted = mountComposer({
    draft: { intentId: "proof-account-a", title: "A private title", sourceMarkdown: "A private body", submissionPending: true },
    respond() { return new Promise((resolve) => { finishStatus = resolve; }); }
  });
  mounted.definition.onLoad.call(mounted.page, { mode: "proof" });
  const submitting = mounted.definition.submit.call(mounted.page);
  assert.equal(mounted.requests.length, 1);
  mounted.stored = { token: "session-b", server: "http://127.0.0.1:8000", user: { forumUserId: "user-b", emailVerified: true }, generation: 2, drafts: { proof: { title: "B draft" } } };
  finishStatus({ status: 200, body: { found: false } });
  await submitting;
  assert.equal(mounted.requests.length, 1);
  assert.deepEqual(mounted.stored.drafts.proof, { title: "B draft" });
  assert.equal(mounted.page.data.sourceMarkdown, "");
  assert.equal(mounted.page.data.title, "");
});

test("switching accounts while a submission is in flight preserves the new account draft", async () => {
  let finishPost;
  const mounted = mountComposer({
    draft: { intentId: "proof-in-flight", title: "A title", sourceMarkdown: "A body" },
    respond() { return new Promise((resolve) => { finishPost = resolve; }); }
  });
  mounted.definition.onLoad.call(mounted.page, { mode: "proof" });
  const submitting = mounted.definition.submit.call(mounted.page);
  assert.equal(mounted.requests[0].header.Authorization, "Bearer session-a");
  mounted.stored = { token: "session-b", server: "http://127.0.0.1:8000", user: { forumUserId: "user-b", emailVerified: true }, generation: 2, drafts: { proof: { title: "B draft" } } };
  mounted.definition.onShow.call(mounted.page);
  finishPost({ status: 200, body: { topicId: 117, state: "pending" } });
  await submitting;
  assert.deepEqual(mounted.stored.drafts.proof, { title: "B draft" });
  assert.equal(mounted.page.data.ok, false);
  assert.equal(mounted.page.data.sourceMarkdown, "");
});

test("pending proof recovers the server status without posting twice", async () => {
  const mounted = mountComposer({
    draft: {
      intentId: "proof-intent-01",
      title: "合成证明",
      sourceMarkdown: "正文",
      communityId: "number-theory",
      submissionPending: true
    },
    respond(options) {
      assert.equal(options.method, "GET");
      return {
        status: 200,
        body: { found: true, kind: "topic", topicId: 117, postNumber: 1, state: "pending", version: 1 }
      };
    }
  });
  mounted.definition.onLoad.call(mounted.page, { mode: "proof" });

  await mounted.definition.submit.call(mounted.page);

  assert.equal(mounted.requests.length, 1);
  assert.equal(mounted.requests[0].url, "http://127.0.0.1:8000/api/v1/me/submissions/topic/proof-intent-01");
  assert.equal(mounted.requests[0].header.Authorization, "Bearer session-a");
  assert.equal(mounted.page.data.ok, true);
  assert.match(mounted.page.data.message, /主题 117/);
  assert.equal(mounted.stored.drafts.proof.submissionPending, undefined);
});

test("pending question checks reply status, then replays the same intent if absent", async () => {
  const mounted = mountComposer({
    mode: "question",
    draft: {
      intentId: "question-intent-01",
      sourceMarkdown: "这一步是否需要紧性？",
      topicId: "102",
      postNumber: "3",
      excerpt: "仍需紧性假设",
      submissionPending: true
    },
    respond(options) {
      if (options.method === "GET") return { status: 200, body: { found: false } };
      return { status: 200, body: { topicId: 102, postNumber: 8, state: "published" } };
    }
  });
  mounted.definition.onLoad.call(mounted.page, { mode: "question", topicId: "102", postNumber: "3" });

  await mounted.definition.submit.call(mounted.page);

  assert.deepEqual(mounted.requests.map((request) => request.method), ["GET", "POST"]);
  assert.equal(mounted.requests[0].url, "http://127.0.0.1:8000/api/v1/me/submissions/reply/question-intent-01");
  assert.equal(mounted.requests[1].data.intentId, "question-intent-01");
  assert.equal(mounted.page.data.ok, true);
  assert.equal(mounted.page.data.submissionPending, false);
});

test("failed status lookup keeps the draft pending and does not submit", async () => {
  const mounted = mountComposer({
    draft: {
      intentId: "proof-intent-02",
      title: "合成证明",
      sourceMarkdown: "正文",
      submissionPending: true
    },
    respond() {
      return { status: 503, body: { error: { message: "服务暂不可用" } } };
    }
  });
  mounted.definition.onLoad.call(mounted.page, { mode: "proof" });

  await mounted.definition.submit.call(mounted.page);

  assert.equal(mounted.requests.length, 1);
  assert.equal(mounted.page.data.submitting, false);
  assert.equal(mounted.page.data.submissionPending, true);
  assert.equal(mounted.stored.drafts.proof.submissionPending, true);
});

test("intent conflict stays pending until the existing submission is recovered", async () => {
  let postCount = 0;
  const mounted = mountComposer({
    draft: {
      intentId: "proof-intent-03",
      title: "合成证明",
      sourceMarkdown: "正文",
      submissionPending: false
    },
    respond(options) {
      if (options.method === "GET") {
        return {
          status: 200,
          body: { found: true, kind: "topic", topicId: 118, postNumber: 1, state: "pending", version: 1 }
        };
      }
      postCount += 1;
      return { status: 409, body: { error: { message: "请求标识已用于其他内容。" } } };
    }
  });
  mounted.definition.onLoad.call(mounted.page, { mode: "proof" });

  await mounted.definition.submit.call(mounted.page);
  assert.equal(mounted.page.data.submissionPending, true);
  await mounted.definition.submit.call(mounted.page);

  assert.equal(postCount, 1);
  assert.deepEqual(mounted.requests.map((request) => request.method), ["POST", "GET"]);
  assert.equal(mounted.page.data.ok, true);
  assert.equal(mounted.page.data.submissionPending, false);
});

test("pending revision recovers the current topic without posting again", async () => {
  const mounted = mountComposer({
    mode: "revise",
    draft: {
      intentId: "revise-intent-01",
      topicId: "117",
      expectedVersion: "2",
      sourceMarkdown: "补充假设后的修订稿。",
      submissionPending: true
    },
    respond(options) {
      assert.equal(options.method, "GET");
      return {
        status: 200,
        body: { found: true, kind: "revision", topicId: 117, postNumber: 1, state: "pending", version: 3 }
      };
    }
  });
  mounted.definition.onLoad.call(mounted.page, { mode: "revise", topicId: "117", expectedVersion: "2" });

  await mounted.definition.submit.call(mounted.page);

  assert.equal(mounted.requests.length, 1);
  assert.equal(mounted.requests[0].url, "http://127.0.0.1:8000/api/v1/me/submissions/revision/revise-intent-01");
  assert.equal(mounted.page.data.ok, true);
  assert.match(mounted.page.data.message, /主题 117/);
  assert.equal(mounted.stored.drafts.revise.submissionPending, undefined);
});

test("pending revision with no server record replays its exact original intent", async () => {
  const mounted = mountComposer({
    mode: "revise",
    draft: {
      intentId: "revise-intent-02",
      topicId: "117",
      expectedVersion: "2",
      sourceMarkdown: "同一份修订稿。",
      submissionPending: true
    },
    respond(options) {
      if (options.method === "GET") return { status: 200, body: { found: false } };
      return { status: 200, body: { topicId: 117, state: "pending", version: 3 } };
    }
  });
  mounted.definition.onLoad.call(mounted.page, { mode: "revise", topicId: "117", expectedVersion: "2" });

  await mounted.definition.submit.call(mounted.page);

  assert.deepEqual(mounted.requests.map((request) => request.method), ["GET", "POST"]);
  assert.equal(mounted.requests[0].url, "http://127.0.0.1:8000/api/v1/me/submissions/revision/revise-intent-02");
  assert.equal(mounted.requests[1].url, "http://127.0.0.1:8000/api/v1/discussions/117/revisions");
  assert.deepEqual(mounted.requests[1].data, {
    sourceMarkdown: "同一份修订稿。",
    expectedVersion: 2,
    intentId: "revise-intent-02"
  });
  assert.equal(mounted.page.data.ok, true);
  assert.equal(mounted.page.data.submissionPending, false);
});

test("revision version conflict after status miss unlocks the draft for refresh", async () => {
  const mounted = mountComposer({
    mode: "revise",
    draft: {
      intentId: "revise-intent-03",
      topicId: "117",
      expectedVersion: "2",
      sourceMarkdown: "旧版本修订稿。",
      submissionPending: true
    },
    respond(options) {
      if (options.method === "GET") return { status: 200, body: { found: false } };
      return {
        status: 409,
        body: { error: { code: "version_conflict", message: "内容已有新版本，请刷新后核对。" } }
      };
    }
  });
  mounted.definition.onLoad.call(mounted.page, { mode: "revise", topicId: "117", expectedVersion: "2" });

  await mounted.definition.submit.call(mounted.page);

  assert.deepEqual(mounted.requests.map((request) => request.method), ["GET", "POST"]);
  assert.equal(mounted.page.data.submissionPending, false);
  assert.equal(mounted.stored.drafts.revise.submissionPending, false);
  assert.match(mounted.page.data.message, /返回「我的发布」刷新/);
});
