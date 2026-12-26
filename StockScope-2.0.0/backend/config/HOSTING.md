# Hosting the StockScope monitor — free-first options and approvals

## Plain truth first

- **No hosted URL exists yet.** The FastAPI hosted app is not running
  anywhere. The GitHub Pages local edition is the only live surface.
- **Closed-app alerts are NOT working.** They cannot work until (1) a
  hosted scheduler is deployed, (2) web-push is wired with VAPID keys and
  a subscription store, and (3) Ani taps "enable notifications" on his
  iPhone and actually receives the test notification. Until all three,
  the app checks when opened and alerts wait in the inbox. Nothing in
  the UI may claim otherwise (`app.monitor_policy.alert_readiness()` is the only
  sanctioned wording).
- Ani deleted his Fly.io account. Fly is not an option and must not be
  re-pitched. Free / no-card is the standing rule.

## What hosting actually has to do

1. Run the monitor job on a Toronto schedule (price scan + event
   discovery, separately; see `config/` templates).
2. Store state durably: inbox items, dedupe keys, push subscriptions,
   run/coverage records (bounded by `app.monitor_policy.StorageBounds`).
3. Serve the app + API (`/api/today`, `/api/monitor/inbox`) over HTTPS —
   web push requires a secure context and, on iOS, the app installed to
   the Home Screen.
4. Send web push with VAPID keys kept in the host's secret store.

A scheduler alone (e.g. GitHub Actions) covers only item 1. Items 2–4
need a host with a database or an equivalent store.

## Free-first options (verify current terms before choosing; free tiers change)

| Option | Covers | Cost / card | Caveats |
| --- | --- | --- | --- |
| **GitHub Actions schedule** (`config/github-actions-schedule.example.yml`) | Scheduler only | Free within included minutes; no card | UTC cron, runs can be delayed; pauses after 60 days of repo inactivity (public repos); needs somewhere to write state the app can read |
| **GitHub Pages** (current) | Static local edition only | Free; no card | No server, no scheduler, no push. Checks when opened — the honest current state |
| **A free-tier PaaS / serverless host** (evaluate at decision time) | App + API + maybe cron | Must be genuinely free with no card, or Ani approves explicitly | Free tiers often sleep, cap hours, or later require a card; check data egress and whether cron is included before committing |
| **Ani's own laptop** (systemd/cron templates adapted, or Task Scheduler) | Scheduler + app while laptop is on | Free; no card | Alerts only while the laptop is awake and online; not a phone-reliable host. Useful for testing the pipeline end-to-end before any signup |
| **Small VPS** | Everything | Paid — NOT free-first | Only if Ani explicitly approves a monthly cost after seeing the free options fail |

Recommendation order: (1) keep Pages local edition as the daily driver;
(2) prove the monitor + push pipeline on the laptop or Actions writing
to a store; (3) only then pick a free host for app+API+push, with terms
verified that week. Do not sign Ani up for anything, and never put a
card on file, without his explicit approval of that specific service.

## Exact approvals needed from Ani (each separate)

1. **Host choice** — which option above, after seeing its real limits
   and whether a card is required.
2. **Account creation** on that host (Ani creates it; credentials never
   pass through chat or the repo).
3. **Deploy** — publishing the app/monitor to that host (creates the
   first hosted URL; until then none exists).
4. **Scheduler enable** — turning on the cron/timer/Actions schedule.
5. **Push enable on device** — Ani taps enable-notifications on his
   iPhone, grants permission, and confirms the test notification
   arrived. Only then may copy say closed-app alerts work.
6. **Any spend** — if a chosen option ever bills, separate explicit
   approval with the amount. Default answer is the free route.

## Setup steps once approved

1. Create the host account (Ani) and a project/app for StockScope.
2. Set secrets in the host's secret store: VAPID key pair (generate
   fresh; private key never in git), database URL, any data-source keys.
3. Deploy the FastAPI app; confirm HTTPS URL loads on the iPhone.
4. Run DB migrations; confirm inbox/dedupe/subscription tables exist.
5. Install the scheduler from `config/` (systemd timer preferred where
   available — Toronto timezone native; Actions/cron templates include
   the in-job Toronto guard requirement).
6. Verify scheduler health endpoint shows runs succeeding; deliberately
   check `app.monitor_policy.scheduler_health()` reports a paused scheduler as
   down, not silent.
7. On the iPhone: install to Home Screen, tap enable notifications
   (permission prompt only behind that tap), receive the test
   notification, confirm inbox fallback shows the same item.
8. Only now flip `hosted_scheduler_deployed=True` in
   `app.monitor_policy.alert_readiness()` and update UI copy.
9. Keep the Pages local edition published in parity
   (`app.local_edition.check_parity`) as the no-host fallback.

## Rollback

Disable the scheduler first (stops all sends), then the deployment.
The local Pages edition keeps working throughout; pins/plans move via
export/import (`app.local_edition.preview_import` → `apply_import`).
