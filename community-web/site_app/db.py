"""站点 SQLite：迁移、连接和演示数据装载。"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

from site_app.demo_data import DEMO_ATTACHMENTS, build_demo
from site_app.textutil import normalize_query

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
  forum_user_id TEXT PRIMARY KEY,
  handle TEXT NOT NULL UNIQUE,
  email TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  nickname TEXT NOT NULL,
  bio TEXT NOT NULL DEFAULT '',
  research_areas TEXT NOT NULL DEFAULT '[]',
  campus_eligible INTEGER NOT NULL DEFAULT 0,
  campus_badge_visible INTEGER NOT NULL DEFAULT 0,
  email_verified INTEGER NOT NULL DEFAULT 0,
  roles TEXT NOT NULL DEFAULT '[]',
  trust_base INTEGER NOT NULL DEFAULT 10,
  private_note TEXT,
  closed INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS sessions (
  token TEXT PRIMARY KEY,
  forum_user_id TEXT NOT NULL,
  generation INTEGER NOT NULL,
  csrf TEXT NOT NULL,
  expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS account_closures (
  id TEXT PRIMARY KEY,
  forum_user_id TEXT NOT NULL UNIQUE,
  intent_id TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS email_tokens (
  token TEXT PRIMARY KEY,
  forum_user_id TEXT NOT NULL,
  purpose TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  consumed INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS campus_auth_events (
  id INTEGER PRIMARY KEY,
  actor_id TEXT NOT NULL,
  action TEXT NOT NULL,
  occurred_at TEXT NOT NULL,
  FOREIGN KEY (actor_id) REFERENCES users(forum_user_id)
);

CREATE TABLE IF NOT EXISTS campus_login_windows (
  scope TEXT NOT NULL,
  window INTEGER NOT NULL,
  attempts INTEGER NOT NULL,
  PRIMARY KEY (scope, window)
);
CREATE INDEX IF NOT EXISTS campus_login_windows_age ON campus_login_windows(window);

CREATE TABLE IF NOT EXISTS communities (
  id TEXT PRIMARY KEY,
  slug TEXT NOT NULL UNIQUE,
  group_name TEXT NOT NULL,
  name TEXT NOT NULL,
  description TEXT NOT NULL,
  forum_category_id INTEGER NOT NULL,
  visibility TEXT NOT NULL,
  topic_premod INTEGER NOT NULL,
  reply_premod INTEGER NOT NULL,
  pinned_topic_ids TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS topics (
  id INTEGER PRIMARY KEY,
  community_id TEXT NOT NULL,
  title TEXT NOT NULL,
  author_id TEXT NOT NULL,
  state TEXT NOT NULL,
  visibility TEXT NOT NULL,
  published_at TEXT,
  last_public_activity_at TEXT,
  views INTEGER,
  views_known INTEGER NOT NULL,
  reply_count INTEGER,
  like_count INTEGER,
  version INTEGER NOT NULL,
  intent_id TEXT,
  private_note TEXT,
  review_reason TEXT,
  topic_kind TEXT
);

CREATE TABLE IF NOT EXISTS posts (
  id INTEGER PRIMARY KEY,
  topic_id INTEGER NOT NULL,
  post_number INTEGER NOT NULL,
  author_id TEXT NOT NULL,
  source_markdown TEXT NOT NULL,
  state TEXT NOT NULL,
  created_at TEXT NOT NULL,
  quote_topic_id INTEGER,
  quote_post_number INTEGER,
  quote_excerpt TEXT,
  quote_source_version INTEGER,
  version INTEGER NOT NULL,
  intent_id TEXT,
  UNIQUE (topic_id, post_number)
);

CREATE TABLE IF NOT EXISTS attachments (
  id TEXT PRIMARY KEY,
  topic_id INTEGER NOT NULL,
  post_number INTEGER NOT NULL,
  name TEXT NOT NULL,
  media_type TEXT NOT NULL CHECK (media_type IN ('image/png', 'application/pdf')),
  content BLOB NOT NULL CHECK (length(content) <= 2097152),
  state TEXT NOT NULL CHECK (state IN ('published', 'withdrawn')),
  FOREIGN KEY (topic_id, post_number) REFERENCES posts(topic_id, post_number)
);

CREATE TABLE IF NOT EXISTS attachment_uploads (
  id TEXT PRIMARY KEY,
  actor_id TEXT NOT NULL,
  intent_id TEXT NOT NULL,
  body_hash TEXT NOT NULL,
  content BLOB CHECK (content IS NULL OR length(content) <= 2097152),
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  consumed_topic INTEGER,
  consumed_post INTEGER,
  UNIQUE (actor_id, intent_id)
);

CREATE TABLE IF NOT EXISTS news (
  id TEXT PRIMARY KEY,
  slug TEXT NOT NULL UNIQUE,
  title TEXT NOT NULL,
  summary TEXT NOT NULL,
  body TEXT NOT NULL,
  source_name TEXT,
  source_url TEXT,
  source_published_on TEXT,
  edition_on TEXT,
  byline TEXT NOT NULL,
  published_at TEXT,
  updated_at TEXT,
  state TEXT NOT NULL,
  image_url TEXT,
  problem_uids TEXT NOT NULL,
  topic_id INTEGER,
  post_number INTEGER,
  version INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS news_leads (
  fingerprint TEXT PRIMARY KEY,
  news_id TEXT NOT NULL,
  origin TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS problems (
  problem_uid TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  statement TEXT NOT NULL,
  assumptions TEXT,
  overall_status TEXT NOT NULL,
  scope_kind TEXT NOT NULL,
  parent_uid TEXT,
  classifications TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS problem_aliases (
  alias TEXT PRIMARY KEY,
  problem_uid TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sources (
  id TEXT PRIMARY KEY,
  problem_uid TEXT,
  title TEXT NOT NULL,
  locator TEXT NOT NULL,
  href TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
  id TEXT PRIMARY KEY,
  problem_uid TEXT NOT NULL,
  event_type TEXT NOT NULL,
  occurred_on TEXT NOT NULL,
  date_precision TEXT NOT NULL,
  scope TEXT NOT NULL,
  statement_ref TEXT NOT NULL,
  source_title TEXT NOT NULL,
  source_href TEXT,
  verification_status TEXT NOT NULL,
  supersedes_id TEXT,
  contributor_handle TEXT,
  affects_overall INTEGER NOT NULL,
  is_public INTEGER NOT NULL,
  version INTEGER NOT NULL DEFAULT 1,
  basis_event_ids TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS archive_editor_events (
  id TEXT PRIMARY KEY,
  problem_uid TEXT NOT NULL,
  event_type TEXT NOT NULL,
  occurred_on TEXT NOT NULL,
  date_precision TEXT NOT NULL,
  scope TEXT NOT NULL,
  statement_ref TEXT NOT NULL,
  source_title TEXT NOT NULL,
  source_href TEXT,
  verification_status TEXT NOT NULL,
  supersedes_id TEXT,
  contributor_handle TEXT,
  affects_overall INTEGER NOT NULL,
  is_public INTEGER NOT NULL,
  version INTEGER NOT NULL DEFAULT 1,
  basis_event_ids TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS archive_event_floor_sources (
  event_id TEXT PRIMARY KEY,
  source_href TEXT NOT NULL,
  topic_id INTEGER NOT NULL,
  post_number INTEGER NOT NULL,
  post_version INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS archive_withdrawn (
  problem_uid TEXT PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS archive_hidden_events (
  event_id TEXT PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS archive_imported_retractions (
  event_id TEXT PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS archive_source_identity (
  id TEXT PRIMARY KEY,
  problem_uid TEXT NOT NULL,
  href TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS topic_problems (
  problem_uid TEXT NOT NULL,
  topic_id INTEGER NOT NULL,
  post_number INTEGER,
  PRIMARY KEY (problem_uid, topic_id)
);

CREATE TABLE IF NOT EXISTS archive_editor_topic_links (
  problem_uid TEXT NOT NULL,
  topic_id INTEGER NOT NULL,
  post_number INTEGER NOT NULL,
  actor_id TEXT NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY (problem_uid, topic_id)
);

CREATE TABLE IF NOT EXISTS archive_topic_link_state (
  problem_uid TEXT NOT NULL,
  topic_id INTEGER NOT NULL,
  state TEXT NOT NULL CHECK (state IN ('visible', 'withdrawn')),
  version INTEGER NOT NULL CHECK (version >= 2),
  PRIMARY KEY (problem_uid, topic_id)
);

CREATE TABLE IF NOT EXISTS archive_topic_link_changes (
  id INTEGER PRIMARY KEY,
  problem_uid TEXT NOT NULL,
  topic_id INTEGER NOT NULL,
  action TEXT NOT NULL,
  old_post_number INTEGER,
  new_post_number INTEGER,
  actor_id TEXT NOT NULL,
  reason TEXT NOT NULL,
  version INTEGER NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cards (
  card_uid TEXT PRIMARY KEY,
  problem_uid TEXT,
  isolation_reason TEXT
);

CREATE TABLE IF NOT EXISTS search_doc (
  doc_key TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  entity_id TEXT NOT NULL,
  title TEXT NOT NULL,
  normalized_title TEXT NOT NULL,
  body TEXT NOT NULL,
  published_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS list_snapshot (
  id TEXT PRIMARY KEY,
  signature TEXT NOT NULL,
  ids_json TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS intents (
  actor_id TEXT NOT NULL,
  action TEXT NOT NULL,
  intent_id TEXT NOT NULL,
  body_hash TEXT NOT NULL,
  response_json TEXT NOT NULL,
  PRIMARY KEY (actor_id, action, intent_id)
);

CREATE TABLE IF NOT EXISTS reports (
  id TEXT PRIMARY KEY,
  reporter_id TEXT NOT NULL,
  topic_id INTEGER NOT NULL,
  post_number INTEGER NOT NULL,
  rule_code TEXT NOT NULL,
  note TEXT NOT NULL,
  state TEXT NOT NULL,
  version INTEGER NOT NULL,
  intent_id TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS decisions (
  id TEXT PRIMARY KEY,
  report_id TEXT,
  subject_user_id TEXT NOT NULL,
  actor_id TEXT NOT NULL,
  rule_code TEXT NOT NULL,
  reason TEXT NOT NULL,
  points_delta INTEGER NOT NULL,
  action TEXT NOT NULL,
  version INTEGER NOT NULL,
  appeal_state TEXT NOT NULL,
  restriction_kind TEXT,
  restriction_enabled INTEGER NOT NULL DEFAULT 0,
  expires_at TEXT,
  created_at TEXT NOT NULL,
  intent_id TEXT
);

CREATE TABLE IF NOT EXISTS ledger (
  id TEXT PRIMARY KEY,
  decision_id TEXT NOT NULL,
  user_id TEXT NOT NULL,
  delta INTEGER NOT NULL,
  kind TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS ledger_one_reversal
  ON ledger(decision_id) WHERE kind = 'reversal';

CREATE TABLE IF NOT EXISTS appeals (
  id TEXT PRIMARY KEY,
  decision_id TEXT NOT NULL UNIQUE,
  appellant_id TEXT NOT NULL,
  reason TEXT NOT NULL,
  state TEXT NOT NULL,
  version INTEGER NOT NULL,
  reviewer_id TEXT,
  outcome TEXT,
  review_reason TEXT,
  reviewed_at TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS blocks (
  blocker_id TEXT NOT NULL,
  blocked_id TEXT NOT NULL,
  PRIMARY KEY (blocker_id, blocked_id)
);

CREATE TABLE IF NOT EXISTS notifications (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL,
  body TEXT NOT NULL,
  topic_id INTEGER,
  post_number INTEGER,
  read_at TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS post_versions (
  id INTEGER PRIMARY KEY,
  post_id INTEGER NOT NULL,
  source_markdown TEXT NOT NULL,
  version INTEGER NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS post_corrections (
  id INTEGER PRIMARY KEY,
  post_id INTEGER NOT NULL,
  author_id TEXT NOT NULL,
  source_markdown TEXT NOT NULL,
  reason TEXT NOT NULL,
  expected_version INTEGER NOT NULL,
  state TEXT NOT NULL,
  created_at TEXT NOT NULL,
  reviewed_at TEXT,
  reviewer_id TEXT,
  review_reason TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS post_corrections_pending ON post_corrections(post_id) WHERE state = 'pending';
CREATE INDEX IF NOT EXISTS post_corrections_post_state ON post_corrections(post_id, state);

CREATE TABLE IF NOT EXISTS likes (
  user_id TEXT NOT NULL,
  topic_id INTEGER NOT NULL,
  post_number INTEGER NOT NULL,
  PRIMARY KEY (user_id, topic_id, post_number)
);

CREATE TABLE IF NOT EXISTS archive_batch (
  batch_id TEXT PRIMARY KEY,
  manifest_hash TEXT NOT NULL,
  state TEXT NOT NULL,
  counts_json TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS archive_active (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  batch_id TEXT
);

CREATE TABLE IF NOT EXISTS archive_snapshot (
  batch_id TEXT NOT NULL,
  kind TEXT NOT NULL,
  item_key TEXT NOT NULL,
  body_json TEXT NOT NULL,
  withdrawn INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (batch_id, kind, item_key)
);
"""

FTS = """
CREATE VIRTUAL TABLE IF NOT EXISTS search_fts USING fts5(
  doc_key UNINDEXED,
  title,
  body,
  tokenize = 'trigram'
);
"""


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def init_db(path: Path) -> None:
    with connect(path) as conn:
        conn.executescript(SCHEMA)
        conn.executescript(FTS)
        topic_columns = {row["name"] for row in conn.execute("PRAGMA table_info(topics)")}
        if "topic_kind" not in topic_columns:
            conn.execute("ALTER TABLE topics ADD COLUMN topic_kind TEXT")
        post_columns = {row["name"] for row in conn.execute("PRAGMA table_info(posts)")}
        if "quote_source_version" not in post_columns:
            conn.execute("ALTER TABLE posts ADD COLUMN quote_source_version INTEGER")
        news_columns = {row["name"] for row in conn.execute("PRAGMA table_info(news)")}
        if "source_published_on" not in news_columns:
            conn.execute("ALTER TABLE news ADD COLUMN source_published_on TEXT")
        if "edition_on" not in news_columns:
            conn.execute("ALTER TABLE news ADD COLUMN edition_on TEXT")
        if "updated_at" not in news_columns:
            conn.execute("ALTER TABLE news ADD COLUMN updated_at TEXT")
        for table in ("events", "archive_editor_events"):
            event_columns = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
            if "basis_event_ids" not in event_columns:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN basis_event_ids TEXT NOT NULL DEFAULT '[]'")
        _recover_editor_events(conn)
        conn.execute("INSERT OR IGNORE INTO archive_withdrawn (problem_uid) SELECT item_key FROM archive_snapshot WHERE kind = 'withdrawn' AND withdrawn = 1")
        conn.execute("INSERT OR IGNORE INTO archive_hidden_events (event_id) SELECT id FROM events WHERE is_public = 0")
        conn.execute("INSERT OR IGNORE INTO archive_source_identity (id, problem_uid, href) SELECT id, problem_uid, href FROM sources WHERE problem_uid IS NOT NULL")
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(users)")}
        if columns and "closed" not in columns:
            conn.execute("ALTER TABLE users ADD COLUMN closed INTEGER NOT NULL DEFAULT 0")
        appeal_columns = {row["name"] for row in conn.execute("PRAGMA table_info(appeals)")}
        if "review_reason" not in appeal_columns:
            conn.execute("ALTER TABLE appeals ADD COLUMN review_reason TEXT")
        if "reviewed_at" not in appeal_columns:
            conn.execute("ALTER TABLE appeals ADD COLUMN reviewed_at TEXT")
        decision_columns = {row["name"] for row in conn.execute("PRAGMA table_info(decisions)")}
        if "restriction_enabled" not in decision_columns:
            conn.execute("ALTER TABLE decisions ADD COLUMN restriction_enabled INTEGER NOT NULL DEFAULT 0")
        probe = conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type = 'table' AND name = 'fts_probe'"
        ).fetchone()[0]
        if not probe:
            conn.execute("CREATE VIRTUAL TABLE fts_probe USING fts5(x, tokenize = 'trigram')")
            conn.execute("DROP TABLE fts_probe")
        conn.commit()


def _recover_editor_events(conn: sqlite3.Connection) -> None:
    """Recover only events still identifiable from their original write receipt."""
    imported_ids: set[str] = set()
    for row in conn.execute("""SELECT s.body_json FROM archive_snapshot s JOIN archive_active a ON a.batch_id = s.batch_id
                                WHERE s.kind = 'problem' AND s.withdrawn = 0"""):
        try:
            imported_ids.update(event["id"] for event in json.loads(row["body_json"]).get("events", []) if event.get("id"))
        except (ValueError, TypeError, KeyError):
            continue
    for row in conn.execute("SELECT actor_id, response_json FROM intents WHERE action = 'add-event'"):
        try:
            receipt = json.loads(row["response_json"])
            event_id, uid = receipt["eventId"], receipt["problemUid"]
        except (ValueError, TypeError, KeyError):
            continue
        if event_id in imported_ids:
            continue
        conn.execute("""INSERT OR IGNORE INTO archive_editor_events
                        SELECT e.* FROM events e JOIN users u ON u.handle = e.contributor_handle
                        WHERE e.id = ? AND e.problem_uid = ? AND u.forum_user_id = ?""",
                     (event_id, uid, row["actor_id"]))


def hash_password(password: str, salt: str) -> str:
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 100_000)
    return f"{salt}${digest.hex()}"


def seed_demo(conn: sqlite3.Connection, *, reset: bool = False) -> None:
    if reset:
        _clear(conn)
    elif conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
        return
    data = build_demo()
    for user in data["users"]:
        conn.execute(
            """
            INSERT INTO users (
              forum_user_id, handle, email, password_hash, nickname, bio,
              research_areas, campus_eligible, campus_badge_visible, email_verified,
              roles, trust_base, private_note
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user["forum_user_id"],
                user["handle"],
                user["email"],
                hash_password(data["password"], user["forum_user_id"]),
                user["nickname"],
                user["bio"],
                json.dumps(user["research_areas"], ensure_ascii=False),
                user["campus_eligible"],
                user["campus_badge_visible"],
                user["email_verified"],
                json.dumps(user["roles"]),
                user["trust_base"],
                user["private_note"],
            ),
        )
    for row in data["communities"]:
        conn.execute(
            """
            INSERT INTO communities (
              id, slug, group_name, name, description, forum_category_id, visibility,
              topic_premod, reply_premod, pinned_topic_ids
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                row["id"],
                row["slug"],
                row["group_name"],
                row["name"],
                row["description"],
                row["forum_category_id"],
                row["visibility"],
                row["topic_premod"],
                row["reply_premod"],
                json.dumps(row["pinned_topic_ids"]),
            ),
        )
    for row in data["problems"]:
        conn.execute(
            """
            INSERT INTO problems (
              problem_uid, title, statement, assumptions, overall_status, scope_kind,
              parent_uid, classifications
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                row["problem_uid"],
                row["title"],
                row["statement"],
                row["assumptions"],
                row["overall_status"],
                row["scope_kind"],
                row["parent_uid"],
                json.dumps(row["classifications"]),
            ),
        )
    for row in data["aliases"]:
        conn.execute(
            "INSERT INTO problem_aliases (alias, problem_uid) VALUES (?, ?)",
            (row["alias"], row["problem_uid"]),
        )
    for row in data["sources"]:
        conn.execute(
            "INSERT INTO sources (id, problem_uid, title, locator, href) VALUES (?, ?, ?, ?, ?)",
            (row["id"], row["problem_uid"], row["title"], row["locator"], row["href"]),
        )
    for row in data["events"]:
        conn.execute(
            """
            INSERT INTO events (
              id, problem_uid, event_type, occurred_on, date_precision, scope, statement_ref,
              source_title, source_href, verification_status, supersedes_id, contributor_handle,
              affects_overall, is_public
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                row["id"],
                row["problem_uid"],
                row["event_type"],
                row["occurred_on"],
                row["date_precision"],
                row["scope"],
                row["statement_ref"],
                row["source_title"],
                row["source_href"],
                row["verification_status"],
                row["supersedes_id"],
                row["contributor_handle"],
                row["affects_overall"],
                row["is_public"],
            ),
        )
    for row in data["topics"]:
        conn.execute(
            """
            INSERT INTO topics (
              id, community_id, title, author_id, state, visibility, published_at,
              last_public_activity_at, views, views_known, reply_count, like_count,
              version, intent_id, private_note
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                row["id"],
                row["community_id"],
                row["title"],
                row["author_id"],
                row["state"],
                row["visibility"],
                row["published_at"],
                row["last_public_activity_at"],
                row["views"],
                row["views_known"],
                row["replies"],
                row["likes"],
                row["version"],
                row["intent_id"],
                row["private_note"],
            ),
        )
    for row in data["posts"]:
        conn.execute(
            """
            INSERT INTO posts (
              id, topic_id, post_number, author_id, source_markdown, state, created_at,
              quote_topic_id, quote_post_number, quote_excerpt, version, intent_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                row["id"],
                row["topic_id"],
                row["post_number"],
                row["author_id"],
                row["source_markdown"],
                row["state"],
                row["created_at"],
                row["quote_topic_id"],
                row["quote_post_number"],
                row["quote_excerpt"],
                row["version"],
                row["intent_id"],
            ),
        )
    for row in data["news"]:
        conn.execute(
            """
            INSERT INTO news (
              id, slug, title, summary, body, source_name, source_url, byline, published_at,
              state, image_url, problem_uids, topic_id, post_number
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                row["id"],
                row["slug"],
                row["title"],
                row["summary"],
                row["body"],
                row["source_name"],
                row["source_url"],
                row["byline"],
                row["published_at"],
                row["state"],
                row["image_url"],
                json.dumps(row["problem_uids"]),
                row["topic_id"],
                row["post_number"],
            ),
        )
    for row in data["cards"]:
        conn.execute(
            "INSERT INTO cards (card_uid, problem_uid, isolation_reason) VALUES (?, ?, ?)",
            (row["card_uid"], row["problem_uid"], row["isolation_reason"]),
        )
    for row in data["links"]:
        conn.execute(
            "INSERT INTO topic_problems (problem_uid, topic_id, post_number) VALUES (?, ?, ?)",
            (row["problem_uid"], row["topic_id"], row["post_number"]),
        )
    attachment_dir = Path(__file__).resolve().parent / "demo_attachments"
    for attachment_id, name, media_type, file_name in DEMO_ATTACHMENTS:
        conn.execute(
            "INSERT INTO attachments (id, topic_id, post_number, name, media_type, content, state) VALUES (?, 102, 3, ?, ?, ?, 'published')",
            (attachment_id, name, media_type, (attachment_dir / file_name).read_bytes()),
        )
    conn.execute(
        "INSERT INTO meta (key, value) VALUES ('stats_as_of', ?), ('identity_backend', 'local-demo')",
        (data["as_of"],),
    )
    reindex(conn)
    conn.commit()


def reindex(conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM search_doc")
    conn.execute("DELETE FROM search_fts")
    docs: list[tuple] = []
    for row in conn.execute("SELECT problem_uid, title, statement, assumptions FROM problems"):
        alias_rows = conn.execute(
            "SELECT alias FROM problem_aliases WHERE problem_uid = ?",
            (row["problem_uid"],),
        ).fetchall()
        aliases = " ".join(item["alias"] for item in alias_rows)
        body = " ".join(part for part in (row["statement"], row["assumptions"], aliases) if part)
        title = f"{row['title']} {aliases}".strip()
        docs.append(("problem", row["problem_uid"], title, body, "2026-11-24T00:00:00Z"))
    for row in conn.execute(
        """
        SELECT id, title, summary, body, published_at FROM news
        WHERE state = 'published' AND COALESCE(source_name, '') != '' AND COALESCE(source_url, '') != ''
        """
    ):
        docs.append(
            ("news", row["id"], row["title"], f"{row['summary']} {row['body']}", row["published_at"])
        )
    for row in conn.execute(
        """
        SELECT t.id, t.title, t.published_at
        FROM topics t
        JOIN communities c ON c.id = t.community_id
        WHERE t.state = 'published' AND t.visibility = 'public' AND c.visibility = 'public'
        """
    ):
        opening = conn.execute(
            """
            SELECT source_markdown FROM posts
            WHERE topic_id = ? AND post_number = 1 AND state = 'published'
            """,
            (row["id"],),
        ).fetchone()
        body = opening["source_markdown"] if opening else ""
        docs.append(("discussion", str(row["id"]), row["title"], body, row["published_at"] or ""))
    for kind, entity_id, title, body, published in docs:
        key = f"{kind}:{entity_id}"
        conn.execute(
            """
            INSERT INTO search_doc (doc_key, kind, entity_id, title, normalized_title, body, published_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (key, kind, entity_id, title, normalize_query(title), normalize_query(body), published),
        )
        conn.execute(
            "INSERT INTO search_fts (doc_key, title, body) VALUES (?, ?, ?)",
            (key, normalize_query(title), normalize_query(body)),
        )


def _clear(conn: sqlite3.Connection) -> None:
    for name in (
        "likes",
        "notifications",
        "blocks",
        "appeals",
        "ledger",
        "decisions",
        "reports",
        "intents",
        "campus_auth_events",
        "campus_login_windows",
        "email_tokens",
        "sessions",
        "account_closures",
        "list_snapshot",
        "archive_topic_link_changes",
        "archive_topic_link_state",
        "archive_editor_topic_links",
        "topic_problems",
        "attachment_uploads",
        "attachments",
        "posts",
        "topics",
        "news",
        "events",
        "archive_editor_events",
        "archive_withdrawn",
        "archive_hidden_events",
        "archive_imported_retractions",
        "archive_source_identity",
        "sources",
        "problem_aliases",
        "cards",
        "problems",
        "communities",
        "users",
        "archive_snapshot",
        "archive_active",
        "archive_batch",
        "meta",
        "search_doc",
    ):
        conn.execute(f"DELETE FROM {name}")
    conn.execute("DELETE FROM search_fts")
