import {fileURLToPath} from 'node:url';
import {defineConfig} from '@playwright/test';
import base from '../../../../playwright.config';

const webkit=process.env.NUTRIUM_DESIGN_B_WEBKIT==='1';

export default defineConfig({
    ...base,
    testDir:'.',
    webServer:{...base.webServer!, cwd:fileURLToPath(new URL('../../../../',import.meta.url))},
    outputDir:'../../../../test-results/design-b',
    use:{
        ...base.use,
        timezoneId:'Europe/Moscow',
        deviceScaleFactor:1,
        ...(webkit
            ? {browserName:'webkit',launchOptions:{},video:'off'}
            : {video:{mode:'on',size:{width:390,height:844}}}),
    },
});
