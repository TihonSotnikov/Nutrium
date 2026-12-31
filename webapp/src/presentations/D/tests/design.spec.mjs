import {createHmac} from 'node:crypto';
import {gunzipSync} from 'node:zlib';
import {expect, test} from '@playwright/test';

const food = {
    name: 'Запечённая тыква с булгуром и соусом из зелени',
    amount: 320, unit: 'g', basis_amount: 100, basis_unit: 'g',
    basis: {kcal: 184, protein: 6.5, fat: 7.3, carbs: 23.1},
};

const button = (page, name) => page.getByRole('button', {name, exact: true});

async function fixture(page, id, start = undefined) {
    const values = {auth_date: String(Math.floor(Date.now() / 1000)), user: JSON.stringify({id})};
    if (start) values.start_param = start;
    const secret = createHmac('sha256', 'WebAppData').update('123456:browser-fixture').digest();
    const signed = Object.entries(values).sort().map(([key, value]) => key + '=' + value).join('\n');
    const raw = new URLSearchParams({...values, hash: createHmac('sha256', secret).update(signed).digest('hex')}).toString();
    await page.route('https://telegram.org/js/telegram-web-app.js', route => route.fulfill({
        contentType: 'application/javascript',
        body: `window.Telegram={WebApp:{platform:'android',initData:${JSON.stringify(raw)},
            initDataUnsafe:${JSON.stringify({start_param: start})},ready(){},expand(){},isActive:true,
            BackButton:{show(){},hide(){},onClick(fn){window.fixtureBack=fn},offClick(){}},
            enableClosingConfirmation(){},disableClosingConfirmation(){}}};`,
    }));
    let generation = '';
    async function api(action, data = {}) {
        const response = await page.request.post('/api', {
            headers: {'X-Telegram-Init-Data': raw},
            data: {action, data, generation, operation: crypto.randomUUID()},
        });
        const json = await response.json();
        expect(response.status(), json.error).toBe(200);
        generation = json.generation;
        return json.result;
    }
    if (![70177, 70178, 70179].includes(id)) await page.route('**/api', async route => {
        const body = route.request().postDataJSON();
        if (body.action === 'bootstrap') {
            const response = await route.fetch();
            const json = await response.json();
            json.result.recognition = true;
            json.result.voice = true;
            await route.fulfill({response, json});
        } else if (body.action === 'recognize') {
            await route.fulfill({response: await route.fetch({postData: JSON.stringify({
                ...body, action: 'new_food', data: {day: body.data.day, items: [{...food, name: 'Салат из печёной свёклы'}]},
            })})});
        } else {
            await route.continue();
        }
    });
    async function open() {
        await page.goto('/?renderer=D');
        await expect(page.locator('html')).toHaveAttribute('data-nutrium-renderer', 'D');
    }
    async function profile() {
        await api('bootstrap');
        const preview = await api('profile_preview', {profile: {
            birth: '2000-01-01', sex: 'male', height: 180, weight: 75, goal: 'maintain',
            training: 'none', training_duration: 'none', everyday_routine: 'seated_mobile', zone: 'Europe/Moscow',
        }});
        await api('profile_confirm', {scope_version:1,id: preview.id, version: preview.version, use_target: true});
    }
    return {api, open, profile};
}

test('a piece weight applies only to its own food through preview and save', async ({page}) => {
    const {api, open, profile} = await fixture(page, 70179);
    await profile();
    await api('settings', {meal_grouped: true});
    await open();
    await button(page, 'Добавить еду: Завтрак').click();
    const capture = page.getByRole('dialog', {name: 'Запись еды'});
    await capture.getByLabel('Опишите еду', {exact: true}).fill(
        'Два пряника, один пряник весит 35 г. Ещё три финика, порция 5 штук весом 40 г. На 100 г фиников 250 ккал, Б 2 Ж 0 У 60. ' +
        'Коктейль 150 мл. На порцию 120 г (100 мл) 120 ккал, Б 10 Ж 4 У 11.',
    );
    await capture.getByRole('button', {name:'Отправить', exact:true}).click();
    await expect(page.getByLabel('Количество: Пряники', {exact: true})).toHaveValue('2');
    await expect(page.getByText('70 г', {exact: true})).toBeVisible();
    const dates = page.getByLabel('Количество: Финики', {exact: true});
    await expect(dates).toHaveValue('3');
    await expect(page.getByText('24 г', {exact: true})).toBeVisible();
    await dates.fill('4');
    await expect(page.getByText('32 г', {exact: true})).toBeVisible();
    const drink = page.getByLabel('Количество: Коктейль', {exact: true});
    await expect(drink).toHaveValue('150');
    await expect(page.locator('.review-card').filter({has: drink}).locator('[data-metric=kcal] strong'))
        .toHaveText('180 ккал');
    const meals = async () => (await api('diary')).entries.filter(entry => entry.kind === 'food');
    expect(await meals()).toHaveLength(0);
    await button(page, 'Записать всё').click();
    await expect.poll(async () => (await meals()).length).toBe(3);
    expect((await meals()).map(({data}) => [data.name, data.item_count, data.amount, data.unit, data.actual.kcal]))
        .toEqual(expect.arrayContaining([
            ['Пряники', 2, 70, 'g', 210], ['Финики', 4, 32, 'g', 80], ['Коктейль', null, 150, 'ml', 180],
        ]));
    await expect(page.getByText('4 шт. · 32 г', {exact: true})).toBeVisible();
});

test('barcode-only response suggests photographing the label without saving', async ({page}) => {
    const {api, open, profile} = await fixture(page, 70178);
    await profile();
    await api('settings', {meal_grouped: true});
    await open();
    await button(page, 'Добавить еду: Завтрак').click();
    const capture = page.getByRole('dialog', {name: 'Запись еды'});
    await expect(capture).not.toContainText('штрихкод');
    const photo = await page.evaluate(() => document.createElement('canvas').toDataURL().split(',')[1]);
    await capture.getByLabel('Галерея', {exact: true}).setInputFiles({
        name: 'fixture.png', mimeType: 'image/png', buffer: Buffer.from(photo, 'base64'),
    });
    await capture.getByRole('button', {name:'Отправить', exact:true}).click();
    await expect(page.getByText('Распознавание по штрихкоду временно недоступно. Сфотографируйте этикетку с пищевой ценностью.')).toBeVisible();
    await expect(button(page, 'Повторить распознавание')).toHaveCount(0);
    await button(page, 'Изменить описание и фото').click();
    await expect(capture).toBeVisible();
    expect((await api('diary')).entries.filter(entry => entry.kind === 'food')).toHaveLength(0);
});

test('label correction is visible and meal can change in review and after saving', async ({page}) => {
    const {api, open, profile} = await fixture(page, 70177);
    await profile();
    await api('settings', {meal_grouped: true});
    await open();
    await button(page, 'Добавить еду: Завтрак').click();
    const capture = page.getByRole('dialog', {name: 'Запись еды'});
    await capture.getByLabel('Опишите еду', {exact: true}).fill('Съел всю упаковку');
    const label = await page.evaluate(() => {
        const canvas = document.createElement('canvas');
        canvas.width = 800;
        canvas.height = 400;
        const ctx = canvas.getContext('2d');
        ctx.fillStyle = 'white';
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        ctx.fillStyle = 'black';
        ctx.font = '26px sans-serif';
        [
            'Тестовые сушёные фрукты · масса нетто 108 г',
            'Пищевая ценность на 100 г',
            '1319 ккал / 1337 кДж',
            'Белки 2 г · Жиры 0,5 г · Углеводы 77 г',
        ].forEach((line, index) => ctx.fillText(line, 24, 44 + 48 * index));
        // Add texture below the label to exercise the large-photo transport.
        const texture = ctx.createImageData(800, 140);
        for (let i = 0; i < texture.data.length; i += 65536) {
            crypto.getRandomValues(texture.data.subarray(i, i + 65536));
        }
        ctx.putImageData(texture, 0, 260);
        return canvas.toDataURL('image/png').split(',')[1];
    });
    await capture.getByLabel('Галерея', {exact: true}).setInputFiles({
        name: 'synthetic-label.png', mimeType: 'image/png', buffer: Buffer.from(label, 'base64'),
    });
    let draftReads = 0, uploaded;
    page.on('request', request => {
        if (!request.url().endsWith('/api')) return;
        if (request.headers()['content-encoding'] === 'gzip') {
            uploaded = JSON.parse(gunzipSync(request.postDataBuffer()).toString()).data.photos;
        } else if (request.postDataJSON()?.action === 'drafts') draftReads++;
    });
    await capture.getByRole('button', {name:'Отправить', exact:true}).click();
    await expect(page.getByText('1337 кДж ≈ 319,55 ккал на 100 г', {exact: false})).toBeVisible();
    expect(draftReads).toBe(1);
    expect(uploaded?.length).toBe(1);
    expect(uploaded[0] === label).toBe(true);
    const items = async () => (await api('diary')).entries.filter(entry => entry.kind === 'food');
    expect(await items()).toHaveLength(0);
    const amount = page.getByLabel('Количество: Тестовые сушёные фрукты', {exact: true});
    await expect(amount).toHaveValue('108');
    await page.getByLabel('Уточнение', {exact: true}).fill('75,5 г');
    await button(page, 'Отправить').click();
    await expect(amount).toHaveValue('75,5');
    await page.getByLabel('Уточнение', {exact: true}).fill('1/2');
    await button(page, 'Отправить').click();
    await expect(amount).toHaveValue('37,75');
    await expect(page.getByText('1337 кДж ≈ 319,55 ккал на 100 г', {exact: false})).toBeVisible();
    expect(await items()).toHaveLength(0);
    await amount.fill('54');
    await expect(page.locator('.review-card [data-metric=kcal] strong')).toHaveText('172,6 ккал');
    const meal = page.getByRole('combobox', {name:'Приём пищи', exact:true});
    await expect(meal).toHaveValue('breakfast');
    await meal.selectOption('lunch');
    await button(page, 'Записать').click();
    await expect.poll(async () => (await items())[0]?.meal_period?.id).toBe('lunch');
    const [saved] = await items();
    expect(saved.data.actual.kcal).toBeCloseTo(1337 / 4.184 * 0.54, 6);
    await page.getByRole('button', {name: /^Тестовые сушёные фрукты/}).click({timeout: 5000});
    await expect(meal).toHaveValue('lunch');
    await meal.selectOption('dinner');
    await button(page, 'Сохранить').click();
    await expect.poll(async () => (await items())[0]?.meal_period?.id).toBe('dinner');
    expect((await items())[0].id).toBe(saved.id);
    await expect(page.getByRole('heading', {name:'Дневник', exact:true})).toBeVisible();
});

async function capture(page, name) {
    await page.screenshot({path: test.info().outputPath(name + '.png'), animations: 'disabled', scale: 'css'});
}

async function fits(page) {
    expect(await page.evaluate(() => {
        const width = document.documentElement.clientWidth;
        const top = [...document.querySelectorAll('[aria-modal=true]')].findLast(el => !el.inert);
        const area = top || document.querySelector('main');
        const bounds = area?.getBoundingClientRect();
        return document.documentElement.scrollWidth <= width
            && (!bounds || (bounds.left >= -1 && bounds.right <= width + 1))
            && (!top || top.scrollWidth <= top.clientWidth + 1);
    })).toBe(true);
}

test('diary, capture, review and focus across stacked sheets', async ({page}) => {
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    const {api, open, profile} = await fixture(page, 70143);
    await profile();
    await api('meal_save', {food});
    const draft = await api('new_food', {items: [{...food, name: 'Гречка с грибами и зеленью'}]});
    await api('confirm', {id: draft.id, version: draft.version});

    await page.setViewportSize({width: 390, height: 844});
    await open();
    await expect(page.getByRole('heading', {name: 'Дневник', exact: true})).toBeVisible();
    await capture(page, '01-diary');
    for (const [width, height] of [[320, 740], [375, 812], [430, 932], [844, 390], [1024, 768]]) {
        await page.setViewportSize({width, height});
        await fits(page);
    }
    await page.setViewportSize({width: 320, height: 740});
    await button(page, 'Записать еду').click();
    const sheet = page.getByRole('dialog', {name: 'Запись еды'});
    await expect(sheet).toBeFocused();
    await fits(page);
    await capture(page, '02-capture-narrow');
    await sheet.getByRole('button', {name: 'Добавить фото'}).click();
    const photos = page.getByRole('dialog', {name: 'Добавить фотографию'});
    await expect(photos).toBeFocused();
    await expect(sheet).toHaveAttribute('inert', '');
    await capture(page, '03-photo-source');
    await photos.getByRole('button', {name: 'Отмена', exact: true}).click();
    await expect(sheet.getByRole('button', {name: 'Добавить фото'})).toBeFocused();
    await sheet.getByLabel('Опишите еду').fill('Салат из свёклы');
    await sheet.getByRole('button', {name: 'Закрыть', exact: true}).click();
    await expect(page.getByRole('dialog', {name: 'Подтверждение'})).toBeFocused();
    await capture(page, '04-draft-confirmation');
    await page.getByRole('dialog', {name: 'Подтверждение'}).getByRole('button', {name: 'Отмена', exact: true}).click();
    await expect(sheet.getByLabel('Опишите еду')).toHaveValue('Салат из свёклы');
    await sheet.getByRole('button', {name: 'Отправить'}).click();
    await expect(page.getByRole('heading', {name: 'Проверка записи'})).toBeVisible();
    await fits(page);
    await capture(page, '05-review-narrow');
    await page.getByLabel('Количество: Салат из печёной свёклы').fill('125,5');
    await button(page, 'Записать').click();
    await expect(page.getByRole('heading', {name: 'Дневник'})).toBeVisible();
    expect((await api('diary')).entries.filter(entry => entry.data.name === 'Салат из печёной свёклы')
        .map(entry => entry.data.amount)).toEqual([125.5]);
    expect(errors).toEqual([]);
});

test('history, settings, reports and repeated renderer switching', async ({page}) => {
    const {api, open, profile} = await fixture(page, 70124);
    await profile();
    await api('test_seed_history');
    await page.setViewportSize({width: 390, height: 844});
    await open();
    await button(page, 'Статистика').click();
    const weightChart = page.locator('[data-chart=weight]');
    const chart = weightChart.getByRole('region', {name: /Просмотр графика/});
    await chart.press('ArrowLeft');
    await expect(page.locator('.chart-selection')).toBeVisible();
    expect((await weightChart.locator('.chart-selection').boundingBox()).y).toBeLessThan((await chart.boundingBox()).y);
    await capture(page, '06-chart-inspection');
    await chart.press('Escape');
    await expect(page.locator('.chart-selection')).toHaveCount(0);
    const graph = await chart.boundingBox();
    const touch = await page.context().newCDPSession(page);
    const x = graph.x + graph.width * .87, y = graph.y + graph.height * .6;
    await touch.send('Input.dispatchTouchEvent', {type: 'touchStart', touchPoints: [{x, y}]});
    const readout = weightChart.locator('.chart-selection');
    await expect(readout).toBeVisible(); // Deliberate hold, using the real touch timer.
    const guide = weightChart.locator('.selection-line');
    const first = await guide.getAttribute('data-selected-index');
    await touch.send('Input.dispatchTouchEvent', {type: 'touchMove', touchPoints: [{x: x - graph.width * .42, y}]});
    await expect(guide).not.toHaveAttribute('data-selected-index', first);
    await touch.send('Input.dispatchTouchEvent', {type: 'touchEnd', touchPoints: []});
    await expect(readout).toBeVisible();
    await weightChart.getByRole('button', {name: 'Месяц'}).click();
    await expect(readout).toHaveCount(0);
    await touch.detach();
    await page.getByRole('button', {name: 'Отчёты', exact: true}).click();
    await expect(page.getByRole('heading', {name: 'Отчёты', exact: true})).toBeVisible();
    await fits(page);
    await capture(page, '07-reports');
    await button(page, 'Сформировать отчёт за 7 дней').click();
    await expect(page.locator('.report-detail')).toBeVisible();
    await capture(page, '07b-report-detail');
    await button(page, 'Назад').click();
    await button(page, 'Назад').click();
    await button(page, 'Настройки').click();
    await expect(page.getByRole('heading', {name: 'Настройки', exact: true})).toBeVisible();
    await capture(page, '08-settings');
    const switchTo = (id) => page.evaluate(id => window.__nutriumRendererTest(id), id);
    const radius = () => page.getByRole('button', {name: 'Профиль', exact: true}).evaluate(el => getComputedStyle(el).borderRadius);
    const designRadius = await radius();
    for (let i = 0; i < 2; i++) {
        expect(await switchTo('neutral')).toBe('switched');
        expect(await radius()).not.toBe(designRadius);
        expect(await switchTo('D')).toBe('switched');
        expect(await radius()).toBe(designRadius);
    }
    await button(page, 'Приёмы пищи').click();
    await expect(page.getByRole('heading', {name: 'Приёмы пищи', exact: true})).toBeVisible();
    await page.setViewportSize({width: 320, height: 740});
    await fits(page);
    await capture(page, '09-meal-settings');
});

test('welcome, onboarding and motion preference', async ({page}) => {
    const {open} = await fixture(page, 70140);
    await page.setViewportSize({width: 375, height: 812});
    await open();
    const pilot = button(page, 'Продолжить');
    await expect(pilot).toBeVisible();
    await expect(page.getByText("Пожалуйста, прочитайте внимательно",{exact:true})).toBeVisible();
    await page.screenshot({path:"test-results/integration/pilot-D.png",fullPage:true,animations:"disabled"});
    await pilot.click();
    await expect(button(page, 'Начать')).toBeVisible();
    await capture(page, '10-welcome');
    await button(page, 'Начать').click();
    await expect(page.getByText('Какая у вас цель по весу?', {exact: true})).toBeVisible();
    await capture(page, '11-onboarding');
    await page.emulateMedia({reducedMotion: 'reduce'});
    await expect(button(page, 'Далее')).toHaveCSS('transition-duration', '0s');
    await fits(page);
});

test('legacy profile review, expired privacy and weight sheet', async ({page}) => {
    await page.setViewportSize({width: 320, height: 740});
    const restricted = await fixture(page, 70128);
    await restricted.open();
    await expect(page.getByText('Чтобы продолжить пользоваться Nutrium, проверьте профиль. Ваши записи сохранены.', {exact: true})).toBeVisible();
    await fits(page);
    await capture(page, '12-restricted');
    await page.unrouteAll();
    const weight = await fixture(page, 70141, 'weight');
    await weight.open();
    const sheet = page.getByRole('dialog', {name: 'Запись веса'});
    await expect(sheet).toBeVisible();
    await capture(page, '13-weight');
    await sheet.getByLabel('Вес, кг').fill('74,5');
    await sheet.getByLabel('Вес, кг').press('Enter');
    await expect(sheet).toHaveCount(0);
    await weight.api('bootstrap');
    expect((await weight.api('diary')).entries.find(entry => entry.kind === 'weight').data.value).toBe(74.5);
    await page.unrouteAll();
    const expired = await fixture(page, 70125);
    await expired.open();
    await expect(button(page, 'Удалить аккаунт')).toBeVisible();
    await fits(page);
    await capture(page, '14-expired');
});

test('touch navigation, motion frames and media cancellation', async ({page}) => {
    const {api, open, profile} = await fixture(page, 70139);
    await profile();
    const boot = await api('bootstrap');
    await page.setViewportSize({width: 390, height: 844});
    await open();
    const surface = page.locator('[data-nutrium-surface=screen]');
    await expect(surface).toHaveAttribute('data-nutrium-day', boot.diary.id);
    await page.evaluate(() => {
        document.documentElement.style.setProperty('--tg-content-safe-area-inset-top', '39px');
        document.documentElement.style.setProperty('--tg-safe-area-inset-bottom', '21px');
    });
    const cdp = await page.context().newCDPSession(page);
    async function drag(x, y, dx, dy) {
        await cdp.send('Input.dispatchTouchEvent', {type: 'touchStart', touchPoints: [{x, y}]});
        for (let step = 1; step <= 7; step++) {
            await cdp.send('Input.dispatchTouchEvent', {
                type: 'touchMove', touchPoints: [{x: x + step * dx / 7, y: y + step * dy / 7}],
            });
        }
        await cdp.send('Input.dispatchTouchEvent', {type: 'touchEnd', touchPoints: []});
    }
    await drag(90, 300, 160, 0);
    await expect(surface).toHaveAttribute('data-nutrium-day', boot.diary.previous.id);
    await drag(285, 300, -160, 0);
    await expect(surface).toHaveAttribute('data-nutrium-day', boot.diary.id);
    await capture(page, '15-diary-safe-area');

    const trigger = button(page, 'Записать еду');
    await trigger.click();
    const sheet = page.getByRole('dialog', {name: 'Запись еды'});
    await expect(sheet).toBeFocused();
    // Restart the actual CSS animation, paused at reproducible sample times.
    let first = 0;
    for (const [index, time] of [0, 40, 100, 200, 320].entries()) {
        const y = await sheet.evaluate((node, at) => {
            const css = getComputedStyle(node).animationName;
            node.style.animationName = 'none';
            void node.offsetHeight;
            node.style.animationName = css;
            const animation = node.getAnimations()[0];
            animation.pause();
            animation.currentTime = at;
            return node.getBoundingClientRect().top;
        }, time);
        if (!index) first = y;
        if (time === 320) expect(first - y).toBeGreaterThan(32);
        await page.screenshot({path: test.info().outputPath('motion-' + index + '.png'), scale: 'css'});
    }
    await sheet.evaluate(node => { node.style.animationName = ''; node.getAnimations().forEach(animation => animation.finish()); });
    const sheetBounds = (await sheet.boundingBox());
    await drag(180, sheetBounds.y + 16, 0, 145);
    await expect(sheet).toHaveCount(0);
    await expect(trigger).toBeFocused();

    await trigger.click();
    await sheet.evaluate(node=>Promise.all(node.getAnimations().map(animation=>animation.finished)));
    const composer = sheet.locator('.composer');
    const beforeRecording = await composer.boundingBox();
    await sheet.getByRole('button', {name: 'Записать голос'}).click();
    await expect(sheet.getByRole('button', {name: 'Остановить'})).toBeVisible();
    expect(Math.abs((await composer.boundingBox()).y - beforeRecording.y)).toBeLessThan(3);
    await expect(sheet.locator('.capture-meals')).toHaveAttribute('inert','');
    await capture(page, '16-voice');
    await sheet.getByRole('button', {name: 'Отменить запись'}).click();
    await expect(sheet.getByLabel('Опишите еду')).toBeVisible();
    await sheet.getByRole('button', {name: 'Добавить фото'}).click();
    await button(page, 'Сделать фото').click();
    const camera = page.getByRole('dialog', {name: 'Камера', exact: true});
    await expect(camera).toBeFocused();
    const shutter = camera.getByRole('button', {name: 'Сделать снимок'});
    await expect(shutter).toBeEnabled();
    await capture(page, '17-camera');
    await shutter.click();
    await expect(camera.getByAltText('Сделанное фото')).toBeVisible();
    await button(page, 'Использовать фото').click();
    await expect(sheet.getByAltText('Фото еды')).toHaveCount(1);

    await sheet.getByLabel('Опишите еду').fill('Тыква');
    // Simulate the shared geometry the real WebView reports when its keyboard opens.
    await page.evaluate(() => {
        document.documentElement.style.setProperty('--visible-height', '540px');
        document.documentElement.style.setProperty('--keyboard-inset', '304px');
    });
    await expect.poll(async () => {
        const {y, height} = await sheet.boundingBox();
        return y >= 35 && y + height <= 540;
    }).toBe(true);
    await fits(page);
    await capture(page, '18-capture-keyboard-geometry');
    await cdp.detach();
});

test('capture search, portion return and keyboard-only dismissal at enlarged text', async ({page}) => {
    const {api, open, profile} = await fixture(page, 70134);
    await profile();
    for (const name of ['Тыква с булгуром', 'Тефтели', 'Гречка', 'Рагу', 'Омлет', 'Рис', 'Винегрет']) {
        await api('meal_save', {food:{...food,name}});
    }
    await page.setViewportSize({width:320,height:740});
    await open();
    await page.evaluate(()=>document.documentElement.style.fontSize='125%');
    await fits(page);
    const trigger = button(page, 'Записать еду');
    await trigger.click();
    const sheet = page.getByRole('dialog',{name:'Запись еды'});
    await expect(sheet).toBeFocused();
    await page.keyboard.press('Tab');
    await expect(sheet.getByRole('button',{name:'Обратная связь'})).toBeFocused();
    const search = sheet.getByLabel('Поиск блюда');
    await search.fill('несуществующее');
    await expect(sheet.getByText('По вашему запросу ничего не найдено.')).toBeVisible();
    await search.fill('');
    const add = sheet.getByRole('button',{name:'Записать Тыква с булгуром'});
    await add.scrollIntoViewIfNeeded();
    const scrollTop = await sheet.evaluate(node=>node.scrollTop);
    await expect(sheet.getByRole('button',{name:'Закрыть',exact:true})).toBeInViewport();
    await fits(page);
    await add.click();
    await expect(page.getByRole('heading',{name:'Запись блюда'})).toBeFocused();
    await page.getByLabel('Количество',{exact:true}).fill('0');
    await expect(button(page,'Записать')).toBeDisabled();
    await button(page,'Назад').click();
    await expect(add).toBeFocused();
    expect(await sheet.evaluate(node=>node.scrollTop)).toBeCloseTo(scrollTop,0);
    await sheet.getByRole('button',{name:'Добавить фото'}).click();
    const photos = page.getByRole('dialog',{name:'Добавить фотографию'});
    await photos.getByRole('button',{name:'Обратная связь'}).click();
    const feedback = page.getByRole('dialog',{name:'Обратная связь'});
    await expect(feedback).toBeFocused();
    await expect(photos).not.toHaveAttribute('aria-modal','true');
    await page.keyboard.press('Escape');
    await expect(photos.getByRole('button',{name:'Обратная связь'})).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(sheet.getByRole('button',{name:'Добавить фото'})).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(trigger).toBeFocused();
    expect((await api('diary')).entries.filter(entry=>entry.kind==='food')).toEqual([]);
});

test('rapid send on a delayed recognition keeps a single request and a single write', async ({page}) => {
    const {api, open, profile} = await fixture(page,70135);
    await profile();
    let release;
    const wait = new Promise(resolve=>{release=resolve;});
    let requests=0;
    await page.route('**/api', async route=>{
        if (route.request().postDataJSON().action==='recognize') {
            requests++;
            await wait;
        }
        await route.fallback();
    });
    await open();
    await button(page, 'Записать еду').click();
    const sheet = page.getByRole('dialog',{name:'Запись еды'});
    const send = sheet.getByRole('button',{name:'Отправить'});
    await expect(send).toBeDisabled();
    await sheet.getByLabel('Опишите еду').fill('Салат из свёклы');
    await send.evaluate(node=>{node.click();node.click();});
    try {
        await expect.poll(()=>requests).toBe(1);
        await expect(send).toBeDisabled();
    } finally {
        release();
    }
    await expect(page.getByRole('heading',{name:'Проверка записи'})).toBeVisible();
    await button(page,'Записать').evaluate(node=>{node.click();node.click();});
    await expect(page.getByRole('heading',{name:'Дневник'})).toBeVisible();
    expect(requests).toBe(1);
    expect((await api('diary')).entries.filter(entry=>entry.data.name==='Салат из печёной свёклы')).toHaveLength(1);
});

test('capture offers working manual entry when recognition is unavailable', async ({page}) => {
    const {api, open, profile} = await fixture(page,70133);
    await profile();
    await page.route('**/api', async route=>{
        if (route.request().postDataJSON().action!=='bootstrap') {
            await route.fallback();
            return;
        }
        const response = await route.fetch();
        const json = await response.json();
        json.result.recognition = false;
        await route.fulfill({response,json});
    });
    await open();
    await button(page,'Записать еду').click();
    const sheet = page.getByRole('dialog',{name:'Запись еды'});
    await expect(sheet.getByText('Автоматическое распознавание сейчас недоступно.')).toBeVisible();
    await expect(sheet.getByLabel('Опишите еду')).toHaveCount(0);
    await sheet.getByRole('button',{name:'Ввести вручную'}).click();
    await page.getByLabel('Название').fill('Суп из тыквы');
    await page.getByLabel('Количество',{exact:true}).fill('120');
    for (const [label,value] of [['Калории, ккал','85'],['Белки, г','3'],['Жиры, г','3,5'],['Углеводы, г','10']]) {
        await page.getByLabel(label,{exact:true}).fill(value);
    }
    await button(page,'Готово').click();
    await button(page,'Записать').click();
    await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
    expect((await api('diary')).entries.find(entry=>entry.data.name==='Суп из тыквы')?.data.amount).toBe(120);
});

test('dictation retry preserves audio, resumes polling and never sends an edited draft', async ({page}) => {
    const {open, profile} = await fixture(page, 70144);
    await profile();
    const starts = [];
    let polls = 0;
    await page.route('**/api', async route => {
        const {action, data, generation, operation} = route.request().postDataJSON();
        const reply = result => route.fulfill({json: {generation, result}});
        if (action === 'voice_start') {
            starts.push({operation, audio: data.audio});
            if (starts.length === 4) return route.abort();
            return reply({id: String(starts.length)});
        }
        if (action === 'voice_status') {
            polls++;
            if (polls === 2) return route.fulfill({status: 400, json: {generation, error: 'Ошибка проверки'}});
            if (polls === 3) return reply({status: 'done', text: 'Четыре печенья'});
            return reply({status: 'failed', error: 'Ошибка расшифровки'});
        }
        if (action === 'voice_cancel') return reply({ok: true});
        return route.fallback();
    });
    await open();
    await button(page, 'Записать еду').click();
    const sheet = page.getByRole('dialog', {name: 'Запись еды'});
    const input = sheet.getByLabel('Опишите еду', {exact: true});
    const retry = button(sheet, 'Повторить');
    const record = async () => {
        await button(sheet, 'Записать голос').click();
        await expect(sheet.locator('.voice-level-track')).toBeVisible();
        await page.waitForTimeout(300);
    };
    await input.fill('Сок');
    await record();
    await button(sheet, 'Отправить').click();
    await expect(sheet.getByText('Ошибка расшифровки')).toBeVisible();
    await input.fill('Сок 150 мл');
    expect(starts).toHaveLength(1);
    await retry.click();
    await expect(sheet.getByText('Ошибка проверки')).toBeVisible();
    expect(starts).toHaveLength(2);
    expect(starts[0].audio.length).toBeGreaterThan(0);
    expect(starts[1].audio).toBe(starts[0].audio);
    expect(starts[1].operation).not.toBe(starts[0].operation);
    await retry.click();
    await expect(input).toHaveValue('Сок 150 мл\nЧетыре печенья');
    await expect(retry).toHaveCount(0);
    expect(starts).toHaveLength(2);
    await record();
    await button(sheet, 'Остановить').click();
    await expect(retry).toBeVisible();
    await button(sheet, 'Удалить аудиозапись').click();
    await expect(retry).toHaveCount(0);
    await expect(input).toHaveValue('Сок 150 мл\nЧетыре печенья');
    expect(starts).toHaveLength(3);
    await record();
    await button(sheet, 'Остановить').click();
    await expect.poll(() => starts.length).toBe(4);
    await button(sheet, 'Отменить запись').click();
    await page.waitForTimeout(700);
    await expect(retry).toHaveCount(0);
    expect(starts).toHaveLength(4);
    await expect(input).toHaveValue('Сок 150 мл\nЧетыре печенья');
});
