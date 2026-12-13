# Nutrium · Design C

Design C follows classic iOS 16–18. Large titles, inset lists, and opaque sheets establish the hierarchy. Cobalt anchors daily energy and the primary action. Violet, amber, and teal identify protein, fat, and carbohydrates across the diary, review, charts, and reports.

The audit introduced a calibrated energy dial, gave diary and saved-meal names more space, and aligned portions and calorie values. Capture now has a fixed-in-place title and a dedicated drag grip inside its scroll surface. Feedback appears above the camera and returns keyboard focus to the previous control when dismissed. The camera keeps its preview and shutter visible side by side in landscape. Chart periods spell out their names, and keyboard inspection can move into observations beyond the visible window. The Russian UI uses the shared runtime, scientific caveats, and underlying actions.

## Rendered evidence

These captures use signed synthetic Telegram accounts. Both motion clips sample actual animation frames from the running app. The second follows a canceled 45 px touch drag, showing the sheet return to rest.

- Diary (historical record retained privately), capture (historical record retained privately), history (historical record retained privately), and settings (historical record retained privately)
- Chart inspection (historical record retained privately) and onboarding, review, reports, and exceptional states (historical record retained privately)
- Capture opening (historical record retained privately) and return after a canceled drag (historical record retained privately)

## Verification

Run the frontend commands from `webapp`. The browser fixtures use localhost, fresh SQLite databases, and a synthetic Telegram bridge. The audit ran on macOS arm64 with Node 26.14.0, npm 11.21.3, and Playwright 1.65.2. The Chromium suite used mobile viewport and touch emulation with synthetic media. The WebKit subset used the same viewport and API fixtures.

| Command | Result |
| --- | --- |
| `npm ci` | Lockfile installed |
| `npm run check` | 0 errors, 0 warnings |
| `npm run build` and `npm run build:test` | Both builds passed |
| `NUTRIUM_BROWSER_PORT=18734 npx playwright test` | 28 shared and neutral tests passed |
| `NUTRIUM_TEST_RENDERER=C NUTRIUM_BROWSER_PORT=18743 npx playwright test renderer-contract.spec.ts --output=test-results/design-c-contract` | 3 passed, including C's persisted decimal portion |
| `NUTRIUM_DESIGN_RECORD=1 NUTRIUM_BROWSER_PORT=18743 npx playwright test -c src/presentations/C/tests/playwright.config.mts` | 7 Design C Chromium scenarios passed |

The WebKit subset passed six scenarios after `npx playwright install webkit`:

```sh
NUTRIUM_DESIGN_WEBKIT=1 NUTRIUM_BROWSER_PORT=18743 npx playwright test \
  -c src/presentations/C/tests/playwright.config.mts --output=test-results/design-c-webkit \
  -g 'welcome|layout, data|compressed visual viewport|pending recognition|restricted diary|weight reminder'
```

Coverage includes 320, 375, 390, and 430 px portrait layouts, 844 × 390 landscape, a 1024 px viewport, and 125% root text size in narrow Settings. The Design C scenarios exercise diary navigation, chart keyboard and touch inspection, native chart panning, appearance isolation, nested dialog focus, synthetic camera and microphone, canceled and committed sheet drags, reduced motion, a simulated keyboard viewport, and preserved capture scroll and text. They also exercise duplicate submission during recognition, manual review, meal distribution validation, weight logging, restricted access, expired export, and destructive cancellation. Additional recovery paths are covered by the shared suite.

From the root, `uv sync --locked` and `uv run --locked ruff check .` passed. `NUTRIUM_TEST_POSTGRES=postgresql+psycopg://nutrium_c@127.0.0.1:18763/nutrium_c_audit uv run --locked pytest -q -rs` returned **325 passed, 1 skipped** on a disposable local PostgreSQL 17 cluster. The audio normalization test was skipped because FFmpeg and FFprobe were unavailable. The cluster was stopped afterward.

## Integration limits

Telegram device acceptance remains open on iOS and Android. This includes native safe areas, system text sizing, the software keyboard, assistive technology, camera and microphone permissions, and motion performance on lower-powered devices. The tests used synthetic media and recognition. Public appearance names, the Settings switch, and multi-design transitions belong to shared integration. Shared requests (historical record retained privately) records Native Back precedence over stacked feedback and the reproducible double navigation during edge-swipe settlement.
