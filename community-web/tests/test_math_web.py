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


def test_display_delimiters_inside_inline_code_remain_literal():
    source = '代码 `$$x^2$$` 是例子，金额 $100。\n\n$$y^2$$\n\n```tex\n$$z^2$$\n```'
    blocks = parse_blocks(source)
    assert blocks == [
        {'type': 'paragraph', 'inlines': [
            {'type': 'text', 'text': '代码 '}, {'type': 'code', 'text': '$$x^2$$'},
            {'type': 'text', 'text': ' 是例子，金额 $100。'}]},
        {'type': 'formula', 'display': True, 'text': 'y^2'},
        {'type': 'code', 'text': '$$z^2$$'},
    ]
    rendered = render_blocks(blocks)
    assert '<code>$$x^2$$</code>' in rendered
    assert '<pre class="code-block"><code>$$z^2$$</code></pre>' in rendered
    assert rendered.count('class="formula-src"') == 1


def test_multiline_inline_code_and_separate_paragraph_formulas():
    wrapped_code = parse_blocks('`code\n$$x$$`')
    assert wrapped_code == [{'type': 'paragraph', 'inlines': [{'type': 'code', 'text': 'code $$x$$'}]}]
    separate = parse_blocks('未闭合 `code\n\n$$y$$\n\n尾部 ` 字符')
    assert any(block['type'] == 'formula' and block['text'] == 'y' for block in separate)
