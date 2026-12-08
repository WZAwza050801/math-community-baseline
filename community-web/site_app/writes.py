"""账号、发帖、审核、举报和档案编辑。真实论坛未接入时，这些写入只存在于本地演示库。"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone

from pathlib import Path
from urllib.parse import urlencode

from anyio import CapacityLimiter, to_thread
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool

from site_app.db import hash_password, reindex
from site_app.errors import ApiError
from site_app.image_uploads import MAX_UPLOAD_BYTES, normalize_png
from site_app import pilot_mail
from site_app.read_api import _basis_source_available, _discussion_source_floor, _public_floor, _public_topic, derived_overall, news_source_href, problem_detail, problem_list
from site_app.textutil import parse_blocks, render_blocks

_pages = Jinja2Templates(directory=str(Path(__file__).resolve().parent / "templates"))
STATE_LABELS = {
    "pending": "待审",
    "needs_revision": "退回",
    "published": "已公开",
    "draft": "草稿",
    "withdrawn": "已撤下",
}
NEWS_STATES = {"draft": "草稿", "published": "已发布", "withdrawn": "已撤下"}

HANDLE = re.compile(r"^[a-z0-9-]{3,32}$")
INTENT = re.compile(r"^[A-Za-z0-9_-]{8,80}$")
ALLOWED_DOMAINS = ("@campus.example", "@outside.example")
SUPPORT_EMAIL = "support@campus.example"
CLOSURE_CONFIRMATION = "注销社区账号"
CLOSURE_EFFECT = (
    "这将注销整个社区账号。网页、小程序和 App 上的登录会一起失效。"
    "已公开的帖子和楼层仍保留在原作者名下。"
    "这不是只退出这一台设备，也不是只解除微信绑定。"
    f"演示环境不会向外发送邮件。支持联系 {SUPPORT_EMAIL}。"
)


def install(app: FastAPI) -> None:
    campus_workers = CapacityLimiter(4)

    async def run_campus(operation, request, payload):
        return await to_thread.run_sync(operation, request, payload, limiter=campus_workers)

    def campus(request):
        return request.app.state.settings.env == "staging"

    @app.post("/api/v1/auth/register")
    async def register(request: Request):
        payload = await _body(request)
        if campus(request):
            return await run_campus(_campus_register, request, payload)
        with _db(request) as conn:
            return _run(conn, lambda: _register(conn, payload))

    @app.post("/api/v1/auth/verify")
    async def verify(request: Request):
        payload = await _body(request)
        if campus(request):
            return await run_campus(_campus_verify, request, payload)
        with _db(request) as conn:
            return _run(conn, lambda: _verify(conn, payload))

    @app.post("/api/v1/auth/resend-verification")
    async def resend_verification(request: Request):
        if not campus(request):
            raise ApiError(404, "not_found", "没有这个地址。")
        return await run_campus(_campus_resend, request, await _body(request))

    @app.post("/api/v1/auth/login")
    async def login(request: Request):
        payload = await _body(request)
        result = await (run_campus(_authenticate, request, payload) if campus(request)
                        else run_in_threadpool(_authenticate, request, payload))
        response = JSONResponse(result)
        response.set_cookie("session", result["token"], httponly=True, samesite="lax", path="/")
        return response

    @app.post("/api/v1/auth/logout")
    def logout(request: Request):
        with _db(request) as conn:
            user = _optional_user(conn, request)
            if user:
                conn.execute("DELETE FROM sessions WHERE token = ?", (user["token"],))
        response = JSONResponse({"ok": True, "accountClosed": False})
        response.delete_cookie("session", path="/")
        return response

    @app.post("/api/v1/account/closure")
    async def close_account(request: Request):
        payload = await _body(request)
        with _db(request) as conn:
            actor = _optional_user(conn, request)
            body = _run(conn, lambda: _close_account(conn, payload, actor))
        response = JSONResponse(body)
        response.delete_cookie("session", path="/")
        return response

    @app.get("/api/v1/account/closures/{closure_id}")
    def closure_receipt(closure_id: str, request: Request):
        with _db(request) as conn:
            row = conn.execute("SELECT * FROM account_closures WHERE id = ?", (closure_id,)).fetchone()
        if row is None:
            raise ApiError(404, "not_found", "没有这张注销回执。")
        return _closure_body(row)

    @app.get("/api/v1/me/blocks")
    def my_blocks(request: Request):
        try:
            with _db(request) as conn:
                user = _require_user(conn, request)
                rows = conn.execute(
                    """
                    SELECT u.handle, u.nickname FROM blocks b
                    JOIN users u ON u.forum_user_id = b.blocked_id
                    WHERE b.blocker_id = ?
                    ORDER BY u.handle
                    """,
                    (user["forum_user_id"],),
                ).fetchall()
        except ApiError as exc:
            return JSONResponse(exc.body(), status_code=exc.status, headers={"Cache-Control": "private, no-store"})
        return JSONResponse({"items": [{"handle": row["handle"], "nickname": row["nickname"]} for row in rows]},
                            headers={"Cache-Control": "private, no-store"})

    @app.get("/api/v1/demo/mailbox")
    def mailbox(request: Request):
        if not request.app.state.settings.demo_fixtures:
            raise ApiError(404, "not_found", "没有这个地址。")
        with _db(request) as conn:
            rows = conn.execute(
                """
                SELECT u.email, t.purpose, t.token, t.consumed
                FROM email_tokens t JOIN users u ON u.forum_user_id = t.forum_user_id
                ORDER BY t.token
                """
            ).fetchall()
        return {"items": [dict(row) for row in rows]}

    @app.get("/api/v1/me")
    def me(request: Request):
        with _db(request) as conn:
            user = _require_user(conn, request)
            return _public_self(user)

    @app.get("/api/v1/me/posts")
    def my_posts(request: Request):
        with _db(request) as conn:
            user = _require_user(conn, request)
            body = _my_posts(conn, user)
        return JSONResponse(body, headers={"Cache-Control": "private, no-store"})

    @app.get("/api/v1/me/submissions/{kind}/{intent_id}")
    def my_submission(kind: str, intent_id: str, request: Request):
        with _db(request) as conn:
            user = _require_user(conn, request)
            body = _submission_status(conn, user, kind, intent_id)
        return JSONResponse(body, headers={"Cache-Control": "private, no-store"})

    @app.get("/api/v1/me/reputation")
    def my_reputation(request: Request):
        with _db(request) as conn:
            user = _require_user(conn, request)
            body = _reputation(conn, user, include_private=True)
        return JSONResponse(body, headers={"Cache-Control": "private, no-store"})

    @app.get("/api/v1/me/notifications")
    def my_notifications(request: Request):
        with _db(request) as conn:
            user = _require_user(conn, request)
            rows = conn.execute(
                "SELECT * FROM notifications WHERE user_id = ? ORDER BY created_at, id",
                (user["forum_user_id"],),
            ).fetchall()
        return JSONResponse(
            {"items": [_notification(row) for row in rows]},
            headers={"Cache-Control": "private, no-store"},
        )

    @app.post("/api/v1/me/notifications/{notification_id}/read")
    def read_notification(notification_id: str, request: Request):
        with _db(request) as conn:
            user = _require_user(conn, request)
            return _run(conn, lambda: _mark_read(conn, user, notification_id))

    @app.put("/api/v1/me")
    async def update_me(request: Request):
        payload = await _body(request)
        with _db(request) as conn:
            user = _require_user(conn, request)
            return _run(conn, lambda: _update_profile(conn, user, payload))

    @app.get("/api/v1/users/{handle}")
    def public_user(handle: str, request: Request):
        with _db(request) as conn:
            body = _public_profile(conn, handle)
        return JSONResponse(body, headers={"Cache-Control": "no-store"})

    @app.post("/api/v1/discussions")
    async def create_discussion(request: Request):
        payload = await _body(request)
        with _db(request) as conn:
            user = _require_user(conn, request)
            if not request.headers.get("authorization", "").lower().startswith("bearer "):
                _check_staff_csrf(user, {"csrf": request.headers.get("x-csrf-token")})
            return _run(conn, lambda: _create_topic(conn, user, payload))

    @app.post("/api/v1/me/attachment-drafts/{upload_intent}")
    async def upload_attachment_draft(upload_intent: str, request: Request):
        if request.app.state.settings.env not in {"dev", "test"}:
            raise ApiError(404, "not_found", "本机图片上传暂不可用。")
        if not INTENT.fullmatch(upload_intent):
            raise ApiError(422, "invalid_field", "图片请求标识无效。")
        with _db(request) as conn:
            _require_image_uploader(conn, request)
        if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "image/png":
            raise ApiError(415, "unsupported_media", "目前只支持 PNG 图片。")
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > MAX_UPLOAD_BYTES:
                raise ApiError(413, "image_too_large", "图片超过 2 MB，请缩小后再试。")
            raw.extend(chunk)
        normalized = await run_in_threadpool(normalize_png, bytes(raw))
        digest = hashlib.sha256(raw).hexdigest()
        with _db(request) as conn:
            result = _run(conn, lambda: _stage_image(conn, _require_image_uploader(conn, request), upload_intent, digest, normalized))
        return JSONResponse(result, headers={"Cache-Control": "private, no-store"})

    @app.delete("/api/v1/me/attachment-drafts/{attachment_id}")
    async def delete_attachment_draft(attachment_id: str, request: Request):
        if request.app.state.settings.env not in {"dev", "test"}:
            raise ApiError(404, "not_found", "本机图片上传暂不可用。")
        with _db(request) as conn:
            result = _run(conn, lambda: _discard_staged_image(conn, _require_image_uploader(conn, request), attachment_id))
        return JSONResponse(result, headers={"Cache-Control": "private, no-store"})

    @app.post("/api/v1/discussions/{topic_id}/replies")
    async def reply(topic_id: int, request: Request):
        payload = await _body(request)
        with _db(request) as conn:
            user = _require_user(conn, request)
            if not request.headers.get("authorization", "").lower().startswith("bearer "):
                _check_staff_csrf(user, {"csrf": request.headers.get("x-csrf-token")})
            return _run(conn, lambda: _reply(conn, user, topic_id, payload))

    @app.post("/api/v1/discussions/{topic_id}/revisions")
    async def revise(topic_id: int, request: Request):
        payload = await _body(request)
        with _db(request) as conn:
            user = _require_user(conn, request)
            if not request.headers.get("authorization", "").lower().startswith("bearer "):
                _check_staff_csrf(user, {"csrf": request.headers.get("x-csrf-token")})
            return _run(conn, lambda: _revise(conn, user, topic_id, payload))

    @app.post('/api/v1/discussions/{topic_id}/posts/{post_number}/corrections')
    async def correct_post(topic_id: int, post_number: int, request: Request):
        payload = await _body(request)
        with _db(request) as conn:
            user = _require_user(conn, request)
            if not request.headers.get('authorization', '').lower().startswith('bearer '):
                _check_staff_csrf(user, {'csrf': request.headers.get('x-csrf-token')})
            result = _run(conn, lambda: _correct_post(conn, user, topic_id, post_number, payload))
        return JSONResponse(result, headers={'Cache-Control': 'private, no-store'})

    @app.get('/api/v1/staff/corrections')
    def staff_corrections(request: Request):
        with _db(request) as conn:
            user = _require_user(conn, request)
            _require_role(user, 'staff')
            items = _pending_corrections(conn)
        return JSONResponse({'items': items}, headers={'Cache-Control': 'private, no-store'})

    @app.get('/api/v1/me/corrections')
    def my_corrections(request: Request):
        with _db(request) as conn:
            user = _require_user(conn, request)
            items = _my_corrections(conn, user)
        return JSONResponse({'items': items}, headers={'Cache-Control': 'private, no-store'})

    @app.post('/api/v1/staff/corrections/{correction_id}/decision')
    async def review_correction(correction_id: int, request: Request):
        payload = await _body(request)
        with _db(request) as conn:
            user = _require_user(conn, request)
            _require_role(user, 'staff')
            if not request.headers.get('authorization', '').lower().startswith('bearer '):
                _check_staff_csrf(user, {'csrf': request.headers.get('x-csrf-token')})
            result = _run(conn, lambda: _review_correction(conn, user, correction_id, payload))
        return JSONResponse(result, headers={'Cache-Control': 'private, no-store'})

    @app.post("/api/v1/discussions/{topic_id}/posts/{post_number}/like")
    async def like(topic_id: int, post_number: int, request: Request):
        try:
            payload = await _body(request)
            with _db(request) as conn:
                user = _require_user(conn, request)
                if not request.headers.get('authorization', '').lower().startswith('bearer '):
                    _check_staff_csrf(user, {'csrf': request.headers.get('x-csrf-token')})
                result = _run(conn, lambda: _like(conn, user, topic_id, post_number, payload))
        except ApiError as exc:
            return JSONResponse(exc.body(), status_code=exc.status, headers={'Cache-Control': 'private, no-store'})
        return JSONResponse(result, headers={'Cache-Control': 'private, no-store'})

    @app.get('/api/v1/me/discussions/{topic_id}/likes')
    def my_discussion_likes(topic_id: int, request: Request):
        try:
            with _db(request) as conn:
                user = _require_user(conn, request)
                if request.app.state.settings.demo_fixtures and request.headers.get('x-demo-forum', 'ok') == 'down':
                    raise ApiError(503, 'forum_unavailable', '讨论暂时不能核对，请稍后再试。')
                if not 1 <= topic_id <= 2**63 - 1 or _public_topic(conn, topic_id) is None:
                    raise ApiError(404, 'not_found', '这个讨论已经撤下或不存在。')
                rows = conn.execute(
                    "SELECT l.post_number FROM likes l JOIN posts p ON p.topic_id = l.topic_id AND p.post_number = l.post_number "
                    "WHERE l.user_id = ? AND l.topic_id = ? AND p.state = 'published' ORDER BY l.post_number",
                    (user['forum_user_id'], topic_id),
                ).fetchall()
                body = {'topicId': topic_id, 'likedPostNumbers': [row['post_number'] for row in rows]}
        except ApiError as exc:
            return JSONResponse(exc.body(), status_code=exc.status, headers={'Cache-Control': 'private, no-store'})
        return JSONResponse(body, headers={'Cache-Control': 'private, no-store'})

    @app.get("/api/v1/staff/topics")
    def staff_topics(request: Request):
        with _db(request) as conn:
            user = _require_user(conn, request)
            _require_role(user, "staff")
            rows = conn.execute(
                """
                SELECT id, title, state, version, author_id, review_reason
                FROM topics WHERE state IN ('pending', 'needs_revision')
                ORDER BY id
                """
            ).fetchall()
        return {"items": [dict(row) for row in rows]}

    @app.post("/api/v1/staff/topics/{topic_id}/decision")
    async def review_topic(topic_id: int, request: Request):
        payload = await _body(request)
        with _db(request) as conn:
            user = _require_user(conn, request)
            _require_role(user, "staff")
            if not request.headers.get("authorization", "").lower().startswith("bearer "):
                _check_staff_csrf(user, {"csrf": request.headers.get("x-csrf-token")})
            return _run(conn, lambda: _review_topic(conn, user, topic_id, payload))

    @app.post("/api/v1/reports")
    async def report(request: Request):
        payload = await _body(request)
        with _db(request) as conn:
            user = _require_user(conn, request)
            if not request.headers.get("authorization", "").lower().startswith("bearer "):
                _check_staff_csrf(user, {"csrf": request.headers.get("x-csrf-token")})
            return _run(conn, lambda: _report(conn, user, payload))

    @app.post("/api/v1/staff/decisions")
    async def decide(request: Request):
        payload = await _body(request)
        with _db(request) as conn:
            user = _require_user(conn, request)
            _require_role(user, "staff")
            return _run(conn, lambda: _decide(conn, user, payload))

    @app.post("/api/v1/me/appeals")
    async def appeal(request: Request):
        payload = await _body(request)
        try:
            with _db(request) as conn:
                user = _require_user(conn, request)
                if not request.headers.get('authorization', '').lower().startswith('bearer '):
                    _check_staff_csrf(user, {'csrf': request.headers.get('x-csrf-token')})
                result = _run(conn, lambda: _appeal(conn, user, payload))
        except ApiError as exc:
            return JSONResponse(exc.body(), status_code=exc.status, headers={'Cache-Control': 'private, no-store'})
        return JSONResponse(result, headers={'Cache-Control': 'private, no-store'})

    @app.post("/api/v1/staff/appeals/{appeal_id}/decisions")
    async def review_appeal(appeal_id: str, request: Request):
        payload = await _body(request)
        with _db(request) as conn:
            user = _require_user(conn, request)
            _require_role(user, "staff")
            return _run(conn, lambda: _review_appeal(conn, user, appeal_id, payload))

    @app.get("/api/v1/staff/users/{handle}/reputation")
    def staff_reputation(handle: str, request: Request):
        with _db(request) as conn:
            user = _require_user(conn, request)
            _require_role(user, "staff")
            subject = _user_by_handle(conn, handle)
            body = _reputation(conn, subject, include_private=True)
        return JSONResponse(body, headers={"Cache-Control": "private, no-store"})

    @app.get("/api/v1/me/reports")
    def my_report_list(request: Request):
        try:
            with _db(request) as conn:
                user = _require_user(conn, request)
                items = _my_report_receipts(conn, user)
        except ApiError as exc:
            return JSONResponse(exc.body(), status_code=exc.status, headers={"Cache-Control": "private, no-store"})
        return JSONResponse({"items": items}, headers={"Cache-Control": "private, no-store"})

    def block_api(request: Request, handle: str, enabled: bool):
        try:
            with _db(request) as conn:
                user = _require_user(conn, request)
                if not request.headers.get('authorization', '').lower().startswith('bearer '):
                    _check_staff_csrf(user, {'csrf': request.headers.get('x-csrf-token')})
                result = _run(conn, lambda: _block(conn, user, handle, enabled))
        except ApiError as exc:
            return JSONResponse(exc.body(), status_code=exc.status, headers={'Cache-Control': 'private, no-store'})
        return JSONResponse(result, headers={'Cache-Control': 'private, no-store'})

    @app.put("/api/v1/me/blocks/{handle}")
    def block_user(handle: str, request: Request):
        return block_api(request, handle, True)

    @app.delete("/api/v1/me/blocks/{handle}")
    def unblock_user(handle: str, request: Request):
        return block_api(request, handle, False)

    @app.get("/api/v1/me/feed")
    def feed(request: Request):
        with _db(request) as conn:
            user = _require_user(conn, request)
            rows = conn.execute(
                """
                SELECT t.id, t.title FROM topics t
                JOIN communities c ON c.id = t.community_id
                WHERE t.state = 'published' AND t.visibility = 'public' AND c.visibility = 'public'
                  AND t.author_id NOT IN (
                    SELECT blocked_id FROM blocks WHERE blocker_id = ?
                  )
                ORDER BY t.id
                """,
                (user["forum_user_id"],),
            ).fetchall()
        return JSONResponse({"items": [dict(row) for row in rows]}, headers={"Cache-Control": "private, no-store"})

    @app.post("/api/v1/news/submissions")
    async def submit_news(request: Request):
        payload = await _body(request)
        with _db(request) as conn:
            user = _require_user(conn, request)
            _require_verified(user)
            return _run(conn, lambda: _submit_news(conn, user, payload))

    @app.get("/account/news")
    def news_submit_page(request: Request):
        with _db(request) as conn:
            user = _optional_user(conn, request)
            if user is None:
                return RedirectResponse("/login?next=/account/news", status_code=303)
            verified = bool(user["email_verified"])
        return _html(request, "news_submit.html", {"intent": _new_intent(), "blocked": not verified})

    @app.post("/account/news")
    async def news_submit_form(request: Request):
        payload = await _body(request)
        if not payload.get("intentId"):
            payload["intentId"] = _new_intent()
        try:
            with _db(request) as conn:
                user = _require_user(conn, request)
                _require_verified(user)
                saved = _run(conn, lambda: _submit_news(conn, user, payload))
        except ApiError as exc:
            return _html(
                request,
                "news_submit.html",
                {
                    "message": exc.message,
                    "intent": payload.get("intentId") or _new_intent(),
                    "blocked": False,
                    "title": payload.get("title", ""),
                    "summary": payload.get("summary", ""),
                    "body": payload.get("body", ""),
                    "sourceName": payload.get("sourceName", ""),
                    "sourceUrl": payload.get("sourceUrl", ""),
                },
                status=exc.status,
            )
        context = {"saved": saved, "intent": _new_intent(), "blocked": False}
        if saved.get("duplicate"):
            context.update({key: payload.get(key, "") for key in ("title", "summary", "body", "sourceName", "sourceUrl")})
            context["message"] = "该来源已有稿件，当前内容未作为新稿送出；请核对来源，正文已保留。"
        else:
            context["message"] = "已进入编辑草稿，还没有公开。"
        return _html(request, "news_submit.html", context)

    @app.get("/api/v1/staff/news")
    def staff_news(request: Request):
        with _db(request) as conn:
            user = _require_user(conn, request)
            _require_role(user, "news_editor")
            rows = conn.execute(
                """
                SELECT n.id, n.slug, n.title, n.state, n.version, n.source_url,
                       COALESCE(l.origin, 'editor') AS origin
                FROM news n
                LEFT JOIN news_leads l ON l.news_id = n.id
                WHERE n.state = 'draft'
                ORDER BY n.id
                """
            ).fetchall()
        return {"items": [dict(row) for row in rows]}

    @app.post("/api/v1/staff/news/ingest")
    async def ingest_news(request: Request):
        payload = await _body(request)
        with _db(request) as conn:
            user = _require_user(conn, request)
            _require_role(user, "news_editor")
            return _run(conn, lambda: _ingest_news(conn, user, payload))

    @app.get("/staff/news")
    def staff_news_page(request: Request, state: str = "draft", edit: str = "", notice: str = "",
                        page: int = 1, q: str = ""):
        return _staff_news_screen(request, state, edit=edit, notice=notice, page=page, query=q)

    @app.post("/staff/news")
    async def staff_news_form(request: Request):
        payload = await _body(request)
        state = _news_editor_state(payload.get("listState"))
        news_id = str(payload.get("newsId") or "")
        try:
            with _db(request) as conn:
                user = _require_user(conn, request)
                _require_role(user, "news_editor")
                _check_staff_csrf(user, payload)
                preview = payload.get("action") == "preview"
                result = None if preview else _run(conn, lambda: _save_news(conn, user, payload, news_id or None))
        except ApiError as exc:
            return _staff_news_screen(request, state, draft=payload, message=exc.message, status=exc.status)
        if preview:
            return _staff_news_screen(request, state, draft=payload, preview=True)
        return _news_editor_redirect(result["state"], edit=result["newsId"], notice="saved")

    @app.post("/staff/news/{news_id}/{action}")
    async def staff_news_action(news_id: str, action: str, request: Request):
        if action not in {"publish", "withdraw"}:
            raise ApiError(404, "not_found", "没有这个操作。")
        payload = await _body(request)
        state = _news_editor_state(payload.get("listState"))
        try:
            with _db(request) as conn:
                user = _require_user(conn, request)
                _require_role(user, "news_editor")
                _check_staff_csrf(user, payload)
                result = _run(conn, lambda: _publish_news(conn, news_id, payload, withdraw=action == "withdraw"))
        except ApiError as exc:
            return _staff_news_screen(request, state, message=exc.message, status=exc.status)
        return _news_editor_redirect(result["state"], edit=news_id, notice=result["state"])

    @app.post("/api/v1/staff/news")
    async def create_news(request: Request):
        payload = await _body(request)
        with _db(request) as conn:
            user = _require_user(conn, request)
            _require_role(user, "news_editor")
            return _run(conn, lambda: _save_news(conn, user, payload, news_id=None))

    @app.post("/api/v1/staff/news/{news_id}")
    async def update_news(news_id: str, request: Request):
        payload = await _body(request)
        with _db(request) as conn:
            user = _require_user(conn, request)
            _require_role(user, "news_editor")
            return _run(conn, lambda: _save_news(conn, user, payload, news_id=news_id))

    @app.post("/api/v1/staff/news/{news_id}/publish")
    async def publish_news(news_id: str, request: Request):
        payload = await _body(request)
        with _db(request) as conn:
            user = _require_user(conn, request)
            _require_role(user, "news_editor")
            return _run(conn, lambda: _publish_news(conn, news_id, payload, withdraw=False))

    @app.post("/api/v1/staff/news/{news_id}/withdraw")
    async def withdraw_news(news_id: str, request: Request):
        payload = await _body(request)
        with _db(request) as conn:
            user = _require_user(conn, request)
            _require_role(user, "news_editor")
            return _run(conn, lambda: _publish_news(conn, news_id, payload, withdraw=True))

    @app.post("/api/v1/staff/problems/{uid}/events")
    async def add_event(uid: str, request: Request):
        payload = await _body(request)
        with _db(request) as conn:
            user = _require_user(conn, request)
            return _run(conn, lambda: _add_event(conn, user, uid, payload))

    @app.post("/api/v1/staff/problems/{uid}/discussion-links")
    async def add_discussion_link(uid: str, request: Request):
        payload = await _body(request)
        with _db(request) as conn:
            user = _require_user(conn, request)
            _require_role(user, "archive_editor")
            if not request.headers.get("authorization", "").lower().startswith("bearer "):
                raise ApiError(403, "forbidden", "请使用编辑账号的授权会话。")
            result = _run(conn, lambda: _link_problem_discussion(conn, user, uid, payload))
        return JSONResponse(result, headers={"Cache-Control": "private, no-store"})

    @app.post("/api/v1/staff/problems/{uid}/discussion-links/{topic_id}/actions")
    async def change_discussion_link(uid: str, topic_id: int, request: Request):
        payload = await _body(request)
        with _db(request) as conn:
            user = _require_user(conn, request)
            _require_role(user, "archive_editor")
            if not request.headers.get("authorization", "").lower().startswith("bearer "):
                raise ApiError(403, "forbidden", "请使用编辑账号的授权会话。")
            result = _run(conn, lambda: _change_problem_discussion(conn, user, uid, topic_id, payload))
        return JSONResponse(result, headers={"Cache-Control": "private, no-store"})

    @app.get("/staff/problems")
    def staff_problems(request: Request):
        with _db(request) as conn:
            user = _optional_user(conn, request)
            if user is None or "archive_editor" not in set(json.loads(user["roles"])):
                return RedirectResponse("/login?next=/staff/problems", status_code=303)
            listing = problem_list(conn, "", cursor=None, limit=50)
        return _html(request, "staff_problems.html", {"listing": listing})

    @app.get("/staff/problems/{uid}")
    def staff_problem(uid: str, request: Request):
        with _db(request) as conn:
            user = _optional_user(conn, request)
            if user is None or "archive_editor" not in set(json.loads(user["roles"])):
                return RedirectResponse(f"/login?next=/staff/problems/{uid}", status_code=303)
            item = problem_detail(conn, "", uid)
            csrf = user["csrf"]
            link_context = _archive_link_context(conn, item["problemUid"])
        response = _html(request, "staff_problem.html", {"item": item, "intent": _new_intent(), "evidenceChainSupported": True,
                                                          "discussionLinkSupported": True, "linkCsrf": csrf, **link_context})
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.post("/staff/problems/{uid}/discussion-links")
    async def staff_discussion_link(uid: str, request: Request):
        payload = await _body(request)
        with _db(request) as conn:
            user = _require_user(conn, request)
            _require_role(user, "archive_editor")
            _check_staff_csrf(user, {"csrf": payload.get("linkCsrf")})
            try:
                result = _run(conn, lambda: _link_problem_discussion(conn, user, uid, payload))
                message = "已关联公开讨论楼层。" if result["created"] else "该楼层已经关联。"
                status = 200
            except ApiError as exc:
                message, status = exc.message, exc.status
            item = problem_detail(conn, "", uid)
            response = _html(request, "staff_problem.html", {
                "item": item, "intent": _new_intent(), "evidenceChainSupported": True,
                "discussionLinkSupported": True, "linkCsrf": user["csrf"],
                "linkDraft": payload, "message": message, **_archive_link_context(conn, item["problemUid"]),
            }, status=status)
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.post("/staff/problems/{uid}/discussion-links/{topic_id}/actions")
    async def staff_discussion_link_action(uid: str, topic_id: int, request: Request):
        payload = await _body(request)
        with _db(request) as conn:
            user = _require_user(conn, request)
            _require_role(user, "archive_editor")
            _check_staff_csrf(user, {"csrf": payload.get("linkCsrf")})
            try:
                result = _run(conn, lambda: _change_problem_discussion(conn, user, uid, topic_id, payload))
                message = "请求已处理，请查看当前关联状态。" if result["replayed"] else {
                    "withdraw": "关联已撤回。", "restore": "关联已恢复。", "correct": "关联楼层已更正。"
                }[payload["action"]]
                status = 200
            except ApiError as exc:
                message, status = exc.message, exc.status
            item = problem_detail(conn, "", uid)
            response = _html(request, "staff_problem.html", {
                "item": item, "intent": _new_intent(), "evidenceChainSupported": True,
                "discussionLinkSupported": True, "linkCsrf": user["csrf"], "message": message,
                "actionDraft": {**payload, "topicId": topic_id}, **_archive_link_context(conn, item["problemUid"]),
            }, status=status)
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.post("/staff/problems/{uid}/events")
    async def staff_problem_event(uid: str, request: Request):
        payload = await _body(request)
        if not payload.get("intentId"):
            payload["intentId"] = _new_intent()
        try:
            with _db(request) as conn:
                user = _require_user(conn, request)
                _run(conn, lambda: _add_event(conn, user, uid, payload))
                item = problem_detail(conn, "", uid)
        except ApiError as exc:
            with _db(request) as conn:
                viewer = _optional_user(conn, request)
                try:
                    item = problem_detail(conn, "", uid)
                except ApiError:
                    item = None
                can_link = viewer is not None and "archive_editor" in set(json.loads(viewer["roles"]))
                link_context = _archive_link_context(conn, item["problemUid"]) if can_link and item else {}
            response = _html(
                request,
                "staff_problem.html",
                {"item": item, "intent": payload.get("intentId") or _new_intent(), "message": exc.message,
                 "draft": payload, "evidenceChainSupported": True, "discussionLinkSupported": can_link,
                 "linkCsrf": viewer["csrf"] if can_link else "", **link_context},
                status=exc.status,
            )
            response.headers["Cache-Control"] = "private, no-store"
            return response
        can_link = "archive_editor" in set(json.loads(user["roles"]))
        with _db(request) as conn:
            link_context = _archive_link_context(conn, item["problemUid"]) if can_link else {}
        response = _html(request, "staff_problem.html", {"item": item, "intent": _new_intent(), "message": "已记入时间线。",
                         "evidenceChainSupported": True, "discussionLinkSupported": can_link,
                         "linkCsrf": user["csrf"] if can_link else "", **link_context})
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.get("/login")
    def login_page(request: Request, next: str = "/account"):
        return _html(request, "login.html", {"next": _safe_next(next)})

    @app.post("/login")
    async def login_form(request: Request):
        payload = await _body(request)
        try:
            result = await (run_campus(_authenticate, request, payload) if campus(request)
                            else run_in_threadpool(_authenticate, request, payload))
        except ApiError as exc:
            return _html(request, "login.html", {"message": exc.message, "next": _safe_next(str(payload.get("next", "")))}, status=exc.status)
        response = RedirectResponse(_safe_next(str(payload.get("next", ""))), status_code=303)
        response.set_cookie("session", result["token"], httponly=True, samesite="lax", path="/")
        return response

    @app.get("/register")
    def register_page(request: Request):
        return _html(request, "register.html", {})

    @app.post("/register")
    async def register_form(request: Request):
        payload = await _body(request)
        if campus(request):
            try:
                await run_campus(_campus_register, request, payload)
            except ApiError as exc:
                return _html(request, "register.html", {"message": exc.message}, status=exc.status)
            return RedirectResponse("/verify", status_code=303)
        try:
            with _db(request) as conn:
                _run(conn, lambda: _register(conn, payload))
        except ApiError as exc:
            return _html(request, "register.html", {"message": exc.message}, status=exc.status)
        return RedirectResponse("/demo/mailbox", status_code=303)

    @app.get("/demo/mailbox")
    def mailbox_page(request: Request):
        if not request.app.state.settings.demo_fixtures:
            raise ApiError(404, "not_found", "没有这个地址。")
        with _db(request) as conn:
            rows = conn.execute(
                """
                SELECT u.email, t.token, t.consumed FROM email_tokens t
                JOIN users u ON u.forum_user_id = t.forum_user_id
                WHERE t.purpose = 'verify' ORDER BY t.token
                """
            ).fetchall()
        return _html(request, "mailbox.html", {"items": [dict(row) for row in rows]})

    @app.get("/verify")
    def verify_page(request: Request, token: str = ""):
        if campus(request):
            return _html(request, "verify.html", {})
        try:
            with _db(request) as conn:
                _run(conn, lambda: _verify(conn, {"token": token}))
        except ApiError as exc:
            return _html(request, "verify.html", {"ok": False, "message": exc.message}, status=exc.status)
        return _html(request, "verify.html", {"ok": True})

    @app.post("/verify")
    async def verify_form(request: Request):
        if not campus(request):
            raise ApiError(404, "not_found", "没有这个地址。")
        payload = await _body(request)
        try:
            if payload.get("action") == "resend":
                await run_campus(_campus_resend, request, payload)
                return _html(request, "verify.html", {"notice": "如果该账号等待验证，验证码将发送到邮箱。"})
            await run_campus(_campus_verify, request, payload)
        except ApiError as exc:
            return _html(request, "verify.html", {"message": exc.message}, status=exc.status)
        return _html(request, "verify.html", {"ok": True})

    @app.post("/logout")
    def logout_page(request: Request):
        with _db(request) as conn:
            user = _optional_user(conn, request)
            if user:
                conn.execute("DELETE FROM sessions WHERE token = ?", (user["token"],))
        response = RedirectResponse("/", status_code=303)
        response.delete_cookie("session", path="/")
        return response

    @app.get("/account/blocks")
    def blocks_page(request: Request):
        with _db(request) as conn:
            user = _optional_user(conn, request)
            if user is None:
                response = RedirectResponse("/login?next=/account/blocks", status_code=303)
                response.headers['Cache-Control'] = 'private, no-store'
                return response
            rows = conn.execute(
                """
                SELECT u.handle, u.nickname FROM blocks b
                JOIN users u ON u.forum_user_id = b.blocked_id
                WHERE b.blocker_id = ?
                ORDER BY u.handle
                """,
                (user["forum_user_id"],),
            ).fetchall()
        response = _html(request, "blocks.html", {"items": [dict(row) for row in rows],
                                                   "blockCsrf": user['csrf'], "blockCsrfSupported": True})
        response.headers['Cache-Control'] = 'private, no-store'
        return response

    @app.post("/account/blocks")
    async def block_form(request: Request):
        payload = await _body(request)
        handle = str(payload.get("handle", "")).strip()
        nxt = _safe_next(str(payload.get("next", "/account/blocks")))
        try:
            with _db(request) as conn:
                user = _require_user(conn, request)
                _check_staff_csrf(user, {'csrf': payload.get('blockCsrf')}, '会话已变更，请核对当前账号后再次操作。')
                _run(conn, lambda: _block(conn, user, handle, True))
        except ApiError as exc:
            response = _html(request, "blocks.html", {"items": [], "message": exc.message,
                                                       "blockCsrfSupported": True}, status=exc.status)
            response.headers['Cache-Control'] = 'private, no-store'
            return response
        return RedirectResponse(nxt, status_code=303)

    @app.post("/account/blocks/remove")
    async def unblock_form(request: Request):
        payload = await _body(request)
        handle = str(payload.get("handle", "")).strip()
        try:
            with _db(request) as conn:
                user = _require_user(conn, request)
                _check_staff_csrf(user, {'csrf': payload.get('blockCsrf')}, '会话已变更，请核对当前账号后再次操作。')
                _run(conn, lambda: _block(conn, user, handle, False))
        except ApiError as exc:
            response = _html(request, "blocks.html", {"items": [], "message": exc.message,
                                                       "blockCsrfSupported": True}, status=exc.status)
            response.headers['Cache-Control'] = 'private, no-store'
            return response
        return RedirectResponse("/account/blocks", status_code=303)

    @app.get("/account/closure")
    def closure_page(request: Request):
        with _db(request) as conn:
            user = _optional_user(conn, request)
        return _html(
            request,
            "closure.html",
            {
                "email": user["email"] if user else "",
                "intent": _new_intent(),
                "effect": CLOSURE_EFFECT,
                "confirmation": CLOSURE_CONFIRMATION,
            },
        )

    @app.post("/account/closure")
    async def closure_form(request: Request):
        payload = await _body(request)
        try:
            with _db(request) as conn:
                actor = _optional_user(conn, request)
                body = _run(conn, lambda: _close_account(conn, payload, actor))
        except ApiError as exc:
            return _html(
                request,
                "closure.html",
                {
                    "message": exc.message,
                    "email": payload.get("email", ""),
                    "intent": payload.get("intentId") or _new_intent(),
                    "effect": CLOSURE_EFFECT,
                    "confirmation": CLOSURE_CONFIRMATION,
                },
                status=exc.status,
            )
        response = RedirectResponse(f"/account/closed?id={body['closureId']}", status_code=303)
        response.delete_cookie("session", path="/")
        return response

    @app.get("/account/closed")
    def closed_page(request: Request, id: str = ""):
        with _db(request) as conn:
            row = conn.execute("SELECT * FROM account_closures WHERE id = ?", (id,)).fetchone()
        if row is None:
            raise ApiError(404, "not_found", "没有这张注销回执。")
        return _html(request, "closed.html", {"receipt": _closure_body(row)})

    @app.get("/account")
    def account_page(request: Request):
        with _db(request) as conn:
            user = _optional_user(conn, request)
            if user is None:
                return RedirectResponse("/login?next=/account", status_code=303)
            unread = conn.execute(
                "SELECT COUNT(*) FROM notifications WHERE user_id = ? AND read_at IS NULL",
                (user["forum_user_id"],),
            ).fetchone()[0]
            corrections = _my_corrections(conn, user)
            session = conn.execute(
                "SELECT expires_at FROM sessions WHERE token = ?", (user["token"],)
            ).fetchone()
            overview = {
                "unread": unread,
                "correctionSupported": True,
                "email": user["email"],
                "campusEligible": bool(user["campus_eligible"]),
                "postCount": len(_my_posts(conn, user)["topics"]),
                "correctionCount": len(corrections),
                "pendingCorrections": sum(1 for item in corrections if item["state"] == "pending"),
                "reportCount": len(_my_report_receipts(conn, user)),
                "reputation": _reputation(conn, user, include_private=False),
                "sessionExpiresAt": session["expires_at"] if session else "",
            }
        return _html(request, "account.html", overview)

    @app.get("/account/profile")
    def profile_page(request: Request):
        with _db(request) as conn:
            user = _optional_user(conn, request)
            if user is None:
                return RedirectResponse("/login?next=/account/profile", status_code=303)
            profile = {
                "nickname": user["nickname"],
                "bio": user["bio"],
                "researchAreas": ", ".join(json.loads(user["research_areas"])),
                "campusEligible": bool(user["campus_eligible"]),
                "campusBadgeVisible": bool(user["campus_badge_visible"]),
                "email": user["email"],
                "emailVerified": bool(user["email_verified"]),
            }
        return _html(request, "profile.html", {"profile": profile})

    @app.post("/account/profile")
    async def profile_form(request: Request):
        payload = await _body(request)
        areas = [part.strip() for part in str(payload.get("researchAreas", "")).split(",") if part.strip()]
        body = {
            "nickname": payload.get("nickname"),
            "bio": payload.get("bio"),
            "researchAreas": areas,
            "campusBadgeVisible": str(payload.get("campusBadgeVisible", "")).lower() in {"1", "true", "on", "yes"},
        }
        try:
            with _db(request) as conn:
                user = _require_user(conn, request)
                eligible = bool(user["campus_eligible"])
                _run(conn, lambda: _update_profile(conn, user, body))
                handle = user["handle"]
        except ApiError as exc:
            return _html(
                request,
                "profile.html",
                {
                    "message": exc.message,
                    "profile": {
                        "nickname": body.get("nickname") or "",
                        "bio": body.get("bio") or "",
                        "researchAreas": ", ".join(areas),
                        "campusEligible": locals().get("eligible", False),
                        "campusBadgeVisible": body["campusBadgeVisible"],
                        "email": "",
                        "emailVerified": False,
                    },
                },
                status=exc.status,
            )
        return RedirectResponse(f"/users/{handle}", status_code=303)

    @app.get("/account/notifications")
    def notifications_page(request: Request):
        with _db(request) as conn:
            user = _optional_user(conn, request)
            if user is None:
                response = RedirectResponse("/login?next=/account/notifications", status_code=303)
                response.headers["Cache-Control"] = "private, no-store"
                return response
            rows = conn.execute(
                "SELECT * FROM notifications WHERE user_id = ? ORDER BY created_at DESC, id DESC",
                (user["forum_user_id"],),
            ).fetchall()
        response = _html(
            request,
            "notifications.html",
            {"items": [_notification(row) for row in rows]},
        )
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.post("/account/notifications/{notification_id}/read")
    def notification_read_form(notification_id: str, request: Request):
        try:
            with _db(request) as conn:
                user = _require_user(conn, request)
                item = _run(conn, lambda: _mark_read(conn, user, notification_id))
                row = conn.execute(
                    "SELECT * FROM notifications WHERE id = ?",
                    (notification_id,),
                ).fetchone()
        except ApiError as exc:
            response = _html(request, "notifications.html", {"items": [], "message": exc.message}, status=exc.status)
            response.headers["Cache-Control"] = "private, no-store"
            return response
        if row and row["topic_id"] and row["post_number"]:
            response = RedirectResponse(f"/discussions/{row['topic_id']}#post-{row['post_number']}", status_code=303)
        else:
            response = RedirectResponse("/account/notifications", status_code=303)
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.get("/users/{handle}")
    def public_profile_page(handle: str, request: Request):
        with _db(request) as conn:
            profile = _public_profile(conn, handle)
        response = _html(request, "user.html", {"profile": profile})
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/account/posts")
    def posts_page(request: Request, message: str = ""):
        with _db(request) as conn:
            user = _optional_user(conn, request)
            if user is None:
                return RedirectResponse("/login?next=/account/posts", status_code=303)
            topics = _my_posts(conn, user)["topics"]
        for topic in topics:
            topic["label"] = "未公开" if topic["state"] == "published" and not topic["publiclyListed"] else _topic_label(topic["state"], topic["visibility"])
        response = _html(request, "posts.html", {"topics": topics, "intent": _new_intent(), "message": message,
                                                  "writeCsrf": user['csrf'], "revisionCsrfSupported": True})
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.get("/account/reputation")
    def reputation_page(request: Request):
        with _db(request) as conn:
            user = _optional_user(conn, request)
            if user is None:
                response = RedirectResponse("/login?next=/account/reputation", status_code=303)
                response.headers['Cache-Control'] = 'private, no-store'
                return response
            reputation = _reputation(conn, user, include_private=True)
        response = _html(request, "reputation.html", {"reputation": reputation, "appealCsrf": user['csrf'],
                                                        "appealCsrfSupported": True})
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.post("/account/appeals")
    async def appeal_form(request: Request):
        payload = await _body(request)
        csrf = payload.pop('appealCsrf', '')
        try:
            with _db(request) as conn:
                user = _require_user(conn, request)
                _check_staff_csrf(user, {'csrf': csrf}, '会话已变更，理由已保留；请核对当前账号后再次提交。')
                result = _run(conn, lambda: _appeal(conn, user, payload))
        except ApiError as exc:
            response = _html(request, 'appeal_error.html', {'message': exc.message,
                'reason': str(payload.get('reason', '')), 'decisionId': str(payload.get('decisionId', ''))}, status=exc.status)
            response.headers['Cache-Control'] = 'private, no-store'
            return response
        if result['duplicate']:
            response = _html(request, 'appeal_error.html', {'message': '该处理决定已有申诉，本次理由未另行提交。',
                'reason': str(payload.get('reason', '')), 'decisionId': str(payload.get('decisionId', ''))})
            response.headers['Cache-Control'] = 'private, no-store'
            return response
        return RedirectResponse("/account/reputation", status_code=303)

    @app.get("/communities/{slug}/compose")
    def compose_page(request: Request, slug: str):
        with _db(request) as conn:
            community = _public_community(conn, slug)
        return _html(request, "compose.html", {"community": community, "intent": _new_intent(), "title": "", "problemUid": "", "body": "", "topicKindSupported": True})

    @app.post("/communities/{slug}/compose")
    async def compose_form(request: Request, slug: str):
        payload = await _body(request)
        csrf = payload.pop("writeCsrf", "")
        image_id = str(payload.pop("attachmentId", ""))
        if payload.get("topicKind") == "":
            payload.pop("topicKind")
        if image_id:
            payload["attachmentIds"] = [image_id]
        payload["communityId"] = slug
        try:
            with _db(request) as conn:
                user = _require_user(conn, request)
                _check_staff_csrf(user, {"csrf": csrf}, "会话已变更，内容已保留；请核对当前账号后再次提交。")
                _run(conn, lambda: _create_topic(conn, user, payload))
        except ApiError as exc:
            with _db(request) as conn:
                community = _public_community(conn, slug)
            return _html(
                request,
                "compose.html",
                {
                    "message": exc.message,
                    "community": community,
                    "intent": str(payload.get("intentId") or _new_intent()),
                    "title": payload.get("title", ""),
                    "problemUid": payload.get("problemUid", ""),
                    "topicKind": payload.get("topicKind", ""),
                    "topicKindSupported": True,
                    "body": payload.get("sourceMarkdown", ""),
                    "attachmentId": image_id,
                },
                status=exc.status,
            )
        return RedirectResponse("/account/posts?message=主题已提交", status_code=303)

    @app.get("/discussions/{topic_id}/reply")
    def reply_page(request: Request, topic_id: int, postNumber: int = 3):
        with _db(request) as conn:
            if _public_topic(conn, topic_id) is None:
                raise ApiError(404, "not_found", "这个楼层不能引用。")
            post = conn.execute(
                "SELECT source_markdown, state FROM posts WHERE topic_id = ? AND post_number = ?",
                (topic_id, postNumber),
            ).fetchone()
            if post is None or post["state"] != "published":
                raise ApiError(404, "not_found", "这个楼层不能引用。")
            excerpt = post["source_markdown"].strip().splitlines()[0][:40]
        response = _html(request, "reply.html", {"topicId": topic_id, "postNumber": postNumber, "excerpt": excerpt, "intent": _new_intent()})
        return response

    @app.post("/discussions/{topic_id}/reply")
    async def reply_form(request: Request, topic_id: int):
        payload = await _body(request)
        post_number = int(payload.get("postNumber") or 0)
        quote = {"topicId": topic_id, "postNumber": post_number, "excerpt": payload.get("excerpt", "")}
        body = {"sourceMarkdown": payload.get("sourceMarkdown", ""), "intentId": payload.get("intentId", ""), "quoteRef": quote}
        image_id = str(payload.get("attachmentId", ""))
        if image_id:
            body["attachmentIds"] = [image_id]
        try:
            with _db(request) as conn:
                user = _require_user(conn, request)
                _check_staff_csrf(user, {"csrf": payload.get("writeCsrf")}, "会话已变更，内容已保留；请核对当前账号后再次提交。")
                _run(conn, lambda: _reply(conn, user, topic_id, body))
        except ApiError as exc:
            response = _html(request, "reply.html", {"message": exc.message, "topicId": topic_id, "postNumber": post_number,
                              "excerpt": payload.get("excerpt", ""), "body": payload.get("sourceMarkdown", ""),
                              "intent": payload.get("intentId") or _new_intent(), "attachmentId": image_id}, status=exc.status)
            response.headers["Cache-Control"] = "private, no-store"
            return response
        return RedirectResponse(f"/discussions/{topic_id}#post-{post_number}", status_code=303)

    @app.post("/discussions/{topic_id}/report")
    async def report_form(request: Request, topic_id: int):
        payload = await _body(request)
        csrf = payload.pop('reportCsrf', '')
        payload["topicId"] = topic_id
        session_verified = False
        try:
            with _db(request) as conn:
                user = _require_user(conn, request)
                _check_staff_csrf(user, {'csrf': csrf}, '会话已变更，说明已保留；请核对当前账号后再次提交。')
                session_verified = True
                result = _run(conn, lambda: _report(conn, user, payload))
        except ApiError as exc:
            intent = str(payload.get("intentId") or "")
            previous = None
            if exc.code == "intent_conflict" and INTENT.fullmatch(intent):
                with _db(request) as conn:
                    user = _optional_user(conn, request)
                    if user is not None:
                        previous = _submission_status(conn, user, "report", intent).get("reportId")
            response = _html(request, "report_error.html", {
                "message": exc.message, "topicId": topic_id, "postNumber": payload.get("postNumber", ""),
                "note": payload.get("note", ""), "ruleCode": payload.get("ruleCode", ""),
                "intent": intent if INTENT.fullmatch(intent) else _new_intent(),
                "conflict": exc.code == "intent_conflict", "previousReportId": previous,
                "reportCsrfSupported": True, "reportCsrf": csrf if session_verified else '',
                "sessionUnverified": not session_verified,
            }, status=exc.status)
            response.headers["Cache-Control"] = "private, no-store"
            return response
        response = RedirectResponse(f"/account/reports/{result['reportId']}", status_code=303)
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.get("/account/reports")
    def my_reports_page(request: Request):
        try:
            with _db(request) as conn:
                user = _require_user(conn, request)
                items = _my_report_receipts(conn, user)
        except ApiError as exc:
            return _private_error(request, exc)
        response = _html(request, "reports.html", {"items": items})
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.get("/account/reports/{report_id}")
    def report_receipt(request: Request, report_id: str):
        try:
            with _db(request) as conn:
                user = _require_user(conn, request)
                row = conn.execute(
                    "SELECT id, topic_id, post_number FROM reports WHERE id = ? AND reporter_id = ?",
                    (report_id, user["forum_user_id"]),
                ).fetchone()
                if row is None:
                    raise ApiError(404, "not_found", "没有这张举报回执。")
                receipt = dict(row)
        except ApiError as exc:
            return _private_error(request, exc)
        response = _html(request, "report_receipt.html", {"receipt": receipt})
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.post("/discussions/{topic_id}/posts/{post_number}/like")
    async def like_form(topic_id: int, post_number: int, request: Request):
        payload = await _body(request)
        try:
            raw_desired = payload.get('desired', '1')
            if raw_desired not in {'0', '1'}:
                raise ApiError(422, 'invalid_field', '请选择赞同或取消赞同。')
            with _db(request) as conn:
                user = _require_user(conn, request)
                _check_staff_csrf(user, {'csrf': payload.get('likeCsrf')})
                _run(conn, lambda: _like(conn, user, topic_id, post_number, {'desired': raw_desired == '1'}))
        except ApiError as exc:
            return _private_error(request, exc)
        return RedirectResponse(f"/discussions/{topic_id}#post-{post_number}", status_code=303)

    @app.get('/discussions/{topic_id}/posts/{post_number}/correct')
    def correction_page(topic_id: int, post_number: int, request: Request):
        with _db(request) as conn:
            user = _require_user(conn, request)
            if not (1 <= topic_id <= 2**63 - 1 and 1 <= post_number <= 2**63 - 1):
                raise ApiError(404, 'not_found', '没有可以更正的楼层。')
            post = conn.execute("SELECT * FROM posts WHERE topic_id=? AND post_number=? AND state='published'", (topic_id, post_number)).fetchone()
            if post is None or post['author_id'] != user['forum_user_id'] or _public_topic(conn, topic_id) is None:
                raise ApiError(404, 'not_found', '没有可以更正的楼层。')
            draft = {'sourceMarkdown': post['source_markdown'], 'expectedVersion': post['version'],
                     'intentId': _new_intent(), 'writeCsrf': user['csrf'], 'topicId': topic_id, 'postNumber': post_number}
        response = _html(request, 'correction.html', {'draft': draft})
        response.headers['Cache-Control'] = 'private, no-store'
        return response

    @app.post('/discussions/{topic_id}/posts/{post_number}/correct')
    async def correction_form(topic_id: int, post_number: int, request: Request):
        form = await _body(request)
        try:
            with _db(request) as conn:
                user = _require_user(conn, request)
                _check_staff_csrf(user, {'csrf': form.get('writeCsrf')}, '会话已变更，内容已保留；请核对当前账号后再次提交。')
                payload = {'sourceMarkdown': form.get('sourceMarkdown'), 'reason': form.get('reason'),
                           'expectedVersion': _form_integer(form.get('expectedVersion'), '版本'), 'intentId': form.get('intentId')}
                _run(conn, lambda: _correct_post(conn, user, topic_id, post_number, payload))
        except ApiError as exc:
            response = _html(request, 'correction_error.html', {'message': exc.message,
                'body': str(form.get('sourceMarkdown', '')), 'reason': str(form.get('reason', '')),
                'topicId': topic_id, 'postNumber': post_number}, status=exc.status)
            response.headers['Cache-Control'] = 'private, no-store'
            return response
        return RedirectResponse('/account/corrections', status_code=303)

    @app.get('/account/corrections')
    def my_corrections_page(request: Request):
        with _db(request) as conn:
            user = _require_user(conn, request)
            items = _my_corrections(conn, user)
        response = _html(request, 'my_corrections.html', {'items': items})
        response.headers['Cache-Control'] = 'private, no-store'
        return response

    @app.post("/discussions/{topic_id}/revisions")
    async def revise_form(request: Request, topic_id: int):
        payload = await _body(request)
        csrf = payload.pop('writeCsrf', '')
        try:
            with _db(request) as conn:
                user = _require_user(conn, request)
                _check_staff_csrf(user, {'csrf': csrf}, '会话已变更，内容已保留；请核对当前账号后再次提交。')
                _run(conn, lambda: _revise(conn, user, topic_id, payload))
        except ApiError as exc:
            response = _html(
                request,
                "revision_error.html",
                {"message": exc.message, "body": str(payload.get("sourceMarkdown", ""))},
                status=exc.status,
            )
            response.headers["Cache-Control"] = "private, no-store"
            return response
        return RedirectResponse("/account/posts?message=修订已重新提交", status_code=303)

    @app.get("/staff/topics")
    def staff_page(request: Request):
        with _db(request) as conn:
            user = _optional_user(conn, request)
            if user is None or "staff" not in set(json.loads(user["roles"])):
                raise ApiError(403, "forbidden", "没有审核权限。")
            rows = conn.execute(
                "SELECT t.id, t.title, t.state, t.version, t.topic_kind, u.nickname, p.source_markdown "
                "FROM topics t LEFT JOIN users u ON u.forum_user_id = t.author_id "
                "LEFT JOIN posts p ON p.topic_id = t.id AND p.post_number = 1 "
                "AND p.state = 'pending' AND p.author_id = t.author_id "
                "WHERE t.state = 'pending' ORDER BY t.id"
            ).fetchall()
            items = []
            for row in rows:
                item = dict(row)
                source = item.pop('source_markdown')
                item['body_html'] = render_blocks(parse_blocks(source)) if source and source.strip() else None
                item['attachments'] = [dict(image) for image in conn.execute(
                    "SELECT id, name FROM attachments WHERE topic_id = ? AND post_number = 1 AND state = 'published' ORDER BY id",
                    (item['id'],),
                )]
                items.append(item)
        response = _html(request, "staff.html", {"items": items, "intent": _new_intent(), "csrf": user['csrf'], "correctionSupported": True,
                                                  "reviewDetailsSupported": True, "reviewIntegritySupported": True})
        response.headers['Cache-Control'] = 'private, no-store'
        return response

    @app.get('/staff/corrections')
    def staff_correction_page(request: Request):
        with _db(request) as conn:
            user = _require_user(conn, request)
            _require_role(user, 'staff')
            items = _pending_corrections(conn)
            csrf = user['csrf']
        for item in items:
            item['bodyHtml'] = render_blocks(parse_blocks(item['sourceMarkdown']))
            item['intentId'] = _new_intent()
        response = _html(request, 'staff_corrections.html', {'items': items, 'csrf': csrf})
        response.headers['Cache-Control'] = 'private, no-store'
        return response

    @app.post('/staff/corrections/{correction_id}/decision')
    async def staff_correction_form(correction_id: int, request: Request):
        payload = await _body(request)
        with _db(request) as conn:
            user = _require_user(conn, request)
            _require_role(user, 'staff')
            try:
                _check_staff_csrf(user, payload)
                payload.pop('csrf', None)
                _run(conn, lambda: _review_correction(conn, user, correction_id, payload))
            except ApiError as exc:
                return _private_error(request, exc)
        return RedirectResponse('/staff/corrections', status_code=303)

    @app.get('/staff/topics/{topic_id}/attachments/{attachment_id}')
    def staff_topic_attachment(request: Request, topic_id: int, attachment_id: str):
        headers = {'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff',
                   'Content-Security-Policy': 'sandbox', 'Cross-Origin-Resource-Policy': 'same-origin'}
        try:
            with _db(request) as conn:
                user = _require_user(conn, request)
                _require_role(user, 'staff')
                attachment = conn.execute(
                    "SELECT a.content, a.media_type FROM attachments a "
                    "JOIN topics t ON t.id = a.topic_id "
                    "JOIN posts p ON p.topic_id = a.topic_id AND p.post_number = a.post_number "
                    "WHERE t.id = ? AND t.state = 'pending' AND p.post_number = 1 AND p.state = 'pending' "
                    "AND a.id = ? AND a.state = 'published'",
                    (topic_id, attachment_id),
                ).fetchone()
                if attachment is None:
                    raise ApiError(404, 'not_found', '待审附件不存在或已不可用。')
            return Response(attachment['content'], media_type=attachment['media_type'], headers=headers)
        except ApiError as exc:
            return JSONResponse(exc.body(), status_code=exc.status, headers=headers)

    @app.post("/staff/topics/{topic_id}/decision")
    async def staff_form(request: Request, topic_id: int):
        payload = await _body(request)
        try:
            with _db(request) as conn:
                user = _require_user(conn, request)
                _require_role(user, "staff")
                _check_staff_csrf(user, payload)
                payload.pop('csrf', None)
                _run(conn, lambda: _review_topic(conn, user, topic_id, payload))
        except ApiError as exc:
            response = _html(request, "staff.html", {"message": exc.message, "items": [], "intent": _new_intent(),
                                                       "reviewDetailsSupported": True, "reviewIntegritySupported": True}, status=exc.status)
            response.headers['Cache-Control'] = 'private, no-store'
            return response
        return RedirectResponse("/staff/topics", status_code=303)

    @app.get("/staff/moderation")
    def moderation_page(request: Request):
        return _moderation_page(request)

    @app.post("/staff/reports/{report_id}/decision")
    async def moderation_report_form(request: Request, report_id: str):
        form = await _body(request)
        with _db(request) as conn:
            user = _require_user(conn, request)
            _require_role(user, "staff")
            try:
                _check_staff_csrf(user, form)
            except ApiError as exc:
                return _private_error(request, exc)
            try:
                expected = _form_integer(form.get("expectedVersion"), "版本")
                points = _form_integer(form.get("pointsDelta"), "分值") if form.get("action") == "uphold" else 0
                payload = {"reportId": report_id, "action": form.get("action"), "pointsDelta": points,
                           "reason": form.get("reason", ""), "expectedVersion": expected, "intentId": form.get("intentId", "")}
                if form.get("restrictionKind"):
                    payload["restrictionKind"] = form["restrictionKind"]
                if form.get("expiresAt"):
                    payload["expiresAt"] = form["expiresAt"]
                _run(conn, lambda: _decide(conn, user, payload))
            except ApiError as exc:
                return _moderation_page(request, message=exc.message, status=exc.status,
                                        draft={**form, "kind": "report", "id": report_id})
        return RedirectResponse("/staff/moderation", status_code=303)

    @app.post("/staff/appeals/{appeal_id}/decision")
    async def moderation_appeal_form(request: Request, appeal_id: str):
        form = await _body(request)
        with _db(request) as conn:
            user = _require_user(conn, request)
            _require_role(user, "staff")
            try:
                _check_staff_csrf(user, form)
            except ApiError as exc:
                return _private_error(request, exc)
            try:
                expected = _form_integer(form.get("expectedVersion"), "版本")
                payload = {"outcome": form.get("outcome"), "reason": form.get("reason", ""),
                           "expectedVersion": expected, "intentId": form.get("intentId", "")}
                if form.get("outcome") == "adjust":
                    payload["adjustedPointsDelta"] = _form_integer(form.get("adjustedPointsDelta"), "调整后分值")
                _run(conn, lambda: _review_appeal(conn, user, appeal_id, payload))
            except ApiError as exc:
                return _moderation_page(request, message=exc.message, status=exc.status,
                                        draft={**form, "kind": "appeal", "id": appeal_id})
        return RedirectResponse("/staff/moderation", status_code=303)


def _check_staff_csrf(user, form: dict, message: str = "页面已失效，请重新打开后再试。") -> None:
    supplied = str(form.get("csrf", "")).encode("utf-8", errors="replace")
    if not secrets.compare_digest(supplied, user["csrf"].encode("utf-8")):
        raise ApiError(403, "forbidden", message)


def _private_error(request: Request, exc: ApiError):
    response = _html(request, "error.html", {"message": exc.message}, status=exc.status)
    response.headers["Cache-Control"] = "private, no-store"
    return response


def _form_integer(value, name: str) -> int:
    text = str(value).strip()
    if not re.fullmatch(r"-?[0-9]+", text):
        raise ApiError(422, "invalid_field", f"{name}必须是整数。")
    try:
        number = int(text)
    except (TypeError, ValueError):
        raise ApiError(422, "invalid_field", f"{name}必须是整数。") from None
    if not -(2**63) <= number < 2**63:
        raise ApiError(422, "invalid_field", f"{name}超出范围。")
    return number


def _moderation_page(request: Request, *, message: str = "", status: int = 200, draft: dict | None = None):
    with _db(request) as conn:
        user = _require_user(conn, request)
        _require_role(user, "staff")
        reports = [dict(row) for row in conn.execute(
            """
            SELECT r.id, r.topic_id, r.post_number, r.rule_code, r.note, r.version, r.created_at,
                   reporter.handle AS reporter, subject.handle AS subject, t.title AS topic_title,
                   p.state AS post_state, t.state AS topic_state, t.visibility AS topic_visibility
            FROM reports r
            LEFT JOIN users reporter ON reporter.forum_user_id = r.reporter_id
            LEFT JOIN posts p ON p.topic_id = r.topic_id AND p.post_number = r.post_number
            LEFT JOIN users subject ON subject.forum_user_id = p.author_id
            LEFT JOIN topics t ON t.id = r.topic_id
            WHERE r.state = 'open' ORDER BY r.created_at, r.id
            """
        )]
        appeals = [dict(row) for row in conn.execute(
            """
            SELECT a.id, a.reason AS appeal_reason, a.version, a.created_at, d.actor_id,
                   d.reason AS decision_reason, d.points_delta, d.rule_code,
                   actor.handle AS actor, subject.handle AS subject, r.topic_id, r.post_number
            FROM appeals a JOIN decisions d ON d.id = a.decision_id
            LEFT JOIN users actor ON actor.forum_user_id = d.actor_id
            LEFT JOIN users subject ON subject.forum_user_id = a.appellant_id
            LEFT JOIN reports r ON r.id = d.report_id
            WHERE a.state = 'open' ORDER BY a.created_at, a.id
            """
        )]
        for row in reports + appeals:
            row["intent"] = _new_intent()
        csrf, staff_id = user["csrf"], user["forum_user_id"]
    response = _html(request, "moderation.html", {"reports": reports, "appeals": appeals,
                     "csrf": csrf, "staffId": staff_id, "message": message, "draft": draft or {}}, status=status)
    response.headers["Cache-Control"] = "private, no-store"
    return response


def _run(conn: sqlite3.Connection, work):
    conn.execute("BEGIN IMMEDIATE")
    try:
        value = work()
    except Exception:
        conn.rollback()
        raise
    conn.commit()
    return value


def _register(conn: sqlite3.Connection, payload: dict) -> dict:
    email = str(payload.get("email", "")).strip().lower()
    handle = str(payload.get("handle", "")).strip().lower()
    password = str(payload.get("password", ""))
    nickname = str(payload.get("nickname", "")).strip()
    if not email.endswith(ALLOWED_DOMAINS) or not HANDLE.match(handle) or len(password) < 8 or not nickname:
        raise ApiError(422, "invalid_field", "请检查邮箱、用户名、昵称和密码。", {"form": "邮箱需使用 campus.example 或 outside.example。"})
    taken = conn.execute(
        "SELECT 1 FROM users WHERE email = ? OR handle = ?",
        (email, handle),
    ).fetchone()
    if taken:
        raise ApiError(422, "invalid_field", "这个邮箱或用户名不能使用。", {"form": "请换一个邮箱或用户名。"})
    user_id = "user-" + secrets.token_hex(4)
    campus = email.endswith("@campus.example")
    conn.execute(
        """
        INSERT INTO users (
          forum_user_id, handle, email, password_hash, nickname, bio, research_areas,
          campus_eligible, campus_badge_visible, email_verified, roles, trust_base, private_note
        ) VALUES (?, ?, ?, ?, ?, '', '[]', ?, 0, 0, '["member"]', 10, NULL)
        """,
        (user_id, handle, email, hash_password(password, user_id), nickname, 1 if campus else 0),
    )
    _issue_token(conn, user_id, "verify")
    return {"ok": True, "handle": handle, "emailVerified": False}


def _verify(conn: sqlite3.Connection, payload: dict) -> dict:
    token = str(payload.get("token", ""))
    row = conn.execute(
        "SELECT * FROM email_tokens WHERE token = ? AND purpose = 'verify'",
        (token,),
    ).fetchone()
    if row is None or row["consumed"] or row["expires_at"] < _now():
        raise ApiError(400, "invalid_token", "这个验证链接无效或已过期。")
    conn.execute("UPDATE email_tokens SET consumed = 1 WHERE token = ?", (token,))
    conn.execute("UPDATE users SET email_verified = 1 WHERE forum_user_id = ?", (row["forum_user_id"],))
    return {"ok": True, "emailVerified": True}


def _campus_register(request: Request, payload: dict) -> dict:
    settings = request.app.state.settings
    config = pilot_mail.CampusMail.from_settings(settings)
    with _db(request) as conn:
        pilot_mail.limit_attempt(conn, settings, config.email(payload.get("email")), "mail")
        email, code = pilot_mail.enroll(conn, config, payload)
    if code is not None:
        config.send(email, code)
    return {"ok": True, "emailVerified": False}


def _campus_resend(request: Request, payload: dict) -> dict:
    settings = request.app.state.settings
    config = pilot_mail.CampusMail.from_settings(settings)
    with _db(request) as conn:
        pilot_mail.limit_attempt(conn, settings, config.email(payload.get("email")), "mail")
        email, code = pilot_mail.resend(conn, config, payload)
    if code is not None:
        config.send(email, code)
    return {"ok": True}


def _campus_verify(request: Request, payload: dict) -> dict:
    settings = request.app.state.settings
    config = pilot_mail.CampusMail.from_settings(settings)
    with _db(request) as conn:
        pilot_mail.limit_attempt(conn, settings, config.email(payload.get("email")), "verify")
        return pilot_mail.verify(conn, config, payload)


def _authenticate(request: Request, payload: dict) -> dict:
    with _db(request) as conn:
        settings = request.app.state.settings
        campus = settings.env == "staging"
        if campus:
            pilot_mail.limit_attempt(conn, settings, payload.get("email"), "login")
        return _login(conn, payload, campus=campus)


def _login(conn: sqlite3.Connection, payload: dict, *, campus=False) -> dict:
    email = str(payload.get("email", "")).strip().lower()
    password = str(payload.get("password", ""))
    user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    if user is None or len(password) > 256 or not _password_ok(password, user["password_hash"]):
        raise ApiError(401, "unauthenticated", "邮箱或密码不正确。")
    if user["closed"]:
        raise ApiError(403, "account_closed", "这个社区账号已经注销，网页、小程序和 App 都不能再登录。")
    if campus and not user["email_verified"]:
        raise ApiError(403, "email_unverified", "请先验证邮箱。")
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(16)
    expires = (datetime.now(timezone.utc) + timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
    # Password verification runs before any write lock. Recheck its input at session creation.
    inserted = conn.execute(
        """INSERT INTO sessions (token, forum_user_id, generation, csrf, expires_at)
           SELECT ?, forum_user_id, 1, ?, ? FROM users
           WHERE forum_user_id=? AND password_hash=? AND closed=0""",
        (token, csrf, expires, user["forum_user_id"], user["password_hash"]),
    )
    if inserted.rowcount != 1:
        raise ApiError(401, "unauthenticated", "账号状态已变化，请重新登录。")
    current = conn.execute("SELECT * FROM users WHERE forum_user_id=?", (user["forum_user_id"],)).fetchone()
    if campus:
        pilot_mail.audit(conn, current["forum_user_id"], "login_success")
    return {"token": token, "csrf": csrf, "user": _public_self(current)}


def _update_profile(conn, user, payload: dict) -> dict:
    nickname = str(payload.get("nickname", user["nickname"])).strip()
    bio = str(payload.get("bio", user["bio"])).strip()
    areas = payload.get("researchAreas", json.loads(user["research_areas"]))
    if not nickname or not isinstance(areas, list):
        raise ApiError(422, "invalid_field", "昵称不能为空。", {"nickname": "请填写昵称。"})
    badge = bool(payload.get("campusBadgeVisible", False)) and bool(user["campus_eligible"])
    conn.execute(
        """
        UPDATE users SET nickname = ?, bio = ?, research_areas = ?, campus_badge_visible = ?
        WHERE forum_user_id = ?
        """,
        (nickname, bio, json.dumps(areas, ensure_ascii=False), 1 if badge else 0, user["forum_user_id"]),
    )
    return {"ok": True, "nickname": nickname, "campusBadge": badge}


def _require_image_uploader(conn, request: Request):
    user = _require_user(conn, request)
    if not request.headers.get("authorization", "").lower().startswith("bearer "):
        _check_staff_csrf(user, {"csrf": request.headers.get("x-csrf-token")})
    _require_verified(user)
    _require_posting_allowed(conn, user)
    return user


def _stage_image(conn, user, intent: str, digest: str, content: bytes) -> dict:
    owner = user["forum_user_id"]
    now = _now()
    previous = conn.execute("SELECT * FROM attachment_uploads WHERE actor_id = ? AND intent_id = ?",
                            (owner, intent)).fetchone()
    if previous is not None:
        if previous["body_hash"] != digest:
            raise ApiError(409, "intent_conflict", "同一图片请求标识对应了不同图片。")
        if previous["consumed_topic"] is None and previous["expires_at"] <= now:
            raise ApiError(409, "upload_expired", "图片已过期，请重新选择。")
        return {"attachmentId": previous["id"], "expiresAt": previous["expires_at"]}
    conn.execute("DELETE FROM attachment_uploads WHERE actor_id = ? AND consumed_topic IS NULL AND expires_at <= ?",
                 (owner, now))
    count = conn.execute("SELECT COUNT(*) FROM attachment_uploads WHERE actor_id = ? AND consumed_topic IS NULL",
                         (owner,)).fetchone()[0]
    if count >= 5:
        raise ApiError(429, "upload_limit", "未使用的图片过多，请移除后再试。")
    attachment_id = "img-" + secrets.token_hex(16)
    expires = (datetime.now(timezone.utc) + timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute("INSERT INTO attachment_uploads (id, actor_id, intent_id, body_hash, content, created_at, expires_at) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?)", (attachment_id, owner, intent, digest, content, now, expires))
    return {"attachmentId": attachment_id, "expiresAt": expires}


def _discard_staged_image(conn, user, attachment_id: str) -> dict:
    row = conn.execute("SELECT consumed_topic FROM attachment_uploads WHERE id = ? AND actor_id = ?",
                       (attachment_id, user["forum_user_id"])).fetchone()
    if row is None:
        raise ApiError(404, "not_found", "没有这张待发表图片。")
    if row["consumed_topic"] is not None:
        raise ApiError(409, "already_attached", "图片已经用于发表，不能从这里移除。")
    conn.execute("DELETE FROM attachment_uploads WHERE id = ? AND actor_id = ?", (attachment_id, user["forum_user_id"]))
    return {"removed": True}


def _pending_images(conn, user, payload: dict) -> list:
    ids = payload.get("attachmentIds", [])
    if not isinstance(ids, list) or len(ids) > 3 or not all(isinstance(item, str) and re.fullmatch(r"img-[0-9a-f]{32}", item) for item in ids) or len(set(ids)) != len(ids):
        raise ApiError(422, "invalid_field", "图片列表无效，最多选择三张不同的图片。")
    rows = []
    for attachment_id in ids:
        row = conn.execute("SELECT * FROM attachment_uploads WHERE id = ? AND actor_id = ?",
                           (attachment_id, user["forum_user_id"])).fetchone()
        if row is None:
            raise ApiError(404, "not_found", "待发表图片不存在。")
        if row["consumed_topic"] is not None or row["expires_at"] <= _now() or row["content"] is None:
            raise ApiError(409, "upload_unavailable", "图片已使用或过期，请重新选择。")
        rows.append(row)
    return rows


def _bind_images(conn, rows: list, topic_id: int, post_number: int) -> None:
    for row in rows:
        conn.execute("INSERT INTO attachments (id, topic_id, post_number, name, media_type, content, state) "
                     "VALUES (?, ?, ?, ?, 'image/png', ?, 'published')",
                     (row["id"], topic_id, post_number, "图片-" + row["id"][-8:] + ".png", row["content"]))
        conn.execute("UPDATE attachment_uploads SET consumed_topic = ?, consumed_post = ?, content = NULL WHERE id = ?",
                     (topic_id, post_number, row["id"]))


def _create_topic(conn, user, payload: dict) -> dict:
    stored = _replay(conn, user["forum_user_id"], "create-topic", payload)
    if stored:
        return stored
    _require_verified(user)
    _require_posting_allowed(conn, user)
    community_key = payload.get("communityId") or payload.get("communitySlug")
    community = conn.execute(
        "SELECT * FROM communities WHERE (slug = ? OR id = ?) AND visibility = 'public'",
        (community_key, community_key),
    ).fetchone()
    title = str(payload.get("title", "")).strip()
    markdown = str(payload.get("sourceMarkdown", "")).strip()
    if community is None or not title or not markdown:
        raise ApiError(422, "invalid_field", "专题、标题和正文都要填写。", {"form": "请补全专题、标题和正文。"})
    topic_kind = payload.get("topicKind")
    if topic_kind is not None and (not isinstance(topic_kind, str) or topic_kind not in {"discussion", "proof_attempt", "new_question"}):
        raise ApiError(422, "invalid_field", "主题类型无效。", {"topicKind": "请选择有效的主题类型。"})
    problem_uid = payload.get("problemUid")
    if problem_uid:
        found = conn.execute("SELECT 1 FROM problems WHERE problem_uid = ?", (problem_uid,)).fetchone()
        if found is None:
            raise ApiError(422, "invalid_field", "没有这个公开问题。", {"problemUid": "问题编号不存在。"})
    images = _pending_images(conn, user, payload)
    state = "pending" if community["topic_premod"] else "published"
    topic_id = conn.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM topics").fetchone()[0]
    post_id = conn.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM posts").fetchone()[0]
    stamp = _activity_stamp(conn) if state == "published" else None
    conn.execute(
        """
        INSERT INTO topics (
          id, community_id, title, author_id, state, visibility, published_at,
          last_public_activity_at, views, views_known, reply_count, like_count, version, intent_id, topic_kind
        ) VALUES (?, ?, ?, ?, ?, 'public', ?, ?, 0, 1, 0, 0, 1, ?, ?)
        """,
        (topic_id, community["id"], title, user["forum_user_id"], state, stamp, stamp, payload["intentId"], topic_kind),
    )
    conn.execute(
        """
        INSERT INTO posts (
          id, topic_id, post_number, author_id, source_markdown, state, created_at, version, intent_id
        ) VALUES (?, ?, 1, ?, ?, ?, ?, 1, ?)
        """,
        (post_id, topic_id, user["forum_user_id"], markdown, state, _activity_stamp(conn), payload["intentId"]),
    )
    _bind_images(conn, images, topic_id, 1)
    if problem_uid:
        conn.execute(
            "INSERT INTO topic_problems (problem_uid, topic_id, post_number) VALUES (?, ?, 1)",
            (problem_uid, topic_id),
        )
    if state == "published":
        reindex(conn)
    body = {"topicId": topic_id, "postNumber": 1, "state": state, "version": 1, "submissionId": f"topic-{topic_id}"}
    if topic_kind is not None:
        body["topicKind"] = topic_kind
    _remember(conn, user["forum_user_id"], "create-topic", payload, body)
    return body


def _reply(conn, user, topic_id: int, payload: dict) -> dict:
    stored = _replay(conn, user["forum_user_id"], "reply", payload, target=("topicId", topic_id))
    if stored:
        return stored
    _require_verified(user)
    _require_posting_allowed(conn, user)
    topic = conn.execute(
        """
        SELECT t.*, c.reply_premod FROM topics t
        JOIN communities c ON c.id = t.community_id
        WHERE t.id = ? AND t.state = 'published' AND t.visibility = 'public' AND c.visibility = 'public'
        """,
        (topic_id,),
    ).fetchone()
    markdown = str(payload.get("sourceMarkdown", "")).strip()
    if topic is None or not markdown:
        raise ApiError(404, "not_found", "这个讨论已经不能回复。")
    quote = payload.get("quoteRef") or {}
    quote_topic = quote.get("topicId")
    quote_number = quote.get("postNumber")
    excerpt = None
    quote_source_version = None
    if quote_topic or quote_number:
        if _public_topic(conn, quote_topic) is None:
            raise ApiError(404, "not_found", "要引用的楼层已经不能使用。")
        target = conn.execute(
            "SELECT source_markdown, state, version FROM posts WHERE topic_id = ? AND post_number = ?",
            (quote_topic, quote_number),
        ).fetchone()
        if target is None or target["state"] != "published":
            raise ApiError(404, "not_found", "要引用的楼层已经不能使用。")
        excerpt = str(quote.get("excerpt") or target["source_markdown"][:80])
        if excerpt not in target["source_markdown"]:
            raise ApiError(422, "invalid_field", "引用片段不在原楼中。", {"excerpt": "请重新选择原文。"})
        quote_source_version = target["version"]
    images = _pending_images(conn, user, payload)
    state = "pending" if topic["reply_premod"] else "published"
    stamp = _activity_stamp(conn)
    number = conn.execute(
        "SELECT COALESCE(MAX(post_number), 0) + 1 FROM posts WHERE topic_id = ?",
        (topic_id,),
    ).fetchone()[0]
    post_id = conn.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM posts").fetchone()[0]
    conn.execute(
        """
        INSERT INTO posts (
          id, topic_id, post_number, author_id, source_markdown, state, created_at,
          quote_topic_id, quote_post_number, quote_excerpt, quote_source_version, version, intent_id
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
        """,
        (
            post_id,
            topic_id,
            number,
            user["forum_user_id"],
            markdown,
            state,
            stamp,
            quote_topic,
            quote_number,
            excerpt,
            quote_source_version,
            payload["intentId"],
        ),
    )
    _bind_images(conn, images, topic_id, number)
    if state == "published":
        conn.execute(
            """
            UPDATE topics
            SET reply_count = reply_count + 1, last_public_activity_at = ?, version = version + 1
            WHERE id = ?
            """,
            (stamp, topic_id),
        )
    if quote_topic and quote_number:
        quoted = conn.execute(
            "SELECT author_id FROM posts WHERE topic_id = ? AND post_number = ?",
            (quote_topic, quote_number),
        ).fetchone()
        if quoted and quoted["author_id"] != user["forum_user_id"]:
            _notify(conn, quoted["author_id"], "有人引用了你的楼层并提出质疑。", topic_id, number)
    body = {
        "topicId": topic_id,
        "postNumber": number,
        "postId": post_id,
        "state": state,
        "version": 1,
        "submissionId": f"post-{post_id}",
    }
    _remember(conn, user["forum_user_id"], "reply", payload, body)
    return body


def _correct_post(conn, user, topic_id: int, post_number: int, payload: dict) -> dict:
    stored = _replay(conn, user['forum_user_id'], 'correct-post', payload, target=('topicId', topic_id))
    if stored:
        if stored['postNumber'] != post_number:
            raise ApiError(409, 'intent_conflict', '同一请求标识对应了不同楼层。')
        return stored
    _require_verified(user)
    _require_posting_allowed(conn, user)
    if not (1 <= topic_id <= 2**63 - 1 and 1 <= post_number <= 2**63 - 1):
        raise ApiError(404, 'not_found', '没有可以更正的楼层。')
    topic = _public_topic(conn, topic_id)
    post = conn.execute("SELECT * FROM posts WHERE topic_id=? AND post_number=? AND state='published'", (topic_id, post_number)).fetchone()
    if topic is None or post is None or post['author_id'] != user['forum_user_id']:
        raise ApiError(404, 'not_found', '没有可以更正的楼层。')
    text, reason, expected = payload.get('sourceMarkdown'), payload.get('reason'), payload.get('expectedVersion')
    if not isinstance(text, str) or not text.strip() or len(text) > 50000 or not isinstance(reason, str) or not reason.strip() or len(reason) > 500:
        raise ApiError(422, 'invalid_field', '请填写更正正文和理由。')
    try:
        text.encode('utf-8')
        reason.encode('utf-8')
    except UnicodeEncodeError:
        raise ApiError(422, 'invalid_field', '正文或理由包含无效字符。')
    if isinstance(expected, bool) or not isinstance(expected, int) or expected != post['version']:
        raise ApiError(409, 'version_conflict', '原楼已经有新版本，请刷新后核对。')
    if conn.execute("SELECT 1 FROM post_corrections WHERE post_id=? AND state='pending'", (post['id'],)).fetchone():
        raise ApiError(409, 'correction_pending', '这一楼已有待审核的更正。')
    if text.strip() == post['source_markdown']:
        raise ApiError(422, 'invalid_field', '更正正文与原文相同。')
    community = conn.execute('SELECT topic_premod, reply_premod FROM communities WHERE id=?', (topic['community_id'],)).fetchone()
    premod = community['topic_premod'] if post_number == 1 else community['reply_premod']
    created = _now()
    row = conn.execute("INSERT INTO post_corrections (post_id,author_id,source_markdown,reason,expected_version,state,created_at) VALUES (?,?,?,?,?,'pending',?)",
                       (post['id'], user['forum_user_id'], text.strip(), reason.strip(), expected, created))
    correction_id = row.lastrowid
    if not premod:
        _publish_correction(conn, correction_id, post, reviewer_id=None)
    body = {'correctionId': correction_id, 'topicId': topic_id, 'postNumber': post_number,
            'state': 'pending' if premod else 'published', 'version': expected if premod else expected + 1}
    _remember(conn, user['forum_user_id'], 'correct-post', payload, body)
    return body


def _publish_correction(conn, correction_id: int, post, reviewer_id: str | None, review_reason: str | None = None) -> None:
    correction = conn.execute("SELECT * FROM post_corrections WHERE id=? AND state='pending'", (correction_id,)).fetchone()
    if correction is None or post['state'] != 'published' or post['version'] != correction['expected_version'] or post['author_id'] != correction['author_id'] or _public_topic(conn, post['topic_id']) is None:
        raise ApiError(409, 'version_conflict', '原楼不可用或已有新版本，请重新核对。')
    affected = set()
    for event in conn.execute("SELECT e.problem_uid,e.source_href FROM events e JOIN problems p ON p.problem_uid=e.problem_uid "
                              "WHERE e.is_public=1 AND e.source_href LIKE '/discussions/%'"):
        floor = _discussion_source_floor(conn, event['source_href'])
        if floor and floor[:2] == (post['topic_id'], post['post_number']):
            affected.add(event['problem_uid'])
    previously_verified = {uid for uid in affected if derived_overall(conn, uid) == 'verified'}
    conn.execute("INSERT INTO post_versions (post_id,source_markdown,version,created_at) VALUES (?,?,?,?)",
                 (post['id'], post['source_markdown'], post['version'], _now()))
    changed = conn.execute("UPDATE posts SET source_markdown=?, version=version+1 WHERE id=? AND state='published' AND version=?",
                           (correction['source_markdown'], post['id'], post['version'])).rowcount
    if changed != 1:
        raise ApiError(409, 'version_conflict', '原楼已有新版本，请重新核对。')
    conn.execute("UPDATE post_corrections SET state='published',reviewed_at=?,reviewer_id=?,review_reason=? WHERE id=? AND state='pending'",
                 (_now(), reviewer_id, review_reason, correction_id))
    reindex(conn)
    for uid in affected:
        if uid in previously_verified and derived_overall(conn, uid) != 'verified':
            _notify_archive_change(conn, uid)
        else:
            for recipient in conn.execute("SELECT forum_user_id, roles FROM users WHERE closed = 0"):
                if 'archive_editor' in set(json.loads(recipient['roles'])):
                    _notify(conn, recipient['forum_user_id'], f'问题 {uid} 的证据来源楼层已更正，请核对档案。', None, None)


def _pending_corrections(conn) -> list[dict]:
    return [{'correctionId': row['id'], 'topicId': row['topic_id'], 'postNumber': row['post_number'],
             'sourceMarkdown': row['source_markdown'], 'reason': row['reason'], 'expectedVersion': row['expected_version']}
            for row in conn.execute("SELECT c.*,p.topic_id,p.post_number FROM post_corrections c JOIN posts p ON p.id=c.post_id WHERE c.state='pending' ORDER BY c.id")]


def _my_corrections(conn, user) -> list[dict]:
    return [{'correctionId': row['id'], 'topicId': row['topic_id'], 'postNumber': row['post_number'],
             'state': row['state'], 'reason': row['reason'], 'reviewReason': row['review_reason'],
             'sourceMarkdown': row['source_markdown'] if row['state'] in {'pending', 'returned'} else None}
            for row in conn.execute("SELECT c.*,p.topic_id,p.post_number FROM post_corrections c JOIN posts p ON p.id=c.post_id WHERE c.author_id=? ORDER BY c.id DESC", (user['forum_user_id'],))]


def _review_correction(conn, user, correction_id: int, payload: dict) -> dict:
    stored = _replay(conn, user['forum_user_id'], 'review-correction', payload, target=('correctionId', correction_id))
    if stored:
        return stored
    if not 1 <= correction_id <= 2**63 - 1:
        raise ApiError(404, 'not_found', '没有这份楼层更正。')
    action, reason = payload.get('action'), payload.get('reason', '')
    if action not in {'approve', 'return'} or not isinstance(reason, str) or len(reason) > 500 or (action == 'return' and not reason.strip()):
        raise ApiError(422, 'invalid_field', '请选择通过或退回；退回时请填写理由。')
    correction = conn.execute("SELECT * FROM post_corrections WHERE id=?", (correction_id,)).fetchone()
    if correction is None or correction['state'] != 'pending':
        raise ApiError(409, 'version_conflict', '这份更正已经处理或不可用。')
    if correction['author_id'] == user['forum_user_id']:
        raise ApiError(403, 'forbidden', '不能审核自己的更正。')
    post = conn.execute('SELECT * FROM posts WHERE id=?', (correction['post_id'],)).fetchone()
    if post is None:
        raise ApiError(409, 'version_conflict', '原楼不可用，请重新核对。')
    if action == 'approve':
        author = conn.execute('SELECT * FROM users WHERE forum_user_id=? AND closed=0', (correction['author_id'],)).fetchone()
        if author is None:
            raise ApiError(409, 'version_conflict', '作者账号不可用，请重新核对。')
        _require_verified(author)
        _require_posting_allowed(conn, author)
        _publish_correction(conn, correction_id, post, user['forum_user_id'], reason.strip() or None)
    else:
        conn.execute("UPDATE post_corrections SET state='returned',reviewed_at=?,reviewer_id=?,review_reason=? WHERE id=? AND state='pending'",
                     (_now(), user['forum_user_id'], reason.strip(), correction_id))
    _notify(conn, correction['author_id'], '楼层更正审核有了结果。', post['topic_id'], post['post_number'])
    body = {'correctionId': correction_id, 'topicId': post['topic_id'], 'postNumber': post['post_number'],
            'state': 'published' if action == 'approve' else 'returned',
            'version': post['version'] + 1 if action == 'approve' else post['version']}
    _remember(conn, user['forum_user_id'], 'review-correction', payload, body)
    return body


def _revise(conn, user, topic_id: int, payload: dict) -> dict:
    stored = _replay(conn, user["forum_user_id"], "revise", payload, target=("topicId", topic_id))
    if stored:
        return stored
    _require_posting_allowed(conn, user)
    topic = conn.execute("SELECT * FROM topics WHERE id = ?", (topic_id,)).fetchone()
    markdown = str(payload.get("sourceMarkdown", "")).strip()
    if topic is None or topic["author_id"] != user["forum_user_id"]:
        raise ApiError(404, "not_found", "没有可以修订的主题。")
    if topic["state"] != "needs_revision" or int(payload.get("expectedVersion", -1)) != topic["version"] or not markdown:
        raise ApiError(409, "version_conflict", "内容已有新版本，请刷新后核对。")
    post = conn.execute(
        "SELECT * FROM posts WHERE topic_id = ? AND post_number = 1",
        (topic_id,),
    ).fetchone()
    version_id = conn.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM post_versions").fetchone()[0]
    conn.execute(
        "INSERT INTO post_versions (id, post_id, source_markdown, version, created_at) VALUES (?, ?, ?, ?, ?)",
        (version_id, post["id"], post["source_markdown"], post["version"], _now()),
    )
    conn.execute(
        "UPDATE posts SET source_markdown = ?, state = 'pending', version = version + 1 WHERE id = ?",
        (markdown, post["id"]),
    )
    changed = conn.execute(
        """
        UPDATE topics SET state = 'pending', review_reason = NULL, version = version + 1
        WHERE id = ? AND version = ? AND state = 'needs_revision'
        """,
        (topic_id, topic["version"]),
    ).rowcount
    if changed != 1:
        raise ApiError(409, "version_conflict", "内容已有新版本，请刷新后核对。")
    body = {"topicId": topic_id, "state": "pending", "version": topic["version"] + 1}
    _remember(conn, user["forum_user_id"], "revise", payload, body)
    return body


def _review_topic(conn, user, topic_id: int, payload: dict) -> dict:
    stored = _replay(conn, user["forum_user_id"], "review-topic", payload, target=("topicId", topic_id))
    if stored:
        return stored
    action = payload.get("action")
    reason = str(payload.get("reason", "")).strip()
    expected = payload.get("expectedVersion")
    if action not in {"approve", "return"} or (action == "return" and not reason):
        raise ApiError(422, "invalid_field", "请选择通过或退回，退回要写理由。", {"action": "动作无效。"})
    opening = conn.execute(
        "SELECT p.source_markdown FROM topics t JOIN posts p ON p.topic_id = t.id "
        "AND p.post_number = 1 AND p.state = 'pending' AND p.author_id = t.author_id "
        "WHERE t.id = ?",
        (topic_id,),
    ).fetchone()
    if opening is None or not opening['source_markdown'].strip():
        raise ApiError(409, "review_content_unavailable", "待审正文不可用，请先核对数据。")
    if action == "approve":
        changed = conn.execute(
            """
            UPDATE topics
            SET state = 'published',
                published_at = COALESCE(published_at, ?),
                last_public_activity_at = ?,
                review_reason = NULL,
                version = version + 1
            WHERE id = ? AND state = 'pending' AND version = ?
            """,
            (_activity_stamp(conn), _activity_stamp(conn), topic_id, expected),
        ).rowcount
        if changed == 1:
            published = conn.execute(
                "UPDATE posts SET state = 'published' WHERE topic_id = ? AND post_number = 1 AND state = 'pending'",
                (topic_id,),
            ).rowcount
            if published != 1:
                raise ApiError(409, "review_content_unavailable", "待审正文不可用，请先核对数据。")
            reindex(conn)
    else:
        changed = conn.execute(
            """
            UPDATE topics SET state = 'needs_revision', review_reason = ?, version = version + 1
            WHERE id = ? AND state = 'pending' AND version = ?
            """,
            (reason, topic_id, expected),
        ).rowcount
    if changed != 1:
        raise ApiError(409, "version_conflict", "这份审核已经有了结果，请刷新。")
    topic = conn.execute("SELECT * FROM topics WHERE id = ?", (topic_id,)).fetchone()
    _notify(conn, topic["author_id"], "主题审核有了结果。", topic_id, 1)
    body = {"topicId": topic_id, "state": topic["state"], "version": topic["version"]}
    _remember(conn, user["forum_user_id"], "review-topic", payload, body)
    return body


def _like(conn, user, topic_id: int, post_number: int, payload: dict) -> dict:
    _require_verified(user)
    if not (1 <= topic_id <= 2**63 - 1 and 1 <= post_number <= 2**63 - 1) or not _public_floor(conn, topic_id, post_number):
        raise ApiError(404, "not_found", "这个楼层不能赞同。")
    desired = payload.get('desired', True)
    if not isinstance(desired, bool):
        raise ApiError(422, 'invalid_field', '请选择赞同或取消赞同。')
    if desired:
        conn.execute(
            "INSERT OR IGNORE INTO likes (user_id, topic_id, post_number) VALUES (?, ?, ?)",
            (user["forum_user_id"], topic_id, post_number),
        )
    else:
        conn.execute(
            "DELETE FROM likes WHERE user_id = ? AND topic_id = ? AND post_number = ?",
            (user["forum_user_id"], topic_id, post_number),
        )
    count = conn.execute(
        "SELECT COUNT(*) FROM likes WHERE topic_id = ? AND post_number = ?",
        (topic_id, post_number),
    ).fetchone()[0]
    return {"liked": desired, "likeCount": count}


def _my_report_receipts(conn, user) -> list[dict]:
    rows = conn.execute(
        "SELECT id, topic_id, post_number, state FROM reports WHERE reporter_id = ? ORDER BY created_at DESC, id DESC",
        (user["forum_user_id"],),
    ).fetchall()
    states = {"open": "processing", "upheld": "processed", "closed": "processed"}
    return [{"reportId": row["id"], "topicId": row["topic_id"], "postNumber": row["post_number"],
             "status": states.get(row["state"], "unknown")} for row in rows]


def _report(conn, user, payload: dict) -> dict:
    stored = _replay(conn, user["forum_user_id"], "report", payload)
    if stored:
        return stored
    _require_verified(user)
    topic_id = payload.get("topicId")
    post_number = payload.get("postNumber")
    rule = str(payload.get("ruleCode", "")).strip()
    note = str(payload.get("note", "")).strip()
    post = conn.execute(
        """
        SELECT p.author_id FROM posts p
        JOIN topics t ON t.id = p.topic_id
        JOIN communities c ON c.id = t.community_id
        WHERE p.topic_id = ? AND p.post_number = ? AND p.state = 'published'
          AND t.state = 'published' AND t.visibility = 'public' AND c.visibility = 'public'
        """,
        (topic_id, post_number),
    ).fetchone()
    if post is None or rule not in {"abuse", "spam", "unverified-batch"} or not note:
        raise ApiError(422, "invalid_field", "请选择公开楼层和举报理由。", {"form": "举报内容不完整。"})
    report_id = "rep-" + secrets.token_hex(4)
    conn.execute(
        """
        INSERT INTO reports (
          id, reporter_id, topic_id, post_number, rule_code, note, state, version, intent_id, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, 'open', 1, ?, ?)
        """,
        (report_id, user["forum_user_id"], topic_id, post_number, rule, note, payload["intentId"], _now()),
    )
    body = {"reportId": report_id, "state": "open", "pointsChanged": False}
    _remember(conn, user["forum_user_id"], "report", payload, body)
    return body


def _decide(conn, user, payload: dict) -> dict:
    stored = _replay(conn, user["forum_user_id"], "decision", payload)
    if stored:
        return stored
    report_id = payload.get("reportId")
    action = payload.get("action")
    reason = str(payload.get("reason", "")).strip()
    report = conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
    if report is None or action not in {"uphold", "close"} or not reason:
        raise ApiError(422, "invalid_field", "处理决定不完整。", {"form": "请填写决定和理由。"})
    if int(payload.get("expectedVersion", -1)) != report["version"] or report["state"] != "open":
        raise ApiError(409, "version_conflict", "这份举报已经处理过。")
    points = 0 if action == "close" else int(payload.get("pointsDelta", -3))
    if action == "uphold" and points >= 0:
        raise ApiError(422, "invalid_field", "确认成立时分值应为负数。", {"pointsDelta": "请填写扣分。"})
    restriction = payload.get("restrictionKind")
    expiry = payload.get("expiresAt")
    if restriction is not None and restriction != "posting":
        raise ApiError(422, "invalid_field", "不支持该限制类型。")
    if (restriction is not None and action != "uphold") or (expiry is not None and restriction is None):
        raise ApiError(422, "invalid_field", "只有确认成立后才能设置发表限制和期限。")
    if expiry is not None:
        if not isinstance(expiry, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", expiry):
            raise ApiError(422, "invalid_field", "限制期限须使用 UTC 格式，例如 2026-12-01T00:00:00Z。")
        try:
            datetime.strptime(expiry, "%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            raise ApiError(422, "invalid_field", "限制期限不是有效时间。")
        if expiry <= _now():
            raise ApiError(422, "invalid_field", "限制期限必须晚于现在。")
    author = conn.execute(
        "SELECT author_id FROM posts WHERE topic_id = ? AND post_number = ?",
        (report["topic_id"], report["post_number"]),
    ).fetchone()
    decision_id = "dec-" + secrets.token_hex(4)
    changed = conn.execute(
        "UPDATE reports SET state = ?, version = version + 1 WHERE id = ? AND state = 'open' AND version = ?",
        ("upheld" if action == "uphold" else "closed", report_id, report["version"]),
    ).rowcount
    if changed != 1:
        raise ApiError(409, "version_conflict", "这份举报已经处理过。")
    conn.execute(
        """
        INSERT INTO decisions (
          id, report_id, subject_user_id, actor_id, rule_code, reason, points_delta, action,
          version, appeal_state, restriction_kind, restriction_enabled, expires_at, created_at, intent_id
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, 'none', ?, ?, ?, ?, ?)
        """,
        (
            decision_id,
            report_id,
            author["author_id"],
            user["forum_user_id"],
            report["rule_code"],
            reason,
            points,
            action,
            restriction,
            int(restriction == "posting"),
            expiry,
            _now(),
            payload["intentId"],
        ),
    )
    if points:
        conn.execute(
            "INSERT INTO ledger (id, decision_id, user_id, delta, kind, created_at) VALUES (?, ?, ?, ?, 'decision', ?)",
            (f"led-{decision_id}", decision_id, author["author_id"], points, _now()),
        )
    _notify(conn, author["author_id"], "有一条与你相关的处理结果。", report["topic_id"], report["post_number"])
    reporter_active = conn.execute(
        "SELECT 1 FROM users WHERE forum_user_id = ? AND closed = 0", (report["reporter_id"],)
    ).fetchone()
    if reporter_active:
        _notify(conn, report["reporter_id"], f"你的举报 {report_id} 已处理，请在我的举报中查看。", None, None)
    body = {"decisionId": decision_id, "action": action, "pointsDelta": points, "version": 1}
    _remember(conn, user["forum_user_id"], "decision", payload, body)
    return body


def _appeal(conn, user, payload: dict) -> dict:
    decision_id = str(payload.get("decisionId", ""))
    reason = str(payload.get("reason", "")).strip()
    decision = conn.execute("SELECT * FROM decisions WHERE id = ?", (decision_id,)).fetchone()
    if decision is None or decision["subject_user_id"] != user["forum_user_id"] or not reason:
        raise ApiError(404, "not_found", "没有可以申诉的决定。")
    existing = conn.execute("SELECT * FROM appeals WHERE decision_id = ?", (decision_id,)).fetchone()
    if existing:
        return {"appealId": existing["id"], "state": existing["state"], "version": existing["version"], "duplicate": True}
    appeal_id = "apl-" + decision_id
    conn.execute(
        """
        INSERT INTO appeals (id, decision_id, appellant_id, reason, state, version, created_at)
        VALUES (?, ?, ?, ?, 'open', 1, ?)
        """,
        (appeal_id, decision_id, user["forum_user_id"], reason, _now()),
    )
    conn.execute("UPDATE decisions SET appeal_state = 'open' WHERE id = ?", (decision_id,))
    return {"appealId": appeal_id, "state": "open", "version": 1, "duplicate": False}


def _review_appeal(conn, user, appeal_id: str, payload: dict) -> dict:
    stored = _replay(conn, user["forum_user_id"], "review-appeal", payload, target=("appealId", appeal_id))
    if stored:
        return stored
    appeal = conn.execute("SELECT * FROM appeals WHERE id = ?", (appeal_id,)).fetchone()
    decision = None if appeal is None else conn.execute(
        "SELECT * FROM decisions WHERE id = ?",
        (appeal["decision_id"],),
    ).fetchone()
    outcome = payload.get("outcome")
    reason = str(payload.get("reason", "")).strip()
    if appeal is None or decision is None or outcome not in {"uphold", "reverse", "adjust"} or not reason:
        raise ApiError(422, "invalid_field", "复核内容不完整。", {"outcome": "请选择维持、撤销或调整扣分。"})
    if decision["actor_id"] == user["forum_user_id"]:
        raise ApiError(403, "forbidden", "原处理人不能复核这件申诉。")
    expected_version = _form_integer(payload.get("expectedVersion"), "版本")
    if appeal["state"] != "open" or expected_version != appeal["version"]:
        raise ApiError(409, "version_conflict", "这件申诉已经有了结果。")
    adjusted = payload.get("adjustedPointsDelta")
    if outcome == "adjust" and (decision["action"] != "uphold" or decision["points_delta"] >= 0 or
            type(adjusted) is not int or not -2147483648 <= adjusted < 0 or adjusted == decision["points_delta"]):
        raise ApiError(422, "invalid_field", "调整后分值须为不同于原扣分的负整数；完全撤销请选择撤销。")
    changed = conn.execute(
        """
        UPDATE appeals SET state = 'closed', outcome = ?, reviewer_id = ?, review_reason = ?, reviewed_at = ?, version = version + 1
        WHERE id = ? AND state = 'open' AND version = ?
        """,
        (outcome, user["forum_user_id"], reason, _now(), appeal_id, appeal["version"]),
    ).rowcount
    if changed != 1:
        raise ApiError(409, "version_conflict", "这件申诉已经有了结果。")
    if outcome == "reverse" and decision["points_delta"]:
        conn.execute(
            """
            INSERT INTO ledger (id, decision_id, user_id, delta, kind, created_at)
            VALUES (?, ?, ?, ?, 'reversal', ?)
            """,
            (
                f"rev-{decision['id']}",
                decision["id"],
                decision["subject_user_id"],
                -decision["points_delta"],
                _now(),
            ),
        )
    if outcome == "adjust":
        conn.execute(
            "INSERT INTO ledger (id, decision_id, user_id, delta, kind, created_at) VALUES (?, ?, ?, ?, 'adjustment', ?)",
            (f"adj-{decision['id']}", decision["id"], decision["subject_user_id"], adjusted - decision["points_delta"], _now()),
        )
    conn.execute(
        "UPDATE decisions SET appeal_state = ? WHERE id = ?",
        ({"reverse": "reversed", "adjust": "adjusted", "uphold": "upheld"}[outcome], decision["id"]),
    )
    _notify(conn, appeal["appellant_id"], "申诉复核有了结果。", None, None)
    body = {"appealId": appeal_id, "outcome": outcome, "version": appeal["version"] + 1}
    if outcome == "adjust":
        body["adjustedPointsDelta"] = adjusted
    _remember(conn, user["forum_user_id"], "review-appeal", payload, body)
    return body


def _fingerprint(payload: dict) -> str:
    raw = str(payload.get("sourceUrl") or payload.get("externalId") or "").strip()
    if not raw:
        raise ApiError(422, "invalid_field", "线索需要来源地址。", {"sourceUrl": "请填写来源地址。"})
    return hashlib.sha256(raw.encode()).hexdigest()


def _lead(conn, payload: dict) -> dict | None:
    row = conn.execute(
        """
        SELECT n.id, n.slug, n.state, n.version
        FROM news n JOIN news_leads l ON l.news_id = n.id
        WHERE l.fingerprint = ?
        """,
        (_fingerprint(payload),),
    ).fetchone()
    if row is None:
        return None
    return {"newsId": row["id"], "slug": row["slug"], "state": row["state"], "version": row["version"]}


def _bind_lead(conn, payload: dict, news_id: str, origin: str) -> None:
    conn.execute(
        "INSERT INTO news_leads (fingerprint, news_id, origin) VALUES (?, ?, ?)",
        (_fingerprint(payload), news_id, origin),
    )


def _submit_news(conn, user, payload: dict) -> dict:
    stored = _replay(conn, user["forum_user_id"], "submit-news", payload)
    if stored:
        return stored
    existing = _lead(conn, payload)
    if existing:
        body = {**existing, "duplicate": True, "origin": "member"}
    else:
        saved = _save_news(conn, user, payload, None)
        _bind_lead(conn, payload, saved["newsId"], "member")
        body = {**saved, "duplicate": False, "origin": "member"}
    _remember(conn, user["forum_user_id"], "submit-news", payload, body)
    return body


def _ingest_news(conn, user, payload: dict) -> dict:
    stored = _replay(conn, user["forum_user_id"], "ingest-news", payload)
    if stored:
        return stored
    if payload.get("upstream") == "timeout":
        raise ApiError(503, "upstream_timeout", "新闻来源暂时不能读取，已有稿件仍在。")
    items = payload.get("items")
    if not isinstance(items, list) or not items:
        raise ApiError(422, "invalid_field", "没有可导入的线索。", {"items": "请提供来稿列表。"})
    created = 0
    reused = 0
    ids = []
    for item in items:
        if not isinstance(item, dict):
            raise ApiError(422, "invalid_field", "线索格式无效。", {"items": "每一条都要是稿件。"})
        existing = _lead(conn, item)
        if existing:
            reused += 1
            ids.append(existing["newsId"])
            continue
        saved = _save_news(conn, user, item, None)
        _bind_lead(conn, item, saved["newsId"], "feed")
        created += 1
        ids.append(saved["newsId"])
    body = {"created": created, "reused": reused, "newsIds": ids, "published": 0}
    _remember(conn, user["forum_user_id"], "ingest-news", payload, body)
    return body


def _news_links(conn, payload: dict, current=None):
    if "problemUid" in payload or "problemUids" in payload:
        raw = payload.get("problemUids")
        if raw is None:
            single = str(payload.get("problemUid") or "").strip()
            raw = [single] if single else []
        if isinstance(raw, str):
            raw = [part.strip() for part in raw.split(",") if part.strip()]
        if not isinstance(raw, list):
            raise ApiError(422, "invalid_field", "问题编号格式无效。", {"problemUid": "请填写问题编号。"})
        uids = []
        for uid in raw:
            uid = str(uid).strip()
            if not uid:
                continue
            found = conn.execute("SELECT 1 FROM problems WHERE problem_uid = ?", (uid,)).fetchone()
            if found is None:
                raise ApiError(422, "invalid_field", "没有这个公开问题。", {"problemUid": "问题编号不存在。"})
            uids.append(uid)
        problem_json = json.dumps(uids, ensure_ascii=False)
    else:
        problem_json = current["problem_uids"] if current is not None else "[]"
    if "topicId" in payload or "postNumber" in payload:
        topic_raw = str(payload.get("topicId") or "").strip()
        post_raw = str(payload.get("postNumber") or "").strip()
        if not topic_raw and not post_raw:
            return problem_json, None, None
        if not re.fullmatch(r"[0-9]{1,18}", topic_raw) or not re.fullmatch(r"[0-9]{1,18}", post_raw):
            raise ApiError(422, "invalid_field", "讨论楼层编号无效。", {"topicId": "请填写主题和楼层。"})
        topic_id = int(topic_raw)
        post_number = int(post_raw)
        topic = _public_topic(conn, topic_id)
        post = conn.execute(
            "SELECT 1 FROM posts WHERE topic_id = ? AND post_number = ? AND state = 'published'",
            (topic_id, post_number),
        ).fetchone()
        if topic is None or post is None:
            raise ApiError(422, "invalid_field", "这个楼层还不能关联。", {"postNumber": "请选择公开楼层。"})
        return problem_json, topic_id, post_number
    if current is not None:
        return problem_json, current["topic_id"], current["post_number"]
    return problem_json, None, None


def _news_editor_state(state) -> str:
    return state if isinstance(state, str) and state in NEWS_STATES else "draft"


def _news_editor_redirect(state: str, *, edit: str, notice: str) -> RedirectResponse:
    query = urlencode({"state": state, "edit": edit, "notice": notice})
    return RedirectResponse(f"/staff/news?{query}", status_code=303)


def _staff_news_screen(request: Request, state: str, *, edit: str = "", draft: dict | None = None,
                       preview: bool = False, notice: str = "", message: str = "", status: int = 200,
                       page: int = 1, query: str = ""):
    state = _news_editor_state(state)
    query = query.strip()[:200]
    page_size = 30
    with _db(request) as conn:
        user = _optional_user(conn, request)
        if user is None or "news_editor" not in json.loads(user["roles"]):
            return RedirectResponse("/login?next=/staff/news", status_code=303)
        total = conn.execute(
            "SELECT COUNT(*) FROM news WHERE state = ? AND instr(lower(title), lower(?)) > 0",
            (state, query),
        ).fetchone()[0]
        last_page = max(1, (total + page_size - 1) // page_size)
        page = min(max(1, page), last_page)
        items = conn.execute(
            """
            SELECT id, slug, title, version,
                   COALESCE(edition_on, source_published_on, date(published_at, '+8 hours')) AS archive_on
            FROM news WHERE state = ? AND instr(lower(title), lower(?)) > 0
            ORDER BY archive_on DESC, (id LIKE 'arxiv-%'), COALESCE(updated_at, published_at) DESC, id
            LIMIT ? OFFSET ?
            """,
            (state, query, page_size, (page - 1) * page_size),
        ).fetchall()
        edit_id = edit or str((draft or {}).get("newsId") or "")
        item = conn.execute("SELECT * FROM news WHERE id=?", (edit_id,)).fetchone() if edit_id else None
        if edit_id and item is None and not message:
            message = "没有这篇稿件。"
            status = 404
        if draft is None and item is not None:
            draft = {
                "newsId": item["id"], "expectedVersion": item["version"],
                "title": item["title"], "summary": item["summary"], "body": item["body"],
                "sourceName": item["source_name"], "sourceUrl": item["source_url"],
                "sourcePublishedOn": item["source_published_on"],
                "editionOn": item["edition_on"],
                "problemUids": ", ".join(json.loads(item["problem_uids"])),
                "topicId": item["topic_id"], "postNumber": item["post_number"],
            }
        csrf = user["csrf"]
    draft = draft or {}
    response = _html(request, "staff_news.html", {
        "items": items, "state": state, "states": NEWS_STATES,
        "news_query": query, "news_page": page, "last_news_page": last_page, "news_total": total,
        "draft": draft, "editing_state": item["state"] if item else None,
        "csrf": csrf, "message": message, "preview": preview,
        "preview_source": news_source_href(draft.get("sourceUrl")) if preview else None,
        "notice": {"saved": "稿件已保存。", "published": "新闻已发布。", "withdrawn": "新闻已撤下。"}.get(notice),
    }, status=status)
    response.headers["Cache-Control"] = "private, no-store"
    return response


def _news_version_matches(payload: dict, current) -> bool:
    supplied = payload.get("expectedVersion")
    return (isinstance(supplied, str) or type(supplied) is int) and str(supplied) == str(current["version"])


def _save_news(conn, user, payload: dict, news_id: str | None) -> dict:
    title = str(payload.get("title", "")).strip()
    summary = str(payload.get("summary", "")).strip()
    body = str(payload.get("body", "")).strip()
    if not title or not summary or not body:
        raise ApiError(422, "invalid_field", "标题、摘要和正文都要填写。", {"form": "稿件不完整。"})
    if len(title) > 200 or len(summary) > 1000 or len(body) > 50000:
        raise ApiError(422, "invalid_field", "标题、摘要或正文太长，请缩短后保存。")
    if "sourceUrl" in payload:
        value = payload["sourceUrl"]
        if value is not None and (not isinstance(value, str) or (value.strip() and not news_source_href(value.strip()))):
            raise ApiError(422, "invalid_field", "请填写有效的原始来源链接。", {"sourceUrl": "使用 HTTP、HTTPS 或本站来源档案链接。"})
        payload["sourceUrl"] = value.strip() if value else None
    if "sourceName" in payload:
        payload["sourceName"] = str(payload["sourceName"] or "").strip()
    for field, label in (("sourcePublishedOn", "原文发布日期"), ("editionOn", "归档日期")):
        if field in payload:
            value = payload[field]
            try:
                payload[field] = date.fromisoformat(str(value)).isoformat() if value else None
            except ValueError:
                raise ApiError(422, "invalid_field", f"请选择有效的{label}。") from None
    if news_id is None:
        news_id = "news-" + secrets.token_hex(3)
        slug = str(payload.get("slug") or news_id)
        conn.execute(
            """
            INSERT INTO news (
              id, slug, title, summary, body, source_name, source_url, source_published_on, edition_on, byline, published_at,
              state, image_url, problem_uids, topic_id, post_number, version
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, 'draft', NULL, ?, ?, ?, 1)
            """,
            (
                news_id,
                slug,
                title,
                summary,
                body,
                payload.get("sourceName"),
                payload.get("sourceUrl"),
                payload.get("sourcePublishedOn"),
                payload.get("editionOn"),
                user["nickname"],
                * _news_links(conn, payload),
            ),
        )
        return {"newsId": news_id, "slug": slug, "state": "draft", "version": 1}
    current = conn.execute("SELECT * FROM news WHERE id = ?", (news_id,)).fetchone()
    if current is None:
        raise ApiError(404, "not_found", "没有这篇稿件。")
    if not _news_version_matches(payload, current):
        raise ApiError(409, "version_conflict", "稿件已有新版本，请刷新后核对。")
    loses_source = current["state"] == "published" and (
        not payload.get("sourceName", current["source_name"]) or not payload.get("sourceUrl", current["source_url"])
    )
    previously_verified = _verified_archive_problems(conn) if loses_source else set()
    changed = conn.execute(
        """
        UPDATE news
        SET title = ?, summary = ?, body = ?, source_name = ?, source_url = ?, source_published_on = ?, edition_on = ?, updated_at = ?,
            problem_uids = ?, topic_id = ?, post_number = ?, version = version + 1
        WHERE id = ? AND version = ?
        """,
        (
            title,
            summary,
            body,
            payload.get("sourceName", current["source_name"]),
            payload.get("sourceUrl", current["source_url"]),
            payload.get("sourcePublishedOn", current["source_published_on"]),
            payload.get("editionOn", current["edition_on"]),
            _now(),
            *_news_links(conn, payload, current),
            news_id,
            current["version"],
        ),
    ).rowcount
    if changed != 1:
        raise ApiError(409, "version_conflict", "稿件已有新版本，请刷新后核对。")
    _notify_changed_archive_problems(conn, previously_verified)
    reindex(conn)
    return {"newsId": news_id, "state": current["state"], "version": current["version"] + 1}


def _publish_news(conn, news_id: str, payload: dict, *, withdraw: bool) -> dict:
    current = conn.execute("SELECT * FROM news WHERE id = ?", (news_id,)).fetchone()
    if current is None:
        raise ApiError(404, "not_found", "没有这篇稿件。")
    if not _news_version_matches(payload, current):
        raise ApiError(409, "version_conflict", "稿件已有新版本，请刷新后核对。")
    if not withdraw and (not current["source_name"] or not news_source_href(current["source_url"])):
        raise ApiError(422, "invalid_field", "发布前请补全来源名称和有效链接。", {"sourceName": "请填写来源。"})
    previously_verified = _verified_archive_problems(conn) if withdraw and current["state"] == "published" else set()
    state = "withdrawn" if withdraw else "published"
    stamp = current["published_at"] or _now()
    changed = conn.execute(
        "UPDATE news SET state = ?, published_at = ?, version = version + 1 WHERE id = ? AND version = ?",
        (state, None if withdraw else stamp, news_id, current["version"]),
    ).rowcount
    if changed != 1:
        raise ApiError(409, "version_conflict", "稿件已有新版本，请刷新后核对。")
    _notify_changed_archive_problems(conn, previously_verified)
    reindex(conn)
    return {"newsId": news_id, "state": state, "version": current["version"] + 1}


def _link_problem_discussion(conn, user, uid: str, payload: dict) -> dict:
    if conn.execute("SELECT 1 FROM problems WHERE problem_uid = ?", (uid,)).fetchone() is None:
        raise ApiError(404, "not_found", "没有这个公开问题。")
    values = []
    for field in ("topicId", "postNumber"):
        raw = payload.get(field)
        if isinstance(raw, bool) or not isinstance(raw, (str, int)) or not re.fullmatch(r"[0-9]{1,15}", str(raw)):
            raise ApiError(422, "invalid_field", "请填写有效的讨论和楼层编号。", {field: "请填写正整数。"})
        value = int(raw)
        if value < 1:
            raise ApiError(422, "invalid_field", "请填写有效的讨论和楼层编号。", {field: "请填写正整数。"})
        values.append(value)
    topic_id, post_number = values
    if not _public_floor(conn, topic_id, post_number):
        raise ApiError(404, "not_found", "这个公开讨论楼层不可用。")
    previous = conn.execute(
        "SELECT post_number FROM topic_problems WHERE problem_uid = ? AND topic_id = ?", (uid, topic_id)
    ).fetchone()
    if previous is not None:
        state = conn.execute("SELECT state FROM archive_topic_link_state WHERE problem_uid = ? AND topic_id = ?",
                             (uid, topic_id)).fetchone()
        if state is not None and state["state"] == "withdrawn":
            raise ApiError(409, "link_withdrawn", "该关联已撤回，请查看处理记录后恢复或更正。")
        if previous["post_number"] != post_number:
            raise ApiError(409, "link_conflict", "该讨论已有原关联楼层，请先人工核对。")
        return {"problemUid": uid, "topicId": topic_id, "postNumber": post_number, "created": False}
    conn.execute("INSERT INTO topic_problems (problem_uid, topic_id, post_number) VALUES (?, ?, ?)",
                 (uid, topic_id, post_number))
    conn.execute("INSERT INTO archive_editor_topic_links (problem_uid, topic_id, post_number, actor_id, created_at) "
                 "VALUES (?, ?, ?, ?, ?)", (uid, topic_id, post_number, user["forum_user_id"], _now()))
    return {"problemUid": uid, "topicId": topic_id, "postNumber": post_number, "created": True}


def _archive_link_context(conn, uid: str) -> dict:
    rows = conn.execute(
        "SELECT tp.topic_id, tp.post_number, COALESCE(st.state, 'visible') AS state, "
        "COALESCE(st.version, 1) AS version FROM topic_problems tp "
        "LEFT JOIN archive_topic_link_state st ON st.problem_uid=tp.problem_uid AND st.topic_id=tp.topic_id "
        "WHERE tp.problem_uid = ? ORDER BY tp.topic_id", (uid,)
    ).fetchall()
    history = conn.execute(
        "SELECT topic_id, action, old_post_number, new_post_number, actor_id, reason, version, created_at "
        "FROM archive_topic_link_changes WHERE problem_uid = ? ORDER BY id DESC LIMIT 50", (uid,)
    ).fetchall()
    return {"linkRows": [{**dict(row), "intent": _new_intent()} for row in rows],
            "linkHistory": [dict(row) for row in history]}


def _change_problem_discussion(conn, user, uid: str, topic_id: int, payload: dict) -> dict:
    if topic_id < 1 or topic_id > 999999999999999:
        raise ApiError(422, "invalid_field", "讨论编号无效。")
    stored = _replay(conn, user["forum_user_id"], "archive-link-action", payload, target=("problemUid", uid))
    if stored:
        if stored.get("topicId") != topic_id:
            raise ApiError(409, "intent_conflict", "同一请求标识对应了不同目标。")
        return {**stored, "replayed": True}
    if conn.execute("SELECT 1 FROM problems WHERE problem_uid = ?", (uid,)).fetchone() is None:
        raise ApiError(404, "not_found", "没有这个公开问题。")
    action = payload.get("action")
    reason = payload.get("reason")
    raw_version = payload.get("expectedVersion")
    if not isinstance(action, str) or action not in {"withdraw", "restore", "correct"} or not isinstance(reason, str) or not reason.strip() or len(reason.strip()) > 500:
        raise ApiError(422, "invalid_field", "请选择处理方式并填写不超过 500 字的原因。")
    if isinstance(raw_version, bool) or not isinstance(raw_version, (str, int)) or not re.fullmatch(r"[0-9]{1,15}", str(raw_version)) or int(raw_version) < 1:
        raise ApiError(422, "invalid_field", "关联版本无效，请刷新后重试。")
    link = conn.execute("SELECT post_number FROM topic_problems WHERE problem_uid = ? AND topic_id = ?",
                        (uid, topic_id)).fetchone()
    if link is None:
        raise ApiError(404, "not_found", "没有这个讨论关联。")
    status = conn.execute("SELECT state, version FROM archive_topic_link_state WHERE problem_uid = ? AND topic_id = ?",
                          (uid, topic_id)).fetchone()
    state, version = (status["state"], status["version"]) if status else ("visible", 1)
    if int(raw_version) != version or (action == "withdraw" and state != "visible") or (action != "withdraw" and state != "withdrawn"):
        raise ApiError(409, "version_conflict", "关联状态已变化，请刷新后核对。")
    old_number = link["post_number"]
    new_number = old_number
    if action == "correct":
        raw_number = payload.get("postNumber")
        if isinstance(raw_number, bool) or not isinstance(raw_number, (str, int)) or not re.fullmatch(r"[0-9]{1,15}", str(raw_number)) or int(raw_number) < 1:
            raise ApiError(422, "invalid_field", "请填写有效的新楼层编号。")
        new_number = int(raw_number)
        if new_number == old_number:
            raise ApiError(422, "invalid_field", "新楼层与原楼层相同，请使用恢复关联。")
    if action != "withdraw" and not _public_floor(conn, topic_id, new_number):
        raise ApiError(404, "not_found", "这个公开讨论楼层不可用。")
    new_state = "withdrawn" if action == "withdraw" else "visible"
    if action == "correct":
        conn.execute("UPDATE topic_problems SET post_number = ? WHERE problem_uid = ? AND topic_id = ?",
                     (new_number, uid, topic_id))
    conn.execute("INSERT INTO archive_topic_link_state (problem_uid, topic_id, state, version) VALUES (?, ?, ?, ?) "
                 "ON CONFLICT(problem_uid, topic_id) DO UPDATE SET state=excluded.state, version=excluded.version",
                 (uid, topic_id, new_state, version + 1))
    conn.execute("INSERT INTO archive_topic_link_changes (problem_uid, topic_id, action, old_post_number, new_post_number, "
                 "actor_id, reason, version, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                 (uid, topic_id, action, old_number, new_number, user["forum_user_id"], reason.strip(), version + 1, _now()))
    result = {"problemUid": uid, "topicId": topic_id, "postNumber": new_number,
              "state": new_state, "version": version + 1, "replayed": False}
    _remember(conn, user["forum_user_id"], "archive-link-action", payload, result)
    return result


def _add_event(conn, user, uid: str, payload: dict) -> dict:
    stored = _replay(conn, user["forum_user_id"], "add-event", payload, target=("problemUid", uid))
    if stored:
        return stored
    roles = set(json.loads(user["roles"]))
    if "archive_editor" not in roles and "overall_verifier" not in roles:
        raise ApiError(403, "forbidden", "没有档案编辑权限。")
    problem = conn.execute("SELECT * FROM problems WHERE problem_uid = ?", (uid,)).fetchone()
    if problem is None:
        raise ApiError(404, "not_found", "没有这个公开问题。")
    event_type = str(payload.get("eventType", ""))
    precision = str(payload.get("datePrecision", ""))
    occurred = str(payload.get("occurredOn", ""))
    scope = str(payload.get("scope", ""))
    statement_ref = str(payload.get("statementRef", "")).strip()
    source_title = str(payload.get("sourceTitle", "")).strip()
    if payload.get("sourceHref") is not None and not isinstance(payload["sourceHref"], str):
        raise ApiError(422, "invalid_field", "来源地址必须是文字。")
    affects_input = payload.get("affectsOverall")
    if affects_input not in (None, False, True, 0, 1, "", "0", "1"):
        raise ApiError(422, "invalid_field", "总体结论选项无效。")
    affects = 1 if affects_input in (True, 1, "1") else 0
    if event_type not in {"author_claim", "formal_verification", "independent_review", "paper_acceptance", "overall_verification", "retraction"}:
        raise ApiError(422, "invalid_field", "事件类型无效。", {"eventType": "不支持这个类型。"})
    verification = payload.get("verificationStatus") or "submitted"
    if verification not in ("submitted", "accepted"):
        raise ApiError(422, "invalid_field", "核验状态无效。")
    basis_input = payload.get("basisEventIds") or []
    if isinstance(basis_input, str):
        basis_input = [part.strip() for part in basis_input.replace("，", ",").split(",") if part.strip()]
    if not isinstance(basis_input, list) or len(basis_input) > 32 or not all(isinstance(part, str) and part.strip() == part and part for part in basis_input):
        raise ApiError(422, "invalid_field", "依据事件编号无效。")
    if len(set(basis_input)) != len(basis_input) or (basis_input and event_type != "overall_verification"):
        raise ApiError(422, "invalid_field", "只有总体核验可关联不重复的依据事件。")
    if event_type == "overall_verification" and verification == "accepted" and not basis_input:
        raise ApiError(422, "invalid_field", "已接纳的总体核验必须关联同题有效依据。")
    for basis_id in basis_input:
        evidence = conn.execute("""SELECT * FROM events WHERE id = ? AND problem_uid = ? AND is_public = 1
                               AND id NOT IN (SELECT supersedes_id FROM events WHERE problem_uid = ?
                                              AND is_public = 1 AND supersedes_id IS NOT NULL)""",
                                (basis_id, uid, uid)).fetchone()
        if (evidence is None or evidence["scope"] != "overall" or evidence["verification_status"] != "accepted"
                or evidence["event_type"] not in {"formal_verification", "independent_review", "paper_acceptance"}
                or not _basis_source_available(conn, evidence)):
            raise ApiError(422, "invalid_field", "总体核验的依据必须是同题、公开、有效且已接纳的总体证据。")
    if precision not in {"year", "month", "day"} or not source_title or not occurred:
        raise ApiError(422, "invalid_field", "日期、精度和来源都要填写。", {"sourceTitle": "请填写来源。"})
    formats = {"year": (r"\d{4}", "%Y"), "month": (r"\d{4}-\d{2}", "%Y-%m"), "day": (r"\d{4}-\d{2}-\d{2}", "%Y-%m-%d")}
    pattern, date_format = formats[precision]
    try:
        if not re.fullmatch(pattern, occurred):
            raise ValueError
        datetime.strptime(occurred, date_format)
    except ValueError:
        raise ApiError(422, "invalid_field", "日期必须有效并与所选精度一致。", {"occurredOn": "请核对日期和精度。"})
    if scope not in {"overall", "special_case"} or not statement_ref:
        raise ApiError(422, "invalid_field", "请填写适用命题并选择有效范围。")
    if affects and event_type not in {"overall_verification", "retraction"}:
        raise ApiError(422, "invalid_field", "作者声明或形式化记录不能自动成为总体核验决定。")
    if affects or event_type == "overall_verification":
        if "overall_verifier" not in roles or scope != "overall":
            raise ApiError(403, "forbidden", "总体结论需要单独的核验权限，并且范围必须是原题。")
        affects = 1
    supersedes = payload.get("supersedesId")
    if event_type == "retraction" and not supersedes:
        raise ApiError(422, "invalid_field", "撤回必须指向已有事件。", {"supersedesId": "请选择要撤回的事件。"})
    if supersedes:
        previous = conn.execute("SELECT problem_uid, event_type, affects_overall, is_public FROM events WHERE id = ?", (supersedes,)).fetchone()
        if previous is None or previous["problem_uid"] != uid or not previous["is_public"]:
            raise ApiError(422, "invalid_field", "更正必须指向同一问题的已有事件。", {"supersedesId": "不能跨题引用。"})
        if previous["affects_overall"] or previous["event_type"] == "overall_verification":
            if "overall_verifier" not in roles or scope != "overall":
                raise ApiError(403, "forbidden", "更正总体核验需要单独的核验权限，并且范围必须是原题。")
            if event_type not in {"overall_verification", "retraction"}:
                raise ApiError(422, "invalid_field", "总体核验只能由总体核验或撤回事件更正。")
            affects = 1
    previous_status = derived_overall(conn, uid)
    event_id = _next_event_id(conn)
    conn.execute(
        """
        INSERT INTO events (
          id, problem_uid, event_type, occurred_on, date_precision, scope, statement_ref,
          source_title, source_href, verification_status, supersedes_id, contributor_handle,
          affects_overall, is_public, basis_event_ids
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
        """,
        (
            event_id,
            uid,
            event_type,
            occurred,
            precision,
            scope,
            statement_ref,
            source_title,
            payload.get("sourceHref"),
            verification,
            supersedes,
            user["handle"],
            affects,
            json.dumps(basis_input, ensure_ascii=False),
        ),
    )
    conn.execute("INSERT INTO archive_editor_events SELECT * FROM events WHERE id = ?", (event_id,))
    href = payload.get("sourceHref")
    floor = _discussion_source_floor(conn, href) if href else None
    if floor:
        conn.execute("INSERT INTO archive_event_floor_sources (event_id, source_href, topic_id, post_number, post_version) VALUES (?, ?, ?, ?, ?)",
                     (event_id, href, *floor))
    current_status = derived_overall(conn, uid)
    if previous_status == "verified" and current_status != "verified":
        _notify_archive_change(conn, uid)
    status = derived_overall(conn, problem["parent_uid"] or uid)
    if problem["parent_uid"]:
        parent_status = derived_overall(conn, problem["parent_uid"])
    else:
        parent_status = derived_overall(conn, uid)
    body = {
        "eventId": event_id,
        "problemUid": uid,
        "overallStatus": current_status,
        "parentOverallStatus": parent_status if problem["parent_uid"] else status,
    }
    _remember(conn, user["forum_user_id"], "add-event", payload, body)
    return body


def _block(conn, user, handle: str, enabled: bool) -> dict:
    target = _user_by_handle(conn, handle)
    if target["forum_user_id"] == user["forum_user_id"]:
        raise ApiError(422, "invalid_field", "不能屏蔽自己。", {"handle": "请选择其他用户。"})
    if enabled:
        conn.execute(
            "INSERT OR IGNORE INTO blocks (blocker_id, blocked_id) VALUES (?, ?)",
            (user["forum_user_id"], target["forum_user_id"]),
        )
    else:
        conn.execute(
            "DELETE FROM blocks WHERE blocker_id = ? AND blocked_id = ?",
            (user["forum_user_id"], target["forum_user_id"]),
        )
    return {"handle": handle, "blocked": enabled}


def _close_account(conn, payload: dict, actor) -> dict:
    email = str(payload.get("email", "")).strip().lower()
    password = str(payload.get("password", ""))
    confirmation = str(payload.get("confirmation", "")).strip()
    intent = str(payload.get("intentId", ""))
    if not INTENT.match(intent):
        raise ApiError(422, "invalid_field", "请提供稳定的请求标识。", {"intentId": "请求标识无效。"})
    if confirmation != CLOSURE_CONFIRMATION:
        raise ApiError(422, "invalid_field", CLOSURE_EFFECT, {"confirmation": "请填写“注销社区账号”以确认。"})
    user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    if user is None or not _password_ok(password, user["password_hash"]):
        raise ApiError(401, "unauthenticated", "邮箱或密码不正确。")
    if actor is not None and actor["forum_user_id"] != user["forum_user_id"]:
        raise ApiError(403, "forbidden", "只能注销当前登录的账号。")
    existing = conn.execute(
        "SELECT * FROM account_closures WHERE forum_user_id = ?",
        (user["forum_user_id"],),
    ).fetchone()
    if existing:
        return _closure_body(existing, duplicate=True)
    closure_id = "cls-" + secrets.token_hex(8)
    conn.execute(
        "INSERT INTO account_closures (id, forum_user_id, intent_id, created_at) VALUES (?, ?, ?, ?)",
        (closure_id, user["forum_user_id"], intent, _now()),
    )
    conn.execute("UPDATE users SET closed = 1 WHERE forum_user_id = ?", (user["forum_user_id"],))
    conn.execute("DELETE FROM attachment_uploads WHERE actor_id = ?", (user["forum_user_id"],))
    conn.execute("DELETE FROM sessions WHERE forum_user_id = ?", (user["forum_user_id"],))
    row = conn.execute("SELECT * FROM account_closures WHERE id = ?", (closure_id,)).fetchone()
    return _closure_body(row, duplicate=False)


def _closure_body(row, *, duplicate: bool | None = None) -> dict:
    body = {
        "closureId": row["id"],
        "scope": "community-account",
        "wechatUnbindOnly": False,
        "sessionsRevoked": True,
        "effect": CLOSURE_EFFECT,
        "supportEmail": SUPPORT_EMAIL,
    }
    if duplicate is not None:
        body["duplicate"] = duplicate
    return body


def _topic_label(state: str, visibility: str) -> str:
    if state == "published" and visibility == "public":
        return "已公开"
    if state == "published":
        return "未公开"
    return STATE_LABELS.get(state, state)


def _my_posts(conn, user) -> dict:
    topics = conn.execute(
        """
        SELECT t.id, t.title, t.state, t.visibility, t.version, t.review_reason, t.topic_kind,
               c.visibility AS community_visibility,
               p.source_markdown
        FROM topics t
        JOIN communities c ON c.id = t.community_id
        LEFT JOIN posts p ON p.topic_id = t.id AND p.post_number = 1
        WHERE t.author_id = ? ORDER BY t.id
        """,
        (user["forum_user_id"],),
    ).fetchall()
    replies = conn.execute(
        """
        SELECT p.topic_id, p.post_number, p.state, p.source_markdown,
               t.title AS topic_title, t.state AS topic_state, t.visibility AS topic_visibility,
               c.visibility AS community_visibility
        FROM posts p JOIN topics t ON t.id = p.topic_id
        JOIN communities c ON c.id = t.community_id
        WHERE p.author_id = ? AND p.post_number > 1 ORDER BY p.id
        """,
        (user["forum_user_id"],),
    ).fetchall()
    return {
        "topics": [
            {
                "topicId": row["id"],
                "title": row["title"],
                "topicKind": row["topic_kind"],
                "state": row["state"],
                "visibility": row["visibility"],
                "publiclyListed": row["state"] == "published" and row["visibility"] == "public" and row["community_visibility"] == "public",
                "version": row["version"],
                "reviewReason": row["review_reason"],
                "sourceMarkdown": row["source_markdown"] if row["state"] == "needs_revision" else None,
            }
            for row in topics
        ],
        "replies": [
            {
                "topicId": row["topic_id"],
                "postNumber": row["post_number"],
                "state": row["state"],
                "sourceMarkdown": row["source_markdown"],
                "topicTitle": row["topic_title"] if row["topic_state"] == "published" and row["topic_visibility"] == "public" and row["community_visibility"] == "public" else "原讨论不可见",
            }
            for row in replies
        ],
    }


def _submission_status(conn, user, kind: str, intent_id: str) -> dict:
    actions = {"topic": "create-topic", "reply": "reply", "revision": "revise", "correction": "correct-post", "report": "report", "news": "submit-news"}
    action = actions.get(kind)
    if action is None:
        raise ApiError(422, "invalid_field", "提交类型无效。", {"kind": "请选择主题、回复、修订、举报或新闻投稿。"})
    if not INTENT.fullmatch(intent_id):
        raise ApiError(422, "invalid_field", "请求标识无效。", {"intentId": "请求标识无效。"})

    intent = conn.execute(
        "SELECT response_json FROM intents WHERE actor_id = ? AND action = ? AND intent_id = ?",
        (user["forum_user_id"], action, intent_id),
    ).fetchone()
    if intent is None:
        return {"found": False}

    original = json.loads(intent["response_json"])
    if kind == 'correction':
        result = {'found': True, 'kind': 'correction', 'correctionId': original['correctionId'],
                  'topicId': original['topicId'], 'postNumber': original['postNumber']}
        current = conn.execute("SELECT c.state,p.version FROM post_corrections c JOIN posts p ON p.id=c.post_id "
                               "WHERE c.id=? AND c.author_id=? AND p.author_id=c.author_id AND p.topic_id=? AND p.post_number=?",
                               (original['correctionId'], user['forum_user_id'], original['topicId'], original['postNumber'])).fetchone()
        if current is None:
            return {**result, 'state': 'unavailable'}
        return {**result, 'state': current['state'], 'version': current['version']}
    if kind == "report":
        return {"found": True, "kind": "report", "reportId": original["reportId"]}
    if kind == "news":
        result = {"found": True, "kind": "news", "newsId": original["newsId"]}
        if isinstance(original.get("duplicate"), bool):
            result["duplicate"] = original["duplicate"]
        return result
    topic_id = int(original["topicId"])
    post_number = int(original.get("postNumber", 1))
    if kind in {"topic", "revision"}:
        current = conn.execute(
            "SELECT state, version, topic_kind FROM topics WHERE id = ? AND author_id = ?",
            (topic_id, user["forum_user_id"]),
        ).fetchone()
        if current is None:
            return {"found": False}
        result = {
            "found": True,
            "kind": kind,
            "topicId": topic_id,
            "postNumber": 1,
            "state": current["state"],
            "version": current["version"],
            "submissionId": f"topic-{topic_id}",
        }
        if kind == "topic" and current["topic_kind"] is not None:
            result["topicKind"] = current["topic_kind"]
        return result

    current = conn.execute(
        "SELECT id, state, version FROM posts WHERE topic_id = ? AND post_number = ? AND author_id = ?",
        (topic_id, post_number, user["forum_user_id"]),
    ).fetchone()
    if current is None:
        return {"found": False}
    return {
        "found": True,
        "kind": kind,
        "topicId": topic_id,
        "postNumber": post_number,
        "state": current["state"],
        "version": current["version"],
        "submissionId": f"post-{current['id']}",
    }


def _public_profile(conn, handle: str) -> dict:
    user = _user_by_handle(conn, handle)
    works = conn.execute(
        """
        SELECT t.id, t.title FROM topics t
        JOIN communities c ON c.id = t.community_id
        WHERE t.author_id = ? AND t.state = 'published' AND t.visibility = 'public' AND c.visibility = 'public'
        ORDER BY t.id
        """,
        (user["forum_user_id"],),
    ).fetchall()
    return {
        "handle": user["handle"],
        "nickname": user["nickname"],
        "bio": user["bio"],
        "researchAreas": json.loads(user["research_areas"]),
        "campusBadge": bool(user["campus_badge_visible"] and user["campus_eligible"]),
        "publicTrustLevel": _level(_net(conn, user["forum_user_id"])),
        "contributions": [{"topicId": row["id"], "title": row["title"]} for row in works],
    }


def _reputation(conn, user, *, include_private: bool) -> dict:
    net = _net(conn, user["forum_user_id"])
    body = {
        "handle": user["handle"],
        "publicTrustLevel": _level(net),
        "netPoints": net,
    }
    if not include_private:
        return body
    rows = conn.execute(
        """
        SELECT d.id, d.reason, d.points_delta, d.appeal_state, d.restriction_kind, d.restriction_enabled, d.expires_at, d.action, d.created_at,
               d.points_delta + COALESCE((SELECT SUM(l.delta) FROM ledger l WHERE l.decision_id = d.id
                   AND l.kind IN ('adjustment', 'reversal')), 0) AS effective_points_delta,
               r.topic_id, r.post_number, a.review_reason, a.reviewed_at
        FROM decisions d
        LEFT JOIN reports r ON r.id = d.report_id
        LEFT JOIN appeals a ON a.decision_id = d.id
        WHERE d.subject_user_id = ?
        ORDER BY d.created_at, d.id
        """,
        (user["forum_user_id"],),
    ).fetchall()
    now = _now()
    body["entries"] = [
        {
            "decisionId": row["id"],
            "reason": row["reason"],
            "pointsDelta": row["points_delta"],
            "effectivePointsDelta": row["effective_points_delta"],
            "appealState": row["appeal_state"],
            "restrictionKind": row["restriction_kind"],
            "restrictionEnforced": bool(row["restriction_enabled"]),
            "expiresAt": row["expires_at"],
            "restrictionActive": _posting_restriction_active(row, now),
            "createdAt": row["created_at"],
            "topicId": row["topic_id"],
            "postNumber": row["post_number"],
            "reviewReason": row["review_reason"],
            "reviewedAt": row["reviewed_at"],
        }
        for row in rows
    ]
    return body


def _mark_read(conn, user, notification_id: str) -> dict:
    changed = conn.execute(
        "UPDATE notifications SET read_at = ? WHERE id = ? AND user_id = ?",
        (_now(), notification_id, user["forum_user_id"]),
    ).rowcount
    if changed != 1:
        raise ApiError(404, "not_found", "没有这条通知。")
    return {"id": notification_id, "read": True}


def _notify(conn, user_id: str, body: str, topic_id, post_number) -> None:
    conn.execute(
        """
        INSERT INTO notifications (id, user_id, body, topic_id, post_number, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        ("ntf-" + secrets.token_hex(4), user_id, body, topic_id, post_number, _now()),
    )


def _notify_archive_change(conn, uid: str) -> None:
    for recipient in conn.execute("SELECT forum_user_id, roles FROM users WHERE closed = 0"):
        if "archive_editor" in set(json.loads(recipient["roles"])):
            _notify(conn, recipient["forum_user_id"], f"问题 {uid} 的总体核验依据发生变化，请核对档案。", None, None)


def _verified_archive_problems(conn) -> set[str]:
    rows = conn.execute("""SELECT DISTINCT e.problem_uid FROM events e JOIN problems p ON p.problem_uid = e.problem_uid
        WHERE e.is_public = 1 AND e.event_type = 'overall_verification' AND e.verification_status = 'accepted'""")
    return {row["problem_uid"] for row in rows if derived_overall(conn, row["problem_uid"]) == "verified"}


def _notify_changed_archive_problems(conn, previously_verified: set[str]) -> None:
    for uid in previously_verified:
        if derived_overall(conn, uid) != "verified":
            _notify_archive_change(conn, uid)


def _issue_token(conn, user_id: str, purpose: str) -> None:
    expires = (datetime.now(timezone.utc) + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute(
        "INSERT INTO email_tokens (token, forum_user_id, purpose, expires_at, consumed) VALUES (?, ?, ?, ?, 0)",
        (secrets.token_urlsafe(24), user_id, purpose, expires),
    )


def _replay(conn, actor_id: str, action: str, payload: dict, *, target: tuple[str, object] | None = None):
    intent = str(payload.get("intentId", ""))
    if not INTENT.match(intent):
        raise ApiError(422, "invalid_field", "请提供稳定的请求标识。", {"intentId": "请求标识无效。"})
    digest = _digest(payload)
    row = conn.execute(
        "SELECT body_hash, response_json FROM intents WHERE actor_id = ? AND action = ? AND intent_id = ?",
        (actor_id, action, intent),
    ).fetchone()
    if row is None:
        return None
    if row["body_hash"] != digest:
        raise ApiError(409, "intent_conflict", "同一请求标识对应了不同内容。")
    response = json.loads(row["response_json"])
    if target is not None and response.get(target[0]) != target[1]:
        raise ApiError(409, "intent_conflict", "同一请求标识对应了不同目标。")
    return response


def _remember(conn, actor_id: str, action: str, payload: dict, body: dict) -> None:
    conn.execute(
        """
        INSERT INTO intents (actor_id, action, intent_id, body_hash, response_json)
        VALUES (?, ?, ?, ?, ?)
        """,
        (actor_id, action, payload["intentId"], _digest(payload), json.dumps(body, ensure_ascii=False)),
    )


def _digest(payload: dict) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


def _next_event_id(conn) -> str:
    numbers = []
    for row in conn.execute("SELECT id FROM events UNION SELECT id FROM archive_editor_events"):
        suffix = row["id"][1:]
        if row["id"].startswith("E") and suffix.isdigit():
            numbers.append(int(suffix))
    for row in conn.execute("SELECT body_json FROM archive_snapshot WHERE kind = 'problem' AND withdrawn = 0"):
        document = json.loads(row["body_json"])
        for event in document.get("events") or []:
            event_id = event.get("id") or ""
            if isinstance(event_id, str) and event_id.startswith("E") and event_id[1:].isdigit():
                numbers.append(int(event_id[1:]))
    return f"E{max(numbers, default=0) + 1}"


def _net(conn, user_id: str) -> int:
    base = conn.execute("SELECT trust_base FROM users WHERE forum_user_id = ?", (user_id,)).fetchone()[0]
    extra = conn.execute(
        "SELECT COALESCE(SUM(delta), 0) FROM ledger WHERE user_id = ?",
        (user_id,),
    ).fetchone()[0]
    return int(base) + int(extra)


def _level(net: int) -> str:
    if net >= 10:
        return "普通"
    if net >= 7:
        return "观察"
    return "受限"


def _public_self(user) -> dict:
    return {
        "forumUserId": user["forum_user_id"],
        "handle": user["handle"],
        "nickname": user["nickname"],
        "bio": user["bio"],
        "researchAreas": json.loads(user["research_areas"]),
        "emailVerified": bool(user["email_verified"]),
        "campusEligible": bool(user["campus_eligible"]),
        "campusBadgeVisible": bool(user["campus_badge_visible"]),
        "roles": json.loads(user["roles"]),
    }


def _notification(row) -> dict:
    return {
        "id": row["id"],
        "body": row["body"],
        "topicId": row["topic_id"],
        "postNumber": row["post_number"],
        "read": row["read_at"] is not None,
    }


def _user_by_handle(conn, handle: str):
    row = conn.execute("SELECT * FROM users WHERE handle = ?", (handle,)).fetchone()
    if row is None:
        raise ApiError(404, "not_found", "没有这个用户。")
    return row


def _viewer_dict(user):
    if user is None:
        return None
    roles = json.loads(user["roles"])
    return {
        "nickname": user["nickname"],
        "handle": user["handle"],
        "roles": roles,
        "emailVerified": bool(user["email_verified"]),
        "moderationUI": "staff" in roles,
    }


def viewer_context(conn, request: Request):
    return _viewer_dict(_optional_user(conn, request))


def side_counts(conn, user) -> dict:
    """左侧栏计数徽章：未读通知 + 站务待办。只做 COUNT；任何异常都退回空字典，不影响页面。"""
    if user is None:
        return {}
    try:
        roles = set(json.loads(user["roles"]))
        counts = {"unread": conn.execute(
            "SELECT COUNT(*) FROM notifications WHERE user_id = ? AND read_at IS NULL",
            (user["forum_user_id"],),
        ).fetchone()[0]}
        if "staff" in roles:
            counts["pendingTopics"] = conn.execute(
                "SELECT COUNT(*) FROM topics WHERE state = 'pending'").fetchone()[0]
            counts["pendingCorrections"] = conn.execute(
                "SELECT COUNT(*) FROM post_corrections WHERE state = 'pending'").fetchone()[0]
            counts["openReports"] = conn.execute(
                "SELECT COUNT(*) FROM reports WHERE state = 'open'").fetchone()[0]
            counts["openAppeals"] = conn.execute(
                "SELECT COUNT(*) FROM appeals WHERE state = 'open'").fetchone()[0]
    except (sqlite3.Error, KeyError, ValueError):
        return {}
    return counts


def _html(request: Request, name: str, context: dict, status: int = 200):
    context.setdefault("query", "")
    context.setdefault("scope", "all")
    context.setdefault("message", "")
    context.setdefault("supportEmail", SUPPORT_EMAIL)
    context.setdefault("closureEffect", CLOSURE_EFFECT)
    context.setdefault("campusTrial", request.app.state.settings.env == "staging")
    context.setdefault("demoMailbox", bool(request.app.state.settings.demo_fixtures))
    with _db(request) as conn:
        user = _optional_user(conn, request)
        context["viewer"] = _viewer_dict(user)
        context.setdefault("sideCounts", side_counts(conn, user))
        if name in {"compose.html", "reply.html"}:
            if user is not None:
                context["writeCsrf"] = user["csrf"]
                if name == "reply.html":
                    # 回复页右栏的举报折叠区也是决策表单，需要与讨论页同一套会话 CSRF
                    context["reportCsrf"] = user["csrf"]
                    context["reportCsrfSupported"] = True
                if request.app.state.settings.env in {"dev", "test"} and user["email_verified"]:
                    context["imageCsrf"] = user["csrf"]
    response = _pages.TemplateResponse(request, name, context, status_code=status)
    if name in {"compose.html", "reply.html"}:
        response.headers["Cache-Control"] = "private, no-store" if context.get("writeCsrf") else "no-store"
    return response


def _safe_next(value: str) -> str:
    if value.startswith("/") and not value.startswith("//") and "\\" not in value:
        return value
    return "/account"


def _new_intent() -> str:
    return "form-" + secrets.token_hex(8)


def _public_community(conn, slug: str) -> dict:
    row = conn.execute(
        "SELECT id, slug, name FROM communities WHERE slug = ? AND visibility = 'public'",
        (slug,),
    ).fetchone()
    if row is None:
        raise ApiError(404, "not_found", "这个专题不存在或尚未公开。")
    return dict(row)


def _optional_user(conn, request: Request):
    token = _token(request)
    if not token:
        return None
    return conn.execute(
        """
        SELECT u.*, s.token, s.csrf FROM sessions s
        JOIN users u ON u.forum_user_id = s.forum_user_id
        WHERE s.token = ? AND s.expires_at > ?
        """,
        (token, _now()),
    ).fetchone()


def _require_user(conn, request: Request):
    user = _optional_user(conn, request)
    if user is None:
        raise ApiError(401, "unauthenticated", "请先登录。")
    return user


def _require_verified(user) -> None:
    if not user["email_verified"]:
        raise ApiError(403, "email_unverified", "验证邮箱后才能发表。")


def _posting_restriction_active(row, now: str) -> bool:
    return (row["action"] == "uphold" and row["restriction_kind"] == "posting" and bool(row["restriction_enabled"])
            and row["appeal_state"] != "reversed" and (not row["expires_at"] or row["expires_at"] > now))


def _require_posting_allowed(conn, user) -> None:
    rows = conn.execute("SELECT action, restriction_kind, restriction_enabled, appeal_state, expires_at FROM decisions WHERE subject_user_id = ?",
                        (user["forum_user_id"],)).fetchall()
    now = _now()
    if any(_posting_restriction_active(row, now) for row in rows):
        raise ApiError(403, "posting_restricted", "当前账号被限制发表讨论，请在风评页面查看处理结果或提出申诉。")


def _require_role(user, role: str) -> None:
    if role not in set(json.loads(user["roles"])):
        raise ApiError(403, "forbidden", "没有这个操作的权限。")


def _password_ok(password: str, stored: str) -> bool:
    if stored.startswith("scrypt$"):
        return pilot_mail.password_matches(password, stored)
    salt, digest = stored.split("$", 1)
    import hmac

    return hmac.compare_digest(hash_password(password, salt).split("$", 1)[1], digest)


def _token(request: Request) -> str:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header.split(" ", 1)[1].strip()
    return request.cookies.get("session", "")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _activity_stamp(conn: sqlite3.Connection) -> str:
    frozen = conn.execute("SELECT value FROM meta WHERE key = 'stats_as_of'").fetchone()
    current = _now()
    if frozen and current > frozen["value"]:
        return frozen["value"]
    return current


async def _body(request: Request) -> dict:
    content = request.headers.get("content-type", "")
    if "application/json" in content:
        data = await request.json()
        if not isinstance(data, dict):
            raise ApiError(422, "invalid_field", "请求格式无效。")
        return data
    form = await request.form()
    return dict(form)


@contextmanager
def _db(request: Request):
    from site_app.db import connect

    conn = connect(request.app.state.settings.db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
