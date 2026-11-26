const test = require('node:test');
const assert = require('node:assert/strict');

function mount() {
  let definition;
  const requests = [];
  const navigation = [];
  global.Page = (value) => { definition = value; };
  global.getApp = () => ({ globalData: { useFixture: false, apiBase: 'http://local' } });
  global.wx = {
    getStorageSync() { return ''; },
    request(options) { requests.push(options); },
    navigateTo(options) { navigation.push(options.url); }
  };
  const path = require.resolve('../pages/search/index');
  delete require.cache[path];
  require(path);
  const page = Object.assign({}, definition, { data: { ...definition.data },
    setData(value) { Object.assign(this.data, value); } });
  page.onLoad();
  page.onShow();
  return { page, requests, navigation };
}

test('new input cancels older results and exposes the correct news and discussion routes', async () => {
  const { page, requests, navigation } = mount();
  page.edit({ detail: { value: '旧词' } });
  const old = page.submit();
  page.edit({ detail: { value: '新词' } });
  const current = page.submit();
  requests[1].success({ statusCode: 200, data: { items: [
    { kind: 'news', id: 'news-database-id', slug: 'independent-slug', title: '新新闻' },
    { kind: 'discussion', id: '101', title: '新讨论' }
  ], nextCursor: null } });
  await current;
  requests[0].success({ statusCode: 200, data: { items: [{ kind: 'problem', id: 'OLD', title: '旧结果' }] } });
  await old;
  assert.deepEqual(page.data.items.map((item) => item.title), ['新新闻', '新讨论']);
  page.open({ currentTarget: { dataset: { index: 0 } } });
  page.open({ currentTarget: { dataset: { index: 1 } } });
  assert.deepEqual(navigation, ['/pages/news/detail?slug=independent-slug', '/pages/discussion/detail?topicId=101&postNumber=1']);
});

test('search appends the next page and returning rechecks public results', async () => {
  const { page, requests } = mount();
  page.edit({ detail: { value: '数论' } });
  const first = page.submit();
  requests[0].success({ statusCode: 200, data: { items: [{ kind: 'problem', id: 'Q-A', title: '问题 A' }], nextCursor: 'cursor-1' } });
  await first;
  const next = page.loadMore();
  assert.match(requests[1].url, /cursor=cursor-1/);
  requests[1].success({ statusCode: 200, data: { items: [{ kind: 'problem', id: 'Q-A', title: '问题 A' }, { kind: 'problem', id: 'Q-B', title: '问题 B' }], nextCursor: null } });
  await next;
  assert.deepEqual(page.data.items.map((item) => item.id), ['Q-A', 'Q-B']);
  page.onHide();
  const returned = page.onShow();
  assert.deepEqual(page.data.items, []);
  requests[2].success({ statusCode: 200, data: { items: [], nextCursor: null } });
  await returned;
  assert.equal(page.data.state, 'empty');
});

test('pagination failure retains results and can be retried', async () => {
  const { page, requests } = mount();
  page.edit({ detail: { value: '数论' } });
  const first = page.submit();
  requests[0].success({ statusCode: 200, data: { items: [{ kind: 'problem', id: 'Q-A', title: '问题 A' }], nextCursor: 'cursor-1' } });
  await first;
  const next = page.loadMore();
  requests[1].success({ statusCode: 503, data: { error: { message: '暂时不可用' } } });
  await next;
  assert.deepEqual(page.data.items.map((item) => item.id), ['Q-A']);
  assert.equal(page.data.nextCursor, 'cursor-1');
  assert.equal(page.data.state, 'ok');
  const retry = page.loadMore();
  requests[2].success({ statusCode: 200, data: { items: [{ kind: 'problem', id: 'Q-B', title: '问题 B' }], nextCursor: null } });
  await retry;
  assert.deepEqual(page.data.items.map((item) => item.id), ['Q-A', 'Q-B']);
});

test('older search responses use the news URL path and reject invalid discussion ids', async () => {
  const { page, requests, navigation } = mount();
  page.edit({ detail: { value: '旧接口' } });
  const pending = page.submit();
  requests[0].success({ statusCode: 200, data: { items: [
    { kind: 'news', id: 'database-id', publicUrl: 'http://local/news/real%20slug', title: '新闻' },
    { kind: 'discussion', id: '1.5', title: '无效讨论' }
  ], nextCursor: null } });
  await pending;
  page.open({ currentTarget: { dataset: { index: 0 } } });
  page.open({ currentTarget: { dataset: { index: 1 } } });
  assert.deepEqual(navigation, ['/pages/news/detail?slug=real%20slug']);
});

test('an empty filtered page can continue to the next page', async () => {
  const { page, requests } = mount();
  page.edit({ detail: { value: '数论' } });
  const first = page.submit();
  requests[0].success({ statusCode: 200, data: { items: [], nextCursor: 'cursor-1' } });
  await first;
  assert.match(page.data.message, /继续加载/);
  const next = page.loadMore();
  requests[1].success({ statusCode: 200, data: { items: [{ kind: 'discussion', id: '101', title: '公开讨论' }], nextCursor: null } });
  await next;
  assert.equal(page.data.items[0].title, '公开讨论');
});
