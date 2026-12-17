<p align="center">
  <b>A Telegram Mini App for daily nutrition tracking.</b><br>
  Log meals from text, photos or voice, track calories and macronutrients, and review how nutrition goals change over time.
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-a8c8f0?style=flat&amp;logo=python&amp;logoColor=white">
  <img alt="TypeScript" src="https://img.shields.io/badge/TypeScript-a8c8f0?style=flat&amp;logo=typescript&amp;logoColor=white">
  <img alt="Svelte" src="https://img.shields.io/badge/Svelte-b8e0d2?style=flat&amp;logo=svelte&amp;logoColor=white">
  <img alt="PostgreSQL" src="https://img.shields.io/badge/PostgreSQL-b8e0d2?style=flat&amp;logo=postgresql&amp;logoColor=white">
  <img alt="Telegram Mini Apps" src="https://img.shields.io/badge/Telegram-Mini%20Apps-f5d5b8?style=flat&amp;logo=telegram&amp;logoColor=white">
</p>

<p align="center">
  <img src="docs/assets/appearances.webp" width="1000" alt="The same synthetic nutrition diary rendered in four closed-beta Nutrium appearances">
</p>
<p align="center"><sub>Four closed-beta appearances, captured from the running app with synthetic data.</sub></p>

## Features

- A daily diary with calorie and macronutrient totals, weight tracking, meal grouping and saved meals.
- Model-assisted food recognition with editable results, manual entry and barcode lookup.
- Personalized nutrition targets for eligible profiles, with adaptive estimates based on recorded intake and weight.
- Historical statistics, weekly reports and configurable reminders.
- Four selectable closed-beta appearances sharing the same application logic and data.

Nutrium is in closed beta. The interface is in Russian.

## Local demo

The synthetic Lab runs all four appearances against the real application backend with isolated test data. No Telegram bot token, provider keys or production database are required.

Requirements: Python 3.13, [uv](https://docs.astral.sh/uv/), Node.js 22 and npm.

```bash
git clone https://github.com/TihonSotnikov/Nutrium.git
cd Nutrium
uv sync --locked
cd webapp
npm ci
npm run build -- --mode test --outDir dist-lab
cd ..
uv run --locked python -m webapp.lab.server
```

The Lab is available at [http://127.0.0.1:18750/lab](http://127.0.0.1:18750/lab). On macOS, `Nutrium Lab.command` also provides a local launcher with frontend watching. It requires ports 18750–18754 to be free and checks locked dependencies on startup. The build indicator identifies the checkout and build time on hover, warns when frontend inputs are newer than the build, and requires a restart after backend or dependency changes. Inspect the terminal if compilation fails; close the launcher before starting another checkout.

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

The [Checks workflow](.github/workflows/checks.yml) runs Python lint, formatting and tests against disposable PostgreSQL, builds the frontend, and runs shared browser, Lab and all four appearance-specific suites on GitHub Actions. Run the Lab regression separately with `npm run test:lab` in `webapp`. For focused renderer checks use `npm run test:contract` or `NUTRIUM_TEST_RENDERER=A npm run test:design` (select the required appearance). The appearance-specific suites under `src/presentations/{A,B,C,D}/tests` have separate Playwright configurations and are not collected by `test:browser`; run the relevant config after `npm run build:test`. Browser tests use synthetic data and mocked integrations. An optional PostgreSQL browser fixture requires a fresh, isolated, empty test database; never use a real tester database. Physical Telegram clients and live provider behavior require separate verification.
