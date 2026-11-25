import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from site_app.archive.importer import ImportError, apply_document, dry_run, rollback
from site_app.db import connect
from site_app.main import create_app

SECRET = "撤下标题-仅批次内"


def _batch(batch_id: str, title: str) -> dict:
    return {
        "batchId": batch_id,
        "problems": [
            {
                "problemUid": "Q-A",
                "title": title,
                "statement": "永久编号仍是 Q-A。",
                "assumptions": "紧性假设",
                "overallStatus": "pending_verification",
                "scopeKind": "overall",
                "classifications": ["11N99"],
                "aliases": ["Q-OLD"],
                "sources": [
                    {
                        "id": "source-01",
                        "title": "合成讲义：紧性假设笔记",
                        "locator": "第 2 节",
                        "href": "/sources/source-01",
                    }
                ],
                "events": [
                    {
                        "id": "E1",
                        "eventType": "author_claim",
                        "occurredOn": "2024",
                        "datePrecision": "year",
                        "scope": "overall",
                        "statementRef": "Q-A",
                        "sourceTitle": "作者在第 3 楼的公开讲解",
                        "sourceHref": "/discussions/102#post-3",
                        "verificationStatus": "submitted",
                        "affectsOverall": False,
                    }
                ],
            },
            {
                "problemUid": "Q-B",
                "title": "Q-A 的有限域特例",
                "statement": "核验这个特例不会把原题标成已解决。",
                "assumptions": "有限域",
                "overallStatus": "pending_verification",
                "scopeKind": "special_case",
                "parentUid": "Q-A",
                "classifications": ["11T99"],
                "sources": [
                    {"id": "source-02", "title": "特例说明", "locator": "第 1 节", "href": "/sources/source-02"}
                ],
            },
        ],
        "withdrawn": [{"problemUid": "Q-HIDDEN", "title": SECRET, "withdrawn": True}],
        "cards": [
            {"cardUid": "card-1", "problemUid": "Q-A"},
            {"cardUid": "card-2", "problemUid": "Q-A"},
            {"cardUid": "card-orphan", "problemUid": None, "isolationReason": "没有核准的永久编号"},
        ],
    }


def test_w08_replay_failure_and_rollback(client, tmp_path):
    db = Path(os.environ["COMMUNITY_DB"])
    original = client.get("/api/v1/problems/Q-A").json()["title"]
    batch_a = _batch("batch-a", "批次甲的标题")
    preview = dry_run(batch_a)
    assert preview["counts"] == {"problems": 2, "withdrawn": 1, "aliases": 1, "sources": 2, "events": 1, "cards": 3}
    assert client.get("/api/v1/problems/Q-A").json()["title"] == original

    missing_source = _batch("batch-bad", "不会公开")
    missing_source["problems"][0]["sources"] = []
    with connect(db) as conn:
        with pytest.raises(ImportError):
            apply_document(conn, missing_source)
    assert client.get("/api/v1/problems/Q-A").json()["title"] == original

    with connect(db) as conn:
        first = apply_document(conn, batch_a)
    assert first["replayed"] is False
    published = client.get("/api/v1/problems/Q-A")
    assert published.status_code == 200
    assert published.json()["title"] == "批次甲的标题"
    assert published.json()["overallStatus"] == "pending_verification"
    year = next(event for event in published.json()["events"] if event["id"] == "E1")
    assert year["occurredOn"] == "2024"
    assert year["datePrecision"] == "year"
    assert client.get("/api/v1/problems/Q-OLD").json()["problemUid"] == "Q-A"
    hidden = client.get("/api/v1/problems/Q-HIDDEN")
    assert hidden.status_code == 404
    assert SECRET not in hidden.text
    assert SECRET not in client.get("/api/v1/problems").text
    with connect(db) as conn:
        cards = conn.execute("SELECT card_uid, problem_uid, isolation_reason FROM cards ORDER BY card_uid").fetchall()
        problem_count = conn.execute("SELECT COUNT(*) FROM problems").fetchone()[0]
        snapshot_count = conn.execute("SELECT COUNT(*) FROM archive_snapshot").fetchone()[0]
    assert problem_count == 2
    assert [(row["card_uid"], row["problem_uid"], row["isolation_reason"]) for row in cards] == [
        ("card-1", "Q-A", None),
        ("card-2", "Q-A", None),
        ("card-orphan", None, "没有核准的永久编号"),
    ]

    with connect(db) as conn:
        again = apply_document(conn, batch_a)
        after = conn.execute("SELECT COUNT(*) FROM problems").fetchone()[0]
        snapshots = conn.execute("SELECT COUNT(*) FROM archive_snapshot").fetchone()[0]
    assert again["replayed"] is True
    assert again["batchId"] == "batch-a"
    assert after == problem_count
    assert snapshots == snapshot_count

    batch_b = _batch("batch-b", "批次乙的标题")
    with connect(db) as conn:
        with pytest.raises(ImportError, match="候选写入中断"):
            apply_document(conn, batch_b, fail_after_rows=1)
        leftover = conn.execute("SELECT COUNT(*) FROM archive_snapshot WHERE batch_id = 'batch-b'").fetchone()[0]
    assert leftover == 0
    assert client.get("/api/v1/problems/Q-A").json()["title"] == "批次甲的标题"

    with connect(db) as conn:
        apply_document(conn, batch_b)
    assert client.get("/api/v1/problems/Q-A").json()["title"] == "批次乙的标题"
    with connect(db) as conn:
        rollback(conn, "batch-a")
    assert client.get("/api/v1/problems/Q-A").json()["title"] == "批次甲的标题"
    assert SECRET not in client.get("/api/v1/problems/Q-A").text

    command = [sys.executable, "-m", "site_app.archive.importer", "dry-run", str(tmp_path / "batch-a.json")]
    (tmp_path / "batch-a.json").write_text(json.dumps(batch_a, ensure_ascii=False), encoding="utf-8")
    env = os.environ.copy()
    env["SITE_ENV"] = "test"
    env["COMMUNITY_DB"] = str(db)
    env["DEMO_FIXTURES"] = "1"
    env["SESSION_SECRET"] = "test-secret"
    completed = subprocess.run(command, cwd=Path(__file__).resolve().parents[1], env=env, capture_output=True, text=True)
    assert completed.returncode == 0, completed.stderr
    assert json.loads(completed.stdout)["counts"]["withdrawn"] == 1
    assert client.get("/api/v1/problems/Q-A").json()["title"] == "批次甲的标题"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SITE_ENV", "test")
    monkeypatch.setenv("COMMUNITY_DB", str(tmp_path / "site.sqlite"))
    monkeypatch.setenv("DEMO_FIXTURES", "1")
    monkeypatch.setenv("SESSION_SECRET", "test-secret")
    monkeypatch.setenv("PUBLIC_ORIGIN", "http://127.0.0.1:8000")
    with TestClient(create_app()) as test_client:
        yield test_client
