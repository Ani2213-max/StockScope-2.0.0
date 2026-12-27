# OMEGA operations: env, backup, migration, rollback

## Environment (server-side only; never commit values)
| Var | Purpose |
|---|---|
| `OMEGA_ENV` | `development` / `test` / `production` |
| `OMEGA_API_TOKEN` | Bearer token; **required in production** (fail-closed, ≥24 chars advised) |
| `OMEGA_SEC_USER_AGENT` | Declared SEC fair-access UA with a real contact, e.g. `StockScope-Omega research (contact: you@example.com)` |
| `OMEGA_CACHE_PATH` | Optional disk TTL-cache JSON (restart survival) |
| `OMEGA_ALERTS_PATH` | Optional alert-engine state JSON |
| `OMEGA_RATE_LIMIT_PER_MIN` | API per-IP limit (default 120) |

`validate_env()` checks these without echoing secret values.
No provider API keys are required: all OMEGA providers are free/no-key.

## Backup
State is small and file-based; back up together, atomically:
```bash
tar czf stockscope-omega-backup-$(date +%F).tgz \
  data/stockscope.db "$OMEGA_CACHE_PATH" "$OMEGA_ALERTS_PATH" 2>/dev/null
```
SQLite: prefer `sqlite3 data/stockscope.db ".backup backup.db"` while running.
Cache/alert JSON writes are tmp-file + rename (no torn writes).

## Migration
OMEGA adds **no database schema** (existing Daily Intelligence DB untouched)
and no new dependencies (stdlib + existing FastAPI). Deploy = copy
`app/omega/`, the `main.py` router include, tests, scripts, docs.
Existing endpoints/behaviour are unchanged; OMEGA import failure is caught
and logged, existing API still boots.

## Rollback
Remove the `omega_router` include block in `app/main.py` (or delete
`app/omega/`) and restart. No data migration to undo; cache/alert JSON
files can be deleted safely (cold start). The live GitHub branch and
Safari app are untouched by this backend copy.

## Hosting honesty
Nothing is hosted. Scheduler (`alerts.ScheduleSpec`) computes Toronto
market-hours due runs; a host/cron must invoke `run_due()`. No email,
push, or closed-app updates are claimed. Free/no-card constraint stands:
any host/spend/signup needs Ani's explicit approval first.
