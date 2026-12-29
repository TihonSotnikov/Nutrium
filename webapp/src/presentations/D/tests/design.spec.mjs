import {createHmac} from 'node:crypto';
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
    await page.route('**/api', async route => {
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
