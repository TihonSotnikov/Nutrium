import {defineConfig} from '@playwright/test';
import {fileURLToPath} from 'node:url';

export default defineConfig({
    testDir: '.',
    testMatch: 'lab.spec.ts',
    outputDir: '../test-results/lab',
    workers: 1,
    timeout: 90000,
    use: {
        browserName: 'chromium',
        baseURL: 'http://127.0.0.1:18750',
        viewport: {width: 1512, height: 982},
        screenshot: 'only-on-failure',
    },
    webServer: {
        cwd: fileURLToPath(new URL('../..', import.meta.url)),
        command: 'uv run --offline python -m webapp.lab.server',
        url: 'http://127.0.0.1:18750/lab',
        reuseExistingServer: false,
        timeout: 30000,
    },
});
