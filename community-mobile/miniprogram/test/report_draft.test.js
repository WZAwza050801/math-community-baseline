const test = require('node:test');
const assert = require('node:assert/strict');

function setup() {
  let definition;
  let server = 'http://one';
  let session = { token: 'token-a', server, user: { forumUserId: 'a' }, generation: 1, drafts: {} };
  let failSave = false;
  const storage = new Map();
  const calls = [];
  global.getApp = () => ({ globalData: { apiBase: server } });
  global.Page = (value) => { definition = value; };
  global.wx = {
    getStorageSync(key) { return key === 'community.session' ? JSON.stringify(session) : storage.get(key); },
    getStorageInfoSync() { return { keys: [...storage.keys()] }; },
    setStorageSync(key, value) {
      if (key === 'community.session') session = JSON.parse(value);
      else if (failSave) throw new Error('storage unavailable');
      else storage.set(key, value);
    },
    removeStorageSync(key) { storage.delete(key); },
    request(options) {
      calls.push(options);
      if (options.method === 'POST') options.fail(new Error('response lost'));
      else options.success({ statusCode: 200, data: { found: true, kind: 'report', reportId: 'rep-1' } });
    }
  };
  const modulePath = require.resolve('../pages/report/index');
  delete require.cache[modulePath];
  require(modulePath);
  function page(floor = '2') {
    const result = Object.assign({}, definition, { data: { ...definition.data }, setData(value) { Object.assign(this.data, value); } });
    result.onLoad({ topicId: '102', postNumber: floor });
    return result;
  }
  return {
    page, calls, storage,
    account(id) { session = { token: `token-${id}`, server, user: { forumUserId: id }, generation: session.generation + 1, drafts: {} }; },
    service(value) { server = value; session = { ...session, server: value, generation: session.generation + 1 }; },
    logout() { session = { token: null, server, user: null, generation: session.generation + 1, drafts: {} }; },
    failStorage(value) { failSave = value; }
  };
}

test('unfinished report survives reopening and is isolated by account, service and floor', () => {
  const x = setup();
  const first = x.page();
  first.choose({ currentTarget: { dataset: { code: 'spam' } } });
  first.edit({ detail: { value: '未提交的说明' } });
  first.onUnload();
  let reopened = x.page();
  assert.equal(reopened.data.note, '未提交的说明');
  assert.equal(reopened.data.ruleCode, 'spam');
  assert.equal(reopened.data.submissionPending, false);
  assert.equal(x.calls.length, 0);
  assert.equal(x.page('3').data.note, '');
  x.account('b');
  assert.equal(x.page().data.note, '');
  x.account('a');
  assert.equal(x.page().data.note, '未提交的说明');
  x.service('http://two');
  assert.equal(x.page().data.note, '');
  x.service('http://one');
  assert.equal(x.page().data.note, '未提交的说明');
  x.logout();
  assert.equal(x.page().data.note, '');
  x.account('a');
  reopened = x.page();
  assert.equal(reopened.data.note, '未提交的说明');
  assert.equal(x.calls.length, 0);
});

test('partially entered report can be restored without a selected reason', () => {
  const x = setup();
  const first = x.page();
  first.edit({ detail: { value: '仅填写了说明' } });
  first.onUnload();
  const reopened = x.page();
  assert.equal(reopened.data.note, '仅填写了说明');
  assert.equal(reopened.data.ruleCode, '');
  assert.equal(reopened.data.submissionPending, false);
  assert.equal(x.calls.length, 0);
});

test('pending report takes precedence and confirms receipt without duplicate submit', async () => {
  const x = setup();
  const first = x.page();
  first.choose({ currentTarget: { dataset: { code: 'spam' } } });
  first.edit({ detail: { value: '原举报说明' } });
  await first.submit();
  assert.equal(first.data.submissionPending, true);
  const original = x.calls[0].data;
  first.onUnload();
  const reopened = x.page();
  assert.equal(reopened.data.submissionPending, true);
  assert.equal(reopened.data.note, '原举报说明');
  await reopened.submit();
  assert.deepEqual(x.calls.map((call) => call.method), ['POST', 'GET']);
  assert.match(x.calls[1].url, new RegExp(encodeURIComponent(original.intentId)));
  assert.equal(reopened.data.ok, true);
  reopened.onUnload();
  const fresh = x.page();
  assert.equal(fresh.data.note, '');
  assert.equal(fresh.data.submissionPending, false);
});

test('an older page cannot silently overwrite a newer report draft', () => {
  const x = setup();
  const first = x.page();
  first.edit({ detail: { value: '初稿' } });
  const second = x.page();
  second.edit({ detail: { value: '新页面的草稿' } });
  first.edit({ detail: { value: '旧页面的迟到编辑' } });
  assert.equal(x.page().data.note, '新页面的草稿');
  assert.match(first.data.message, /变化|冲突/);
  assert.equal(x.calls.length, 0);
});

test('storage failure keeps the entered note visible and prevents submitting', async () => {
  const x = setup();
  const first = x.page();
  x.failStorage(true);
  first.choose({ currentTarget: { dataset: { code: 'spam' } } });
  first.edit({ detail: { value: '尚未保存的内容' } });
  assert.equal(first.data.note, '尚未保存的内容');
  assert.match(first.data.message, /保存|存储/);
  await first.submit();
  assert.equal(x.calls.length, 0);
  assert.equal(first.data.note, '尚未保存的内容');
});
