import {fileURLToPath} from 'node:url';
import {defineConfig} from '@playwright/test';
import shared from '../../../../playwright.config';

const webkit = process.env.NUTRIUM_DESIGN_WEBKIT === '1';

export default defineConfig({
    ...shared,
    testDir: '.',
    webServer: {...shared.webServer, cwd:fileURLToPath(new URL('../../../../',import.meta.url))},
    outputDir: '../../../../test-results/design-c',
    use: {...shared.use, timezoneId:'Europe/Moscow', ...(webkit ? {browserName:'webkit', launchOptions:{}} : {})},
});
