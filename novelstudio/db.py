"""SQLite 单库：canon、章节版本、计划、问题、状态机、调用日志都放在一个文件里。

为什么只用一个库：状态机每一步要把「产出 + 状态转移」放进同一个事务里提交，
拆成多个库就做不到原子提交了，崩溃恢复也会变成对账问题。
"""
import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS entities(
  id TEXT PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL, aliases TEXT NOT NULL DEFAULT '[]',
  tier TEXT NOT NULL DEFAULT 'main', first_ch INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'active');
CREATE TABLE IF NOT EXISTS world_rules(kind TEXT, key TEXT, value TEXT, rank INTEGER, PRIMARY KEY(kind, key));
CREATE TABLE IF NOT EXISTS plans(kind TEXT, ch INTEGER, body TEXT NOT NULL, approved INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(kind, ch));
CREATE TABLE IF NOT EXISTS chapters(ch INTEGER PRIMARY KEY, current INTEGER, final INTEGER NOT NULL DEFAULT 0,
  story_day INTEGER, summary TEXT);
CREATE TABLE IF NOT EXISTS versions(id INTEGER PRIMARY KEY, ch INTEGER NOT NULL, parent INTEGER, actor TEXT,
  reason TEXT, created_at REAL);
CREATE TABLE IF NOT EXISTS paragraphs(version INTEGER, seq INTEGER, pid TEXT, scene TEXT, text TEXT,
  PRIMARY KEY(version, seq));
CREATE TABLE IF NOT EXISTS scenes(version INTEGER, id TEXT, location TEXT, characters TEXT, PRIMARY KEY(version, id));
CREATE TABLE IF NOT EXISTS deltas(
  id INTEGER PRIMARY KEY, ch INTEGER NOT NULL, version INTEGER, entity TEXT NOT NULL, slot TEXT NOT NULL,
  key TEXT NOT NULL DEFAULT '', op TEXT NOT NULL, value TEXT, days INTEGER, quote TEXT, pid TEXT,
  source TEXT NOT NULL, void INTEGER NOT NULL DEFAULT 0, void_reason TEXT);
CREATE TABLE IF NOT EXISTS facts(
  id INTEGER PRIMARY KEY, entity TEXT, slot TEXT, key TEXT, value TEXT, days INTEGER,
  from_ch INTEGER, to_ch INTEGER, end_delta INTEGER);
CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY, ch INTEGER, version INTEGER, entity TEXT, text TEXT, quote TEXT);
CREATE TABLE IF NOT EXISTS arcs(start_ch INTEGER, end_ch INTEGER, summary TEXT NOT NULL, PRIMARY KEY(start_ch, end_ch));
CREATE TABLE IF NOT EXISTS threads(id TEXT PRIMARY KEY, title TEXT, plant_ch INTEGER, payoff_ch INTEGER);
CREATE TABLE IF NOT EXISTS thread_events(id INTEGER PRIMARY KEY, thread TEXT, ch INTEGER, version INTEGER,
  kind TEXT, quote TEXT);
CREATE TABLE IF NOT EXISTS issues(
  id INTEGER PRIMARY KEY, ch INTEGER, version INTEGER, kind TEXT, severity TEXT, action TEXT,
  edit_mode TEXT NOT NULL DEFAULT '', pids TEXT NOT NULL DEFAULT '[]', fact_ids TEXT NOT NULL DEFAULT '[]',
  canon_ops TEXT NOT NULL DEFAULT '[]', quote TEXT, message TEXT, proposal TEXT, alt TEXT,
  status TEXT NOT NULL DEFAULT 'open', ruling TEXT, key TEXT);
CREATE TABLE IF NOT EXISTS machine(id INTEGER PRIMARY KEY CHECK(id = 1), state TEXT, ch INTEGER, round INTEGER,
  version INTEGER, heartbeat REAL, note TEXT);
CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY, kind TEXT, payload TEXT, preview TEXT,
  status TEXT NOT NULL DEFAULT 'proposed', result TEXT, created_at REAL);
CREATE TABLE IF NOT EXISTS sessions(id INTEGER PRIMARY KEY, role TEXT, task TEXT, path TEXT, ok INTEGER, created_at REAL);
CREATE TABLE IF NOT EXISTS llm_calls(id INTEGER PRIMARY KEY, purpose TEXT, chars_in INTEGER, chars_out INTEGER, ts REAL);
CREATE TABLE IF NOT EXISTS approvals(id INTEGER PRIMARY KEY, gate TEXT NOT NULL, ch INTEGER, version INTEGER,
  by TEXT NOT NULL, preset TEXT, note TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS log(id INTEGER PRIMARY KEY, ts REAL, kind TEXT, data TEXT);
"""


class DB:
    def __init__(self, path: Path, clock=time.time):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path, self.clock = path, clock
        # isolation_level=None：不让 sqlite3 模块偷偷开事务，事务边界全部由 tx() 显式决定
        self.conn = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")  # API 进程读、worker 进程写，互不阻塞
        self.conn.executescript(SCHEMA)
        for table, col, ddl in (("issues", "edit_mode", "TEXT NOT NULL DEFAULT ''"),
                                ("issues", "canon_ops", "TEXT NOT NULL DEFAULT '[]'"),
                                ("issues", "alt", "TEXT"),
                                # 回灌取消勾选（D35）：谁拒的、为什么。extract_error 是抽取 P/R 的人工标注
                                ("deltas", "rejected_by", "TEXT"),
                                ("deltas", "reject_reason", "TEXT")):
            if col not in {r["name"] for r in self.q(f"PRAGMA table_info({table})")}:
                self.x(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")
        from . import hierarchy   # 层级表与列的幂等迁移（旧库自动补齐为「隐式单部单卷」）
        hierarchy.migrate(self)

    def q(self, sql, *args) -> list[sqlite3.Row]:
        return self.conn.execute(sql, args).fetchall()

    def one(self, sql, *args) -> sqlite3.Row | None:
        return self.conn.execute(sql, args).fetchone()

    def x(self, sql, *args) -> sqlite3.Cursor:
        return self.conn.execute(sql, args)

    @contextmanager
    def tx(self):
        """嵌套调用时并入外层事务：canon.replay() 既能单独调用，也能放进状态机的一步里一起提交。"""
        if self.conn.in_transaction:
            yield
            return
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.conn.execute("COMMIT")
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise

    def get(self, key, default=None):
        row = self.one("SELECT value FROM kv WHERE key = ?", key)
        return json.loads(row["value"]) if row else default

    def put(self, key, value):
        self.x("INSERT INTO kv(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
               key, json.dumps(value, ensure_ascii=False))

    def log(self, event, **data):
        self.x("INSERT INTO log(ts, kind, data) VALUES (?, ?, ?)", self.clock(), event,
               json.dumps(data, ensure_ascii=False))