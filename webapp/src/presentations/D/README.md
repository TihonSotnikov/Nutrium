# Presentation D

Design D interprets Material 3 Expressive through an aubergine calorie dial, a pear-colored capture action, and compact groups of softly joined controls. The diary puts energy first and carries distinct protein, fat, and carbohydrate colors through review and reports. Weight has its own lilac surface. Primary form actions use aubergine, pear identifies adding food, and destructive actions use rose with a written consequence.

The final audit refined the dial and calendar, stabilized the capture layout while the user types or records, and moved chart inspection above the plot so it leaves observations visible. Capture keeps its heading and controls in reach during scrolling. Quick-entry search reports empty results, manual entry works when recognition is unavailable, and returning from a portion restores the list position and originating control. Only the top dialog participates in keyboard navigation. Capture returns focus after Escape, short drags settle back, and committed drags dismiss through the shared runtime. The presentation uses system fonts and has no external assets.

## Evidence

- Daily diary (historical record retained privately)
- Rendered screen and state overview (historical record retained privately)
- Live capture motion (historical record retained privately), 27 Chromium screencast frames showing entry, a partial pull and return, and a committed dismissal
- Shared findings and reproductions (historical record retained privately)

## Final audit verification

Browser verification used Node 26.14, npm 11.21, Playwright 1.65.2, and bundled Chromium. The fixtures used signed synthetic Telegram data and temporary SQLite databases. Backend tests ran against a separate disposable PostgreSQL 17 cluster.

| Command | Result |
| --- | --- |
| `npm run check` | No errors or warnings. |
| `npm run build` and `npm run build:test` | Both builds passed. |
| `NUTRIUM_BROWSER_PORT=18734 npx playwright test --output /tmp/nutrium-d-neutral-final` | 28 passed with Neutral as the default. |
| `NUTRIUM_TEST_RENDERER=D NUTRIUM_BROWSER_PORT=18745 npx playwright test renderer-contract.spec.ts --output /tmp/nutrium-d-contract-final` | 3 passed. Includes the D persisted saved-portion smoke test and shared renderer lifecycle checks. |
| `NUTRIUM_BROWSER_PORT=18744 npx playwright test --config src/presentations/D/tests/playwright.config.mjs --output /tmp/nutrium-d-accepted` | 8 passed. Covers 320–1024 CSS px, landscape, 125% root text size, chart hold and drag, keyboard and nested focus, portion return, reduced motion, synthetic camera and microphone, safe areas and keyboard geometry, recognition unavailable, and persistence after rapid taps. |
| `uv run --locked ruff check .` | Passed. |
| `NUTRIUM_TEST_POSTGRES=postgresql+psycopg://127.0.0.1:18754/postgres uv run --locked pytest -q` | 325 passed, 1 skipped. The audio normalization test requires system FFmpeg and FFprobe. |

Physical Telegram iOS and Android checks, WebView performance and OS text scaling, native keyboard and picker behavior, real provider and notification delivery, and all-four renderer switching remain integration acceptance. The audit used no deployment or live data.
