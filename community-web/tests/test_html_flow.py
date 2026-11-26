import re

import pytest
from fastapi.testclient import TestClient

from site_app.main import create_app


def test_hidden_post_is_not_called_public(client):
    client.post(
        "/login",
        data={"email": "lin.an@campus.example", "password": "fixture-password"},
        follow_redirects=False,
    )
    page = client.get("/account/posts")
    assert page.status_code == 200
    assert "HIDDEN-TITLE-113，未公开" in page.text
    assert "HIDDEN-TITLE-113，已公开" not in page.text
    assert 'href="/discussions/113"' not in page.text
    assert "PRIVATE-FIXTURE-ONLY" not in page.text
    home = client.get("/")
    assert "HIDDEN-TITLE-113" not in home.text
    assert "PRIVATE-FIXTURE-ONLY" not in home.text
    hidden = client.get("/discussions/113")
    assert hidden.status_code == 404
    assert "HIDDEN-TITLE-113" not in hidden.text


def test_returned_draft_prefills_and_conflict_preserves_edits(client):
    author = client.post(
        "/api/v1/auth/login",
        json={"email": "lin.an@campus.example", "password": "fixture-password"},
    ).json()["token"]
    created = client.post(
        "/api/v1/discussions",
        headers={"Authorization": f"Bearer {author}"},
        json={
            "communityId": "number-theory",
            "title": "网页退回稿",
            "sourceMarkdown": "原稿 $$x^2$$ 和 <假设>。",
            "intentId": "html-returned-topic-01",
        },
    )
    assert created.status_code == 200
    topic_id = created.json()["topicId"]
    staff = client.post(
        "/api/v1/auth/login",
        json={"email": "s1@campus.example", "password": "fixture-password"},
    ).json()["token"]
    decision = client.post(
        f"/api/v1/staff/topics/{topic_id}/decision",
        headers={"Authorization": f"Bearer {staff}"},
        json={"action": "return", "reason": "请补充假设。", "expectedVersion": 1, "intentId": "html-return-01"},
    )
    assert decision.status_code == 200
    client.post("/login", data={"email": "lin.an@campus.example", "password": "fixture-password"})
    page = client.get("/account/posts")
    assert page.headers["cache-control"] == "private, no-store"
    assert "原稿 $$x^2$$ 和 &lt;假设&gt;。" in page.text
    client.post("/logout", follow_redirects=False)
    client.post("/login", data={"email": "qiao.bei@outside.example", "password": "fixture-password"})
    assert "原稿 $$x^2$$" not in client.get("/account/posts").text
    client.post("/logout", follow_redirects=False)
    client.post("/login", data={"email": "lin.an@campus.example", "password": "fixture-password"})

    conflict = client.post(
        f"/discussions/{topic_id}/revisions",
        data={"sourceMarkdown": "修订内容 <保留>", "expectedVersion": "1", "intentId": "html-conflict-01"},
    )
    assert conflict.status_code == 409
    assert conflict.headers["cache-control"] == "private, no-store"
    assert "修订内容 &lt;保留&gt;" in conflict.text
    assert "返回我的发表" in conflict.text

    saved = client.post(
        f"/discussions/{topic_id}/revisions",
        data={"sourceMarkdown": "修订内容 <保留>", "expectedVersion": "2", "intentId": "html-revision-01"},
        follow_redirects=False,
    )
    assert saved.status_code == 303
    assert "待审" in client.get("/account/posts").text


def test_html_login_compose_and_quote(client):
    login = client.post(
        "/login",
        data={"email": "lin.an@campus.example", "password": "fixture-password", "next": "/communities/number-theory/compose"},
        follow_redirects=False,
    )
    assert login.status_code == 303
    assert login.headers["location"] == "/communities/number-theory/compose"
    compose = client.get("/communities/number-theory/compose")
    assert compose.status_code == 200
    assert "发表证明" in compose.text
    posted = client.post(
        "/communities/number-theory/compose",
        data={
            "title": "页面上的证明讲解",
            "sourceMarkdown": "我在网页里写下这一步。",
            "problemUid": "Q-A",
            "intentId": "html-proof-01",
        },
        follow_redirects=False,
    )
    assert posted.status_code == 303
    mine = client.get("/account/posts")
    assert "页面上的证明讲解" in mine.text
    assert "待审" in mine.text
    client.post("/logout", follow_redirects=False)

    other = client.post(
        "/login",
        data={"email": "qiao.bei@outside.example", "password": "fixture-password"},
        follow_redirects=False,
    )
    assert other.status_code == 303
    reply_page = client.get("/discussions/102/reply?postNumber=3")
    assert "引用第 3 楼" in reply_page.text
    quoted = client.post(
        "/discussions/102/reply",
        data={
            "sourceMarkdown": "网页上的质疑：这一步是否还需要紧性假设？",
            "postNumber": "3",
            "excerpt": "仍需紧性假设",
            "intentId": "html-quote-01",
        },
        follow_redirects=False,
    )
    assert quoted.status_code == 303
    floor = client.get("/discussions/102")
    assert "网页上的质疑" in floor.text
    assert "仍需紧性假设" in floor.text


def test_register_page_reaches_mailbox(client):
    created = client.post(
        "/register",
        data={
            "email": "page.user@campus.example",
            "handle": "page-user",
            "nickname": "页面用户",
            "password": "mailbox-pass",
        },
        follow_redirects=False,
    )
    assert created.status_code == 303
    mailbox = client.get("/demo/mailbox")
    assert "page.user@campus.example" in mailbox.text
    assert "打开验证链接" in mailbox.text


def test_archive_editor_keeps_parent_pending_until_overall_evidence(client):
    client.post(
        "/login",
        data={"email": "r@campus.example", "password": "fixture-password"},
        follow_redirects=False,
    )
    editor = client.get("/staff/problems/Q-B")
    assert editor.status_code == 200
    assert "当前状态待核验" in editor.text or "待核验" in editor.text
    special = client.post(
        "/staff/problems/Q-B/events",
        data={
            "eventType": "formal_verification",
            "occurredOn": "2026-11",
            "datePrecision": "month",
            "scope": "special_case",
            "statementRef": "Q-B 特例",
            "sourceTitle": "页面上的特例核验",
            "sourceHref": "/sources/source-02",
            "intentId": "html-event-special-01",
        },
    )
    assert special.status_code == 200, special.text
    assert "页面上的特例核验" in special.text
    parent = client.get("/problems/Q-A")
    assert "当前状态待核验" in parent.text
    overall = client.post(
        "/staff/problems/Q-A/events",
        data={
            "eventType": "overall_verification",
            "occurredOn": "2026-11-24",
            "datePrecision": "day",
            "scope": "overall",
            "statementRef": "Q-A 原题",
            "sourceTitle": "页面总体核验",
            "sourceHref": "/sources/source-01",
            "affectsOverall": "1",
            "intentId": "html-event-overall-01",
        },
    )
    assert overall.status_code == 200, overall.text
    assert "已有总体核验" in client.get("/problems/Q-A").text
    event_id = re.search(r"(E\d+) Q-A 原题 页面总体核验", overall.text)
    assert event_id, overall.text
    retracted = client.post(
        "/staff/problems/Q-A/events",
        data={
            "eventType": "retraction",
            "occurredOn": "2026-11-24",
            "datePrecision": "day",
            "scope": "overall",
            "statementRef": "Q-A 原题",
            "sourceTitle": "撤回页面总体核验",
            "sourceHref": "/sources/source-01",
            "affectsOverall": "1",
            "supersedesId": event_id.group(1),
            "intentId": "html-event-retract-01",
        },
    )
    assert retracted.status_code == 200, retracted.text
    assert "当前状态待核验" in client.get("/problems/Q-A").text


def test_member_news_submission_stays_in_editor_queue(client):
    client.post(
        "/login",
        data={"email": "lin.an@campus.example", "password": "fixture-password"},
        follow_redirects=False,
    )
    page = client.get("/account/news")
    assert page.status_code == 200
    assert "投稿新闻" in page.text
    posted = client.post(
        "/account/news",
        data={
            "title": "页面投稿",
            "summary": "还不能上首页。",
            "body": "正文",
            "sourceName": "会员",
            "sourceUrl": "https://example.test/page-lead",
            "intentId": "html-news-submit-01",
        },
    )
    assert posted.status_code == 200, posted.text
    assert "已进入编辑草稿" in posted.text
    assert "页面投稿" not in client.get("/").text
    client.post("/logout", follow_redirects=False)
    client.post(
        "/login",
        data={"email": "e@campus.example", "password": "fixture-password"},
        follow_redirects=False,
    )
    queue = client.get("/staff/news")
    assert "页面投稿" in queue.text


def test_discussion_separates_report_block_logout_and_closure(client):
    guest = client.get("/discussions/102")
    assert "登录后可以举报或屏蔽" in guest.text
    assert "提交举报" not in guest.text
    assert "赞同这一楼" not in guest.text
    client.post(
        "/login",
        data={"email": "qiao.bei@outside.example", "password": "fixture-password"},
        follow_redirects=False,
    )
    floor = client.get("/discussions/102")
    assert "提交举报" in floor.text
    assert "屏蔽 林安" in floor.text
    assert "赞同这一楼" in floor.text
    assert "赞同 0" in floor.text
    liked = client.post(
        "/discussions/102/posts/3/like",
        data={"desired": "1"},
        follow_redirects=False,
    )
    assert liked.status_code == 303
    assert liked.headers["location"] == "/discussions/102#post-3"
    after = client.get("/discussions/102")
    assert "赞同 1" in after.text
    blocked = client.post(
        "/account/blocks",
        data={"handle": "lin-an", "next": "/discussions/102#post-1"},
        follow_redirects=False,
    )
    assert blocked.status_code == 303
    assert blocked.headers["location"] == "/discussions/102#post-1"
    managed = client.get("/account/blocks")
    assert "解除屏蔽 林安" in managed.text
    account = client.get("/account")
    assert "退出这一台设备" in account.text
    assert "注销社区账号" in account.text
    closure = client.get("/account/closure")
    assert "不是只退出这一台设备" in closure.text
    assert "不是只解除微信绑定" in closure.text


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SITE_ENV", "test")
    monkeypatch.setenv("COMMUNITY_DB", str(tmp_path / "site.sqlite"))
    monkeypatch.setenv("DEMO_FIXTURES", "1")
    monkeypatch.setenv("SESSION_SECRET", "test-secret")
    monkeypatch.setenv("PUBLIC_ORIGIN", "http://127.0.0.1:8000")
    with TestClient(create_app()) as test_client:
        yield test_client
