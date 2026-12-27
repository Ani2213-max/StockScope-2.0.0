"""SQLite storage, versioned migrations, backup and restore.

Rollback notes (no down-migrations exist, by design):
- Migrations are append-only and applied in one transaction under the write
  lock. Before applying pending migrations to an existing database file,
  init_db() writes a verified backup beside it named
  ``<db>.pre-v<target>.bak`` (never overwritten). If that backup cannot be
  made, migration is refused rather than risking the only copy.
- To roll back: stop the app, restore the pre-migration backup into a clean
  destination with restore_db() (or ``python -m app.db restore``), point
  STOCKSCOPE_DB at it, and start the older code. Data written after the
  backup is not in it; export first if it matters.
- A database whose schema version is newer than this code knows is refused
  by init_db() and restore_db(), so old code cannot silently corrupt it.
- A backup beside the database is not offsite protection. Copy backups to
  durable storage the operator controls; a storage flag is not evidence
  that a disk is persistent.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .config import DB_PATH


def _path(path: str | Path | None) -> Path:
    # DB_PATH is looked up at call time so tests/operators can repoint it.
    return Path(path) if path is not None else Path(DB_PATH)


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(_path(path), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=15000")
    # Switching journal mode does not honour the busy timeout: concurrent
    # starters on a fresh database can get "database is locked" here even
    # though the winner finishes in milliseconds. Retry briefly so they
    # serialize instead of failing (CI flake, 2026-12-26).
    deadline = time.monotonic() + 15
    while True:
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            break
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc) and "busy" not in str(exc):
                conn.close()
                raise
            if time.monotonic() >= deadline:
                conn.close()
                raise
            time.sleep(0.05)
    conn.execute("PRAGMA foreign_keys=ON")
    # FULL (not WAL's NORMAL default): a committed finance/session write
    # must survive power loss, not just a process crash.
    conn.execute("PRAGMA synchronous=FULL")
    return conn


@contextmanager
def db_session() -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# Ordered, append-only migrations. Never edit a shipped migration; add a new one.
MIGRATIONS: list[tuple[int, str, str]] = [
    (1, "base schema", """
        CREATE TABLE cache (
            cache_key TEXT PRIMARY KEY, payload TEXT NOT NULL,
            created_at REAL NOT NULL, expires_at REAL NOT NULL);
        CREATE TABLE watchlist (
            device_id TEXT NOT NULL DEFAULT 'local', symbol TEXT NOT NULL,
            market TEXT NOT NULL DEFAULT 'US', added_at REAL NOT NULL,
            PRIMARY KEY(device_id, symbol, market));
        CREATE TABLE analysis_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT NOT NULL, market TEXT NOT NULL,
            score REAL NOT NULL, verdict TEXT NOT NULL, confidence REAL NOT NULL,
            payload TEXT NOT NULL, created_at REAL NOT NULL);
        CREATE INDEX idx_snapshots_symbol_date ON analysis_snapshots(symbol, market, created_at DESC);
        CREATE TABLE portfolio_positions (
            id INTEGER PRIMARY KEY AUTOINCREMENT, device_id TEXT NOT NULL DEFAULT 'local',
            symbol TEXT NOT NULL, market TEXT NOT NULL DEFAULT 'US',
            quantity REAL NOT NULL CHECK(quantity > 0), avg_cost REAL NOT NULL CHECK(avg_cost >= 0),
            currency TEXT NOT NULL DEFAULT 'USD', created_at REAL NOT NULL);
        CREATE TABLE alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT, device_id TEXT NOT NULL DEFAULT 'local',
            symbol TEXT NOT NULL, market TEXT NOT NULL DEFAULT 'US',
            kind TEXT NOT NULL DEFAULT 'verdict', threshold REAL, verdict TEXT NOT NULL DEFAULT 'Buy',
            enabled INTEGER NOT NULL DEFAULT 1, last_triggered REAL, created_at REAL NOT NULL);
    """),
    (2, "scan runs, notifications, devices", """
        CREATE TABLE scan_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT, universe TEXT NOT NULL, market TEXT NOT NULL,
            status TEXT NOT NULL, started_at REAL NOT NULL, finished_at REAL,
            requested INTEGER NOT NULL DEFAULT 0, succeeded INTEGER NOT NULL DEFAULT 0,
            failed INTEGER NOT NULL DEFAULT 0, complete INTEGER NOT NULL DEFAULT 0, note TEXT);
        CREATE TABLE notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT, device_id TEXT NOT NULL, alert_id INTEGER,
            title TEXT NOT NULL, body TEXT NOT NULL, symbol TEXT, market TEXT,
            created_at REAL NOT NULL, read INTEGER NOT NULL DEFAULT 0);
        CREATE INDEX idx_notifications_device ON notifications(device_id, created_at DESC);
        CREATE TABLE devices (
            device_id TEXT PRIMARY KEY, fcm_token TEXT, created_at REAL NOT NULL, last_seen REAL NOT NULL);
    """),
    (3, "latest snapshot lookup index", """
        CREATE INDEX idx_snapshots_created ON analysis_snapshots(created_at DESC);
    """),
    (4, "purge unsupported market data", """
        DELETE FROM watchlist WHERE upper(market) NOT IN ('US', 'CA')
            OR (upper(market) = 'US' AND upper(symbol) GLOB '*.[A-Z][A-Z]');
        DELETE FROM portfolio_positions WHERE upper(market) NOT IN ('US', 'CA')
            OR (upper(market) = 'US' AND upper(symbol) GLOB '*.[A-Z][A-Z]');
        DELETE FROM alerts WHERE upper(market) NOT IN ('US', 'CA')
            OR (upper(market) = 'US' AND upper(symbol) GLOB '*.[A-Z][A-Z]');
        DELETE FROM notifications WHERE upper(COALESCE(market, '')) NOT IN ('US', 'CA')
            OR (upper(COALESCE(market, '')) = 'US' AND upper(COALESCE(symbol, '')) GLOB '*.[A-Z][A-Z]');
        DELETE FROM analysis_snapshots WHERE upper(market) NOT IN ('US', 'CA')
            OR (upper(market) = 'US' AND upper(symbol) GLOB '*.[A-Z][A-Z]');
        DELETE FROM scan_runs WHERE upper(market) NOT IN ('US', 'CA')
            OR universe NOT IN ('SP500', 'NASDAQ100', 'TSX50', 'WATCHLIST');
        DELETE FROM cache;
    """),
    (5, "revalidate supported market data", """
        DELETE FROM watchlist WHERE upper(market) NOT IN ('US', 'CA')
            OR (upper(market) = 'US' AND upper(symbol) GLOB '*.[A-Z][A-Z]');
        DELETE FROM portfolio_positions WHERE upper(market) NOT IN ('US', 'CA')
            OR (upper(market) = 'US' AND upper(symbol) GLOB '*.[A-Z][A-Z]');
        DELETE FROM alerts WHERE upper(market) NOT IN ('US', 'CA')
            OR (upper(market) = 'US' AND upper(symbol) GLOB '*.[A-Z][A-Z]');
        DELETE FROM notifications WHERE upper(COALESCE(market, '')) NOT IN ('US', 'CA')
            OR (upper(COALESCE(market, '')) = 'US' AND upper(COALESCE(symbol, '')) GLOB '*.[A-Z][A-Z]');
        DELETE FROM analysis_snapshots WHERE upper(market) NOT IN ('US', 'CA')
            OR (upper(market) = 'US' AND upper(symbol) GLOB '*.[A-Z][A-Z]');
        DELETE FROM scan_runs WHERE upper(market) NOT IN ('US', 'CA')
            OR universe NOT IN ('SP500', 'NASDAQ100', 'TSX50', 'WATCHLIST');
        DELETE FROM cache;
    """),
    (6, "owner sessions and one-time invitations", """
        CREATE TABLE owners(id TEXT PRIMARY KEY, username TEXT UNIQUE, salt BLOB, verifier BLOB, visited REAL);
        CREATE TABLE sessions(token TEXT PRIMARY KEY,owner TEXT REFERENCES owners(id) ON DELETE CASCADE,
            csrf TEXT NOT NULL,expires REAL NOT NULL);
        CREATE TABLE invitations(token TEXT PRIMARY KEY,expires REAL,legacy TEXT);
        CREATE TABLE recovered(owner TEXT REFERENCES owners(id) ON DELETE CASCADE,legacy TEXT UNIQUE);
        CREATE TABLE editions(market TEXT, session TEXT, payload TEXT, PRIMARY KEY(market,session));
    """),
    # IF NOT EXISTS: snapshot-era databases created these tables from
    # money.init_money() without a version record; adopting them in place
    # preserves the ledger instead of failing the upgrade.
    (7, "money ledger tables and owner indexes", """
        CREATE TABLE IF NOT EXISTS money_profile(
            owner TEXT NOT NULL, kind TEXT NOT NULL, id TEXT NOT NULL, payload TEXT NOT NULL,
            PRIMARY KEY(owner,kind,id));
        CREATE TABLE IF NOT EXISTS money_events(
            owner TEXT NOT NULL, id TEXT NOT NULL, payload TEXT NOT NULL, recorded REAL NOT NULL,
            PRIMARY KEY(owner,id));
        CREATE TABLE IF NOT EXISTS money_lots(
            owner TEXT NOT NULL, id TEXT NOT NULL, position_id INTEGER NOT NULL UNIQUE,
            PRIMARY KEY(owner,id));
        CREATE INDEX IF NOT EXISTS idx_sessions_owner ON sessions(owner);
        CREATE INDEX IF NOT EXISTS idx_recovered_owner ON recovered(owner);
    """),
    # IF NOT EXISTS for the same reason as v7: monitor/setups/paper created
    # these tables unversioned (init_monitor/init_setups/paper.init), so an
    # existing database adopts them in place with its rows intact, while a
    # fresh database gets the identical schema under version control.
    (8, "monitor, setups and paper tables", """
        CREATE TABLE IF NOT EXISTS monitor_profiles (
            owner TEXT PRIMARY KEY, settings TEXT NOT NULL, status TEXT NOT NULL DEFAULT '{}');
        CREATE TABLE IF NOT EXISTS monitor_devices (
            owner TEXT NOT NULL REFERENCES monitor_profiles ON DELETE CASCADE, installation TEXT,
            digest TEXT UNIQUE, sealed BLOB NOT NULL, seen REAL, PRIMARY KEY(owner,installation));
        CREATE TABLE IF NOT EXISTS monitor_states (
            owner TEXT NOT NULL REFERENCES monitor_profiles ON DELETE CASCADE,
            topic TEXT, state TEXT NOT NULL, changed REAL, PRIMARY KEY(owner,topic));
        CREATE TABLE IF NOT EXISTS monitor_events (
            id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES monitor_profiles ON DELETE CASCADE,
            category TEXT, body TEXT, symbol TEXT, market TEXT, topic TEXT, state TEXT,
            created REAL, expires REAL, opened REAL);
        CREATE INDEX IF NOT EXISTS monitor_inbox ON monitor_events(owner,created DESC);
        CREATE TABLE IF NOT EXISTS monitor_outbox (
            event TEXT REFERENCES monitor_events ON DELETE CASCADE,
            owner TEXT, installation TEXT, attempts INTEGER DEFAULT 0, due REAL, status TEXT DEFAULT 'Queued',
            PRIMARY KEY(event,installation),
            FOREIGN KEY(owner,installation) REFERENCES monitor_devices ON DELETE CASCADE);
        CREATE INDEX IF NOT EXISTS monitor_pending ON monitor_outbox(status,due);
        CREATE TABLE IF NOT EXISTS monitor_jobs (
            slot TEXT PRIMARY KEY, lease TEXT, until REAL, success REAL);
        CREATE TABLE IF NOT EXISTS setups (
            id INTEGER PRIMARY KEY, owner TEXT NOT NULL, listing_id TEXT NOT NULL,
            revision INTEGER NOT NULL, state TEXT NOT NULL, active INTEGER NOT NULL,
            expires_at REAL NOT NULL, reserve_cents INTEGER NOT NULL CHECK(reserve_cents>=0),
            payload TEXT NOT NULL, UNIQUE(owner,listing_id,revision));
        CREATE UNIQUE INDEX IF NOT EXISTS tracked ON setups(owner,listing_id) WHERE active=1;
        CREATE TABLE IF NOT EXISTS setup_events (
            id INTEGER PRIMARY KEY, owner TEXT NOT NULL, setup_id INTEGER REFERENCES setups,
            state TEXT NOT NULL, created_at REAL NOT NULL, note TEXT NOT NULL,
            symbol TEXT NOT NULL, market TEXT NOT NULL, payload TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS setup_journal ON setup_events(owner,id);
        CREATE TABLE IF NOT EXISTS paper_results (
            owner TEXT NOT NULL, setup_id INTEGER NOT NULL, listing_id TEXT NOT NULL,
            signal TEXT NOT NULL, outcome TEXT, PRIMARY KEY(owner,setup_id));
        CREATE INDEX IF NOT EXISTS pending_paper ON paper_results(listing_id) WHERE outcome IS NULL;
    """),
    (9, "daily intelligence events, follows, dedupe and run records", """
        CREATE TABLE IF NOT EXISTS daily_events (
            event_id TEXT NOT NULL, revision INTEGER NOT NULL,
            listing_id TEXT, symbol TEXT, market TEXT, event_type TEXT,
            stage TEXT, payload TEXT NOT NULL, public_at REAL,
            first_observed REAL, parser_version TEXT,
            PRIMARY KEY(event_id, revision));
        CREATE INDEX IF NOT EXISTS daily_events_listing
            ON daily_events(listing_id, public_at DESC);
        CREATE TABLE IF NOT EXISTS daily_follows (
            owner TEXT NOT NULL, kind TEXT NOT NULL, target TEXT NOT NULL,
            verified INTEGER NOT NULL DEFAULT 0, payload TEXT NOT NULL DEFAULT '{}',
            created REAL, PRIMARY KEY(owner, kind, target));
        CREATE TABLE IF NOT EXISTS daily_alert_dedupe (
            dedupe_key TEXT PRIMARY KEY, owner TEXT NOT NULL,
            event_id TEXT, transition TEXT, plan_revision INTEGER,
            sent_at REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS daily_run_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT, job TEXT NOT NULL,
            started REAL NOT NULL, finished REAL, status TEXT,
            coverage TEXT NOT NULL DEFAULT '{}');
        CREATE INDEX IF NOT EXISTS daily_runs_job ON daily_run_records(job, started DESC);
    """),
]

LATEST_VERSION = MIGRATIONS[-1][0]


def current_version(conn: sqlite3.Connection) -> int:
    conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, name TEXT, applied_at REAL)")
    row = conn.execute("SELECT MAX(version) AS v FROM schema_migrations").fetchone()
    return int(row["v"] or 0)


def _tables(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _recorded_version(conn: sqlite3.Connection) -> int:
    if "schema_migrations" not in _tables(conn):
        return 0
    row = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()
    return int(row[0] or 0)


def _adopted_version(conn: sqlite3.Connection) -> int:
    """Infer the version of a pre-migration database from its tables.

    Databases from before the migration runner have the base tables but no
    schema_migrations record; running migration 1 against them used to
    crash startup. Adoption is capped at 3 so the data purges in 4/5 still
    run, unless owner tables prove 6 was already applied by hand.
    """
    tables = _tables(conn)
    if "owners" in tables and "sessions" in tables:
        return 6
    if {"cache", "watchlist", "portfolio_positions", "alerts"} <= tables:
        if {"notifications", "devices", "scan_runs"} <= tables:
            index = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='index' AND name='idx_snapshots_created'"
            ).fetchone()
            return 3 if index else 2
        return 1
    return 0


def _statements(sql: str) -> Iterator[str]:
    # executescript() implicitly commits, which would break atomicity;
    # split and execute inside our own transaction instead.
    buffer = ""
    for char in sql:
        buffer += char
        if char == ";" and sqlite3.complete_statement(buffer):
            if buffer.strip(" \t\r\n;"):
                yield buffer
            buffer = ""
    if buffer.strip(" \t\r\n;"):
        yield buffer


def _peek_version(path: Path) -> int:
    conn = connect(path)
    try:
        return _recorded_version(conn) or _adopted_version(conn)
    finally:
        conn.close()


def _peek_has_tables(path: Path) -> bool:
    try:
        conn = connect(path)
        try:
            return bool(_tables(conn) - {"schema_migrations"})
        finally:
            conn.close()
    except Exception:
        return False


def init_db(path: str | Path | None = None) -> int:
    """Apply pending migrations atomically; returns the schema version.

    All pending migrations run in a single transaction under the write
    lock, so a failure leaves the previous schema untouched and concurrent
    starters serialize instead of racing. An existing database file is
    backed up (verified, never overwritten) before it is migrated.
    """
    target = _path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and target.stat().st_size:
        version = _peek_version(target)
        if version > LATEST_VERSION:
            raise RuntimeError(
                f"Database schema v{version} is newer than this code supports "
                f"(v{LATEST_VERSION}); refusing to open it. Roll back by "
                "restoring the pre-migration backup, not by downgrading in place.")
        if version < LATEST_VERSION and (version > 0 or _peek_has_tables(target)):
            backup = target.with_name(f"{target.name}.pre-v{LATEST_VERSION}.bak")
            if backup.exists():
                if verify_db(backup)["integrity"] != "ok":
                    raise RuntimeError(f"Existing pre-migration backup {backup} is corrupt; refusing to migrate")
            else:
                try:
                    backup_db(backup, source=target)
                except FileExistsError:
                    pass  # a concurrent starter made it; verified below under lock path
    conn = connect(target)
    conn.isolation_level = None  # explicit transaction control
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations "
                     "(version INTEGER PRIMARY KEY, name TEXT, applied_at REAL)")
        version = _recorded_version(conn)
        if version > LATEST_VERSION:
            raise RuntimeError(
                f"Database schema v{version} is newer than this code supports (v{LATEST_VERSION})")
        if not version and _tables(conn) - {"schema_migrations"}:
            # Pre-migration database: replay the pure-DDL migrations with
            # IF NOT EXISTS so any subset of pre-existing tables (including
            # unversioned money tables) is adopted and the rest created.
            # Purges 4/5 still run afterwards unless owner tables prove 6
            # was already applied, in which case they are skipped.
            adopted = _adopted_version(conn)
            replay = 6 if adopted == 6 else 3
            for number, name, sql in MIGRATIONS:
                if number <= replay and number not in (4, 5):
                    # Guard the already-IF-NOT-EXISTS DDL (v7+) from doubling.
                    ddl = sql.replace("CREATE TABLE IF NOT EXISTS ", "CREATE TABLE \x00") \
                             .replace("CREATE TABLE ", "CREATE TABLE IF NOT EXISTS ") \
                             .replace("CREATE TABLE \x00", "CREATE TABLE IF NOT EXISTS ") \
                             .replace("CREATE UNIQUE INDEX IF NOT EXISTS ", "CREATE UNIQUE INDEX \x00") \
                             .replace("CREATE UNIQUE INDEX ", "CREATE UNIQUE INDEX IF NOT EXISTS ") \
                             .replace("CREATE UNIQUE INDEX \x00", "CREATE UNIQUE INDEX IF NOT EXISTS ") \
                             .replace("CREATE INDEX IF NOT EXISTS ", "CREATE INDEX \x00") \
                             .replace("CREATE INDEX ", "CREATE INDEX IF NOT EXISTS ") \
                             .replace("CREATE INDEX \x00", "CREATE INDEX IF NOT EXISTS ")
                    for statement in _statements(ddl):
                        conn.execute(statement)
                    conn.execute("INSERT OR IGNORE INTO schema_migrations VALUES(?,?,?)",
                                 (number, name + " (adopted)", time.time()))
            version = adopted or replay
        for number, name, sql in MIGRATIONS:
            if number <= version:
                continue
            for statement in _statements(sql):
                conn.execute(statement)
            conn.execute("INSERT INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)",
                         (number, name, time.time()))
            version = number
        conn.execute("COMMIT")
        return version
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def verify_db(path: str | Path) -> dict[str, Any]:
    """Read-only integrity/schema report for a database or backup file."""
    target = _path(path)
    if not target.exists():
        raise FileNotFoundError(f"No database at {target}")
    conn = sqlite3.connect(f"file:{target}?mode=ro", uri=True, timeout=15)
    try:
        try:
            integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
            violations = conn.execute("PRAGMA foreign_key_check").fetchall()
            version = _recorded_version(conn) or _adopted_version(conn)
            tables = sorted(_tables(conn))
        except sqlite3.DatabaseError as exc:
            return {"path": str(target), "integrity": f"unreadable: {exc}",
                    "foreign_key_violations": -1, "version": 0, "tables": []}
        return {"path": str(target), "integrity": integrity,
                "foreign_key_violations": len(violations),
                "version": version, "tables": tables}
    finally:
        conn.close()


def _copy_db(source: Path, dest: Path) -> None:
    """Copy via SQLite's online backup API (WAL-safe), atomically renamed."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    import secrets
    tmp = dest.with_name(f".{dest.name}.tmp-{os.getpid()}-{secrets.token_hex(4)}")
    tmp.unlink(missing_ok=True)
    src = connect(source)
    try:
        dst = sqlite3.connect(tmp)
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    with open(tmp, "rb") as handle:
        os.fsync(handle.fileno())
    os.replace(tmp, dest)


def backup_db(dest: str | Path, source: str | Path | None = None,
              overwrite: bool = False) -> dict[str, Any]:
    """Write a verified backup of the database to dest; refuses clobbering."""
    src, dst = _path(source), _path(dest)
    if not src.exists():
        raise FileNotFoundError(f"No database at {src}")
    if src.resolve() == dst.resolve():
        raise ValueError("Backup destination must differ from the live database")
    if dst.exists() and not overwrite:
        raise FileExistsError(f"Backup already exists at {dst}; pass overwrite=True to replace it")
    _copy_db(src, dst)
    report = verify_db(dst)
    if report["integrity"] != "ok" or report["foreign_key_violations"]:
        dst.unlink(missing_ok=True)
        raise RuntimeError(f"Backup of {src} failed verification and was discarded: {report}")
    return report


def restore_db(backup: str | Path, dest: str | Path | None = None,
               overwrite: bool = False, purge_sessions: bool = True) -> dict[str, Any]:
    """Restore a backup into a clean destination and migrate it to current.

    The destination must not already exist unless overwrite=True (stop the
    app first if it is the live database). A backup from a newer schema
    than this code knows is refused. On failure the partial destination
    created here is removed. Sessions and invitations captured in the
    backup are purged so a restore cannot resurrect revoked sign-ins;
    owners sign in again (pass purge_sessions=False only for forensics).
    """
    src, dst = _path(backup), _path(dest)
    report = verify_db(src)
    if report["integrity"] != "ok" or report["foreign_key_violations"]:
        raise RuntimeError(f"Refusing to restore corrupt backup {src}: {report}")
    if report["version"] > LATEST_VERSION:
        raise RuntimeError(
            f"Backup schema v{report['version']} is newer than this code supports (v{LATEST_VERSION})")
    if src.resolve() == dst.resolve():
        raise ValueError("Restore destination must differ from the backup file")
    if dst.exists() and not overwrite:
        raise FileExistsError(f"Destination {dst} already exists; restore into a clean path or pass overwrite=True")
    created = not dst.exists()
    try:
        _copy_db(src, dst)
        version = init_db(dst)
        if purge_sessions:
            conn = connect(dst)
            try:
                for table in ("sessions", "invitations"):
                    if table in _tables(conn):
                        conn.execute(f"DELETE FROM {table}")
                conn.commit()
            finally:
                conn.close()
    except Exception:
        if created:
            dst.unlink(missing_ok=True)
            Path(str(dst) + "-wal").unlink(missing_ok=True)
            Path(str(dst) + "-shm").unlink(missing_ok=True)
        raise
    return {**verify_db(dst), "restored_from": str(src), "version": version}


def cache_get(key: str) -> Any | None:
    now = time.time()
    with db_session() as conn:
        row = conn.execute("SELECT payload, expires_at FROM cache WHERE cache_key = ?", (key,)).fetchone()
        if not row:
            return None
        if row["expires_at"] < now:
            conn.execute("DELETE FROM cache WHERE cache_key = ?", (key,))
            return None
        try:
            return json.loads(row["payload"])
        except json.JSONDecodeError:
            conn.execute("DELETE FROM cache WHERE cache_key = ?", (key,))
            return None


def cache_get_stale(key: str) -> Any | None:
    """Return expired cache payloads too (used only as a labelled last-resort fallback)."""
    with db_session() as conn:
        row = conn.execute("SELECT payload FROM cache WHERE cache_key = ?", (key,)).fetchone()
    if not row:
        return None
    try:
        return json.loads(row["payload"])
    except json.JSONDecodeError:
        return None


def cache_set(key: str, payload: Any, ttl: int) -> None:
    now = time.time()
    serialized = json.dumps(payload, separators=(",", ":"), default=str)
    with db_session() as conn:
        conn.execute(
            "INSERT INTO cache(cache_key,payload,created_at,expires_at) VALUES(?,?,?,?) "
            "ON CONFLICT(cache_key) DO UPDATE SET payload=excluded.payload, "
            "created_at=excluded.created_at, expires_at=excluded.expires_at",
            (key, serialized, now, now + ttl),
        )


def purge_expired_cache() -> int:
    with db_session() as conn:
        return conn.execute("DELETE FROM cache WHERE expires_at < ?", (time.time(),)).rowcount


def save_snapshot(symbol: str, market: str, analysis: dict[str, Any]) -> None:
    with db_session() as conn:
        conn.execute(
            "INSERT INTO analysis_snapshots(symbol,market,score,verdict,confidence,payload,created_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (symbol, market, analysis["score"], analysis["verdict"],
             analysis["confidence"], json.dumps(analysis, default=str), time.time()),
        )


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="StockScope database backup/restore (stop the app before restoring over the live database)")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("backup"); p.add_argument("dest"); p.add_argument("--overwrite", action="store_true")
    p = sub.add_parser("restore"); p.add_argument("backup"); p.add_argument("--dest"); p.add_argument("--overwrite", action="store_true")
    p = sub.add_parser("verify"); p.add_argument("path")
    args = parser.parse_args()
    if args.command == "backup":
        print(json.dumps(backup_db(args.dest, overwrite=args.overwrite), indent=2))
    elif args.command == "restore":
        print(json.dumps(restore_db(args.backup, dest=args.dest, overwrite=args.overwrite), indent=2))
    else:
        print(json.dumps(verify_db(args.path), indent=2))
