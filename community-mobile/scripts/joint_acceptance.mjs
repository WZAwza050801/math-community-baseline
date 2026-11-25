#!/usr/bin/env node
/** Run Mini Program and Flutter API clients against one isolated synthetic site. */
import assert from "node:assert/strict";
import { execFileSync, spawn, spawnSync } from "node:child_process";
import { createRequire } from "node:module";
import { readFileSync, rmSync } from "node:fs";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const { callApi, createSession, loginSession, proofBody } = require("../miniprogram/utils/client.js");
const here = path.dirname(fileURLToPath(import.meta.url));
const mobileRoot = path.resolve(here, "..");
const projectRoot = path.resolve(mobileRoot, "..");
const webRoot = path.join(projectRoot, "community-web");
const appRoot = path.join(mobileRoot, "app");
const demo = JSON.parse(readFileSync(path.join(mobileRoot, "contracts/v1/demo.json"), "utf8"));
const miniTitle = "小程序跨端验收证明";
const appTitle = "Flutter 跨端验收证明";
const database = path.join(os.tmpdir(), `community-joint-${process.pid}-${Date.now()}.sqlite`);
let server;
let serverLog = "";

async function freePort() {
  const socket = net.createServer();
  await new Promise((resolve, reject) => {
    socket.once("error", reject);
    socket.listen(0, "127.0.0.1", resolve);
  });
  const { port } = socket.address();
  await new Promise((resolve, reject) => socket.close((error) => error ? reject(error) : resolve()));
  return port;
}

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function waitForServer(origin) {
  for (let attempt = 0; attempt < 80; attempt += 1) {
    if (server.exitCode !== null) throw new Error("uvicorn exited before health check passed");
    try {
      const response = await fetch(`${origin}/health/live`);
      if (response.ok && (await response.json()).status === "live") return;
    } catch {
      // The isolated site is still starting.
    }
    await wait(250);
  }
  throw new Error(`isolated site did not start\n${serverLog.slice(-3000)}`);
}

async function request(origin, session, requestData) {
  const result = await callApi(fetch, origin, {
    ...requestData,
    token: session?.token,
  });
  assert.equal(result.ok, true, `${requestData.method || "GET"} ${requestData.path}: ${JSON.stringify(result.body)}`);
  return result.body;
}

async function loginMini(origin) {
  const body = await request(origin, null, {
    method: "POST",
    path: "/api/v1/auth/login",
    json: { email: "lin.an@campus.example", password: "fixture-password" },
  });
  const session = loginSession(createSession(), body);
  assert.equal(session.user.forumUserId, "user-a");
  return session;
}

async function stopServer() {
  if (server?.pid && server.exitCode === null) {
    if (process.platform === "win32") {
      try {
        execFileSync("taskkill", ["/PID", String(server.pid), "/T", "/F"], { stdio: "ignore" });
      } catch {
        server.kill();
      }
    } else {
      server.kill("SIGTERM");
    }
    await Promise.race([
      new Promise((resolve) => server.once("exit", resolve)),
      wait(2000),
    ]);
  }
  for (const suffix of ["", "-wal", "-shm"]) {
    const file = `${database}${suffix}`;
    for (let attempt = 0; attempt < 12; attempt += 1) {
      try {
        rmSync(file, { force: true });
        break;
      } catch {
        await wait(100);
      }
    }
  }
}

async function main() {
  const port = await freePort();
  const origin = `http://127.0.0.1:${port}`;
  server = spawn(
    "uv",
    ["run", "uvicorn", "site_app.main:app", "--host", "127.0.0.1", "--port", String(port)],
    {
      cwd: webRoot,
      env: {
        ...process.env,
        SITE_ENV: "test",
        DEMO_FIXTURES: "1",
        COMMUNITY_DB: database,
        SESSION_SECRET: "joint-acceptance-test-session",
        PUBLIC_ORIGIN: origin,
      },
      stdio: ["ignore", "pipe", "pipe"],
    },
  );
  server.stdout.on("data", (data) => { serverLog += data.toString(); });
  server.stderr.on("data", (data) => { serverLog += data.toString(); });
  await waitForServer(origin);

  const mini = await loginMini(origin);
  const home = await request(origin, null, { path: "/api/v1/home" });
  assert.deepEqual(home.topTopics.slice(0, 10).map((item) => item.id), demo.topTopicIds);
  const floor = await request(origin, null, { path: "/api/v1/discussions/102?postNumber=3" });
  assert.equal(floor.targetPostNumber, 3);
  assert.equal(floor.targetState, "visible");
  assert.ok(floor.posts.find((post) => post.postNumber === 3).sourceMarkdown.includes("仍需紧性假设"));
  const problem = await request(origin, null, { path: "/api/v1/problems/Q-A" });
  assert.equal(problem.problemUid, "Q-A");
  assert.equal(problem.overallStatus, "pending_verification");
  const source = await request(origin, null, { path: "/api/v1/sources/source-01" });
  assert.equal(source.id, demo.floor.sourceId);
  assert.equal(source.problemUid, problem.problemUid);

  const miniProof = proofBody({
    communityId: "number-theory",
    title: miniTitle,
    sourceMarkdown: "联合验收合成证明：由小程序 API 客户端创建。",
    problemUid: "Q-A",
    intentId: "joint-mini-proof-01",
  });
  const miniPost = await request(origin, mini, {
    method: "POST",
    path: "/api/v1/discussions",
    json: miniProof,
  });
  assert.equal(miniPost.state, "pending");
  const miniRetry = await request(origin, mini, {
    method: "POST",
    path: "/api/v1/discussions",
    json: miniProof,
  });
  assert.equal(miniRetry.topicId, miniPost.topicId);
  const miniTopicId = miniPost.topicId;
  const miniMine = await request(origin, mini, { path: "/api/v1/me/posts" });
  assert.ok(miniMine.topics.some((topic) => topic.topicId === miniTopicId && topic.title === miniTitle));

  const flutter = spawnSync(
    process.platform === "win32" ? "flutter.bat" : "flutter",
    ["test", "test/joint_acceptance_test.dart", "--concurrency=1"],
    {
      cwd: appRoot,
      env: {
        ...process.env,
        COMMUNITY_ORIGIN: origin,
        COMMUNITY_MINI_TOPIC_ID: String(miniTopicId),
      },
      encoding: "utf8",
      shell: process.platform === "win32",
      timeout: 120_000,
      maxBuffer: 16 * 1024 * 1024,
    },
  );
  if (flutter.stdout) process.stdout.write(flutter.stdout);
  if (flutter.stderr) process.stderr.write(flutter.stderr);
  if (flutter.error || flutter.status !== 0) {
    throw new Error(`Flutter joint test failed: ${flutter.error || `exit ${flutter.status}`}`);
  }

  const miniAgain = await loginMini(origin);
  const appMine = await request(origin, miniAgain, { path: "/api/v1/me/posts" });
  const appPost = appMine.topics.find((topic) => topic.title === appTitle);
  assert.ok(appPost, "Mini Program client could not read the proof created by Flutter");
  const afterBothWrites = await request(origin, null, { path: "/api/v1/problems/Q-A" });
  assert.equal(afterBothWrites.overallStatus, "pending_verification");

  console.log(JSON.stringify({
    origin,
    account: { handle: miniAgain.user.handle, communityUid: miniAgain.user.forumUserId },
    topTopicIds: home.topTopics.slice(0, 10).map((item) => item.id),
    floor: { topicId: 102, postNumber: floor.targetPostNumber, state: floor.targetState },
    problem: { uid: problem.problemUid, statusAfterBothWrites: afterBothWrites.overallStatus },
    source: { id: source.id, problemUid: source.problemUid },
    miniCreatedTopicId: miniTopicId,
    flutterCreatedTopicId: appPost.topicId,
    sameDatabase: true,
    ok: true,
  }, null, 2));
}

try {
  await main();
} catch (error) {
  console.error(error);
  if (serverLog) console.error(serverLog.slice(-3000));
  process.exitCode = 1;
} finally {
  await stopServer();
}
