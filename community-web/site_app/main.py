"""主站入口：健康检查、公开 JSON 和阅读页。"""

from __future__ import annotations

import secrets
import re
import json
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from site_app.config import Settings
from site_app.db import connect, init_db, seed_demo
from site_app.errors import ApiError
from site_app.read_api import (
    NEWS_KINDS,
    NEWS_PERIODS,
    NEWS_TIMEZONE,
    community_detail,
    community_index,
    discussion_detail,
    discussion_list,
    home_payload,
    news_detail,
    news_list,
    problem_detail,
    problem_list,
    public_attachment,
    search,
    source_detail,
)
from site_app.textutil import parse_blocks, render_blocks
from site_app.writes import install

ROOT = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(ROOT / "templates"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings: Settings = app.state.settings
    init_db(settings.db_path)
    if settings.demo_fixtures:
        with connect(settings.db_path) as conn:
            seed_demo(conn)
    yield


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    settings.check()
    app = FastAPI(title="数学社区", lifespan=lifespan)
    app.state.settings = settings
    app.mount("/static", StaticFiles(directory=str(ROOT / "static")), name="static")

    @app.exception_handler(ApiError)
    async def on_api_error(request: Request, exc: ApiError):
        if request.url.path.startswith("/api/"):
            return JSONResponse(exc.body(), status_code=exc.status)
        return templates.TemplateResponse(
            request,
            "error.html",
            {"message": exc.message, "query": "", "scope": "all"},
            status_code=exc.status,
        )

    @app.get("/health/live")
    def health():
        return {"status": "live"}

    @app.get("/api/v1/capabilities")
    def capabilities():
        return JSONResponse({"topicKind": True, "postCorrection": True}, headers={"Cache-Control": "no-store"})

    @app.post("/api/v1/content/preview")
    async def content_preview(request: Request):
        headers = {"Cache-Control": "private, no-store"}
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > 400000:
                return JSONResponse({"message": "正文过长，无法预览。"}, status_code=422, headers=headers)
        try:
            payload = json.loads(raw)
        except (ValueError, UnicodeDecodeError, RecursionError):
            return JSONResponse({"message": "预览请求无效。"}, status_code=400, headers=headers)
        source = payload.get("sourceMarkdown") if isinstance(payload, dict) else None
        if not isinstance(source, str) or len(source) > 50000:
            return JSONResponse({"message": "正文无效或过长，无法预览。"}, status_code=422, headers=headers)
        try:
            source.encode("utf-8")
        except UnicodeEncodeError:
            return JSONResponse({"message": "正文包含无效字符，无法预览。"}, status_code=422, headers=headers)
        blocks = parse_blocks(source)
        return JSONResponse({"html": render_blocks(blocks), "blocks": blocks}, headers=headers)

    @app.get("/api/v1/home")
    def api_home(request: Request):
        with _conn(request) as conn:
            return home_payload(conn, _origin(request), forum_ok=_forum_ok(request))

    @app.get("/api/v1/news")
    def api_news(request: Request, cursor: str | None = None, limit: int = 20, period: str = "all",
                 date: str | None = None, kind: str = "all"):
        with _conn(request) as conn:
            return news_list(conn, _origin(request), cursor=cursor, limit=limit, period=period,
                             selected_date=date, kind=kind)

    @app.get("/api/v1/news/{slug}")
    def api_news_detail(slug: str, request: Request):
        with _conn(request) as conn:
            return news_detail(conn, _origin(request), slug)

    @app.get("/api/v1/communities")
    def api_communities(request: Request):
        with _conn(request) as conn:
            return community_index(conn)

    @app.get("/api/v1/communities/{slug}")
    def api_community(slug: str, request: Request, sort: str = "activity", cursor: str | None = None, limit: int = 20):
        with _conn(request) as conn:
            return community_detail(conn, _origin(request), slug, sort=sort, cursor=cursor, limit=limit, forum_ok=_forum_ok(request))

    @app.get("/api/v1/discussions")
    def api_discussions(request: Request, sort: str = "new", community: str | None = None, cursor: str | None = None, limit: int = 20):
        with _conn(request) as conn:
            return discussion_list(conn, _origin(request), sort=sort, community=community, cursor=cursor, limit=limit, forum_ok=_forum_ok(request))

    @app.get("/api/v1/discussions/{topic_id}")
    def api_discussion(topic_id: int, request: Request, postNumber: int | None = None):
        with _conn(request) as conn:
            item = discussion_detail(conn, _origin(request), topic_id, post_number=postNumber, forum_ok=_forum_ok(request))
        return JSONResponse(item, headers={"Cache-Control": "no-store"})

    @app.get("/api/v1/attachments/{attachment_id}/content")
    def api_attachment_content(attachment_id: str, request: Request):
        headers = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                   "Content-Security-Policy": "sandbox", "Cross-Origin-Resource-Policy": "same-origin"}
        try:
            with _conn(request) as conn:
                attachment = public_attachment(conn, attachment_id, forum_ok=_forum_ok(request))
        except ApiError as exc:
            return JSONResponse(exc.body(), status_code=exc.status, headers=headers)
        return Response(attachment["content"], media_type=attachment["media_type"], headers=headers)

    @app.get("/api/v1/problems")
    def api_problems(request: Request, cursor: str | None = None, limit: int = 20):
        with _conn(request) as conn:
            return problem_list(conn, _origin(request), cursor=cursor, limit=limit)

    @app.get("/api/v1/problems/{uid}")
    def api_problem(uid: str, request: Request):
        with _conn(request) as conn:
            return problem_detail(conn, _origin(request), uid)

    @app.get("/api/v1/sources/{source_id}")
    def api_source(source_id: str, request: Request):
        with _conn(request) as conn:
            return source_detail(conn, source_id)

    @app.get("/api/v1/search")
    def api_search(request: Request, q: str = "", scope: str = "all", cursor: str | None = None, limit: int = 20):
        with _conn(request) as conn:
            return search(conn, _origin(request), q=q, scope=scope, cursor=cursor, limit=limit)

    @app.get("/", response_class=HTMLResponse)
    def page_home(request: Request):
        with _conn(request) as conn:
            home = home_payload(conn, _origin(request), forum_ok=_forum_ok(request))
        return _page(request, "home.html", {"home": home})

    @app.get("/news", response_class=HTMLResponse)
    def page_news(request: Request, period: str = "all", cursor: str | None = None,
                  date: str | None = None, kind: str = "all"):
        with _conn(request) as conn:
            listing = news_list(conn, _origin(request), cursor=cursor, limit=20, period=period,
                                selected_date=date, kind=kind)
        filters = {"date": date} if date else {"period": period}
        next_url = None
        if listing["nextCursor"]:
            next_url = "/news?" + urlencode({**filters, "kind": kind, "cursor": listing["nextCursor"]})
        kind_urls = {value: "/news?" + urlencode({**filters, "kind": value}) for value in NEWS_KINDS}
        return _page(request, "news_list.html", {
            "listing": listing, "period": period, "periods": NEWS_PERIODS, "next_url": next_url,
            "selected_date": date, "today": datetime.now(NEWS_TIMEZONE).date().isoformat(),
            "kind": kind, "kinds": NEWS_KINDS, "kind_urls": kind_urls,
        })

    @app.get("/news/{slug}", response_class=HTMLResponse)
    def page_news_detail(slug: str, request: Request):
        with _conn(request) as conn:
            item = news_detail(conn, _origin(request), slug)
        return _page(request, "news_detail.html", {"item": item})

    @app.get("/communities", response_class=HTMLResponse)
    def page_communities(request: Request):
        with _conn(request) as conn:
            index = community_index(conn)
        return _page(request, "communities.html", {"index": index})

    @app.get("/communities/{slug}", response_class=HTMLResponse)
    def page_community(slug: str, request: Request, sort: str = "activity"):
        with _conn(request) as conn:
            item = community_detail(conn, _origin(request), slug, sort=sort, cursor=None, limit=20, forum_ok=_forum_ok(request))
        return _page(request, "community.html", {"item": item, "sort": sort})

    @app.get("/discussions", response_class=HTMLResponse)
    def page_discussions(request: Request, sort: str = "new"):
        with _conn(request) as conn:
            listing = discussion_list(conn, _origin(request), sort=sort, community=None, cursor=None, limit=20, forum_ok=_forum_ok(request))
        return _page(request, "discussions.html", {"listing": listing, "sort": sort})

    @app.get("/discussions/{topic_id}", response_class=HTMLResponse)
    def page_discussion(topic_id: int, request: Request, postNumber: int | None = None):
        from site_app.writes import _optional_user

        with _conn(request) as conn:
            item = discussion_detail(conn, _origin(request), topic_id, post_number=postNumber, forum_ok=_forum_ok(request))
            user = _optional_user(conn, request)
            if user is not None:
                liked = {row['post_number'] for row in conn.execute(
                    'SELECT post_number FROM likes WHERE user_id = ? AND topic_id = ?', (user['forum_user_id'], topic_id)
                )}
                for post in item['posts']:
                    post['likedByViewer'] = post['postNumber'] in liked
        for post in item["posts"]:
            post["html"] = render_blocks(post["blocks"])
            post["reportIntent"] = "floor-report-" + secrets.token_hex(4)
        response = _page(request, "discussion.html", {"item": item, "reportCsrfSupported": True,
                                                        "blockCsrfSupported": True, "correctionSupported": True})
        response.headers["Cache-Control"] = "private, no-store" if request.cookies.get('session') or request.headers.get('authorization') else "no-store"
        return response

    @app.get("/problems", response_class=HTMLResponse)
    def page_problems(request: Request):
        with _conn(request) as conn:
            listing = problem_list(conn, _origin(request), cursor=None, limit=20)
        return _page(request, "problems.html", {"listing": listing})

    @app.get("/problems/{uid}")
    def page_problem(uid: str, request: Request):
        with _conn(request) as conn:
            item = problem_detail(conn, _origin(request), uid)
            origin_floor = _origin_floor(conn, item, request)
        if item["aliasUsed"]:
            suffix = f"?{urlencode(origin_floor)}" if origin_floor else ""
            return RedirectResponse(f"/problems/{item['problemUid']}{suffix}", status_code=302)
        for source in item["sources"]:
            source["pageHref"] = _source_page_href(source["safeHref"], item["problemUid"], origin_floor)
        for event in item["events"]:
            event["pageSourceHref"] = _source_page_href(event["safeSourceHref"], item["problemUid"], origin_floor)
        return _page(request, "problem.html", {"item": item, "originFloor": origin_floor})

    @app.get("/search", response_class=HTMLResponse)
    def page_search(request: Request, q: str = "", scope: str = "all"):
        if not q.strip():
            message = "请输入关键词。" if "q" in request.query_params else ""
            return _page(
                request,
                "search.html",
                {"result": None, "query": "", "scope": scope, "message": message},
            )
        with _conn(request) as conn:
            result = search(conn, _origin(request), q=q, scope=scope, cursor=None, limit=20)
        return _page(request, "search.html", {"result": result, "query": q, "scope": scope, "message": ""})

    @app.get("/sources/{source_id}", response_class=HTMLResponse)
    def page_source(source_id: str, request: Request):
        with _conn(request) as conn:
            item = source_detail(conn, source_id)
            problem = None
            return_to_problem = False
            requested_uid = request.query_params.get("fromProblem", "")
            if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", requested_uid):
                try:
                    candidate = problem_detail(conn, _origin(request), requested_uid)
                except ApiError as exc:
                    if exc.status != 404:
                        raise
                else:
                    if (any(source["id"] == source_id for source in candidate["sources"]) or
                            any(event["sourceHref"] == f"/sources/{source_id}" for event in candidate["events"])):
                        problem = candidate
                        return_to_problem = True
            if problem is None and item["problemUid"]:
                try:
                    problem = problem_detail(conn, _origin(request), item["problemUid"])
                except ApiError as exc:
                    if exc.status != 404:
                        raise
            origin_floor = _origin_floor(conn, problem, request) if problem else None
            related = [link for link in (problem["discussions"] if problem else [])
                       if _visible_floor(conn, link["topicId"], link["postNumber"])]
        return _page(request, "source.html", {"item": item, "problem": problem, "returnToProblem": return_to_problem,
                                                "originFloor": origin_floor, "relatedDiscussions": related})

    install(app)
    return app


def _visible_floor(conn, topic_id: int, post_number: int) -> bool:
    return conn.execute(
        "SELECT 1 FROM posts WHERE topic_id = ? AND post_number = ? AND state = 'published'",
        (topic_id, post_number),
    ).fetchone() is not None


def _origin_floor(conn, problem: dict, request: Request) -> dict | None:
    raw_topic = request.query_params.get("topicId", "")
    raw_post = request.query_params.get("postNumber", "")
    if not (re.fullmatch(r"[0-9]{1,18}", raw_topic) and re.fullmatch(r"[0-9]{1,18}", raw_post)):
        return None
    topic_id, post_number = int(raw_topic), int(raw_post)
    if topic_id < 1 or post_number < 1:
        return None
    if not any(link["topicId"] == topic_id for link in problem["discussions"]):
        return None
    if not _visible_floor(conn, topic_id, post_number):
        return None
    return {"topicId": topic_id, "postNumber": post_number}


def _source_page_href(href: str | None, problem_uid: str, origin_floor: dict | None) -> str | None:
    if href and re.fullmatch(r"/sources/[A-Za-z0-9_-]+", href):
        params = {"fromProblem": problem_uid, **(origin_floor or {})}
        return f"{href}?{urlencode(params)}"
    return href


@contextmanager
def _conn(request: Request):
    conn = connect(request.app.state.settings.db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _origin(request: Request) -> str:
    return request.app.state.settings.public_origin


def _forum_ok(request: Request) -> bool:
    if not request.app.state.settings.demo_fixtures:
        return True
    return request.headers.get("x-demo-forum", "ok") != "down"


def _page(request: Request, name: str, context: dict):
    from site_app.writes import CLOSURE_EFFECT, SUPPORT_EMAIL, _optional_user, _viewer_dict, side_counts

    context.setdefault("query", "")
    context.setdefault("scope", "all")
    context.setdefault("supportEmail", SUPPORT_EMAIL)
    context.setdefault("closureEffect", CLOSURE_EFFECT)
    context.setdefault("demoMailbox", bool(request.app.state.settings.demo_fixtures))
    with _conn(request) as conn:
        user = _optional_user(conn, request)
        context["viewer"] = _viewer_dict(user)
        context.setdefault("sideCounts", side_counts(conn, user))
        if name == 'discussion.html':
            context['likeCsrf'] = user['csrf'] if user is not None else ''
            context['reportCsrf'] = user['csrf'] if user is not None else ''
            context['blockCsrf'] = user['csrf'] if user is not None else ''
    return templates.TemplateResponse(request, name, context)


app = create_app()
