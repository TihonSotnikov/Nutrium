import { test, expect, type Page, type TestInfo } from '@playwright/test';
import { createHmac } from 'node:crypto';

const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true });
const back = (page: Page) => page.evaluate(() => (window as any).nativeBack());
const picture = async (page: Page, testInfo: TestInfo, name: string) => {
    await page.evaluate(async () => {
        await document.fonts.ready;
        await new Promise<void>((resolve) =>
            requestAnimationFrame(() => requestAnimationFrame(() => resolve())),
        );
        await Promise.all(
            document
                .getAnimations()
                .filter((animation) => animation.effect?.getTiming().iterations !== Infinity)
                .map((animation) => animation.finished.catch(() => undefined)),
        );
    });
    await page.screenshot({ path: testInfo.outputPath(name + '.png'), animations: 'disabled' });
};

async function fixture(page: Page, id: number, canRecognize = false) {
    const fields = { auth_date: String(Math.floor(Date.now() / 1000)), user: JSON.stringify({ id }) };
    const payload = Object.entries(fields)
        .sort()
        .map(([key, value]) => key + '=' + value)
        .join('\n');
    const key = createHmac('sha256', 'WebAppData').update('123456:browser-fixture').digest();
    const raw = new URLSearchParams({
        ...fields,
        hash: createHmac('sha256', key).update(payload).digest('hex'),
    }).toString();
    await page.route('https://telegram.org/js/telegram-web-app.js', (route) =>
        route.fulfill({
            contentType: 'application/javascript',
            body: `window.chromeColors={};
            window.Telegram={WebApp:{
              platform:'ios',isVersionAtLeast(){return true},initData:${JSON.stringify(raw)},
              ready(){},expand(){},BackButton:{show(){},hide(){},onClick(fn){window.nativeBack=fn},offClick(){}},
              setHeaderColor(color){chromeColors.header=color},setBackgroundColor(color){chromeColors.background=color},
              setBottomBarColor(color){chromeColors.bottom=color},
              enableClosingConfirmation(){},disableClosingConfirmation(){},isActive:true
            }};`,
        }),
    );
    if (canRecognize)
        await page.route('**/api', async (route) => {
            const request = route.request().postDataJSON();
            if (request.action === 'recognize') {
                const response = await route.fetch({
                    postData: JSON.stringify({
                        ...request,
                        action: 'new_food',
                        data: {
                            day: request.data.day,
                            items: [
                                {
                                    name: 'Йогурт с грушей',
                                    amount: 180,
                                    unit: 'g',
                                    basis_amount: 100,
                                    basis_unit: 'g',
                                    basis: { kcal: 98, protein: 4, fat: 4, carbs: 12 },
                                },
                            ],
                        },
                    }),
                });
                return route.fulfill({ response });
            }
            if (request.action !== 'bootstrap') return route.continue();
            const response = await route.fetch();
            const json = await response.json();
            json.result.recognition = true;
            json.result.voice = true;
            await route.fulfill({ response, json });
        });
    let generation = '';
    return async (action: string, data: Record<string, unknown> = {}) => {
        const response = await page.request.post('/api', {
            headers: { 'X-Telegram-Init-Data': raw },
            data: { action, data, generation, operation: crypto.randomUUID() },
        });
        const json = await response.json();
        expect(response.status(), json.error).toBe(200);
        generation = json.generation;
        return json.result;
    };
}

async function start(page: Page) {
    await page.goto('/?renderer=A');
    await expect(page.locator('html')).toHaveAttribute('data-nutrium-renderer', 'A');
}
async function fit(page: Page) {
    const geometry = await page.evaluate(() => ({
        document: document.documentElement.scrollWidth,
        viewport: window.innerWidth,
        active: [
            ...document.querySelectorAll<HTMLElement>(
                'button:not(:disabled), input:not(:disabled), textarea:not(:disabled)',
            ),
        ]
            .filter(
                (element) =>
                    !element.closest('[inert]') &&
                    !element.matches('.capture-backdrop, .weight-backdrop') &&
                    element.getClientRects().length,
            )
            .filter((element) => element.closest('.capture-meal-picker,.history-scroll') === null)
            .map((element) => element.getBoundingClientRect())
            .every((rect) => rect.left >= -1 && rect.right <= window.innerWidth + 1),
    }));
    expect(geometry.document).toBeLessThanOrEqual(geometry.viewport);
    expect(geometry.active).toBe(true);
}

test('ledger, capture, portion, review and camera stay usable across viewport widths', async ({
    page,
    context,
}, testInfo) => {
    const api = await fixture(page, 70124, true);
    const errors: string[] = [];
    page.on('pageerror', (error) => errors.push(error.message));
    await api('bootstrap');
    const profile = await api('profile_preview', {
        profile: {
            birth: '2000-01-01',
            sex: 'male',
            height: 180,
            weight: 75,
            goal: 'maintain',
            training: 'none',
            training_duration: 'none',
            everyday_routine: 'seated_mobile',
            zone: 'Europe/Moscow',
        },
    });
    await api('profile_confirm', {scope_version:1, id: profile.id, version: profile.version, use_target: true });
    await api('test_seed_history');
    const food = {
        name: 'Овсяная каша с черникой и греческим йогуртом',
        amount: 240,
        unit: 'g',
        basis_amount: 100,
        basis_unit: 'g',
        basis: { kcal: 165, protein: 7, fat: 5, carbs: 23 },
    };
    await api('meal_save', { food });
    const draft = await api('new_food', { items: [food] });
    await api('confirm', { id: draft.id, version: draft.version });

    await start(page);
    await expect(page.getByRole('heading', { name: 'Дневник', exact: true })).toBeVisible();
    for (const [width, height] of [
        [320, 720],
        [375, 812],
        [390, 844],
        [430, 932],
        [844, 390],
        [1024, 850],
    ]) {
        await page.setViewportSize({ width, height });
        await fit(page);
        await button(page, 'Записать еду').click();
        await expect(page.getByRole('dialog', { name: 'Запись еды' })).toBeFocused();
        await fit(page);
        await back(page);
        await expect(page.getByRole('dialog', { name: 'Запись еды' })).toHaveCount(0);
    }
    await page.setViewportSize({ width: 390, height: 844 });
    if (await button(page, 'Пропустить').isVisible()) await button(page, 'Пропустить').click();
    await picture(page, testInfo, 'diary');
    await button(page, 'Записать еду').click();
    const capture = page.getByRole('dialog', { name: 'Запись еды' });
    await picture(page, testInfo, 'capture');
    await capture.getByRole('button', { name: 'Записать ' + food.name, exact: true }).click();
    await expect(page.locator('[data-nutrium-action="portion.amount"]')).toBeVisible();
    await picture(page, testInfo, 'portion');
    await back(page);
    const addPhoto = capture.getByRole('button', { name: 'Добавить фото' });
    const pickerPromise = page.waitForEvent('filechooser');
    await addPhoto.click();
    await (await pickerPromise).setFiles([]);
    await page.evaluate(() => {
        (window as any).Telegram.WebApp.platform = 'android';
    });
    await addPhoto.click();
    const source = page.getByRole('dialog', { name: 'Добавить фотографию' });
    await expect(source).toBeFocused();
    await page.keyboard.press('Shift+Tab');
    await expect(source.getByRole('button', { name: 'Встроенная камера' })).toBeFocused();
    await page.keyboard.press('Tab');
    const feedbackButton = source.getByRole('button', { name: 'Обратная связь' });
    await expect(feedbackButton).toBeFocused();
    await page.keyboard.press('Enter');
    await expect(page.getByRole('dialog', { name: 'Обратная связь' })).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(feedbackButton).toBeFocused();
    await picture(page, testInfo, 'photo-choice');
    await source.getByRole('button', { name: 'Встроенная камера' }).click();
    const camera = page.getByRole('dialog', { name: 'Камера' });
    await expect(camera).toBeVisible();
    await expect(camera.getByRole('button', { name: 'Сделать снимок' })).toBeEnabled();
    await picture(page, testInfo, 'camera');
    await camera.getByRole('button', { name: 'Сделать снимок' }).click();
    await camera.getByRole('button', { name: 'Использовать фото' }).click();
    await expect(capture.getByAltText('Фото еды')).toBeVisible();
    await capture.getByRole('button', { name: 'Удалить фото 1' }).click();
    await capture.getByRole('button', { name: 'Ввести вручную' }).click();
    await expect(page.locator('main')).toHaveAttribute('data-nutrium-screen', 'review');
    await picture(page, testInfo, 'manual');
    await back(page);
    await expect(page.locator('main')).toHaveAttribute('data-nutrium-screen', 'diary');
    await button(page, 'Записать еду').click();
    await capture.getByRole('textbox', { name: 'Опишите еду' }).fill('Йогурт и груша, 180 г');
    await capture.getByRole('button', { name: 'Распознать' }).click();
    const recognized = page.getByLabel('Количество: Йогурт с грушей', { exact: true });
    await recognized.fill('150');
    await picture(page, testInfo, 'review');
    await button(page, 'Записать').click();
    await expect(page.locator('main')).toHaveAttribute('data-nutrium-screen', 'diary');
    const entries = (await api('diary')).entries.filter(
        (entry: any) => entry.data.name === 'Йогурт с грушей',
    );
    expect(entries).toHaveLength(1);
    expect(entries[0].data.amount).toBe(150);
    await button(page, 'Скрыть уведомление').click();
    await button(page, 'Статистика').click();
    await expect(page.getByRole('heading', { name: 'Калории и БЖУ', exact: true })).toBeVisible();
    const plot = page.getByRole('region', { name: 'Просмотр графика' }).last();
    await plot.focus();
    const plotOffset = () => plot.evaluate((node) => {
        const chart = node.closest('.chart-tile')!;
        return node.getBoundingClientRect().top - chart.getBoundingClientRect().top;
    });
    const beforeInspection = await plotOffset();
    await plot.press('ArrowLeft');
    const inspection = page.locator('.chart-selection.selection-active');
    await expect(inspection).toBeVisible();
    expect(await plotOffset()).toBeCloseTo(beforeInspection, 1);
    await plot.evaluate((node) => node.closest('.chart-tile')?.scrollIntoView({ block: 'center' }));
    await picture(page, testInfo, 'chart-inspection');
    await plot.press('Escape');
    await expect(inspection).toHaveCount(0);
    await plot.scrollIntoViewIfNeeded();
    const graph = (await plot.boundingBox())!;
    const point = { x: graph.x + graph.width * 0.6, y: graph.y + graph.height * 0.5 };
    const touch = await context.newCDPSession(page);
    await touch.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [point] });
    await expect(inspection).toBeVisible();
    const selected = page.locator('.selection-line');
    const heldIndex = await selected.getAttribute('data-selected-index');
    await touch.send('Input.dispatchTouchEvent', {
        type: 'touchMove',
        touchPoints: [{ x: point.x - graph.width * 0.3, y: point.y }],
    });
    await touch.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
    await expect(selected).not.toHaveAttribute('data-selected-index', heldIndex!);
    await expect(inspection).toBeVisible();
    await touch.detach();
    const nutritionPeriods = page.getByRole('group', { name: 'Период: Калории и БЖУ' });
    for (const name of ['День', 'Год', 'Месяц', 'Неделя']) {
        const period = nutritionPeriods.getByRole('button', { name, exact: true });
        await period.click();
        await expect(period).toHaveAttribute('aria-pressed', 'true');
        await expect(inspection).toHaveCount(0);
    }
    await page.evaluate(() => window.scrollTo(0, 0));
    await picture(page, testInfo, 'statistics');
    await button(page, 'Настройки').click();
    await expect(page.getByRole('heading', { name: 'Настройки', exact: true })).toBeVisible();
    await picture(page, testInfo, 'settings');
    await button(page, 'Приёмы пищи').click();
    await expect(page.getByRole('heading', { name: 'Приёмы пищи', exact: true })).toBeVisible();
    await fit(page);
    await picture(page, testInfo, 'meal-settings');
    await back(page);
    await button(page, 'Отчёты').click();
    await button(page, 'Сформировать отчёт за 7 дней').click();
    await expect(page.getByRole('heading', { name: 'Динамика веса' })).toBeVisible();
    await picture(page, testInfo, 'report-detail');
    expect(errors).toEqual([]);
});

test('capture keeps controls, search, scroll and focus stable through interrupted use', async ({
    page,
}, testInfo) => {
    const api = await fixture(page, 70141, true);
    await api('bootstrap');
    for (const name of ['Яблоко', 'Гречка с овощами', 'Перловая каша с грибами', 'Омлет со шпинатом', 'Суп с чечевицей', 'Творог с ягодами', 'Рис с печёными овощами']) {
        await api('meal_save', {
            food: {
                name,
                amount: 240,
                unit: 'g',
                basis_amount: 100,
                basis_unit: 'g',
                basis: { kcal: 165, protein: 7, fat: 5, carbs: 23 },
            },
        });
    }
    await page.setViewportSize({ width: 320, height: 720 });
    await start(page);
    if (await button(page, 'Пропустить').isVisible()) await button(page, 'Пропустить').click();
    await page.evaluate(() => (document.documentElement.style.fontSize = '20px'));

    const launch = button(page, 'Записать еду');
    await launch.click();
    const capture = page.getByRole('dialog', { name: 'Запись еды' });
    await expect(capture).toBeFocused();
    await fit(page);
    const compose = capture.getByRole('textbox', { name: 'Опишите еду' });
    const recognize = capture.getByRole('button', { name: 'Распознать' });
    const voice = capture.getByRole('button', { name: 'Записать голос' });
    await expect(recognize).toBeDisabled();
    const startX = (await voice.boundingBox())!.x;
    await compose.fill('Гречка с овощами');
    await expect(recognize).toBeEnabled();
    expect((await voice.boundingBox())!.x).toBe(startX);

    await picture(page, testInfo, 'capture-scaled');
    const beforeRecording = await capture.boundingBox();
    await voice.click();
    await expect(capture.getByText('Идёт запись голоса')).toBeVisible();
    await expect(capture.locator('.capture-meals')).toHaveAttribute('inert', '');
    expect(await capture.boundingBox()).toEqual(beforeRecording);
    await expect(capture.locator('.voice-levels')).toBeVisible();
    await picture(page, testInfo, 'voice-scaled');
    await capture.getByRole('button', { name: 'Отменить запись' }).click();
    await expect(compose).toHaveValue('Гречка с овощами');
    await expect(recognize).toBeEnabled();

    const search = capture.getByRole('searchbox', { name: 'Поиск блюда' });
    await search.fill('Несуществующее блюдо');
    await expect(capture.getByText('Блюда не найдены.')).toBeVisible();
    await search.fill('');
    const lastMeal = capture.getByRole('button', { name: /^Записать / }).last();
    await lastMeal.scrollIntoViewIfNeeded();
    const beforePortion = await capture.evaluate((node) => node.scrollTop);
    expect(beforePortion).toBeGreaterThan(0);
    await expect(capture.getByRole('button', { name: 'Закрыть', exact: true })).toBeInViewport();
    await picture(page, testInfo, 'capture-library-scaled');
    await lastMeal.click();
    await expect(page.locator('main')).toHaveAttribute('data-nutrium-screen', 'portion');
    await page.locator('[data-nutrium-action="portion.amount"]').fill('0');
    await expect(page.locator('[data-nutrium-action="portion.confirm"]')).toBeDisabled();
    await back(page);
    await expect(compose).toHaveValue('Гречка с овощами');
    await expect.poll(() => capture.evaluate((node) => node.scrollTop)).toBeCloseTo(beforePortion, 0);

    await capture.getByRole('button', { name: 'Закрыть', exact: true }).click();
    const confirm = page.getByRole('dialog', { name: 'Подтверждение' });
    await expect(confirm).toBeFocused();
    await confirm.getByRole('button', { name: 'Отмена', exact: true }).click();
    await expect(compose).toHaveValue('Гречка с овощами');
    await compose.fill('');
    await back(page);
    await expect(capture).toHaveCount(0);
    await expect(launch).toBeFocused();

    for (let i = 0; i < 2; i++) {
        await launch.press('Enter');
        await expect(capture).toBeFocused();
        await page.keyboard.press('Escape');
        await expect(capture).toHaveCount(0);
        await expect(launch).toBeFocused();
    }
    await expect(page.locator('.capture-scrim')).toHaveCount(0);
    expect(await page.evaluate(() => document.body.style.position)).toBe('');
});

test('scoped appearance restores neutral and reduced motion removes panel movement', async ({
    page,
}, testInfo) => {
    await fixture(page, 70141);
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await start(page);
    const root = page.locator('html');
    await expect(root).toHaveCSS('background-color', 'rgb(245, 240, 226)');
    await expect.poll(() => page.evaluate(() => (window as any).chromeColors.header)).toBe('#f5f0e2');
    const switchTo = (id: string) => page.evaluate((id) => (window as any).__nutriumRendererTest(id), id);

    await button(page, 'Настройки').click();
    await expect(page.locator('main')).toHaveAttribute('data-nutrium-screen', 'settings');
    expect(await switchTo('neutral')).toBe('switched');
    await expect(root).toHaveCSS('background-color', 'rgb(245, 246, 243)');
    expect(await switchTo('A')).toBe('switched');
    await expect(root).toHaveCSS('background-color', 'rgb(245, 240, 226)');
    await expect(page.locator('main')).toHaveAttribute('data-nutrium-screen', 'settings');
    await back(page);
    await button(page, 'Записать вес').click();
    const weight = page.getByRole('dialog', { name: 'Запись веса' });
    await expect(weight).toBeVisible();
    expect(
        await weight.evaluate((element) =>
            element
                .getAnimations({ subtree: true })
                .every((animation) => animation.effect?.getTiming().duration === 0),
        ),
    ).toBe(true);
    await picture(page, testInfo, 'weight');
    await weight.getByRole('textbox').fill('74,5');
    await weight.getByRole('button', { name: 'Записать', exact: true }).click();
    await expect(button(page, 'Изменить вес')).toContainText('74,5');
});

test('welcome, expired, legacy review and update retain their complete surface', async ({ page }, testInfo) => {
    await page.setViewportSize({ width: 320, height: 720 });
    await fixture(page, 70139);
    await start(page);
    const pilot = button(page, 'Продолжить');
    await expect(pilot).toBeVisible();
    await expect(page.getByText("Пожалуйста, прочитайте внимательно",{exact:true})).toBeVisible();
    await page.screenshot({path:"test-results/integration/pilot-A.png",fullPage:true,animations:"disabled"});
    await pilot.click();
    await expect(button(page, 'Начать')).toBeVisible();
    await picture(page, testInfo, 'welcome');
    await button(page, 'Начать').click();
    await expect(page.locator('main')).toHaveAttribute('data-nutrium-screen', 'onboarding');
    await fit(page);
    await picture(page, testInfo, 'onboarding');

    await page.unrouteAll({ behavior: 'wait' });
    await fixture(page, 70125);
    await start(page);
    await expect(button(page, 'Скачать свои данные')).toBeVisible();
    await fit(page);
    await picture(page, testInfo, 'expired');

    await page.unrouteAll({ behavior: 'wait' });
    await fixture(page, 70128);
    await start(page);
    await expect(page.getByText('Чтобы продолжить пользоваться Nutrium, проверьте профиль. Ваши записи сохранены.', { exact: true })).toBeVisible();
    await fit(page);
    await picture(page, testInfo, 'restricted');

    await page.unrouteAll({ behavior: 'wait' });
    await fixture(page, 70138);
    await start(page);
    const update = page.getByRole('dialog', { name: 'Что нового в Nutrium' });
    await expect(update).toBeVisible();
    await update.getByRole('button', { name: 'Понятно' }).click();
    await expect(update).toHaveCount(0);
});

test('touch reversal, day commit and nested Back follow shared motion', async ({
    page,
    context,
}, testInfo) => {
    await fixture(page, 70127, true);
    await page.setViewportSize({ width: 390, height: 844 });
    await start(page);
    const main = page.locator('main');
    const original = await main.getAttribute('data-nutrium-day');
    const touch = await context.newCDPSession(page);
    const gesture = async (
        x: number,
        y: number,
        deltas: [number, number][],
        verify?: () => Promise<void>,
    ) => {
        await touch.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x, y }] });
        for (const [dx, dy] of deltas) {
            await touch.send('Input.dispatchTouchEvent', {
                type: 'touchMove',
                touchPoints: [{ x: x + dx, y: y + dy }],
            });
        }
        await verify?.();
        await touch.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
    };
    await gesture(
        120,
        310,
        [
            [20, 0],
            [42, 0],
        ],
        async () => {
            await expect(main).toHaveClass(/gesture-moving/);
            expect(await main.evaluate((node) => Number.parseFloat(node.style.translate))).toBeGreaterThan(
                10,
            );
        },
    );
    await expect(main).toHaveAttribute('data-nutrium-day', original!);
    await expect(main).not.toHaveClass(/gesture-moving/);
    await gesture(120, 310, [
        [20, 0],
        [85, 0],
        [134, 0],
    ]);
    await expect(main).not.toHaveAttribute('data-nutrium-day', original!);
    await gesture(210, 310, [
        [-20, 0],
        [-81, 0],
        [-131, 0],
    ]);
    await expect(main).toHaveAttribute('data-nutrium-day', original!);

    await button(page, 'Настройки').click();
    await expect(main).toHaveAttribute('data-nutrium-screen', 'settings');
    await gesture(8, 320, [
        [22, 0],
        [90, 0],
        [145, 0],
    ]);
    await expect(main).toHaveAttribute('data-nutrium-screen', 'diary');

    await button(page, 'Записать еду').click();
    const capture = page.getByRole('dialog', { name: 'Запись еды' });
    const input = capture.getByRole('textbox', { name: 'Опишите еду' });
    await input.fill('Черновик для проверки');
    await back(page);
    const confirmation = page.getByRole('dialog', { name: 'Подтверждение' });
    await expect(confirmation).toBeFocused();
    await picture(page, testInfo, 'discard-confirmation');
    await confirmation.getByRole('button', { name: 'Отмена', exact: true }).click();
    await expect(input).toHaveValue('Черновик для проверки');
    await input.fill('');
    await expect(capture).toBeVisible();
    const box = (await capture.boundingBox())!;
    await gesture(box.x + 40, box.y + 20, [
        [0, 20],
        [0, 63],
        [0, 119],
    ]);
    await expect(capture).toHaveCount(0);
    await touch.detach();
});

test('profile, reports, privacy and feedback retain narrow and scaled layouts', async ({
    page,
}, testInfo) => {
    await fixture(page, 70129);
    await page.setViewportSize({ width: 320, height: 720 });
    await start(page);
    await page.evaluate(() => {
        document.documentElement.style.fontSize = '20px';
    });
    await button(page, 'Настройки').click();
    await fit(page);
    await button(page, 'Профиль').click();
    await expect(page.getByRole('heading', { name: 'Профиль', exact: true })).toBeVisible();
    await fit(page);
    await picture(page, testInfo, 'profile-scaled');
    await back(page);
    await button(page, 'Отчёты').click();
    await expect(page.getByRole('heading', { name: 'Отчёты', exact: true })).toBeVisible();
    await fit(page);
    await picture(page, testInfo, 'reports');
    await back(page);
    await button(page, 'Данные и конфиденциальность').click();
    await fit(page);
    await button(page, 'Очистить дневник').click();
    const confirmation = page.getByRole('dialog', { name: 'Подтверждение' });
    await expect(confirmation.getByRole('button', { name: 'Очистить', exact: true })).toHaveCSS(
        'background-color',
        'rgb(255, 217, 223)',
    );
    await fit(page);
    await picture(page, testInfo, 'clear-confirmation');
    await confirmation.getByRole('button', { name: 'Отмена', exact: true }).click();
    await expect(confirmation).toHaveCount(0);

    await button(page, 'Обратная связь').click();
    const feedback = page.getByRole('dialog', { name: 'Обратная связь' });
    await expect(feedback).toBeFocused();
    await feedback.getByRole('textbox').fill('Синтетический отзыв для проверки.');
    await fit(page);
    const attachment = page.waitForEvent('filechooser');
    await feedback.getByRole('button', { name: 'Прикрепить снимки' }).click();
    const picker = await attachment;
    expect(picker.isMultiple()).toBe(true);
    await picker.setFiles([]);
    await picture(page, testInfo, 'feedback');
    await feedback.getByRole('button', { name: 'Отправить' }).click();
    await expect(feedback).toHaveCount(0);
});
