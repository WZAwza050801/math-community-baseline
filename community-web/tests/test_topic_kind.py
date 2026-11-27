import sqlite3

import pytest
from fastapi.testclient import TestClient

from site_app.db import init_db
from site_app.main import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('SITE_ENV', 'test')
    monkeypatch.setenv('COMMUNITY_DB', str(tmp_path / 'site.sqlite'))
    monkeypatch.setenv('DEMO_FIXTURES', '1')
    monkeypatch.setenv('SESSION_SECRET', 'test-secret')
    monkeypatch.setenv('PUBLIC_ORIGIN', 'http://127.0.0.1:8000')
    with TestClient(create_app()) as result:
        yield result


def login(client, email):
    result = client.post('/api/v1/auth/login', json={'email': email, 'password': 'fixture-password'})
    assert result.status_code == 200
    return {'Authorization': 'Bearer ' + result.json()['token']}


@pytest.mark.parametrize('kind', ['discussion', 'proof_attempt', 'new_question'])
def test_kind_survives_review_and_appears_only_when_public(client, kind):
    author = login(client, 'lin.an@campus.example')
    payload = {'communityId': 'number-theory', 'title': '合成主题', 'sourceMarkdown': '合成正文',
               'topicKind': kind, 'intentId': 'topic-kind-' + kind}
    first = client.post('/api/v1/discussions', headers=author, json=payload)
    assert first.status_code == 200
    topic_id = first.json()['topicId']
    retry = client.post('/api/v1/discussions', headers=author, json=payload)
    assert retry.json()['topicId'] == topic_id
    changed = client.post('/api/v1/discussions', headers=author,
                          json={**payload, 'topicKind': 'proof_attempt' if kind != 'proof_attempt' else 'discussion'})
    assert changed.status_code == 409
    assert client.get(f'/api/v1/discussions/{topic_id}').status_code == 404
    mine = client.get('/api/v1/me/posts', headers=author).json()['topics']
    assert next(item for item in mine if item['topicId'] == topic_id)['topicKind'] == kind
    staff = login(client, 's1@campus.example')
    reviewed = client.post(f'/api/v1/staff/topics/{topic_id}/decision', headers=staff,
                           json={'action': 'approve', 'reason': '合成审核', 'expectedVersion': 1,
                                 'intentId': 'approve-kind-' + kind})
    assert reviewed.status_code == 200
    assert client.get(f'/api/v1/discussions/{topic_id}').json()['topic']['topicKind'] == kind
    listing = client.get('/api/v1/communities/number-theory?sort=new').json()
    assert next(item for item in listing['items'] if item['id'] == topic_id)['topicKind'] == kind
    assert client.get('/api/v1/problems/Q-A').json()['overallStatus'] == 'pending_verification'


def test_legacy_and_invalid_topic_kinds(client):
    author = login(client, 'lin.an@campus.example')
    base = {'communityId': 'number-theory', 'title': '旧版主题', 'sourceMarkdown': '合成正文'}
    created = client.post('/api/v1/discussions', headers=author, json={**base, 'intentId': 'legacy-kind'})
    assert created.status_code == 200
    item = next(row for row in client.get('/api/v1/me/posts', headers=author).json()['topics']
                if row['topicId'] == created.json()['topicId'])
    assert item['topicKind'] is None
    assert client.get('/api/v1/discussions/102').json()['topic']['topicKind'] is None
    for index, value in enumerate(['proof', '', 1, False, [], {}]):
        invalid = client.post('/api/v1/discussions', headers=author,
                              json={**base, 'topicKind': value, 'intentId': f'invalid-kind-{index}'})
        assert invalid.status_code == 422


def test_migration_preserves_old_topics_without_inventing_kind(tmp_path):
    path = tmp_path / 'old.sqlite'
    init_db(path)
    with sqlite3.connect(path) as conn:
        columns = {row[1] for row in conn.execute('PRAGMA table_info(topics)')}
        if 'topic_kind' in columns:
            conn.execute('ALTER TABLE topics DROP COLUMN topic_kind')
        conn.execute("INSERT INTO topics (id, community_id, title, author_id, state, visibility, views_known, version) "
                     "VALUES (42, 'old', '旧主题', 'old-user', 'pending', 'public', 0, 1)")
    init_db(path)
    init_db(path)
    with sqlite3.connect(path) as conn:
        assert conn.execute('SELECT title, topic_kind FROM topics WHERE id = 42').fetchone() == ('旧主题', None)
