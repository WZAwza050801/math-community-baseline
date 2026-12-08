"""正文 Markdown 子集：标题、强调、列表、引用、表格与反斜杠转义。"""

from site_app.textutil import parse_blocks, render_blocks


def _html(source: str) -> str:
    return render_blocks(parse_blocks(source))


def test_headings_map_to_h3_h4_h5():
    assert _html("# 一级\n\n## 二级\n\n### 三级") == "<h3>一级</h3><h4>二级</h4><h5>三级</h5>"


def test_four_hashes_stay_literal():
    assert _html("#### 四级") == "<p>#### 四级</p>"


def test_bold_italic_and_combined():
    rendered = _html("**粗** 与 *斜* 与 ***又粗又斜***")
    assert "<strong>粗</strong>" in rendered
    assert "<em>斜</em>" in rendered
    assert "<strong><em>又粗又斜</em></strong>" in rendered


def test_emphasis_keeps_formula_and_link_inside():
    rendered = _html("**记号 \\(x\\) 见 [讲义](https://example.org)**")
    assert rendered.startswith("<p><strong>")
    assert 'class="formula-scroll formula-inline"' in rendered
    assert '<a href="https://example.org">讲义</a>' in rendered


def test_bullet_and_ordered_lists():
    rendered = _html("- 甲\n- 乙\n\n1. 一\n2. 二")
    assert '<ul class="md-list"><li>甲</li><li>乙</li></ul>' in rendered
    assert '<ol class="md-list"><li>一</li><li>二</li></ol>' in rendered


def test_list_marker_needs_following_space():
    assert _html("-不是列表") == "<p>-不是列表</p>"
    assert _html("1.不是列表") == "<p>1.不是列表</p>"


def test_quote_merges_lines_and_keeps_paragraph_breaks():
    assert _html("> 引用一句\n> 继续\n>\n> 第二段") == (
        '<blockquote class="md-quote"><p>引用一句 继续</p><p>第二段</p></blockquote>'
    )


def test_table_renders_head_and_body():
    rendered = _html("| 列 | 值 |\n| --- | --- |\n| a | 1 |")
    assert '<div class="md-table"><table><thead><tr><th>列</th><th>值</th></tr></thead>' in rendered
    assert "<tbody><tr><td>a</td><td>1</td></tr></tbody>" in rendered


def test_table_requires_separator_row():
    assert _html("| 甲 | 乙 |\n| 丙 | 丁 |") == "<p>| 甲 | 乙 | | 丙 | 丁 |</p>"


def test_escaped_pipe_inside_table_cell():
    rendered = _html("| 记号 | 说明 |\n| --- | --- |\n| a \\| b | 或 |")
    assert "<td>a | b</td>" in rendered


def test_emphasis_closing_is_not_confused_by_escaped_star():
    assert _html("**a\\***") == "<p><strong>a*</strong></p>"
    assert _html("*a\\**") == "<p><em>a*</em></p>"


def test_escapes_render_literal_markers():
    assert _html("2 \\* 3 \\* 4") == "<p>2 * 3 * 4</p>"
    assert _html("反引号 \\` 不是代码") == "<p>反引号 ` 不是代码</p>"


def test_new_syntax_escapes_html_everywhere():
    source = (
        "# <img src=x onerror=alert(1)>\n\n"
        "> <script>alert(1)</script>\n\n"
        "- <b>x</b>\n\n"
        "| <i>h</i> |\n| --- |\n| <u>c</u> |"
    )
    rendered = _html(source)
    for tag in ("<img", "<script", "<b>", "<i>", "<u>"):
        assert tag not in rendered
    assert "&lt;img" in rendered and "&lt;script" in rendered


def test_unsafe_link_inside_list_stays_text():
    rendered = _html("- [点我](javascript:alert(1))")
    assert "javascript:" in rendered and "<a " not in rendered


def test_plain_prose_keeps_single_newline_collapse():
    assert parse_blocks("第一行\n第二行\n\n新的一段。") == [
        {"type": "paragraph", "inlines": [{"type": "text", "text": "第一行 第二行"}]},
        {"type": "paragraph", "inlines": [{"type": "text", "text": "新的一段。"}]},
    ]


def test_multiline_inline_code_still_one_paragraph():
    assert parse_blocks("`code\n$$x$$`") == [
        {"type": "paragraph", "inlines": [{"type": "code", "text": "code $$x$$"}]}
    ]


def test_editor_shaped_source_renders_expected_structure():
    """富文本编辑器序列化出来的源码，交给后端必须还原成同样的结构。"""
    source = (
        "表前一句\n\n"
        "| 列一 | 列二 |\n| --- | --- |\n| 值一 | \\(a^2+b^2=c^2\\) |\n\n"
        "# 小标题\n\n- 甲\n- 乙\n\n> 引用一句\n\n"
        "***又粗又斜*** 与 `code`"
    )
    rendered = _html(source)
    assert '<div class="md-table">' in rendered
    assert 'class="formula-scroll formula-inline"' in rendered
    assert "<h3>小标题</h3>" in rendered
    assert '<ul class="md-list"><li>甲</li><li>乙</li></ul>' in rendered
    assert '<blockquote class="md-quote"><p>引用一句</p></blockquote>' in rendered
    assert "<strong><em>又粗又斜</em></strong>" in rendered
    assert "<code>code</code>" in rendered


def test_block_marker_after_prose_starts_new_block():
    blocks = parse_blocks("引子一句话\n- 列表项")
    assert [block["type"] for block in blocks] == ["paragraph", "list"]
