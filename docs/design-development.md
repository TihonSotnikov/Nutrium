# Mini App presentation development

**Status: integrated A–D production presentations, 2026-12-11.** See integration acceptance (historical record retained privately). The original design history is retained in the private development archive. Read this document first for any independent Stage 3 design session. The December 11 owner decisions in [miniapp-ux.md](miniapp-ux.md#owner-decisions--design-preparation-and-weight-prompt-2026-12-11) supersede earlier experiment proposals. The functional neutral reference was frozen at `06d94f4aa23809912f7df41e2fd5418129efe829`; start every design branch from the subsequent shared architecture commit, not that older commit.

## Ownership and scope

| Owner | Directory | Responsibility |
| --- | --- | --- |
| Shared architecture | `webapp/src/runtime/` | Application controller, API transport and session, feature workflows, domain view models, draft persistence, appearance host, shared contracts and terminology. |
| Shared platform | `webapp/src/platform/` | Telegram native chrome, shared safe-area and visual viewport geometry, keyboard focus visibility, camera and microphone lifecycle. Telegram startup and native Back coordination remain in the mounted runtime. |
| Shared motion | `webapp/src/motion/` | Timing profiles, reduced-motion handling, swipe intent; screen/sheet gesture orchestration remains in the mounted runtime. |
| Neutral reference | `webapp/src/presentations/neutral/` | Fully functioning neutral markup, components and scoped CSS; the reference for product coverage and approved copy. |
| A | `webapp/src/presentations/A/` | Neo-brutalism Classic; visual reference nsusosed.ru. |
| B | `webapp/src/presentations/B/` | Neo-brutalism Minimal. |
| C | `webapp/src/presentations/C/` | Classic iOS 16–18, excluding Liquid Glass. |
| D | `webapp/src/presentations/D/` | Android-inspired Material 3 Expressive. |
| Test only | `webapp/src/presentations/proof/` | Deliberately incomplete architectural proof; never a production design or aesthetic reference. |

Each design session owns its directory, including its renderer, components, tokens, locally licensed assets and visual-test evidence. Choose screen composition, layout, hierarchy, icons, typography, textures, chart geometry, overlay composition and motion independently. The neutral components are optional references, not a component library that every design must use. See [product requirements](product.md) for the current appearance scope. Do not copy the full runtime, build an alternate router, add a CSS-only theme, or edit another design. Keep all user-visible application text Russian, addressing users formally. Keep code comments, docs and reports English. Preserve approved wording, scientific caveats, accessibility and interaction outcomes.

Shared files, backend APIs, tests used by other designs, dependencies and build configuration are owned by integration. If a capability is missing, record the exact scenario, state/action needed, proposed signature and reproducible test in your design's `SHARED-REQUESTS.md`. Do not implement a private copy of that workflow or silently change shared files. The integrator reviews requests and applies shared fixes once; design sessions rebase onto that commit. Isolated presentation development can continue while a request is unresolved. A design that relies on an unresolved capability is not production-ready.

## Renderer contract and entry

Create `entry.ts` in your own directory:

```ts
import Renderer from './Renderer.svelte';
import type {RendererDefinition} from '../../runtime/appearance';
import {neutralMotion} from '../../motion/foundation';

export default {
  component: Renderer,
  chrome: {header: '#ffffff', background: '#ffffff', bottomBar: '#ffffff'},
  motion: {...neutralMotion},
} satisfies RendererDefinition;
```

The example colors and motion are placeholders, not design requirements. Define your own valid Telegram chrome colors and motion profile. The host discovers A–D entry modules with a lazy Vite glob; no shared registration edit is needed. A renderer receives a single `runtime: RendererRuntime` prop (defined in [contract.ts](../webapp/src/runtime/contract.ts)). Svelte 5 supports the existing store subscriptions and independent component composition. For example:

```svelte
<script lang="ts">
  import type {RendererRuntime} from '../../runtime/contract';
  export let runtime: RendererRuntime;
  const {currentDay, busy} = runtime.state;
  const {chooseDay, openCapture} = runtime.actions;
</script>
{#if $currentDay}
  <button aria-label="Предыдущий день" disabled={$busy}
    on:click={() => chooseDay($currentDay!.previous.id)}>‹</button>
  <button on:click={() => openCapture()}>Записать еду</button>
{/if}
```

`Runtime.svelte` is mounted once by `main.ts`; it owns all shared stores and callbacks, session lifecycle and the dynamic renderer. `state.ts` owns authenticated transport, session generation, uncertain-operation receipts, request retries and navigation primitives. The backend remains authoritative for eligibility, day IDs, nutrition, quotas and all mutations. Readable stores are application facts: do not mutate nested objects or collections. Writable stores are existing input or interaction channels; use replacement assignments or normal Svelte bindings. Do not use them to bypass eligibility or dirty-state confirmation. Call the shared actions for meaningful transitions.

The contract intentionally preserves the working controller rather than introducing a generalized feature plugin system. It is relatively broad and retains some legacy loosely typed payloads. Treat the typed fields and actions as the supported boundary; use the neutral call sites to understand sequencing, including `perform` around actions that require error/busy handling. Never import `api`, global writable transport state or Telegram lifecycle handlers directly in a new renderer. Use pure formatting/model helpers from the shared modules.

| Feature | Runtime entry points and state |
| --- | --- |
| Launch, onboarding, profile | `initializing`, `initializationError`, `boot`, `screen`, `profile`, `step`, `preview`, `preferences`; `init`, `saveStep`, `makePreview`, `finishProfile`, `editField`, `setRisk`, `onBack`; `profile-flow.ts` and `createGoalEstimate()` in `goal-estimate.ts`. |
| Diary, navigation, weight | `currentDay`, `displayScreen`, `stack`, `collapsedMeals`, `entry`, `weightDialog`, `entryWeight`; `chooseDay`, `openDiary`, `openEntry`, `toggleMeal`, `openWeight`, `submitWeight`, `submitWeightEdit`, `changeDayStatus`. Logical day IDs are not date strings. Automatic reminder display is claimed server-side, account/day scoped, in startup. |
| Capture, review, portions | `inputText`, `photos`, `captureFoodTab`, `recentFoods`, `meals`, `reviewGroups`, `reviewAmounts`, `reviewTotals`, `portionDraft`, `portionAmount`, `portionFood`, `recoveryLocal`; `openCapture`, `recognize`, `openManualEntry`, `confirmFood`, `editValue`, `acceptValue`, `replaceItem`, `openMealPortion`, `logMeal`, recovery/retry/exclusion actions. Preserve group versions and day context; never compute persistence from visual order. |
| Saved meals, offers | `openMeals`, `createSavedMeal`, `editSavedMeal`, `saveMeal`, `saveEditedMeal`, `askDeleteSavedMeal`, `answerOffer`, `dismissOffer`. Capture defaults to saved meals; recent plus opens editable portion before confirmation. |
| Settings, reports, privacy | `settingsPage`, `mealPlan`, `boundary`, notification state, `report`, `reports`, `targetEditor`; `openSettings`, `openSettingsPage`, `saveMealSettings`, `saveMealLayout`, `changeBoundary`, `changeNotification`, `openTarget`, `openReport`, `exportData`, `askClearDiary`, `askDeleteAccount`. `createMealSettingsEditor()` in `meal-editor.ts` owns the schedule/share draft, validation, save/reset/delete actions, editor pages and Back/dirty confirmation. Use its stores and methods, register its `back()` and `saved()` as the `MealSettingsPort`, synchronize `mealSettingsDirty` and `mealSettingsTitle` using its `dirty()` and `mealEditorTitle()`. Only the presentation and scroll restoration are local. |
| Statistics | `recentHistory`, `historyLoading`, `openStats`, `history-model.ts`, `history-inspection.ts`. Use existing historical aggregation, period preference, stable indexed groups and inspection helpers. Render any appropriate chart; keep missing/zero/incomplete data, distinct scales and historical targets semantically correct. |
| Overlays, feedback, survey | `hasDialog`, `confirmation`, `confirmAction`, `feedback`, `surveyAnswers`, `failure`, `busy`, `connectionWaiting`; `onBack`, `confirmPendingAction`, `cancelPendingAction`, `confirmDraft`, `showFeedback`, `sendFeedback`, `setSurvey`, `finishSurvey`, `stopRecognitionWaiting`. Preserve existing feedback/survey behavior and eligibility; revised comparison telemetry is deferred. |

For photo/voice, compose your own controls around `createCamera()` and `createVoiceRecorder()` in platform, and `createVoiceTranscription()` in runtime. Subscribe to their state, attach the actual video element before starting, use the existing file picker ports and runtime photo callbacks, and dispose controllers when the owner component unmounts. Reuse the neutral Composer's transcription-to-text and submit-after-speech wiring, including cancellation and reporting errors; register its stop/cancel port with `runtime.state.voiceControl`. Do not open a second media stream or duplicate voice-job API logic. No switch can occur while recording, transcription, camera, recognition processing or mutation is active.

## Appearance lifecycle and styling

`runtime.appearance.state` exposes the active ID, pending ID, failed ID and available implemented designs. Public selection is available exclusively in main Settings via the shared appearance section, without an active overlay or unsafe work. Production loads the persisted random account assignment during initialization; only test/development builds expose renderer overrides. Neutral and the architectural proof are not public choices.

The host loads a target before committing, discards superseded requests, rechecks route and busy/media/dirty guards, and retains the current renderer on module load failure or unavailable ID. The runtime survives component replacement. It cancels old gesture animations and preview cache, sets the document renderer ID, updates native chrome, and restores document scroll and corresponding focus where `data-nutrium-focus` matches. Use stable focus IDs on important controls. The host uses View Transitions where supported, otherwise a bounded fallback; reduced motion avoids animated switching. Preserve necessary application state in the runtime. Preference writes use the authenticated operation path; no comparison telemetry is enabled. Presentation branches must not duplicate this lifecycle.

Scope **every** global selector (including overlays and styles injected outside a component) under `:where(html[data-nutrium-renderer="A"])` or your corresponding ID. Root rules use `:root[data-nutrium-renderer="A"]`; namespace global keyframe/font names and custom assets. Local Svelte component styles are normally scoped by the compiler; explicitly scope any `:global` rule. Vite leaves loaded styles in the document after a renderer is replaced. Do not depend on CSS unloading, modify another renderer's styles, or put visual rules in `main.ts`. Avoid global body mutations outside the host. CSS isolation is a convention, not a security sandbox; verify it by switching both ways. Keep tokens local and assets in the design directory or imported from a documented shared source.

Use shared `--safe-top`, `--safe-bottom`, `--safe-left`, `--safe-right` (defined in `platform/viewport.css` from system and Telegram geometry) and the runtime-managed `--visible-top`, `--visible-height`, `--keyboard-inset` values from `platform/viewport.ts`. Preserve usable content at narrow widths and when the software keyboard opens, with accessible touch targets and focus. Document any scroll container that requires a shared runtime adaptation; current shared navigation assumes ordinary document scrolling.

## Motion and interaction contract

`motion/foundation.ts` provides `MotionProfile`, neutral defaults, `animateSurface`, shared gesture thresholds and reduced-motion detection. Each profile sets navigation keyframes, banner duration and the timing of horizontal gestures, sheet dismissal and return. The runtime scales settling time to the remaining distance. `motion/swipe.ts` provides reusable swipe intent and trailing-click suppression with renderer-provided offset and remove callback. No new animation engine or dependency is required.

Bind the active screen surface with `data-nutrium-surface="screen"`, `use:screenMotion={$displayScreen}`, `dayStart`, `dayMove`, `dayEnd` and pointer cancellation/lost capture as in neutral. The runtime handles touch gestures globally and preserves iOS edge-Back vs ordinary diary swipe arbitration. Mark the actual capture surface with `data-nutrium-surface="capture"`, bind the capture panel port when needed, use `dismissCaptureGesture` on its scrollable panel and `lockCaptureScroll` on the overlay. Use `data-nutrium-surface="sheet"` and `use:dismissCaptureGesture={'weight'}` for weight sheets. Mark swipe-removable cards with `data-nutrium-swipe-removable`, controls that should exclude diary gesture handling with `data-nutrium-gesture-exclude`, capture backdrop with `data-nutrium-capture-backdrop`, contextual info control with `data-nutrium-info`. Use accessible Back actions even when gestures are offered.

Keep both date arrows in place when the Today shortcut appears. A returning diary page can be grabbed again until navigation commits. Cached previews must remain still during handoff. If a sheet uses a separate backdrop, mark it with `data-sheet-veil` so the drag controller can fade it once with the panel. Do not add a second exit to the backdrop. A disclosure can inherit its presentation’s easing via `--disclosure-ease`.

The shared gesture orchestrator currently applies transient translate styles and `.gesture-moving` / `.gesture-preview` classes, with bounded inert shadow-DOM snapshots for cached previous pages. Own the scoped visual treatment of these classes; use the neutral example to avoid layering glitches. Custom gesture geometry, chart hold/pan arbitration, interruption/reversal of design-specific animations, entry insertion/removal, press feedback and optional supported haptics belong to the presentation or a reviewed extension of shared motion. Use transform/opacity where appropriate, avoid layout-thrashing animation, respect reduced motion, and cancel timers/animations on unmount. Do not introduce haptics into neutral or change action outcomes. The integrated appearance transition is implemented; physical WebView motion acceptance remains outstanding.

## Development and verification

From each independent worktree use its own dependencies and generated output. Install from lockfiles: `uv sync --locked` in the root, `npm ci` in webapp, and `npx playwright install chromium` if needed. No production .env, bot token, provider keys or live database. Use the existing synthetic signed Telegram fixture (see `webapp/tests/fixture_server.py`, `audit_fixture.py` and test launch helpers). Browser emulation is not a real Telegram device test.

Run from webapp:

```sh
npm run check
npm run build
NUTRIUM_BROWSER_PORT=18734 npm run test:browser
NUTRIUM_BROWSER_PORT=18734 npm run test:contract
# In design A (use the corresponding ID and unique port in each worktree):
NUTRIUM_TEST_RENDERER=A NUTRIUM_BROWSER_PORT=18741 npm run test:design
```

Assign A/B/C/D ports 18741/18742/18743/18744, respectively; neutral uses 18734. The browser scripts build `dist-test` separately from the production `dist`; the fixture defaults to `dist-test` and a temporary SQLite DB, with serialized requests. Optionally point `NUTRIUM_BROWSER_POSTGRES` at a **fresh disposable empty** local PostgreSQL DB unique to the worktree (migrations applied by fixture); never use a real or reused tester DB. For interactive design development use a Vite server bound to localhost, e.g. `NUTRIUM_API_ORIGIN=http://127.0.0.1:18741 npm run dev -- --host 127.0.0.1 --port 5171 --strictPort`, with the fixture server separately started on that API port. A signed fixture Telegram environment is still needed to enter protected flows; use Playwright route injection rather than weakening auth. Reserve frontend ports 5171–5174. Do not run Vite against real API data. Use the test build and `?renderer=A` (or corresponding ID) for design-specific browser runs.

Backend commands at root: `uv run --locked ruff check .`; `NUTRIUM_TEST_POSTGRES=<disposable PostgreSQL URL> uv run --locked pytest -q`. The latter may recreate schemas; use a separately initialized disposable cluster. Install FFmpeg and FFprobe locally if already authorized/available for the actual audio normalization test. No server deployment or tester data reset is authorized by this handoff.

`tests/renderer-contract.spec.ts` verifies the host and a separately composed proof through real shared workflows and API outcomes. Existing browser cases cover neutral interactions and include visual selectors; keep those as the neutral regression reference. Future shared functional tests should use accessible names, roles, logical IDs and semantic surface hooks, not CSS classes, exact geometry or screenshots. Separate design-only layout, screenshot and motion assertions into each presentation's own test directory. The existing “shared functional smoke” uses `NUTRIUM_TEST_RENDERER` and verifies persisted results for the selected renderer; extend that common scenario for all four rather than cloning neutral visual assertions. Put `data-nutrium-screen` on the active screen surface with the displayed Screen ID, and `data-nutrium-day` on its diary surface with the selected logical day ID. Stable `data-nutrium-action` values used by the smoke test are `diary.previous`, `diary.next`, `settings.open`, `capture.open`, `portion.amount`, and `portion.confirm`. Keep equivalent accessible roles and names, including the capture dialog, saved/recent tabs and portion controls. Mark only the relevant active control for each action; visual layout is unrestricted. Each independent branch must at least validate its own renderer and the neutral contract, record exact commands/environment/results and any unverified paths.

## Required coverage and acceptance

Implement every applicable state in the neutral reference, not just diary and capture happy paths. The complete feature list and behavior are in [miniapp-ux.md](miniapp-ux.md), [product.md](product.md), [methodology.md](methodology.md) and stage2-acceptance.md (historical record retained privately); the newest owner decisions override historical experiment descriptions. Include onboarding and privacy/about, restricted/expired/pilot access, deep links, questionnaire recovery, profile edits and target previews, all diary dates/empty/future/complete/incomplete, weight sheets/opt-out/reminders, capture text/photo/audio/barcode, permissions, recognition waiting/reconnect/retry/paused/partial/mixed-day, manual edits and draft restoration, entry/saved-meal add/edit/delete/duplicate/offer, settings and meal schedule/distribution, notifications/clock, statistics/chart inspection, reports/loading/empty/detail, limits, feedback/admin, survey, export and destructive confirmations. Include all failure and busy states and legitimate alternatives to gestures.

| Dimension | Minimum acceptance matrix for each A–D and integration |
| --- | --- |
| Function/data | Same API results, mutation counts and receipts, quotas, eligibility, logical dates, preserved drafts/back stack, confirmations and recovery as neutral. Account isolation and weight reminder once per logical day. |
| Responsive | 320, 375, 390, 430 px and larger portrait/landscape/tablet widths; long Russian labels, long food names, dense data, decimals, units and system text scaling. No clipped essential actions or accidental horizontal overflow. |
| Platform | Safe areas and Telegram native controls across iOS/Android, keyboard open/close, scroll retention and focus, camera/gallery permission and fallback, voice cancellation and interruptions, relaunch/recovery. |
| Interaction | Horizontal diary/edge Back, vertical sheet dismiss vs scroll, swipe exclusions, chart tap/hold/pan, touch and keyboard alternatives; no duplicate action after drag, animation reversal or rapid taps. |
| Accessibility | Formal Russian accessible labels, logical reading/focus order, visible focus, contrast, status/alert announcements, accessible overlays and confirmation, reduced-motion, targets comfortably usable by touch. |
| Visual and motion | Intentional hierarchy, typography, spacing, assets, transitions, press/entry/overlay feedback, interruption, cancellation and state change; inspect reduced-motion and actual low/mid-range Telegram WebView performance. Record representative screenshots and short motion evidence from each design, without personal data. |
| Integration | Repeated A/B/C/D switching only in main Settings; loading and failure fallback, no flash/reload, no CSS/asset leakage, correct native colors, data/route retention, focus restoration and no lingering media or timers. |
| Real-device acceptance | Actual Telegram iOS and Android owner checks, supported older clients where practical, native Back/fullscreen/keyboard, camera/mic, real provider/delivery only on separately authorized isolated test environment. Explicitly record missing physical-device evidence. |

The integrator merges each design directory after review, reconciles shared capability requests, implements the final animated Settings appearance transition and separately approved policy, runs the shared acceptance matrix and actual devices, and obtains separate deployment authorization. The current task does not authorize creation of design branches/worktrees or deployment.
