"""导出三端共用的公开夹具。"""

from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi.testclient import TestClient

from site_app.main import create_app


def export_contract(target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with TestClient(create_app()) as client:
        home = client.get("/api/v1/home").json()
        problem = client.get("/api/v1/problems/Q-A").json()
        discussion = client.get("/api/v1/discussions/102", params={"postNumber": 3}).json()
        communities = client.get("/api/v1/communities").json()
        empty = client.get("/api/v1/communities/empty-seminar").json()
        search = client.get("/api/v1/search", params={"q": "数论"}).json()
    payload = {
        "fixtureVersion": "2026-11-24",
        "identityBackend": "local-demo",
        "statsAsOf": home["statsAsOf"],
        "topTopicIds": [item["id"] for item in home["topTopics"]],
        "home": home,
        "problemQA": problem,
        "discussion102": discussion,
        "communities": communities,
        "emptyCommunity": empty,
        "searchShulun": search,
        "floor": {"topicId": 102, "postNumber": 3, "problemUid": "Q-A", "sourceId": "source-01"},
        "routes": {
            "web": "/discussions/102#post-3",
            "wechat": "pages/discussion/detail/index?topicId=102&postNumber=3",
            "app": "/topics/102/posts/3",
        },
        "accounts": [
            {"handle": "lin-an", "email": "lin.an@campus.example", "password": "fixture-password", "role": "已验证校内"},
            {"handle": "qiao-bei", "email": "qiao.bei@outside.example", "password": "fixture-password", "role": "已验证校外"},
            {"handle": "wei-wei", "email": "wei.wei@campus.example", "password": "fixture-password", "role": "未验证"},
            {"handle": "shen-yi", "email": "s1@campus.example", "password": "fixture-password", "role": "站务"},
            {"handle": "shen-er", "email": "s2@campus.example", "password": "fixture-password", "role": "站务"},
            {"handle": "jiang-he", "email": "e@campus.example", "password": "fixture-password", "role": "新闻编辑"},
            {"handle": "ruan-dang", "email": "r@campus.example", "password": "fixture-password", "role": "档案编辑"},
        ],
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if "PRIVATE-FIXTURE-ONLY" in text or "HIDDEN-TITLE-113" in text or "WITHDRAWN-SECRET-TITLE" in text:
        raise SystemExit("公开夹具含有私有哨兵")
    target.write_text(text + "\n", encoding="utf-8")


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    os.environ.setdefault("SITE_ENV", "test")
    os.environ.setdefault("DEMO_FIXTURES", "1")
    os.environ.setdefault("SESSION_SECRET", "export-secret")
    os.environ.setdefault("PUBLIC_ORIGIN", "http://127.0.0.1:8000")
    os.environ.setdefault("COMMUNITY_DB", str(root / "community-web" / "var" / "export.sqlite"))
    destination = root / "community-mobile" / "contracts" / "v1" / "demo.json"
    export_contract(destination)
    copy = root / "community-mobile" / "miniprogram" / "fixtures" / "demo.json"
    copy.parent.mkdir(parents=True, exist_ok=True)
    copy.write_text(destination.read_text(encoding="utf-8"), encoding="utf-8")
    print(destination)


if __name__ == "__main__":
    main()
