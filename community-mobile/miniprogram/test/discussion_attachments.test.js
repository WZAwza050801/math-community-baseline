const test = require('node:test');
const assert = require('node:assert/strict');
const demo = require('../fixtures/demo.json');

function setup() {
  let definition;
  let server = 'http://127.0.0.1:8000';
  let fixture = false;
  let response = JSON.parse(JSON.stringify(demo.discussion102));
  let deferNext = null;
  const downloads = [];
  const images = [];
  const documents = [];
  global.Page = (value) => { definition = value; };
  global.getApp = () => ({ globalData: { apiBase: server, useFixture: fixture } });
  global.getCurrentPages = () => [{}, {}];
  global.wx = {
    getStorageSync: () => '',
    request(options) {
      if (deferNext) { const wait = deferNext; deferNext = null; wait(options); }
      else options.success({ statusCode: 200, data: response });
    },
    downloadFile(options) {
      downloads.push(options);
      options.success({ statusCode: 200, tempFilePath: 'wxfile://synthetic' });
    },
    previewImage(options) { images.push(options); },
    openDocument(options) { documents.push(options); },
    pageScrollTo() {}
  };
  const modulePath = require.resolve('../pages/discussion/detail');
  delete require.cache[modulePath];
  require(modulePath);
  const page = Object.assign({}, definition, {
    data: { ...definition.data },
    setData(value, callback) { Object.assign(this.data, value); if (callback) callback(); }
  });
  return {
    page, downloads, images, documents,
    response(value) { response = value; },
    service(value) { server = value; },
    offline(value) { fixture = value; },
    defer(callback) { deferNext = callback; }
  };
}

function event(id) { return { currentTarget: { dataset: { number: 3, id } } }; }

test('public image and PDF reopen from their own floor using the configured service', async () => {
  const x = setup();
  await x.page.onLoad({ topicId: '102', postNumber: '3' });
  const floor = x.page.data.posts.find((p) => p.postNumber === 3);
  assert.deepEqual(floor.attachments.map((a) => a.id), ['demo-image-1', 'demo-pdf-1']);
  await x.page.openAttachment(event('demo-image-1'));
  await x.page.openAttachment(event('demo-pdf-1'));
  assert.deepEqual(x.downloads.map((d) => d.url), [
    'http://127.0.0.1:8000/api/v1/attachments/demo-image-1/content',
    'http://127.0.0.1:8000/api/v1/attachments/demo-pdf-1/content'
  ]);
  assert.deepEqual(x.images[0].urls, ['wxfile://synthetic']);
  assert.equal(x.documents[0].filePath, 'wxfile://synthetic');
  assert.equal(x.documents[0].fileType, 'pdf');
  assert.equal(x.documents[0].showMenu, false);
  assert.equal(x.downloads[0].header, undefined);
});

test('withdrawal before opening refuses to download or invoke the native viewer', async () => {
  const x = setup();
  await x.page.onLoad({ topicId: '102', postNumber: '3' });
  const changed = JSON.parse(JSON.stringify(demo.discussion102));
  changed.posts.find((p) => p.postNumber === 3).attachments = [];
  x.response(changed);
  await x.page.openAttachment(event('demo-pdf-1'));
  assert.equal(x.downloads.length, 0);
  assert.equal(x.documents.length, 0);
  assert.match(x.page.data.notice, /撤下|不可用/);
});

test('external, mismatched, unknown or oversized attachment metadata is not actionable', async () => {
  const x = setup();
  const changed = JSON.parse(JSON.stringify(demo.discussion102));
  changed.posts.find((p) => p.postNumber === 3).attachments = [
    { id: 'external', name: '外部', mediaType: 'application/pdf', size: 10, contentPath: 'https://evil.example/file.pdf' },
    { id: 'different', name: '错误编号', mediaType: 'application/pdf', size: 10, contentPath: '/api/v1/attachments/other/content' },
    { id: 'large', name: '过大', mediaType: 'image/png', size: 2097153, contentPath: '/api/v1/attachments/large/content' },
    { id: 'wrong', name: '不支持', mediaType: 'text/html', size: 10, contentPath: '/api/v1/attachments/wrong/content' }
  ];
  x.response(changed);
  await x.page.onLoad({ topicId: '102', postNumber: '3' });
  assert.deepEqual(x.page.data.posts.find((p) => p.postNumber === 3).attachments, []);
  await x.page.openAttachment(event('external'));
  assert.equal(x.downloads.length, 0);
});

test('a late visibility check cannot open a file after leaving or changing services', async () => {
  for (const mode of ['hidden', 'server']) {
    const x = setup();
    await x.page.onLoad({ topicId: '102', postNumber: '3' });
    let finish;
    x.defer((options) => { finish = options.success; });
    const pending = x.page.openAttachment(event('demo-pdf-1'));
    await x.page.openAttachment(event('demo-pdf-1'));
    if (mode === 'hidden') x.page.onHide();
    else x.service('http://other');
    finish({ statusCode: 200, data: demo.discussion102 });
    await pending;
    assert.equal(x.downloads.length, 0);
    assert.equal(x.documents.length, 0);
    if (mode === 'server') {
      assert.equal(x.page.data.attachmentBusy, false);
      assert.equal(x.page.data.posts.length, 0);
      assert.match(x.page.data.message, /来源已变化/);
    }
  }
});

test('a mismatched discussion or floor response cannot authorize an attachment', async () => {
  for (const mode of ['topic', 'floor']) {
    const x = setup();
    await x.page.onLoad({ topicId: '102', postNumber: '3' });
    const changed = JSON.parse(JSON.stringify(demo.discussion102));
    if (mode === 'topic') changed.topic.id = 103;
    else changed.posts.find((p) => p.postNumber === 3).topicId = 103;
    x.response(changed);
    await x.page.openAttachment(event('demo-pdf-1'));
    assert.equal(x.downloads.length, 0);
  }
});

test('a downloaded file is not opened after the reader leaves the page', async () => {
  const x = setup();
  await x.page.onLoad({ topicId: '102', postNumber: '3' });
  let finish;
  global.wx.downloadFile = (options) => { finish = options.success; };
  const pending = x.page.openAttachment(event('demo-pdf-1'));
  await new Promise((resolve) => setImmediate(resolve));
  x.page.onHide();
  finish({ statusCode: 200, tempFilePath: 'wxfile://synthetic' });
  await pending;
  assert.equal(x.documents.length, 0);
});

test('offline fixture mode explains why attachment contents cannot be opened', async () => {
  const x = setup();
  x.offline(true);
  await x.page.onLoad({ topicId: '102', postNumber: '3' });
  await x.page.openAttachment(event('demo-image-1'));
  assert.equal(x.downloads.length, 0);
  assert.match(x.page.data.notice, /离线|连接网站/);
});

test('failed downloads and native preview errors give a retry message', async () => {
  const x = setup();
  await x.page.onLoad({ topicId: '102', postNumber: '3' });
  global.wx.downloadFile = ({ success }) => success({ statusCode: 404, tempFilePath: 'wxfile://error' });
  await x.page.openAttachment(event('demo-pdf-1'));
  assert.equal(x.documents.length, 0);
  assert.match(x.page.data.notice, /撤下|失败|重试/);
  global.wx.downloadFile = ({ success }) => success({ statusCode: 200, tempFilePath: 'wxfile://synthetic' });
  global.wx.openDocument = ({ fail }) => fail({ errMsg: 'no viewer' });
  await x.page.openAttachment(event('demo-pdf-1'));
  assert.match(x.page.data.notice, /打开|预览|重试/);
});
