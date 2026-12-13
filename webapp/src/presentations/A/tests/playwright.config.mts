import { fileURLToPath } from 'node:url';
import { defineConfig } from '@playwright/test';
import base from '../../../../playwright.config';

const port = process.env.NUTRIUM_BROWSER_PORT || '18741';
process.env.NUTRIUM_BROWSER_PORT = port;
const baseURL = `http://127.0.0.1:${port}`;

export default defineConfig({
    ...base,
    testDir: '.',
    outputDir: '../../../../test-results/design-a',
    use: {
        ...base.use,
        baseURL,
        timezoneId: 'Europe/Moscow',
        video:
            process.env.NUTRIUM_DESIGN_VIDEO === '1'
                ? { mode: 'on', size: { width: 390, height: 844 } }
                : 'off',
    },
    webServer: {
        ...base.webServer,
        cwd: fileURLToPath(new URL('../../../../../', import.meta.url)),
        command: 'uv run --offline python -m webapp.tests.fixture_server',
        url: baseURL + '/health',
        timeout: 30000,
    },
});
