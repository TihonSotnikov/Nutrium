# Nutrium Lab

Double-click `Nutrium Lab.command` at the repository root or execute
`./"Nutrium Lab.command"`. It builds the current checkout into `webapp/dist-lab`,
opens the local dashboard at http://127.0.0.1:18750/lab and watches frontend
changes. Close the Terminal process to stop the server. Reopening while the
lab is running opens the existing dashboard. Selecting a scenario or resetting
creates new independent synthetic accounts for A, B, C and D; the temporary
database is discarded when the lab stops.

The scenario selector starts the selected workflow with appropriate data.
The standard diary and statistics scenarios use 120 closed days of a
reproducible fictional adult weight-loss profile, plus the current day. Meals
have approximate prepared-food portions and per-100-g macronutrient values.
An energy-balance heuristic (roughly 7,700 kcal/kg) is used only to generate
plausible correlated weight and intake, with a declining expenditure,
day-to-day noise, occasional higher intake, incomplete days and missing
measurements. It is not a physiological model, a product calculation, or
validation evidence for Nutrium's algorithms. The actual profile target,
diary aggregation, history and all normal mutations are handled by the real
application backend.

The default synchronized mode relays clicks and field edits to the real
renderers, matching stable semantic action/focus IDs or accessible control
names. An unmatched or ambiguous action is reported in the pane and journal.
If the panes diverge, reset the scenario before comparing again. Disable
synchronization for independent interaction, and select any design for
full-size inspection. The native Back button is emulated above each frame.
Touch gestures, chart pointer interactions, native permissions, media
capture and OS keyboard behavior still require independent or physical
device testing. The keyboard option approximates the reduced viewport.

The environment panel controls simulated API latency/failures, recognition
responses, platform and clock. Changing platform or clock starts a fresh
scenario. Recognition is deterministic and uses real draft/confirmation
workflows with synthetic food; it does not call any provider. A diagnostic
report downloads a JSON event history; the optional tab screenshot requires
browser screen-sharing permission and support. The build watcher reloads
frames after a changed successful build, retaining their server-side data;
the currently open screen or unfinished local interaction may change.

Lab binds only loopback ports 18750–18754. Separate origins isolate browser
storage and four independently signed identities isolate account mutations.
The server constructs its settings from explicit values alone; neither
shell configuration nor the production `.env` is read by the backend.
No live Telegram bot, external recognition credentials, production
database, migrations or deployment are involved. The lab is a test-only
entrypoint, not a new Mini App feature or a replacement for the existing
Playwright tests and actual Telegram verification.

Run the synchronized lab regression with `cd webapp && npm run test:lab`.
