# Nutrium

Nutrium is a nutrition diary for Telegram. Log meals from text, photos or voice, review the portions and nutrition before saving, and track intake and weight against your goals. The app is in closed beta and its interface is in Russian.

See the [latest released version](https://github.com/TihonSotnikov/Nutrium/releases/latest) or try it locally in the Lab below.

<p align="center">
  <img src="docs/assets/appearances.webp" width="1000" alt="The same synthetic nutrition diary rendered in four closed-beta Nutrium appearances">
</p>
<p align="center"><sub>The diary in the four beta appearances, captured from the v0.3.2 Lab with synthetic data.</sub></p>

## Features

- A daily diary with calorie and macronutrient totals, weight tracking, meal grouping and saved meals.
- Model-assisted food recognition with editable results and manual entry.
- Personalized nutrition targets for eligible profiles, with adaptive estimates based on recorded intake and weight.
- Historical statistics, weekly reports and configurable reminders.
- Four selectable closed-beta appearances sharing the same application logic and data.

## Run the released version locally

The Lab runs all four appearances on the application's own backend with disposable synthetic data. It requires no Telegram bot token, provider keys or production database. The Lab builds the source in its checkout. For a production comparison, use a separate checkout at the tag listed in the [latest GitHub Release](https://github.com/TihonSotnikov/Nutrium/releases/latest).

Requirements: Python 3.13, [uv](https://docs.astral.sh/uv/), Node.js 22 and npm.

```bash
# Replace v0.3.2 with the tag of the release you want to test.
git clone --branch v0.3.2 --single-branch https://github.com/TihonSotnikov/Nutrium.git Nutrium-Release
cd Nutrium-Release
export VITE_NUTRIUM_VERSION="$(python3 ops/release-id.py --version)"
uv sync --locked
cd webapp
npm ci
VITE_NUTRIUM_RELEASE=local npm run build -- --mode test --outDir dist-lab
cd ..
uv run --locked python -m webapp.lab.server
```

Open [Nutrium Lab](http://127.0.0.1:18750/lab). The version is in the Settings footer of each appearance. If another Lab is already open, hover over the build indicator to see its checkout and build time, then close that instance before launching the release checkout.

On macOS, `Nutrium Lab.command` starts the Lab from its own checkout and watches frontend edits. It requires ports 18750–18754 to be free. Run it from a release checkout with the version variable above, or from a development checkout to preview local changes. Restart after backend or dependency changes.

Select or reset scenarios to create independent synthetic accounts. The synchronized mode relays matching controls across appearances; reset after divergence or disable synchronization for independent inspection. Simulated recognition, latency, failures, platform and clock allow testing without live services. Close the launcher process to stop the server. Lab uses loopback-only isolated storage and explicit synthetic settings, not the production environment. Its fictional history is not scientific validation. Gesture, keyboard, media and native Telegram behavior still require appropriate independent or physical-device checks.

## Architecture

A Python application core owns nutrition policy, diary operations, persistence and background jobs. The Svelte frontend shares one runtime across independently rendered appearances. The Telegram bot handles launch and notifications; PostgreSQL stores persistent application state.

- [Product requirements](docs/product.md)
- [Calculation methodology and limitations](docs/methodology.md)
- [Deployment and recovery](DEPLOY.md)

## Testing

For local diagnosis, run the relevant commands from the repository root:

```bash
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest -q
cd webapp
npm ci
npm run check
npm run build
npx playwright install chromium
npm run test:browser
```

The [Checks workflow](.github/workflows/checks.yml) runs Python checks against disposable PostgreSQL alongside separate shared browser, Lab and appearance-specific jobs. The shared browser job checks and builds the production frontend. Failed browser suites attach an HTML report with Playwright traces for seven days. Download the matching artifact from the run summary, extract it, and open the report with `npx playwright show-report /path/to/playwright-report` from `webapp`. Run the Lab regression separately with `npm run test:lab` in `webapp`. For focused renderer checks use `npm run test:contract` or `NUTRIUM_TEST_RENDERER=A npm run test:design` (select the required appearance). The appearance-specific suites under `src/presentations/{A,B,C,D}/tests` have separate Playwright configurations and are not collected by `test:browser`; run the relevant config after `npm run build:test`. Browser tests use synthetic data and mocked integrations. An optional PostgreSQL browser fixture requires a fresh, isolated, empty test database; never use a real tester database. Physical Telegram clients and live provider behavior require separate verification.
