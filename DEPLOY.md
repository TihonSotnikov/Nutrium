# Deploy and recover Nutrium

This runbook documents deployment and recovery. The [operation semantics](#operation-semantics) apply to all persistent Nutrium instances, including the closed pilot. Historical procedures and approvals do not authorize new operations.

## Operation semantics

An ordinary deployment updates an existing instance. Preserve its database, user state (including unfinished work), configuration, credentials, deletion safeguards and unrelated infrastructure. Apply required migrations and configuration changes within the authorized task. Verify the intended release and preservation of existing state.

Provisioning creates a new, independent instance. A clean database is appropriate for a new instance or an isolated disposable test environment, not for replacing an existing pilot database.

An application rollback returns to a compatible previous application version while preserving current data and writes made since deployment. Check schema, stored data, queued work and client compatibility. If rollback cannot preserve state, prefer a forward fix where feasible.

Recovery restores service or data after failure. Recovery that may discard current data requires explicit owner approval of its scope before execution. Apply the current deletion journal and recovery safeguards before resuming service so that previously deleted data does not become accessible again.

A destructive reset deliberately removes data or persistent resources. Require current, explicit owner approval of the identified target, deletion scope, recoverable copies and recovery consequences. Previous reset approvals do not carry forward. Disposable, isolated test environments can be recreated freely.


## Runtime configuration

Use distinct databases, allowlists and bot tokens for synthetic and real environments.
A synthetic deployment uses `SYNTHETIC=true`, `TEST_TELEGRAM_TOKEN`, and disabled
Polza and catalogue integrations. The closed real deployment uses `SYNTHETIC=false`,
`PILOT=true`, `BETA_TOOLS=true`, the intended `TELEGRAM_TOKEN` and a trusted
`ALLOWLIST`. Keep network, administrative and other host overrides private. The
allowlist controls admission. Every participant uses the same nutrition policy and
ordinary limits.

Real mode requires the persistent writable deletion journal and its stable,
high-entropy `DELETION_SECRET`. Set `NUTRIUM_LEDGER_DIR=/var/lib/nutrium/deletions` for
the single-server pilot. Compose exposes it at `/ledger`. Initialize
`deletions.jsonl` for a new installation with mode 0600 and keep the directory at
0700, owned by UID 10001. Preserve the journal and HMAC secret across releases and
recovery. It records pseudonymous account keys, timestamps and operation types.
Do not prune it while any backup it covers remains restorable. Startup and health
checks require the file to be present and accessible. A failed write prevents the
requested deletion and is visible in service logs.

When enabling model features, use an authorized Polza key and the configured voice
model. Set `POLZA_HISTORY_VERIFIED=true` after confirming that optional
request/response history is disabled for that key. On rotation, check the relevant
[API key settings](https://polza.ai/dashboard/api-keys) again. Polza's dashboard
setting, Nutrium technical diagnostics and downstream model-provider handling are
separate. [Polza retention and routing](https://polza.ai/security)

### Mini App recognition providers

The existing Polza key is sufficient for backwards-compatible operation. Optional
`NODUL_KEY` and `ROUTERAI_KEY` add two OpenAI-compatible routes for **Mini App food
recognition**, without changing the model prompt, schema, output budgets or user
quota. Transcription and the older bot-only recognition/profile flows still use
Polza. Model IDs: `openai/gpt-6-luna` (Polza/RouterAI), and
`global-1/openai/gpt-6-luna` (Nodul, explicitly requesting `provider.zdr=true`).

Keep keys only in the private environment file; never paste them into logs, Git,
or shell command arguments. Set the new route weights to zero while preparing
credentials. Before setting `NODUL_HISTORY_VERIFIED=true` or
`ROUTERAI_HISTORY_VERIFIED=true`, review the providers' history settings,
downstream processors, permitted data use and the project's privacy/consent
requirements. These flags are operator attestations, not automatic verification.
Do not enable a route for real user traffic until compatibility and data handling
have been verified. See [Nodul ZDR](https://router.nodul.ru/docs/ru/zero-data-retention)
and [RouterAI privacy terms](https://routerai.ru/terms/privacy).

`POLZA_RECOGNITION_WEIGHT`, `NODUL_RECOGNITION_WEIGHT` and
`ROUTERAI_RECOGNITION_WEIGHT` default to 1. Set a route to 0 to disable it.
Three equally weighted healthy routes receive approximately equal shares of primary
calls, not an exact round-robin count. Optional `ADDITIONAL_RECOGNITION_ROUTES`
accepts a private JSON array of named HTTPS endpoints and their credentials, model,
weight, history verification, reported cost unit, optional ZDR flag and tariff.

Each recognition/refinement call draws a weighted random order without replacement.
A job preserves the existing two extra retry slots shared across recognition and
catalogue refinement; each provider attempt reserves its own existing daily API
budget slot. If multiple routes are configured, retries proceed to another eligible
route without same-route backoff. A single configured route retains the original
5/20 second retry delays. HTTP timeouts remain unchanged. After two consecutive
route failures, a worker-local, thread-safe circuit opens for 60 seconds; one
trial on subsequent user demand can close it or double the interval, capped at
900 seconds. All routes unavailable means a retryable draft failure rather than
extra calls to blocked routes. Health state resets on worker restart; there are
no unattended paid health-check requests.

Each attempt is persisted in the existing model_costs table, including the selected
gateway, attempt role, phase, requested and (if returned) actual model, upstream
provider, generation/request identifiers, outcome, duration, HTTP status, and
available token counts. Reported costs use Polza's usage.cost_rub,
[RouterAI's usage.cost in rubles](https://routerai.ru/pages/gpt-6-luna-sol-astra-routerai),
or [Nodul's usage.cost in PnP](https://router.nodul.ru/docs/ru/api/chat-completions)
converted at the nominal 100 RUB/PnP rate. The original amount and unit are retained.
This does not infer funding fees or taxes. A failed or truncated response may still
have a reported charge. Missing charges are unknown, not zero. Optional
`POLZA_TARIFF`, `NODUL_TARIFF`, `ROUTERAI_TARIFF` JSON price snapshots
(input/output/optional cached RUB per million tokens) generate separate estimates,
never replace actual cost. No provider payloads or credentials are persisted in
cost records. The existing 90-day retention remains unchanged.

`python -m nutrium.ops metrics` now includes `recognition_providers_7d`, separated
by gateway and primary/fallback/legacy attempt, with result counts, HTTP errors,
known costs, unknown/estimated-only charges, tokens and latency percentiles.
Use raw attempt records for later comparison; historical Polza records are not
retroactively given a primary/fallback label.

Before enabling a new route, run explicitly authorized synthetic text, image,
label, multi-food and correction fixtures through the real Mini App prompt and
validate the resulting foods, not just HTTP success. Do not send tester diary data
to an unverified route. Release the recognition change separately from pending UI
changes if an emergency deployment is needed; preserve the database, allowlist,
secrets and deletion journal.


### Pilot administration and diagnostics

Configure `ADMIN_IDS` as a comma-separated list of trusted Telegram IDs already in
`ALLOWLIST`. Pilot participants can submit feedback. Administrators can view and export
shared pilot feedback, view usage and change limits. `/admin` shows participant and food-entry
totals and seven days of provider attempts and reported costs in rubles. Unpriced attempts are counted
separately. The administrator can change the three limits immediately or enter `сбросить` to
restore the environment default. The limits are global settings for the pilot. `BETA_TOOLS=false`
disables pilot feedback, privileged operations, and database limit overrides.

The operator command also reports queue health and provider outcomes.

```sh
docker compose exec -T worker python -m nutrium.ops metrics
```

The current defaults are `FOOD_QUOTA=12` model-assisted tasks per `FOOD_QUOTA_HOURS=6`
rolling hours, and `PROVIDER_CALLS_PER_ACCOUNT=120` and `PROVIDER_CALLS_GLOBAL=1200`
per rolling 24 hours. The provider caps count attempts, including onboarding, retries and
attempts with unknown outcomes or prices. Both windows are independent of the diary clock.
The provider caps are operational pilot guardrails, not a financial spending ceiling; revisit
them using measured attempt rates and billed costs before adding more participants.
See the [approved quota and tester access](docs/miniapp-ux.md#existing-behavior-and-historical-evidence).

Mini App feedback offers a previewable diagnostic snapshot with an explicit opt-out.
Its bounded schema contains release and renderer, screen/overlay, supported Telegram
and viewport geometry, selected non-sensitive preferences, and at most 20 recent
allowlisted technical events (15 minutes). Device details are limited to Telegram's
[documented Android user-agent suffix](https://core.telegram.org/bots/webapps#additional-data-in-user-agent)
when available. No raw user agent, diary content, credentials, or request/provider
bodies are included. User-selected screenshots are separate. Admin report copying
includes the text and diagnostic context. Feedback retention is 30 days; legacy bot
diagnostics remain compatible. Historical integration evidence is retained privately.

### Legal links and launch preparation

The welcome presents one legal link opening the in-chat terms and privacy screen. That screen
explains the data Nutrium stores and the data it sends to enabled providers. It lists the
configured legal documents when published. The pilot text explains that proceeding to the
questionnaire does not record consent while those documents are unpublished.

Before commercial launch, publish the reviewed documents, review processing and provider
handling, and set `LEGAL_DOCUMENT_VERSION` to an immutable version for the reviewed documents
and `DATA_PROCESSING_REVIEW` to the actual review reference. When the published configuration
is active, the welcome explains that `Начать` records acceptance. The button records the
timestamp, legal version and document links. Replace the version whenever the documents change.
Existing pilot accounts have no historical acceptance and require a separate transition before
public launch. Set the production catalogue identification and actual support address.

Independent recovery storage and complete-server-loss recovery are deferred.
`INDEPENDENT_RECOVERY_LOCATION` is reserved for a future independently verified destination
and stays empty for this pilot. `Settings.commercial_launch_gaps()` reports configuration gaps
separately. Real startup remains restricted to the allowlisted deployment.

### Current pilot entitlement

Allowlisted pilot participants receive free access after onboarding while they remain
allowlisted. Their recognition slots, model routes and core behavior use the same policy
as ordinary users. `PILOT_PAID_UNTIL` is a legacy setting and is not required for pilot
access. Removing a tester from the allowlist revokes pilot access. Ordinary payment and
trial entitlement logic remains separate. See the [closed-testing requirements](docs/miniapp-ux.md#closed-testing-and-deployment).


### Test history (Round 05)

The approved pilot welcome promises a year of free access starting when the ordinary
version opens to participants. The commercial entitlement mechanism is deferred;
pilot access remains governed by the existing allowlist.

The former opt-in test history action and its service configuration have been removed.
A newly provisioned test instance starts with an empty application database. Synthetic
history helpers are restricted to disposable automated-test databases and are not
included in the application image. Do not configure a fixture override.

## Local Telegram testing

Copy [`.env.example`](.env.example) to `.env`, set a local `POSTGRES_PASSWORD`,
populate `ALLOWLIST` with tester IDs, and configure a dedicated
`TEST_TELEGRAM_TOKEN`. Use a separate Compose project and database volume.

```sh
docker compose -p nutrium-local -f compose.yaml -f ops/compose.local.yaml up -d --build --wait bot worker
```

The override binds PostgreSQL to localhost port 5432 and mounts the local Python
source, migrations and Alembic config read-only. Compose migrates before starting
the bot and worker. On macOS, `ops/run-local.command` uses Colima for PostgreSQL and
runs both Python processes on the host so Telegram traffic follows the host's VPN
route. It requires dependencies installed with `uv sync --locked` and writes
`logs/local.log`.

For release rehearsals, verify the Compose project, database volume, bot identity
with `getMe`, webhook state and other pollers. Validate the candidate's effective
`Settings().check_deployment()`, migration and backup restore in isolation.
A fresh database starts with empty accounts, entries and jobs. Check both service
health checks and restart counts. Exercise Polza text, photo, label and voice and
catalogue lookup in a separate allowlisted real-mode test deployment with its own
bot and database. [Telegram verification](docs/telegram.md#verification)

## Release workflow

Release only at the owner's direction; ordinary development and source publication do not trigger deployment or a version bump. Each successful update of the running product, including a Mini App-only change, corresponds to exactly one GitHub Release, and each GitHub Release corresponds to such an update. An update request authorizes the full release workflow. Keep experimental deployments isolated from the running product. Restoring an unchanged previous release during recovery does not create a new release.

1. Select the clean integrated source on `main`, verify its successful GitHub Actions run and complete risk-appropriate additional checks. Review the changes since the previous release and assign the next product version.
2. Create the local version tag on the selected commit. Build one application image for the target architecture from that exact source, outside the resource-constrained VPS. Verify the candidate before transfer; retain its source commit, version, fingerprint and immutable image ID. Do not mix application images or apply ad hoc frontend overlays in an ordinary release.
3. Inventory the actual target, effective Compose overrides, storage and available space. Confirm a fresh usable backup and assess rollback compatibility and artifact availability, then perform the [existing-instance deployment](#existing-instance-deployment). Do not cut over if a necessary safeguard or check is missing.
4. Verify the installed image and application behavior, including the affected user journeys, preservation of existing data and [client update](#client-update-verification). If verification fails, investigate and restore service through a compatible application rollback or forward fix; do not silently restore an older database.
5. After successful deployment and verification, push only the selected version tag and publish the GitHub Release with a concise English summary of meaningful changes. Never push all local tags. Do not report a failed or unverified deployment as a successful release. Retry unchanged candidates as needed; do not reuse a version already published or exposed to users for different source.

Git tags and GitHub Releases provide release history; do not maintain a separate changelog or release database. Keep deployment-specific evidence private. Retain the previous compatible application image when space permits; verify any space or rollback limitations before cutover.

### Release versioning

The product version is the immutable `vMAJOR.MINOR.PATCH` Git tag of the release source, starting with `v0.1.0`. Major milestones require owner approval; use minor versions for new or substantially revised functionality and patch versions for corrections or polish. Package metadata is not the product version. Publish a concise English summary with each GitHub Release; never reuse a published version for different source.

For a tagged release, derive `NUTRIUM_VERSION` in the clean tagged source checkout with `python3 ops/release-id.py --version` and pass that value unchanged to the build host. Untagged development builds use `unversioned`. The build embeds this version in the frontend and application image, separately from the 64-character release fingerprint. The settings footer reflects the loaded bundle; `/release` reports the server version and fingerprint. Keep the source commit and immutable image identity distinct from both.

### Candidate preparation (non-destructive)

Require successful GitHub Actions checks for the selected source. Run any additional
checks against disposable environments, never the existing deployment. Build and
exercise the frontend using the locked package versions:

```sh
uv sync --locked
uv run --locked ruff check .
uv run --locked pytest -q
(cd webapp && npm ci && npm run check && npm run build && npm run test:browser)
```

Record the source fingerprint; it includes runtime sources, dependency locks and
the supplied `NUTRIUM_VERSION`, not secrets. For a tagged release export the
version derived above before computing the fingerprint. On the identified build host,
use the approved checkout and explicit Compose project. Set `PROJECT` to the
inventoried project name and export `MINIAPP_URL` to the approved HTTPS origin
(no trailing slash or path). The environment override does not rewrite `.env`.
Use the same explicit project/config files and environment overrides throughout.
Do not start services during candidate preparation.

```sh
export NUTRIUM_RELEASE="$(python3 ops/release-id.py)"
docker compose -p "$PROJECT" config --services
docker compose -p "$PROJECT" config --images
docker compose -p "$PROJECT" build bot worker migrate miniapp
docker image inspect "nutrium:$NUTRIUM_RELEASE" --format '{{.Id}} {{index .Config.Labels "org.opencontainers.image.revision"}}'
```

Record the built image ID and source fingerprint together. The fingerprint is
not a guarantee of byte-identical images: record the base image digests and
actual image identity as well. The Mini App listens on loopback (default port
8080); use the approved shared HTTPS reverse proxy on a dedicated origin.
Forward the entire origin, including `/api`, `/assets/` and `/health`.
Allow the application media request limit and processing timeout without
logging authorization headers, payloads or sensitive query parameters.
Do not replace unrelated proxy configuration or TLS certificates. No shared
cache for HTML/API; generated Vite asset names include content hashes.

### Client update verification

Verify a fresh launch through Telegram, including a previously issued launch link, and resuming an existing client. Compare the loaded version and, when investigating discrepancies, its diagnostic release fingerprint with `/release`. Verify the served HTML and assets, including a lazy-loaded appearance. A launch URL or healthy server alone does not identify a bundle already loaded on a phone. Preserve unfinished work and check compatibility with the preceding client during the transition; if older assets are needed, retain only the necessary preceding assets within the disk budget. Exercise a real two-build transition and rollback when changing update mechanics. Do not claim physical-device validation without observing it.


## Single-server backup and restoration

The closed pilot accepts the risk of losing test data if the entire VPS is lost. Preserve data during ordinary operations, but keep the existing lightweight local backup system; no external user-data archive or additional server is required at this stage. Reassess recovery targets, independent backups and retention before public operation or when the value of the data or commitments to users change.

The pilot stores age-encrypted compressed PostgreSQL custom dumps in
`/var/lib/nutrium/backups`, outside the database volume and application containers.
The backup host needs Docker Compose and `age`.
Provision that directory with mode 0700, owned by the backup operator (root on the
target), and keep the age recovery private key in a separate root-only directory
outside Compose mounts. Create `/var/lib/nutrium/backup.env` at mode 0600 with
`NUTRIUM_BACKUP_DIR` and the public `NUTRIUM_AGE_RECIPIENT`. Install
the [service](ops/nutrium-backup.service) and [timer](ops/nutrium-backup.timer)
with systemd. The service expects the checkout at `/opt/nutrium`. Run the service
once to verify the first archive and its permissions, then enable the timer.
It triggers daily at 03:15 UTC and catches missed runs. A successful same-day
run is reused.

For a data-preserving release, run the same backup
script with `--force` in the backup service's environment and working directory
to capture a fresh pre-cutover archive even when today's scheduled backup exists.

`ops/backup.sh` retains at most the three most recent successful archives and
100,000,000 total bytes. It reserves 256 MiB free space in addition to the bounded
temporary archive, stages only encrypted bytes, and publishes atomically.
On low space or an unsuccessful replacement it exits with a warning and keeps the
previous archives. Check `systemctl list-timers nutrium-backup.timer`,
`systemctl status nutrium-backup.service`,
`journalctl -u nutrium-backup.service` and archive timestamps. The local archives
and journal support recovery from database and container failures on this host.
Loss of the host can destroy both.

Check that scheduled backups succeed, the archives remain within the disk budget, and a fresh pre-deployment backup is usable before cutover. Verify an isolated restoration after changes to the backup/recovery mechanism or when its reliability is in doubt. Archive readability alone does not establish a successful restoration. Include deletion replay and quarantining of uncertain jobs in restoration checks. Remove obsolete release-specific copies through the applicable retention and deletion policy; do not let staging backups bypass normal limits.

Keep the source and Git history recoverable separately from the VPS. Preserve a protected copy of the active deployment configuration and recovery key outside the VPS, refreshing it when they change. For the current pilot, the owner's Mac login Keychain holds a configuration archive; [backup-config-macos.swift](ops/backup-config-macos.swift) refreshes and verifies it over SSH without writing plaintext credentials to disk or printing them. Run `swift ops/backup-config-macos.swift <verified-ssh-target>` on the Mac after a relevant configuration/key change. The generic password item is named `Nutrium recovery configuration`, with the SSH target as its account. Its value is a base64-encoded compressed tar archive protected by the Keychain. Recover it only into a private directory when needed, using `security find-generic-password -s 'Nutrium recovery configuration' -a '<verified-ssh-target>' -w | base64 -D` with its output directed to a private file or extractor, never a terminal or log. It does not contain the database or deletion journal. This is independent of the VPS, not a guarantee against simultaneous loss of both machines.

Restore only from a backup covered by the intact current journal and original HMAC
secret. Do not expose restored data when the required journal or secret is missing or its continuity is uncertain. Keep the bot, worker and Mini App stopped until restore, migration, replay and
health checks finish. Start only PostgreSQL on the restore target with an empty
Nutrium database. Decrypt to a private working file on a filesystem with sufficient
space. A successful age verification must complete before importing.

```sh
umask 077
age -d -i /var/lib/nutrium/keys/recovery.agekey -o /private/work/nutrium.dump /path/to/backup.dump.age
docker compose exec -T database pg_restore -U nutrium --exit-on-error --single-transaction -d nutrium < /private/work/nutrium.dump
docker compose run --rm migrate
docker compose run --rm --no-deps worker python -m nutrium.ops replay-deletions
docker compose run --rm --no-deps worker python -m nutrium.ops health
```

Remove the decrypted working file securely from the private working directory after
recovery. Replay removes deleted accounts and clears restored diaries using current tombstones,
then quarantines pending jobs whose delivery status may be unknown. Run the same
exercise with synthetic records before changing operational recovery settings.


## HTTPS and resource-constrained hosts

Keep actual host identities, service overrides, provider credentials and participant records outside the public repository. The Caddy configuration in `ops/nutrium-https.Caddyfile` is an example, not the live host configuration. Set the intended HTTPS origin and certificate issuer for the actual host, retain certificate state, and verify trust from an external client. Preserve unrelated services and infrastructure.

For small hosts, build and test on a separate machine for the target architecture. Record the image identity, measure available space, stream the image rather than storing a second archive on the VPS, and clean only verified obsolete Nutrium artifacts. Preserve effective private Compose overrides, credentials and persistent storage.

## Operational monitoring

Use the password-gated admin panel's «Состояние» section for on-demand operational observations and an independent external HTTPS `/health` monitor (e.g. UptimeRobot free tier) with owner mobile/email alerts. Verify alert delivery during setup. Neither container health nor external HTTP availability proves that every user journey works. Diagnose incidents using the affected behavior, actual release, health, bounded logs, queue state and relevant user-provided diagnostic evidence; do not expose credentials or diary contents. No paid probes or historical infrastructure metrics are required for the pilot.

On the next authorized deployment, install `ops/status-snapshot.py` and the `nutrium-status.service` and `.timer` units from the selected source. Verify the unit's working directory, Compose project/configuration and backup directory match the actual deployment. Create `/var/lib/nutrium/status` as root-owned, mode 0755, and add this read-only directory mount to the existing private Compose override for `miniapp` (preserve its existing mounts):

```yaml
services:
  miniapp:
    volumes:
      - /var/lib/nutrium/status:/run/nutrium-status:ro
```

Reload systemd, run the status service once, enable the timer, and verify that the admin panel receives a fresh snapshot. The host collector publishes only service health states, available memory/disk and the latest local archive timestamp once per minute. Snapshots older than three minutes or unavailable observations are not presented as healthy. The web process has no Docker socket, host command execution or backup/key access. Use bounded container logs (Compose `local`, 5 MB × 2 files per container); ensure the effective private override preserves the limits. The external monitor requires a separate owner account and is not provisioned by deploying Nutrium.

## Existing-instance deployment

The current pilot uses a persistent private Compose override and a pinned application image. Check the actual target and effective configuration before every operation; use the same explicit project/configuration selection throughout. Transfer the verified image without rebuilding on the VPS. Preserve the private override and change only authorized settings, including the image pins for bot, worker, Mini App and migration service. Confirm the effective configuration selects the candidate image for all four services before cutover. Preserve the database, deletion safeguards and unrelated infrastructure. Quiesce application services as required by the migration, apply migrations, then start the intended services using the prepared image without an implicit rebuild. Verify actual container image IDs, schema, health, restart counts, public HTTPS assets, server release identity and affected user journeys. Confirm existing state remains intact. Historical reset approvals do not authorize an update to delete data.
