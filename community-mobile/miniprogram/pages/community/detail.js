const { demo } = require('../../utils/logic');
const { origin, request } = require('../../utils/net');
const { readLifecycle } = require('../../utils/read_lifecycle');

function fixtureMode() {
  const app = getApp();
  return Boolean(app && app.globalData && app.globalData.useFixture);
}

const blank = { name: '', description: '', pinned: [], items: [], nextCursor: null,
  state: 'loading', message: '', loadingMore: false, moreError: '' };
const changed = { ...blank, state: 'error', message: '数据来源已变化，请刷新专题。' };
const validSlug = slug => typeof slug === 'string' && /^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$/.test(slug);
const validTopic = (topic, slug) => topic && Number.isSafeInteger(topic.id) && topic.id > 0 &&
  typeof topic.title === 'string' && topic.title.length > 0 && topic.communitySlug === slug;

function validPage(body, slug) {
  return body && body.slug === slug && typeof body.name === 'string' && body.name.length > 0 &&
    ['ok', 'unavailable'].includes(body.topicsState) && Array.isArray(body.pinned) && Array.isArray(body.items) &&
    body.pinned.every(topic => validTopic(topic, slug)) && body.items.every(topic => validTopic(topic, slug)) &&
    (body.nextCursor === null || (typeof body.nextCursor === 'string' && body.nextCursor.length > 0));
}

function fixtureCommunity(slug) {
  const community = demo.communities.groups.flatMap(group => group.communities).find(item => item.slug === slug);
  if (!community) return null;
  return { ...community, topicsState: 'ok', pinned: [],
    items: demo.home.topTopics.filter(topic => topic.communitySlug === slug), nextCursor: null };
}

function uniqueTopics(items, seen = new Set()) {
  return items.filter(item => !seen.has(item.id) && seen.add(item.id));
}

Page({
  data: { ...blank },
  ...readLifecycle(blank, changed),
  onLoad(query) {
    this.initRead();
    this.slug = typeof query.slug === 'string' ? query.slug : '';
    return this.reload();
  },
  async reload() {
    const ticket = this.beginRead();
    if (!validSlug(this.slug)) {
      this.setData({ ...changed, message: '专题链接不完整，请返回专题目录。', readLoading: false });
      return;
    }
    const result = ticket.fixture
      ? { ok: true, body: fixtureCommunity(this.slug) }
      : await request(`/api/v1/communities/${encodeURIComponent(this.slug)}`);
    if (!this.acceptRead(ticket)) return;
    const body = result.body;
    if (!result.ok || !validPage(body, this.slug) || body.topicsState !== 'ok') {
      this.setData({ ...changed, message: (result.error && result.error.message) || '专题讨论暂时不能读取，请稍后重试。', readLoading: false });
      return;
    }
    const seen = new Set();
    const pinned = uniqueTopics(body.pinned, seen);
    const items = uniqueTopics(body.items, seen);
    this.loadedServer = ticket.server;
    this.loadedFixture = ticket.fixture;
    this.setData({ name: body.name, description: typeof body.description === 'string' ? body.description : '',
      pinned, items, nextCursor: body.nextCursor, state: pinned.length || items.length || body.nextCursor ? 'ok' : 'empty',
      message: '', loadingMore: false, moreError: '', readLoading: false });
  },
  current() {
    if (!this.readVisible || this.data.readLoading || !['ok', 'empty'].includes(this.data.state)) return false;
    if (origin() !== this.loadedServer || fixtureMode() !== this.loadedFixture) {
      this.readEpoch++;
      this.setData({ ...changed, readLoading: false });
      return false;
    }
    return true;
  },
  onReachBottom() { return this.loadMore(); },
  async loadMore() {
    const cursor = this.data.nextCursor;
    if (!this.current() || this.loadedFixture || !cursor || this.data.loadingMore) return;
    const ticket = { epoch: this.readEpoch, server: this.loadedServer, fixture: false };
    this.setData({ loadingMore: true, moreError: '' });
    const result = await request(`/api/v1/communities/${encodeURIComponent(this.slug)}?cursor=${encodeURIComponent(cursor)}`);
    if (!this.acceptRead(ticket)) return;
    if (!result.ok || !validPage(result.body, this.slug) || result.body.topicsState !== 'ok') {
      if ([403, 404, 503].includes(result.status) ||
          (result.status === 409 && result.error && result.error.code === 'snapshot_expired') ||
          (result.ok && result.body && result.body.topicsState === 'unavailable')) {
        this.setData({ ...changed, message: '专题讨论已变化或暂时不可用，请刷新。', readLoading: false });
      } else {
        this.setData({ loadingMore: false, moreError: (result.error && result.error.message) || '加载更多失败，请重试。' });
      }
      return;
    }
    const seen = new Set();
    const pinned = uniqueTopics(result.body.pinned, seen);
    const retained = uniqueTopics(this.data.items, seen);
    const additional = uniqueTopics(result.body.items, seen);
    const items = retained.concat(additional);
    const repeated = result.body.nextCursor === cursor;
    const nextCursor = repeated ? null : result.body.nextCursor;
    this.setData({ pinned, items, loadingMore: false, nextCursor,
      state: pinned.length || items.length || nextCursor ? 'ok' : 'empty',
      moreError: repeated ? '专题分页异常，请刷新。' : '' });
  },
  back() { wx.navigateBack({ delta: 1 }); },
  compose() {
    if (!this.current()) return;
    wx.navigateTo({ url: `/pages/composer/index?mode=proof&communityId=${encodeURIComponent(this.slug)}` });
  },
  openTopic(event) {
    if (!this.current()) return;
    const id = Number(event.currentTarget.dataset.id);
    if (!Number.isSafeInteger(id) || id < 1 || ![...this.data.pinned, ...this.data.items].some(item => item.id === id)) return;
    wx.navigateTo({ url: `/pages/discussion/detail?topicId=${id}&postNumber=1` });
  }
});
