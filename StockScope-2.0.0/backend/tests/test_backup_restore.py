"""Versioned migrations, backup/restore, restart recovery (synthetic data)."""
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from app import db


def seed(path):
    assert db.init_db(path) == db.LATEST_VERSION
    conn = db.connect(path)
    conn.execute("INSERT INTO owners VALUES('o_test','tester',x'00',x'00',0)")
    conn.execute("INSERT INTO sessions VALUES('digest','o_test','csrf',9999999999)")
    conn.execute("INSERT INTO money_profile VALUES('o_test','profile','default','{}')")
    conn.execute("INSERT INTO watchlist VALUES('o_test','RY','CA',0)")
    conn.commit()
    conn.close()


def test_backup_and_restore_into_clean_destination(tmp_path):
    source, backup, restored = tmp_path/"live.db", tmp_path/"backup.db", tmp_path/"clean.db"
    seed(source)
    report = db.backup_db(backup, source=source)
    assert report["integrity"] == "ok" and report["version"] == db.LATEST_VERSION
    assert "money_events" in report["tables"]
    with pytest.raises(FileExistsError):
        db.backup_db(backup, source=source)
    with pytest.raises(ValueError):
        db.backup_db(source, source=source)
    result = db.restore_db(backup, dest=restored)
    assert result["version"] == db.LATEST_VERSION and result["integrity"] == "ok"
    conn = db.connect(restored)
    assert conn.execute("SELECT username FROM owners").fetchone()[0] == "tester"
    # Sessions captured in a backup never resurrect on restore.
    assert conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM money_profile").fetchone()[0] == 1
    conn.close()
    with pytest.raises(FileExistsError):
        db.restore_db(backup, dest=restored)


def test_restore_refuses_corrupt_and_newer_schema(tmp_path):
    garbage = tmp_path/"garbage.db"
    garbage.write_bytes(b"not a database at all")
    assert db.verify_db(garbage)["integrity"] != "ok"
    with pytest.raises(RuntimeError):
        db.restore_db(garbage, dest=tmp_path/"out.db")
    assert not (tmp_path/"out.db").exists()

    newer = tmp_path/"newer.db"
    seed(newer)
    conn = db.connect(newer)
    conn.execute("INSERT INTO schema_migrations VALUES(999,'future',0)")
    conn.commit(); conn.close()
    with pytest.raises(RuntimeError, match="newer"):
        db.init_db(newer)
    with pytest.raises(RuntimeError, match="newer"):
        db.restore_db(newer, dest=tmp_path/"out2.db")


def test_legacy_database_is_adopted_not_crashed(tmp_path):
    legacy = tmp_path/"legacy.db"
    conn = sqlite3.connect(legacy)
    conn.executescript("""
        CREATE TABLE cache(cache_key TEXT PRIMARY KEY, payload TEXT NOT NULL,
            created_at REAL NOT NULL, expires_at REAL NOT NULL);
        CREATE TABLE watchlist(device_id TEXT NOT NULL DEFAULT 'local', symbol TEXT NOT NULL,
            market TEXT NOT NULL DEFAULT 'US', added_at REAL NOT NULL,
            PRIMARY KEY(device_id, symbol, market));
        INSERT INTO watchlist VALUES('dev1','RY','CA',0);
    """)
    conn.commit(); conn.close()
    assert db.init_db(legacy) == db.LATEST_VERSION
    conn = db.connect(legacy)
    assert conn.execute("SELECT symbol FROM watchlist WHERE device_id='dev1'").fetchone()[0] == "RY"
    assert {"owners", "sessions", "money_events", "money_profile", "money_lots"} <= db._tables(conn)
    conn.close()
    # A verified pre-migration backup was left beside it for rollback.
    backup = tmp_path/f"legacy.db.pre-v{db.LATEST_VERSION}.bak"
    assert backup.exists() and db.verify_db(backup)["integrity"] == "ok"
    # Restoring that backup (the rollback path) also migrates cleanly.
    assert db.restore_db(backup, dest=tmp_path/"rolled.db")["version"] == db.LATEST_VERSION


def test_snapshot_money_tables_adopted_at_v7(tmp_path):
    path = tmp_path/"snapshot.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY, name TEXT, applied_at REAL)")
    for number, name, sql in db.MIGRATIONS:
        if number <= 6:
            conn.executescript(sql)
            conn.execute("INSERT INTO schema_migrations VALUES(?,?,0)", (number, name))
    # Snapshot-era init_money() created these without a version record.
    conn.executescript("""
        CREATE TABLE money_profile(owner TEXT NOT NULL, kind TEXT NOT NULL, id TEXT NOT NULL,
            payload TEXT NOT NULL, PRIMARY KEY(owner,kind,id));
        CREATE TABLE money_events(owner TEXT NOT NULL, id TEXT NOT NULL, payload TEXT NOT NULL,
            recorded REAL NOT NULL, PRIMARY KEY(owner,id));
        CREATE TABLE money_lots(owner TEXT NOT NULL, id TEXT NOT NULL,
            position_id INTEGER NOT NULL UNIQUE, PRIMARY KEY(owner,id));
        INSERT INTO money_profile VALUES('o_test','profile','default','{}');
    """)
    conn.commit(); conn.close()
    assert db.init_db(path) == db.LATEST_VERSION
    conn = db.connect(path)
    assert conn.execute("SELECT COUNT(*) FROM money_profile").fetchone()[0] == 1
    conn.close()


def test_failed_migration_rolls_back_atomically(tmp_path, monkeypatch):
    path = tmp_path/"atomic.db"
    seed(path)
    monkeypatch.setattr(db, "MIGRATIONS", db.MIGRATIONS + [
        (db.LATEST_VERSION + 1, "broken", "CREATE TABLE should_not_exist(a); INSERT INTO nope VALUES(1);")])
    with pytest.raises(sqlite3.OperationalError):
        db.init_db(path)
    conn = db.connect(path)
    assert db._recorded_version(conn) == db.LATEST_VERSION
    assert "should_not_exist" not in db._tables(conn)
    conn.close()


def test_concurrent_init_and_restart_recovery(tmp_path, monkeypatch):
    path = tmp_path/"restart.db"
    with ThreadPoolExecutor(4) as pool:
        assert list(pool.map(lambda _: db.init_db(path), range(4))) == [db.LATEST_VERSION] * 4
    monkeypatch.setattr(db, "DB_PATH", path)
    with db.db_session() as conn:
        assert conn.execute("PRAGMA synchronous").fetchone()[0] == 2  # FULL
        conn.execute("INSERT INTO watchlist VALUES('o_test','SHOP','CA',0)")
    # Simulated restart: fresh init is a no-op and committed data survives.
    assert db.init_db() == db.LATEST_VERSION
    with db.db_session() as conn:
        assert conn.execute("SELECT symbol FROM watchlist").fetchone()[0] == "SHOP"


V8_TABLES = {"monitor_profiles", "monitor_devices", "monitor_states", "monitor_events",
             "monitor_outbox", "monitor_jobs", "setups", "setup_events", "paper_results"}
V8_INDEXES = {"monitor_inbox", "monitor_pending", "tracked", "setup_journal", "pending_paper"}


def _unversioned_v8_tables(conn):
    """Recreate the pre-v8 state: init_monitor/init_setups/paper.init DDL
    (identical to migration 8) plus live rows, with no version record."""
    conn.executescript(dict((n, sql) for n, _, sql in db.MIGRATIONS)[8])
    conn.execute("INSERT INTO monitor_profiles VALUES('o_test','{}','{}')")
    conn.execute("INSERT INTO monitor_events VALUES('e1','o_test','risk','body','RY','CA','t','on',1,2,NULL)")
    conn.execute("INSERT INTO monitor_jobs VALUES('slot1',NULL,NULL,1)")
    conn.execute("INSERT INTO setups VALUES(1,'o_test','CA:RY',1,'Confirmed',1,9999999999,100,'{}')")
    conn.execute("INSERT INTO setup_events VALUES(1,'o_test',1,'Confirmed',1,'note','RY','CA','{}')")
    conn.execute("INSERT INTO paper_results VALUES('o_test',1,'CA:RY','{}',NULL)")


def _assert_v8_rows(conn):
    assert conn.execute("SELECT COUNT(*) FROM monitor_profiles WHERE owner='o_test'").fetchone()[0] == 1
    assert conn.execute("SELECT body FROM monitor_events WHERE id='e1'").fetchone()[0] == "body"
    assert conn.execute("SELECT COUNT(*) FROM monitor_jobs").fetchone()[0] == 1
    assert conn.execute("SELECT reserve_cents FROM setups WHERE id=1").fetchone()[0] == 100
    assert conn.execute("SELECT note FROM setup_events WHERE id=1").fetchone()[0] == "note"
    assert conn.execute("SELECT COUNT(*) FROM paper_results WHERE owner='o_test'").fetchone()[0] == 1


def test_fresh_database_gets_versioned_v8_schema(tmp_path):
    path = tmp_path/"fresh.db"
    assert db.init_db(path) == db.LATEST_VERSION == 9
    conn = db.connect(path)
    assert V8_TABLES <= db._tables(conn)
    indexes = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    assert V8_INDEXES <= indexes
    conn.close()


def test_v7_database_with_unversioned_tables_adopts_at_v8(tmp_path):
    path = tmp_path/"v7.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY, name TEXT, applied_at REAL)")
    for number, name, sql in db.MIGRATIONS:
        if number <= 7:
            conn.executescript(sql)
            conn.execute("INSERT INTO schema_migrations VALUES(?,?,0)", (number, name))
    _unversioned_v8_tables(conn)
    conn.commit(); conn.close()
    assert db.init_db(path) == 9
    # Verified pre-migration backup left beside it for rollback.
    backup = tmp_path/"v7.db.pre-v9.bak"
    assert backup.exists() and db.verify_db(backup)["integrity"] == "ok"
    conn = db.connect(path)
    _assert_v8_rows(conn)
    conn.close()
    # Idempotent rerun: no duplicate version record, rows untouched.
    assert db.init_db(path) == 9
    conn = db.connect(path)
    assert conn.execute("SELECT COUNT(*) FROM schema_migrations WHERE version=8").fetchone()[0] == 1
    _assert_v8_rows(conn)
    conn.close()


def test_pre_migration_database_with_unversioned_tables_adopts(tmp_path):
    path = tmp_path/"ancient.db"
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE watchlist(device_id TEXT NOT NULL DEFAULT 'local', symbol TEXT NOT NULL,
            market TEXT NOT NULL DEFAULT 'US', added_at REAL NOT NULL,
            PRIMARY KEY(device_id, symbol, market));
        INSERT INTO watchlist VALUES('dev1','RY','CA',0);
    """)
    _unversioned_v8_tables(conn)
    conn.commit(); conn.close()
    assert db.init_db(path) == db.LATEST_VERSION
    conn = db.connect(path)
    assert conn.execute("SELECT symbol FROM watchlist WHERE device_id='dev1'").fetchone()[0] == "RY"
    _assert_v8_rows(conn)
    conn.close()
    assert db.init_db(path) == db.LATEST_VERSION  # rerun is a no-op


def test_partial_unversioned_tables_completed_at_v8(tmp_path):
    path = tmp_path/"partial.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY, name TEXT, applied_at REAL)")
    for number, name, sql in db.MIGRATIONS:
        if number <= 7:
            conn.executescript(sql)
            conn.execute("INSERT INTO schema_migrations VALUES(?,?,0)", (number, name))
    conn.executescript("""
        CREATE TABLE setups (id INTEGER PRIMARY KEY, owner TEXT NOT NULL, listing_id TEXT NOT NULL,
            revision INTEGER NOT NULL, state TEXT NOT NULL, active INTEGER NOT NULL,
            expires_at REAL NOT NULL, reserve_cents INTEGER NOT NULL CHECK(reserve_cents>=0),
            payload TEXT NOT NULL, UNIQUE(owner,listing_id,revision));
        INSERT INTO setups VALUES(1,'o_test','CA:RY',1,'Confirmed',1,9999999999,100,'{}');
    """)
    conn.commit(); conn.close()
    assert db.init_db(path) == 9
    conn = db.connect(path)
    assert V8_TABLES <= db._tables(conn)
    assert conn.execute("SELECT reserve_cents FROM setups WHERE id=1").fetchone()[0] == 100
    conn.close()
