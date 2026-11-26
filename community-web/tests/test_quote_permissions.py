import sqlite3

import pytest
from fastapi.testclient import TestClient

from site_app.main import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('SITE_ENV', 'test')
    monkeypatch.setenv('COMMUNITY_DB', str(tmp_path / 'quote.sqlite'))
    monkeypatch.setenv('DEMO_FIXTURES', '1')
    monkeypatch.setenv('SESSION_SECRET', 'quote-isolated-test-secret')
    monkeypatch.setenv('PUBLIC_ORIGIN', 'http://127.0.0.1:8000')
    with TestClient(create_app()) as instance:
        yield instance


def login(client):
    response = client.post('/api/v1/auth/login', json={
        'email': 'qiao.bei@outside.example', 'password': 'fixture-password',
    })
    assert response.status_code == 200
    return {'Authorization': 'Bearer ' + response.json()['token']}


def other_public_floor(db):
    return db.execute('''
        SELECT t.id, p.post_number, p.source_markdown
        FROM topics t JOIN communities c ON c.id=t.community_id
        JOIN posts p ON p.topic_id=t.id
        WHERE t.id != 102 AND t.community_id != (SELECT community_id FROM topics WHERE id=102)
          AND t.state='published' AND t.visibility='public' AND c.visibility='public'
          AND p.state='published' AND length(p.source_markdown)>0
        ORDER BY t.id, p.post_number LIMIT 1
    ''').fetchone()


@pytest.mark.parametrize('mode', ['community', 'topic', 'withdrawn', 'floor'])
def test_reply_cannot_quote_nonpublic_source(client, mode):
    headers = login(client)
    with sqlite3.connect(client.app.state.settings.db_path) as db:
        source = other_public_floor(db)
        assert source is not None
        topic, number, text = source
        if mode == 'community':
            db.execute("UPDATE communities SET visibility='private' WHERE id=(SELECT community_id FROM topics WHERE id=?)", (topic,))
        elif mode == 'topic':
            db.execute("UPDATE topics SET visibility='private' WHERE id=?", (topic,))
        elif mode == 'withdrawn':
            db.execute("UPDATE topics SET state='withdrawn' WHERE id=?", (topic,))
        else:
            db.execute("UPDATE posts SET state='withdrawn' WHERE topic_id=? AND post_number=?", (topic, number))
        before_posts = db.execute('SELECT COUNT(*) FROM posts WHERE topic_id=102').fetchone()[0]
        before_notices = db.execute('SELECT COUNT(*) FROM notifications').fetchone()[0]
        db.commit()
    response = client.post('/api/v1/discussions/102/replies', headers=headers, json={
        'sourceMarkdown': '合成回复', 'intentId': 'quote-hidden-' + mode,
        'quoteRef': {'topicId': topic, 'postNumber': number},
    })
    assert response.status_code == 404
    assert text not in response.text
    with sqlite3.connect(client.app.state.settings.db_path) as db:
        assert db.execute('SELECT COUNT(*) FROM posts WHERE topic_id=102').fetchone()[0] == before_posts
        assert db.execute('SELECT COUNT(*) FROM notifications').fetchone()[0] == before_notices


def test_public_cross_topic_quote_and_duplicate_retry(client):
    headers = login(client)
    with sqlite3.connect(client.app.state.settings.db_path) as db:
        topic, number, text = other_public_floor(db)
    body = {
        'sourceMarkdown': '合成跨讨论引用回复', 'intentId': 'quote-public-cross-topic',
        'quoteRef': {'topicId': topic, 'postNumber': number, 'excerpt': text[:8]},
    }
    first = client.post('/api/v1/discussions/102/replies', headers=headers, json=body)
    assert first.status_code == 200, first.text
    retry = client.post('/api/v1/discussions/102/replies', headers=headers, json=body)
    assert retry.status_code == 200
    assert retry.json() == first.json()
    posts = client.get('/api/v1/discussions/102').json()['posts']
    reply = next(post for post in posts if post['postNumber'] == first.json()['postNumber'])
    assert reply['quoteRef']['topicId'] == topic
    assert reply['quoteRef']['postNumber'] == number
    assert reply['quoteRef']['excerpt'] == text[:8]
