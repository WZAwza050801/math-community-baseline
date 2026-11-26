const test = require('node:test');
const assert = require('node:assert/strict');
const demo = require('../fixtures/demo.json');

function mount(modulePath, response) {
  let definition;
  const navigation = [];
  global.Page = (value) => { definition = value; };
  global.getApp = () => ({ globalData: { useFixture: false, apiBase: 'http://local' } });
  global.getCurrentPages = () => [{}, {}];
  global.wx = {
    getStorageSync: () => '',
    request(options) { options.success({ statusCode: 200, data: response }); },
    navigateTo(options) { navigation.push(options.url); },
    pageScrollTo() {}
  };
  const path = require.resolve(modulePath);
  delete require.cache[path];
  require(path);
  const page = Object.assign({}, definition, {
    data: { ...definition.data },
    setData(value, done) { Object.assign(this.data, value); if (done) done(); }
  });
  return { page, navigation };
}

test('discussion opens its associated problem while preserving the visited floor', async () => {
  const discussion = { ...demo.discussion102, targetPostNumber: 4, targetState: 'visible',
    problemUids: ['Q-A', 'Q-B'] };
  const { page, navigation } = mount('../pages/discussion/detail', discussion);
  await page.onLoad({ topicId: '102', postNumber: '4' });
  assert.deepEqual(page.data.problemUids, ['Q-A', 'Q-B']);
  page.openProblem({ currentTarget: { dataset: { uid: 'Q-A' } } });
  assert.deepEqual(navigation, ['/pages/problems/detail?uid=Q-A&topicId=102&postNumber=4']);
  page.openProblem({ currentTarget: { dataset: { uid: 'Q-NOT-RELATED' } } });
  assert.equal(navigation.length, 1);
});

test('copy source uses the current visible floor and stops after the page hides', async () => {
  const { page } = mount('../pages/discussion/detail', demo.discussion102);
  const copied = [];
  global.wx.setClipboardData = ({ data }) => copied.push(data);
  await page.onLoad({ topicId: '102', postNumber: '3' });
  const target = page.data.posts.find((post) => post.postNumber === 3);
  page.copyFloorSource({ currentTarget: { dataset: { number: 3 } } });
  assert.deepEqual(copied, [target.sourceMarkdown]);
  page.copyFloorSource({ currentTarget: { dataset: { number: 999 } } });
  page.onHide();
  page.copyFloorSource({ currentTarget: { dataset: { number: 3 } } });
  assert.equal(copied.length, 1);
});

test('problem and its evidence keep the visited floor rather than the first linked floor', async () => {
  const { page, navigation } = mount('../pages/problems/detail', demo.problemQA);
  await page.onLoad({ uid: 'Q-A', topicId: '102', postNumber: '4' });
  assert.equal(page.data.floorTopic, 102);
  assert.equal(page.data.floorPost, 4);
  assert.equal(page.data.returningToOrigin, true);
  page.openSource();
  page.openEventSource({ currentTarget: { dataset: { id: 'E2' } } });
  page.openFloor();
  assert.deepEqual(navigation, [
    '/pages/source/index?id=source-01&topicId=102&postNumber=4',
    '/pages/source/index?id=source-02&topicId=102&postNumber=4',
    '/pages/discussion/detail?topicId=102&postNumber=4'
  ]);
});

test('unrelated or invalid return context does not replace a published association', async () => {
  for (const query of [
    { uid: 'Q-A', topicId: '999', postNumber: '4' },
    { uid: 'Q-A', topicId: '102', postNumber: '-1' },
    { uid: 'Q-A', topicId: '102', postNumber: '9007199254740992' }
  ]) {
    const { page } = mount('../pages/problems/detail', demo.problemQA);
    await page.onLoad(query);
    assert.equal(page.data.floorTopic, 102);
    assert.equal(page.data.floorPost, 3);
    assert.equal(page.data.returningToOrigin, false);
  }
});

test('return to an existing discussion pops to the visited floor for revalidation', async () => {
  const { page, navigation } = mount('../pages/problems/detail', demo.problemQA);
  await page.onLoad({ uid: 'Q-A', topicId: '102', postNumber: '4' });
  const discussion = { route: 'pages/discussion/detail', topicId: 102, postNumber: 4 };
  global.getCurrentPages = () => [{}, discussion, {}, page];
  let delta;
  global.wx.navigateBack = (options) => { delta = options.delta; };
  page.openFloor();
  assert.equal(delta, 2);
  assert.deepEqual(navigation, []);
});

test('withdrawn target or unrelated problem cannot be opened from discussion', async () => {
  const discussion = { ...demo.discussion102, targetPostNumber: 4, targetState: 'withdrawn',
    problemUids: ['Q-A'] };
  const { page, navigation } = mount('../pages/discussion/detail', discussion);
  await page.onLoad({ topicId: '102', postNumber: '4' });
  page.openProblem({ currentTarget: { dataset: { uid: 'Q-A' } } });
  assert.deepEqual(navigation, []);
});
