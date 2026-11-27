import re
import sqlite3
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from site_app.main import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('SITE_ENV', 'test')
    monkeypatch.setenv('COMMUNITY_DB', str(tmp_path / 'writing.sqlite'))
    monkeypatch.setenv('DEMO_FIXTURES', '1')
    monkeypatch.setenv('SESSION_SECRET', 'isolated-writing-test-secret')
    monkeypatch.setenv('PUBLIC_ORIGIN', 'http://127.0.0.1:8000')
    with TestClient(create_app()) as instance:
        yield instance


def login(client, email):
    response = client.post('/api/v1/auth/login', json={'email': email, 'password': 'fixture-password'})
    assert response.status_code == 200
    return response.json()['token']


def csrf(page):
    assert page.headers['cache-control'] == 'private, no-store'
    return re.search(r'name="writeCsrf" value="([^"]+)"', page.text).group(1)


@pytest.mark.parametrize('kind', ['topic', 'reply'])
def test_form_rejects_missing_or_stale_session_and_preserves_draft(client, kind):
    login(client, 'lin.an@campus.example')
    page_path = '/communities/number-theory/compose' if kind == 'topic' else '/discussions/102/reply?postNumber=3'
    target = '/communities/number-theory/compose' if kind == 'topic' else '/discussions/102/reply'
    data = {'title': '合成测试标题', 'problemUid': 'Q-A', 'sourceMarkdown': '保留的合成草稿 <内容>',
            'postNumber': '3', 'excerpt': '仍需紧性假设', 'intentId': 'csrf-form-' + kind}
    old = csrf(client.get(page_path))
    denied = client.post(target, data=data)
    assert denied.status_code == 403 and '保留的合成草稿 &lt;内容&gt;' in denied.text
    login(client, 'qiao.bei@outside.example')
    denied = client.post(target, data={**data, 'writeCsrf': old})
    assert denied.status_code == 403 and '保留的合成草稿 &lt;内容&gt;' in denied.text
    assert '请核对当前账号后再次提交' in denied.text
    with sqlite3.connect(client.app.state.settings.db_path) as db:
        assert db.execute('SELECT COUNT(*) FROM posts WHERE source_markdown=?', (data['sourceMarkdown'],)).fetchone()[0] == 0
    new = csrf(denied)
    assert new != old
    response = client.post(target, data={**data, 'writeCsrf': new}, follow_redirects=False)
    assert response.status_code == 303
    repeat = client.post(target, data={**data, 'writeCsrf': new}, follow_redirects=False)
    assert repeat.status_code == 303
    with sqlite3.connect(client.app.state.settings.db_path) as db:
        assert db.execute('SELECT COUNT(*) FROM posts WHERE source_markdown=?', (data['sourceMarkdown'],)).fetchone()[0] == 1


@pytest.mark.parametrize('kind', ['topic', 'reply'])
def test_api_cookie_requires_csrf_and_bearer_remains_compatible(client, kind):
    token = login(client, 'lin.an@campus.example')
    page = client.get('/communities/number-theory/compose')
    valid = csrf(page)
    target = '/api/v1/discussions' if kind == 'topic' else '/api/v1/discussions/102/replies'
    data = {'communityId': 'number-theory', 'title': 'API 合成测试', 'sourceMarkdown': 'API 合成正文',
            'intentId': 'csrf-api-' + kind}
    denied = client.post(target, json=data)
    assert denied.status_code == 403
    assert client.post(target, headers={'X-CSRF-Token': 'wrong'}, json=data).status_code == 403
    with sqlite3.connect(client.app.state.settings.db_path) as db:
        assert db.execute('SELECT COUNT(*) FROM posts WHERE source_markdown=?', (data['sourceMarkdown'],)).fetchone()[0] == 0
    accepted = client.post(target, headers={'X-CSRF-Token': valid}, json=data)
    assert accepted.status_code == 200, accepted.text
    again = client.post(target, headers={'Authorization': 'Bearer ' + token}, json=data)
    assert again.status_code == 200 and again.json() == accepted.json()
    assert client.post(target, headers={'Authorization': 'Bearer invalid'}, json=data).status_code == 401


def test_csrf_is_available_without_demo_images_and_does_not_bypass_verification(client):
    login(client, 'wei.wei@campus.example')
    client.app.state.settings = replace(client.app.state.settings, env='production')
    page = client.get('/communities/number-theory/compose')
    value = csrf(page)
    assert 'data-image-csrf="' not in page.text or 'data-image-csrf=""' in page.text
    denied = client.post('/communities/number-theory/compose', data={
        'writeCsrf': value, 'title': '未验证测试', 'sourceMarkdown': '内容', 'intentId': 'unverified-csrf-test'})
    assert denied.status_code == 403 and '验证邮箱后才能发表' in denied.text
