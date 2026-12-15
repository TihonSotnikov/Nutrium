import {test, expect} from '@playwright/test';

test('four real renderers synchronize independent mutations, scenarios and inputs', async ({page}) => {
    await page.goto('/lab');
    const panes = ['A', 'B', 'C', 'D'].map(id => page.frameLocator('iframe[title="Оформление ' + id + '"]'));
    const ready = async () => {
        await expect(page.locator('.device-status')).toHaveText(
            ['Готово', 'Готово', 'Готово', 'Готово'], {timeout: 45000},
        );
    };
    const scenario = async (value: string) => {
        await page.locator('#scenario').selectOption(value);
        await ready();
    };
    const screen = async (name: string) => {
        await Promise.all(panes.map(p => expect(p.locator('[data-nutrium-screen="' + name + '"]')).toBeVisible()));
    };
    await ready();
    const revision = await (await page.request.get('/lab/revision')).json();
    expect(revision.checkout).toBeTruthy();
    expect(revision.built_at).toBeTruthy();
    expect(revision.backend_changed).toBe(false);
    expect(revision.frontend_stale).toBe(false);
    await expect(page.locator('#revision')).toContainText('Сборка ');
    await page.route('**/lab/revision',route=>route.fulfill({json:{...revision,frontend_stale:true}}));
    await expect(page.locator('#revision')).toContainText('Сборка устарела');
    await page.unroute('**/lab/revision');
    await expect(page.locator('#revision')).toHaveText('Сборка '+revision.revision.slice(0,8));
    await screen('diary');
    await panes[0].locator('[data-nutrium-action="diary.previous"]').click();
    await Promise.all(panes.map(p => expect(p.locator('body')).toContainText('Вчера')));
    await panes[1].getByRole('button', {name: 'Статистика', exact: true}).click();
    await screen('stats');

    await scenario('onboarding');
    await panes[2].getByRole('textbox', {name: 'Рост, см'}).fill('182');
    await Promise.all(panes.map(p => expect(p.getByRole('textbox', {name: 'Рост, см'})).toHaveValue('182')));
    await panes[2].getByRole('textbox', {name: 'Текущий вес, кг'}).fill('84.2');
    await panes[2].getByRole('button', {name: 'Далее', exact: true}).click();
    await Promise.all(panes.map(p => expect(p.getByText('Какими тренировками вы занимаетесь?', {exact: true})).toBeVisible()));

    await scenario('weight');
    await panes[0].getByRole('textbox', {name: 'Вес, кг'}).fill('80.5');
    await panes[0].getByRole('button', {name: 'Записать', exact: true}).click();
    await Promise.all(panes.map(p => expect(p.locator('body')).toContainText('80,5')));

    await scenario('food');
    await panes[0].getByRole('dialog', {name: 'Запись еды'}).locator('textarea').fill('Гречка с курицей');
    await panes[0].getByRole('button', {name: 'Распознать', exact: true}).click();
    await screen('review');
    await panes[0].getByRole('button', {name: 'Записать', exact: true}).click();
    await screen('diary');
    await Promise.all(panes.map(p => expect(p.locator('body')).toContainText('Гречка с курицей')));

    await page.locator('#sync').uncheck();
    await panes[0].locator('[data-nutrium-action="diary.previous"]').click();
    await expect(panes[0].locator('body')).toContainText('Вчера');
    for (const p of panes.slice(1)) await expect(p.locator('body')).toContainText('Сегодня');
    await page.locator('#sync').check();
    await page.locator('#reset').click();
    await ready();
    await Promise.all(panes.map(p => expect(p.getByRole('dialog', {name: 'Запись еды'})).toBeVisible()));
    await Promise.all(panes.map(p => expect(p.locator('body')).not.toContainText('Гречка с курицей')));
    await ready();
});
