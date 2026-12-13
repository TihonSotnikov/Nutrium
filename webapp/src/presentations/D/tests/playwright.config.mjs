import {defineConfig, devices} from '@playwright/test';
import {fileURLToPath} from 'node:url';

const port = process.env.NUTRIUM_BROWSER_PORT || '18744';
const baseURL = 'http://127.0.0.1:' + port;

export default defineConfig({
    testDir: '.',
    outputDir: fileURLToPath(new URL('../../../../test-results/design-d', import.meta.url)),
    workers: 1,
    timeout: 90_000,
    use: {
        ...devices['Pixel 7'],
        browserName: 'chromium',
        timezoneId: 'Europe/Moscow',
        baseURL,
        screenshot: 'only-on-failure',
        launchOptions: {args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream']},
    },
    webServer: {
        command: 'uv run --offline python -m webapp.tests.fixture_server',
        cwd: fileURLToPath(new URL('../../../../../', import.meta.url)),
        url: baseURL + '/health',
        env: {NUTRIUM_BROWSER_PORT: port},
        timeout: 30_000,
    },
});
