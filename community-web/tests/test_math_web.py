import pytest
from fastapi.testclient import TestClient

from site_app.main import create_app
from site_app.textutil import parse_blocks, render_blocks


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('SITE_ENV', 'test')
    monkeypatch.setenv('COMMUNITY_DB', str(tmp_path / 'site.sqlite'))
    monkeypatch.setenv('DEMO_FIXTURES', '1')
    monkeypatch.setenv('SESSION_SECRET', 'test-secret')
    monkeypatch.setenv('PUBLIC_ORIGIN', 'http://127.0.0.1:8000')
    with TestClient(create_app()) as test_client:
        yield test_client


def test_discussion_loads_local_math_assets_and_keeps_source_fallback(client):
    page = client.get('/discussions/102')
    assert page.status_code == 200
    assert '/static/vendor/katex/katex.min.css' in page.text
    assert '/static/vendor/katex/katex.min.js' in page.text
    assert '/static/math-render.js' in page.text
    assert '<code class="formula-src">' in page.text
    for path in ('/static/vendor/katex/katex.min.css', '/static/vendor/katex/katex.min.js', '/static/math-render.js'):
        assert client.get(path).status_code == 200


def test_source_markup_escapes_html_and_preserves_literal_code_and_money():
    blocks = parse_blocks('金额 $100。 `\\(x\\)`\n\n$$<img src=x onerror=alert(1)>$$')
    rendered = render_blocks(blocks)
    assert '$100' in rendered and '<code>\\(x\\)</code>' in rendered
    assert '&lt;img src=x onerror=alert(1)&gt;' in rendered
    assert '<img' not in rendered
