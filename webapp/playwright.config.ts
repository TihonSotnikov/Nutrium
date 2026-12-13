import {defineConfig,devices} from '@playwright/test';
const port=process.env.NUTRIUM_BROWSER_PORT||'18734';
const baseURL=`http://127.0.0.1:${port}`;
export default defineConfig({testDir:'./tests',workers:1,timeout:120000,use:{actionTimeout:10000,...devices['iPhone 13'],timezoneId:'Europe/Moscow',browserName:'chromium',launchOptions:{args:['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream']},baseURL,screenshot:'only-on-failure'},webServer:{command:'cd .. && uv run --offline python -m webapp.tests.fixture_server',url:baseURL+'/health',reuseExistingServer:false,timeout:30000}});
