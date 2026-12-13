# Nutrium · Design A

Design A treats the diary as a printed food ledger. Onest typesets the
large energy readout and tabular values. Warm paper, ink outlines and hard
shadows give panels and controls a physical edge. Lime identifies primary
actions and the calorie gauge. Mint, peach and ochre consistently identify
protein, fat and carbohydrates. Violet identifies weight. The reference
contributed the outlined, offset-shadow vocabulary. Nutrium uses its own
wordmark, icon paths, palette and screen composition. [Visual reference](https://nsusosed.ru/)

The entry is registered by the shared appearance host. The renderer uses the
existing runtime for navigation, diary mutations, recognition, reports,
settings, notifications and recovery. The diary and settings are composed
locally alongside the chart, camera, inputs and sheets. Onest is bundled as
[Cyrillic and Latin webfont files](assets) with its [SIL OFL license](assets/Onest-OFL.txt).
The running UI loads those fonts from the app build.

## Polish and interaction

- The primary control sinks into its shadow on press and remains pressed
  while the capture request is pending. The diary pairs relative labels with
  the calendar date and keeps the return-to-today control in the date strip.
- The capture toolbar keeps photo, voice and recognition in fixed positions
  as text is entered. Voice recording retains the sheet geometry and announces
  status. The compact library pairs search with creation, shows empty and
  filtered states, and puts the editable portion shortcut on each receipt row.
- Day swipes and native Back use shared gesture arbitration and cached previews.
  The A motion profile controls navigation, release, cancellation and dismissal.
- Capture, weight and confirmation sheets enter with a short eased lift and
  opaque paper surfaces. The capture backdrop fades independently of the
  sheet. Its header stays reachable while scrolling the library. Stacked
  dialogs scope the feedback control and tab stops to the top surface and
  restore focus on close.
- Metrics animate with transform-based meter fills. Statistics preserve
  shared historical scales, targets, missing observations, confirmed zero
  and excluded days. Selecting a slot updates the summary panel and guide
  without adding a floating callout over nearby controls. Touch and mouse
  inspection are joined by arrow-key inspection, with Home and End jumping
  to the history bounds.
- Reduced motion removes transitions and the live waveform movement.

## Verification

The audit ran on macOS arm64 with Node 26.14.0, Playwright Chromium and signed
Telegram fixtures. Each browser suite launched its own disposable SQLite
database. Run the browser commands from `webapp` after `npm run build:test`.
The development and test override is `?renderer=A`.

| Command | Result |
| --- | --- |
| `npm run check` | 0 errors, 0 warnings |
| `npm run build` and `npm run build:test -- --outDir /tmp/nutrium-a-release-dist` | Passed |
| `NUTRIUM_BROWSER_PORT=18754 npx playwright test --output=/tmp/nutrium-a-neutral` | 28 passed, including the 3 renderer contract cases |
| `NUTRIUM_BROWSER_DIST=/tmp/nutrium-a-release-dist NUTRIUM_TEST_RENDERER=A NUTRIUM_BROWSER_PORT=18755 npx playwright test renderer-contract.spec.ts --grep 'shared functional smoke' --output=/tmp/nutrium-a-smoke` | 1 passed |
| `NUTRIUM_BROWSER_DIST=/tmp/nutrium-a-release-dist NUTRIUM_DESIGN_VIDEO=1 NUTRIUM_BROWSER_PORT=18741 npx playwright test -c src/presentations/A/tests/playwright.config.mts --output=/tmp/nutrium-a-release` | 6 passed |
| `uv run --offline --locked ruff check .` | Passed from the repository root |
| `NUTRIUM_TEST_POSTGRES=<disposable postgresql+psycopg URL> uv run --offline --locked pytest -q --tb=short` | PostgreSQL 17.12. 325 passed, 1 skipped because FFmpeg and ffprobe were unavailable. |

The A suite checks 320, 375, 390 and 430 px phone widths plus landscape and
tablet viewports, and exercises selected narrow routes with 125% root text
size. It covers actual fixture writes for food and weight, capture and
portion editing, fake camera capture, chart inspection, reports, onboarding
and access variants, privacy, destructive confirmations and feedback. It
checks keyboard and held-touch chart inspection, period changes, microphone
cancellation, no-results search, invalid portions and capture scroll and
draft continuity. It also checks focus, cancellation, swipe reversal, edge Back,
reduced motion, native chrome color calls and A–neutral–A styling isolation.
The neutral browser suite covers additional shared workflows such as
recognition reconnect, survey recovery, schedule editing and signed deep links.

The primary screens (historical record retained privately) and interaction states (historical record retained privately)
show the rendered app using synthetic accounts. The browser recording (historical record retained privately)
shows a reversed diary swipe, an adjacent-day commit and cached return, edge
Back, a discard confirmation and drag dismissal. Reviewing its individual
frames confirmed the shared exposure of blank paper during the first uncached
day swipe.

## Integration status

The worktree used macOS arm64, Chromium through Playwright and synthetic media.
Physical Telegram iOS and Android inputs, keyboard and safe-area behavior,
camera and microphone permissions, screen-reader behavior and low-end
WebView motion performance still need device acceptance. Live provider and
delivery were outside the local fixture. No deployment or live data changes
were made.

The branch uses the existing development override and shared host. Public
appearance naming, selection, the polished switch transition and A/B/C/D
integration belong to the integration phase. The outstanding food-deletion
metadata, uncached swipe, native Back precedence and draggable feedback
capability are tracked in SHARED-REQUESTS.md (historical record retained privately).
