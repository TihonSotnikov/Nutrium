import {test, expect, type Page, type TestInfo} from '@playwright/test';
import {createHmac, randomUUID} from 'node:crypto';
import {syntheticWebKitMedia, touchInput} from '../../../../tests/mobile-input';

const button = (page: Page, name: string) => page.getByRole('button', {name, exact:true});
const heading = (page: Page, name: string) => page.getByRole('heading', {name, exact:true});
const surface = (page: Page) => page.locator('[data-nutrium-screen]');
const profile = {
    birth:'2000-01-01', sex:'male', height:180, weight:75, goal:'maintain',
    training:'none', training_duration:'none', everyday_routine:'seated_mobile', zone:'Europe/Moscow',
};
const food = {
    name:'Овсяная каша с черникой и греческим йогуртом', amount:240, unit:'g',
    basis_amount:100, basis_unit:'g', basis:{kcal:154, protein:6, fat:5, carbs:21},
};

async function account(page: Page, id: number, recognition = false, platform = 'ios', start?: string) {
    const fields = {auth_date:String(Math.floor(Date.now()/1000)), user:JSON.stringify({id}), ...(start?{start_param:start}:{})};
    const check = Object.entries(fields).sort().map(([key,value])=>key+'='+value).join('\n');
    const secret = createHmac('sha256','WebAppData').update('123456:browser-fixture').digest();
    const raw = new URLSearchParams({...fields,hash:createHmac('sha256',secret).update(check).digest('hex')}).toString();
    await page.route('https://telegram.org/js/telegram-web-app.js', route => route.fulfill({
        contentType:'application/javascript',
        body:'window.Telegram={WebApp:{platform:'+JSON.stringify(platform)+',isActive:true,initData:'+JSON.stringify(raw)+
            ',initDataUnsafe:'+JSON.stringify({start_param:start})+',ready(){},expand(){},BackButton:{show(){},hide(){},onClick(fn){window.nativeBack=fn},offClick(){}}}};',
    }));
    if (recognition) await page.route('**/api', async route => {
        if (route.request().postDataJSON().action!=='bootstrap') return route.continue();
        const response = await route.fetch();
        const json = await response.json();
        json.result.recognition=true;
        json.result.voice=true;
        await route.fulfill({response,json});
    });
    let generation = '';
    return async (action: string, data: Record<string,unknown> = {}) => {
        const response = await page.request.post('/api',{
            headers:{'X-Telegram-Init-Data':raw},
            data:{action,data,generation,operation:randomUUID()},
        });
        const payload = await response.json();
        expect(response.status(),payload.error).toBe(200);
        generation=payload.generation;
        return payload.result;
    };
}

async function evidence(page: Page, info: TestInfo, name: string, fullPage = false) {
    await page.screenshot({path:info.outputPath(name+'.png'), fullPage, animations:'disabled'});
}

async function fits(page: Page, width: number, height: number) {
    await page.setViewportSize({width,height});
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    const clipped = await surface(page).locator('button:visible, h1:visible, h2:visible, input:visible').evaluateAll(elements =>
        elements.filter(node => {
            const box=node.getBoundingClientRect();
            const style=getComputedStyle(node);
            return box.left < -1 || box.right > innerWidth + 1 ||
                (style.overflowX==='visible' && node.scrollWidth>node.clientWidth+2 && !node.classList.contains('settings-switch'));
        }).map(node=>node.getAttribute('aria-label')||node.textContent?.trim()));
    expect(clipped).toEqual([]);
}

async function swipe(page: Page, x: number, y: number, dx: number, dy: number, options?: {cancel?:boolean; hold?:boolean; beforeRelease?:()=>Promise<void>}) {
    const touch=await touchInput(page);
    await touch.send('touchStart',{x,y});
    if(options?.hold)await expect(page.locator('.chart-selection')).toBeVisible();
    for (let step=1;step<=7;step++) {
        await touch.send('touchMove',{x:x+step*dx/7,y:y+step*dy/7});
    }
    await options?.beforeRelease?.();
    await touch.send(options?.cancel?'touchCancel':'touchEnd');
    await touch.detach();
}

test('welcome and questionnaire on a narrow phone', async ({page},info) => {
    await account(page,70123);
    await page.goto('/?renderer=C');
    await expect(button(page,'Продолжить')).toBeVisible();
    await page.screenshot({path:'test-results/integration/pilot-C.png',fullPage:true,animations:'disabled'});
    await button(page,'Продолжить').click();
    await expect(page.locator('.nutrium-startup')).toHaveCount(0);
    await expect(heading(page,'Nutrium')).toBeVisible();
    await evidence(page,info,'welcome',true);
    await button(page,'Начать').click();
    await expect(heading(page,'Какая у вас цель по весу?')).toBeVisible();
    await fits(page,320,720);
    await evidence(page,info,'questionnaire');
});

test('layout, data, chart inspection and appearance isolation', async ({page,browserName},info) => {
    const api=await account(page,70124);
    await api('bootstrap');
    const estimate=await api('profile_preview',{profile});
    await api('profile_confirm',{scope_version:1,id:estimate.id,version:estimate.version,use_target:true});
    await api('test_seed_history');
    const today=await api('diary');
    await api('confirm_food',{day:today.id,items:[food,{...food,name:'Тост с авокадо',amount:150}]});
    await page.goto('/?renderer=C');
    await expect(surface(page)).toHaveAttribute('data-nutrium-day',today.id);
    for (const [width,height] of [[320,720],[375,812],[390,844],[430,932],[844,390],[1024,900]]) await fits(page,width,height);
    await fits(page,390,844);
    const skip=button(page,'Пропустить');
    if (await skip.isVisible()) await skip.click();
    await evidence(page,info,'diary');
    await button(page,'Следующий день').click();
    await expect(surface(page)).toHaveAttribute('data-nutrium-day',today.next.id);
    await swipe(page,95,250,130,0);
    await expect(surface(page)).toHaveAttribute('data-nutrium-day',today.id);
    await button(page,'Статистика').click();
    const chart=page.locator('.chart-tile').last();
    const plot=chart.getByRole('region',{name:/Просмотр графика/});
    await expect(plot).toBeVisible();
    const currentDate = today.date.split('-').reverse().join('.');
    await expect(chart.locator('.chart-range')).toContainText(currentDate);
    await page.setViewportSize({width:390,height:1130});
    await evidence(page,info,'history');
    await page.setViewportSize({width:390,height:844});
    await expect(chart.locator('.chart-range')).toContainText(currentDate);
    await plot.press('Enter');
    await expect(chart.locator('.chart-selection')).toBeVisible();
    const initial=await chart.locator('.chart-inspection').getAttribute('data-selected-index');
    await plot.press('ArrowLeft');
    await expect(chart.locator('.chart-inspection')).not.toHaveAttribute('data-selected-index',initial!);
    await plot.press('Escape');
    await expect(chart.locator('.chart-selection')).toHaveCount(0);
    const scrollBefore=await plot.evaluate(node=>node.scrollLeft);
    await plot.press('Enter');
    for(let i=0;i<8;i++)await plot.press('ArrowLeft');
    await expect.poll(()=>plot.evaluate(node=>node.scrollLeft)).toBeLessThan(scrollBefore);
    await expect(chart.locator('.chart-selection')).toBeVisible();
    await evidence(page,info,'history-inspection');
    await plot.press('Escape');
    await chart.getByRole('button',{name:'Год',exact:true}).click();
    await plot.press('Enter');
    for(let i=0;i<14;i++)await plot.press('ArrowLeft');
    await expect(chart.locator('.chart-selection')).toBeVisible();
    await chart.getByRole('button',{name:'Неделя',exact:true}).click();
    await expect(chart.locator('.chart-range')).toContainText(currentDate);
    if(browserName==='chromium'){
        await plot.scrollIntoViewIfNeeded();
        const plotBox=(await plot.boundingBox())!;
        const plotX=plotBox.x+plotBox.width*.3,plotY=plotBox.y+plotBox.height*.45;
        await swipe(page,plotX,plotY,90,0,{hold:true});
        await expect(chart.locator('.chart-selection')).toBeVisible();
        await swipe(page,plotX,plotY,90,0);
        await expect.poll(()=>plot.evaluate(node=>node.scrollLeft)).toBeLessThan(scrollBefore);
        await expect(chart.locator('.chart-selection')).toHaveCount(0);
    }
    await button(page,'Отчёты').click();
    const generate=button(page,'Сформировать отчёт за 7 дней');
    await expect(generate).toBeVisible();
    await generate.click();
    await expect(heading(page,'Вес')).toBeVisible();
    await evidence(page,info,'report',true);
    await button(page,'Назад').click();
    await button(page,'Назад').click();
    await button(page,'Настройки').click();
    await expect(heading(page,'Настройки')).toBeVisible();
    await fits(page,320,720);
    await page.evaluate(()=>document.documentElement.style.fontSize='125%');
    await fits(page,320,720);
    await page.evaluate(()=>document.documentElement.style.removeProperty('font-size'));
    await fits(page,390,844);
    await evidence(page,info,'settings',true);
    const switchTo=(id: string) => page.evaluate(id=>(window as Window & {__nutriumRendererTest?(id:string):Promise<string>}).__nutriumRendererTest?.(id),id);
    const cColor=await page.locator('html').evaluate(node=>getComputedStyle(node).backgroundColor);
    expect(await switchTo('neutral')).toBe('switched');
    const neutralColor=await page.locator('html').evaluate(node=>getComputedStyle(node).backgroundColor);
    expect(neutralColor).not.toBe(cColor);
    expect(await switchTo('C')).toBe('switched');
    expect(await page.locator('html').evaluate(node=>getComputedStyle(node).backgroundColor)).toBe(cColor);
    expect(await switchTo('neutral')).toBe('switched');
    expect(await page.locator('html').evaluate(node=>getComputedStyle(node).backgroundColor)).toBe(neutralColor);
    expect((await api('diary')).entries.filter((entry:{kind:string})=>entry.kind==='food')).toHaveLength(2);
});

test('capture stack, keyboard focus, touch dismissal and reduced motion', async ({page},info) => {
    await syntheticWebKitMedia(page);
    const api=await account(page,70142,true,'android');
    await api('bootstrap');
    const estimate=await api('profile_preview',{profile});
    await api('profile_confirm',{scope_version:1,id:estimate.id,version:estimate.version,use_target:true});
    await api('meal_save',{food});
    await page.goto('/?renderer=C');
    const launch=button(page,'Записать еду');
    await launch.focus();
    await launch.press('Enter');
    const capture=page.getByRole('dialog',{name:'Запись еды'});
    await expect(capture).toBeFocused();
    expect(await capture.evaluate(node=>getComputedStyle(node).animationName)).toBe('nutrium-c-sheet');
    if (process.env.NUTRIUM_DESIGN_RECORD) {
        const overlay=page.locator('.capture-overlay');
        const times=[0,20,40,65,95,130,180,260];
        for (const time of times) {
            await overlay.evaluate((node,time)=>{
                for (const animation of node.getAnimations({subtree:true})) {
                    if (!(animation instanceof CSSAnimation) || !['nutrium-c-fade','nutrium-c-sheet'].includes(animation.animationName)) continue;
                    animation.pause();
                    animation.currentTime=time;
                }
            },time);
            // Capture the real animation at known times for a reproducible motion sample.
            await page.screenshot({path:info.outputPath('motion-'+time+'.png'),scale:'css'});
        }
        await overlay.evaluate(node=>node.getAnimations({subtree:true}).forEach(animation=>animation.play()));
    }
    await evidence(page,info,'capture');
    await page.keyboard.press('Tab');
    await expect(capture.getByRole('button',{name:'Закрыть'})).toBeFocused();
    await capture.getByLabel('Опишите еду').fill('Незавершённая запись');
    await capture.getByRole('button',{name:'Добавить фото'}).press('Enter');
    const source=page.getByRole('dialog',{name:'Добавить фотографию'});
    await expect(source).toBeFocused();
    await evidence(page,info,'photo-source');
    await button(page,'Обратная связь').click();
    const feedback=page.getByRole('dialog',{name:'Обратная связь'});
    await expect(feedback).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(feedback).toHaveCount(0);
    await expect(source).toBeFocused();
    await source.getByRole('button',{name:'Отмена'}).click();
    await expect(capture.getByRole('button',{name:'Добавить фото'})).toBeFocused();
    await capture.getByRole('button',{name:'Добавить фото'}).click();
    await source.getByRole('button',{name:'Сделать фото',exact:true}).click();
    const camera=page.getByRole('dialog',{name:'Камера',exact:true});
    await expect(camera).toBeFocused();
    const shutter=camera.getByRole('button',{name:'Сделать снимок',exact:true});
    await expect(shutter).toBeEnabled();
    await camera.getByRole('button').last().focus();
    await page.keyboard.press('Tab');
    await expect(button(page,'Обратная связь')).toBeFocused();
    await page.keyboard.press('Enter');
    await expect(feedback).toBeFocused();
    await feedback.getByRole('textbox').fill('Синтетический отзыв');
    await evidence(page,info,'camera-feedback');
    await feedback.getByRole('button',{name:'Закрыть'}).click();
    await expect(camera.getByRole('button').last()).toBeFocused();
    await expect(shutter).toBeEnabled();
    await evidence(page,info,'camera');
    await page.setViewportSize({width:844,height:390});
    await evidence(page,info,'camera-landscape');
    await expect(shutter).toBeInViewport();
    await page.setViewportSize({width:390,height:844});
    await shutter.click();
    await expect(camera.getByAltText('Сделанное фото')).toBeVisible();
    await camera.getByRole('button',{name:'Использовать фото',exact:true}).click();
    await expect(capture.getByAltText('Фото еды')).toBeVisible();
    await capture.getByRole('button',{name:'Удалить фото 1'}).click();
    await capture.getByRole('button',{name:'Записать голос'}).click();
    const cancelRecording=capture.getByRole('button',{name:'Отменить запись'});
    await expect(cancelRecording).toBeVisible();
    await cancelRecording.click();
    await page.keyboard.press('Escape');
    const confirmation=page.getByRole('dialog',{name:'Подтверждение'});
    await expect(confirmation).toBeFocused();
    await confirmation.getByRole('button',{name:'Отмена'}).click();
    await expect(capture.getByLabel('Опишите еду')).toHaveValue('Незавершённая запись');
    await capture.getByLabel('Опишите еду').fill('');
    await capture.getByRole('button',{name:'Записать '+food.name}).click();
    await expect(page.getByLabel('Количество',{exact:true})).toHaveValue('240');
    await page.getByLabel('Количество',{exact:true}).fill('120,5');
    await fits(page,320,720);
    await evidence(page,info,'portion');
    await button(page,'Записать').click();
    await expect(capture).toBeVisible();
    await expect(capture.getByRole('button',{name:'Закрыть'})).toBeEnabled();
    const grip=capture.locator('.sheet-grip');
    await grip.scrollIntoViewIfNeeded();
    const box=(await grip.boundingBox())!;
    const translate=()=>capture.evaluate(node=>node.style.translate);
    await swipe(page,box.x+box.width/2,box.y+box.height/2,0,45,{
        cancel:true,
        beforeRelease:async()=>{
            await expect.poll(translate).toBe('0px 45px');
            await evidence(page,info,'sheet-drag',false);
        },
    });
    await expect.poll(translate).toBe('');
    await expect(capture).toBeVisible();
    if(process.env.NUTRIUM_DESIGN_RECORD){
        const times=[0,24,52,90,142,200];
        await capture.evaluate(node=>{
            for(const animation of node.getAnimations()){
                if(animation instanceof CSSAnimation)continue;
                animation.pause();
            }
        });
        for(const time of times){
            await capture.evaluate((node,time)=>{
                for(const animation of node.getAnimations()){
                    if(!(animation instanceof CSSAnimation))animation.currentTime=time;
                }
            },time);
            await page.screenshot({path:info.outputPath('return-'+time+'.png'),scale:'css'});
        }
        await capture.evaluate(node=>node.getAnimations().forEach(animation=>animation.finish()));
    }
    await grip.scrollIntoViewIfNeeded();
    const settled=(await grip.boundingBox())!;
    await swipe(page,settled.x+settled.width/2,settled.y+settled.height/2,0,126);
    await expect(capture).toHaveCount(0);
    expect((await api('diary')).entries.find((entry:{data:{name:string}})=>entry.data.name===food.name)?.data.amount).toBe(120.5);
    await page.emulateMedia({reducedMotion:'reduce'});
    await launch.click();
    await expect(capture).toBeFocused();
    expect(await capture.evaluate(node=>getComputedStyle(node).animationDuration)).toBe('0s');
    await page.keyboard.press('Escape');
    await expect(launch).toBeFocused();
});

test('capture keeps text and the selected list usable in a compressed visual viewport', async ({page},info) => {
    const api=await account(page,70143,true);
    await api('bootstrap');
    const estimate=await api('profile_preview',{profile});
    await api('profile_confirm',{scope_version:1,id:estimate.id,version:estimate.version,use_target:true});
    for(let i=1;i<=9;i++)await api('meal_save',{food:{...food,name:food.name+' '+i}});
    await page.goto('/?renderer=C');
    const launch=button(page,'Записать еду');
    await launch.click();
    const capture=page.getByRole('dialog',{name:'Запись еды'});
    const field=capture.getByLabel('Опишите еду');
    await field.fill('Незавершённая запись');
    await page.evaluate(()=>{
        Object.defineProperty(window.visualViewport,'height',{configurable:true,value:278});
        window.visualViewport!.dispatchEvent(new Event('resize'));
    });
    await expect.poll(()=>capture.evaluate(node=>Math.round(node.getBoundingClientRect().bottom))).toBe(278);
    await expect.poll(()=>field.evaluate(node=>Math.round(node.getBoundingClientRect().bottom))).toBeLessThan(278);
    await evidence(page,info,'compressed-viewport');
    await page.evaluate(()=>{
        Reflect.deleteProperty(window.visualViewport!,'height');
        window.visualViewport!.dispatchEvent(new Event('resize'));
    });
    const listTarget=capture.getByRole('button',{name:'Записать '+food.name+' 9',exact:true});
    await listTarget.scrollIntoViewIfNeeded();
    const top=await capture.evaluate(node=>node.scrollTop);
    expect(top).toBeGreaterThan(0);
    await listTarget.click();
    await expect(page.getByLabel('Количество',{exact:true})).toHaveValue('240');
    await button(page,'Назад').click();
    await expect(field).toHaveValue('Незавершённая запись');
    await expect.poll(()=>capture.evaluate((node,expected)=>Math.abs(node.scrollTop-expected),top)).toBeLessThanOrEqual(1);
    await expect.poll(()=>capture.evaluate(node=>{
        const header=node.querySelector('.capture-header')!;
        return Math.abs(header.getBoundingClientRect().top-node.getBoundingClientRect().top);
    })).toBeLessThan(1);
    await capture.getByRole('button',{name:'Закрыть'}).click();
    await page.getByRole('dialog',{name:'Подтверждение'}).getByRole('button',{name:'Отмена',exact:true}).click();
    await expect(field).toHaveValue('Незавершённая запись');
});

test('pending recognition keeps its capture surface and records only after review', async ({page},info) => {
    const api=await account(page,70135,true);
    await api('bootstrap');
    const estimate=await api('profile_preview',{profile});
    await api('profile_confirm',{scope_version:1,id:estimate.id,version:estimate.version,use_target:true});
    await api('meal_save',{food});
    const release=Promise.withResolvers<void>();
    let submissions=0;
    await page.route('**/api',async route=>{
        const body=route.request().postDataJSON();
        if(body.action==='recognize'){
            submissions++;
            const response=await route.fetch({postData:JSON.stringify({...body,action:'new_food',data:{day:body.data.day,items:[food]}})});
            expect(response.ok()).toBe(true);
            const result=await response.json();
            // The test server already has the final revision. Acknowledge the preceding one.
            return route.fulfill({response,json:{...result,result:{...result.result,version:result.result.version-1,processing:true}}});
        }
        if(body.action==='drafts'&&submissions)await release.promise;
        await route.fallback();
    });
    await page.goto('/?renderer=C');
    await button(page,'Записать еду').click();
    const capture=page.getByRole('dialog',{name:'Запись еды'});
    await capture.getByLabel('Опишите еду').fill('Овсяная каша, 240 г');
    const before=(await capture.boundingBox())!.height;
    try {
        await capture.getByRole('button',{name:'Отправить',exact:true}).dblclick({delay:20});
        await expect(capture.getByRole('status')).toContainText('Распознаём блюдо');
        await expect(capture.getByRole('button',{name:'Записать '+food.name,exact:true})).toHaveCount(0);
        // The recognition sheet follows its current content rather than the previous composer height.
        await expect.poll(async()=>before-(await capture.boundingBox())!.height).toBeGreaterThan(50);
        expect(submissions).toBe(1);
        expect((await api('diary')).entries.filter((entry:{kind:string})=>entry.kind==='food')).toHaveLength(0);
        await evidence(page,info,'recognition-pending');
    } finally {
        release.resolve();
    }
    await expect(heading(page,food.name)).toBeVisible();
    await button(page,'Записать').click();
    await expect(button(page,'Записать еду')).toBeVisible();
    expect((await api('diary')).entries.filter((entry:{kind:string})=>entry.kind==='food')).toHaveLength(1);
});

test('legacy profile review, expired export and destructive cancellation', async ({page},info) => {
    await account(page,70128);
    await page.goto('/?renderer=C');
    await expect(page.getByText('Чтобы продолжить пользоваться Nutrium, проверьте профиль. Ваши записи сохранены.')).toBeVisible();
    await expect(button(page,'Записать еду')).toHaveCount(0);
    await evidence(page,info,'legacy-review');
    await page.unroute('https://telegram.org/js/telegram-web-app.js');
    const api=await account(page,70125);
    await page.goto('/?renderer=C');
    await expect(page.getByText(/Доступ истёк/)).toBeVisible();
    await expect(page.locator('html')).toHaveAttribute('data-nutrium-renderer','C');
    await fits(page,320,720);
    await evidence(page,info,'expired');
    const download=page.waitForEvent('download');
    await button(page,'Скачать свои данные').click();
    expect((await download).suggestedFilename()).toBe('nutrium-data.json');
    await button(page,'Удалить аккаунт').click();
    const dialog=page.getByRole('dialog',{name:'Подтверждение'});
    await expect(dialog).toBeFocused();
    await evidence(page,info,'destructive-confirmation');
    await dialog.getByRole('button',{name:'Отмена',exact:true}).click();
    expect((await api('bootstrap')).access).toBe('expired');
});

test('weight reminder, manual review and meal schedule validation', async ({page},info) => {
    const api=await account(page,70141,false,'ios','weight');
    await page.goto('/?renderer=C');
    const weight=page.getByRole('dialog',{name:'Запись веса'});
    await expect(weight).toBeVisible();
    await weight.getByLabel('Вес, кг').fill('74,5');
    await weight.getByRole('button',{name:'Записать',exact:true}).click();
    await expect(weight).toHaveCount(0);
    await page.reload();
    await expect(heading(page,'Дневник')).toBeVisible();
    await expect(weight).toHaveCount(0);
    await api('bootstrap');
    const day=await api('diary');
    expect(day.entries.find((entry:{kind:string})=>entry.kind==='weight')?.data.value).toBe(74.5);
    await button(page,'Записать еду').click();
    await button(page,'Ввести вручную').click();
    await page.getByLabel('Название',{exact:true}).fill('Тыквенный суп с имбирём');
    await page.getByLabel('Количество',{exact:true}).fill('150');
    for (const [label,value] of [['Калории, ккал','90'],['Белки, г','3'],['Жиры, г','2'],['Углеводы, г','15']]) {
        await page.getByLabel(label,{exact:true}).fill(value);
    }
    await button(page,'Готово').click();
    await expect(heading(page,'Тыквенный суп с имбирём')).toBeVisible();
    await evidence(page,info,'review');
    await button(page,'Записать').click();
    await expect(page.getByRole('button',{name:/Тыквенный суп с имбирём/})).toBeVisible();
    await button(page,'Настройки').click();
    await button(page,'Приёмы пищи').click();
    const grouped=page.getByRole('radio',{name:'По приёмам пищи'});
    await grouped.click();
    await expect(grouped).toBeChecked();
    await button(page,'Распределение калорий').click();
    await page.getByRole('spinbutton',{name:'Доля: Завтрак'}).fill('26');
    await expect(button(page,'Сохранить')).toBeDisabled();
    await fits(page,320,720);
    await evidence(page,info,'meal-distribution',true);
    await button(page,'Назад').click();
    const dialog=page.getByRole('dialog',{name:'Подтверждение'});
    await expect(dialog).toBeFocused();
    await dialog.getByRole('button',{name:'Выйти',exact:true}).click();
    await expect(heading(page,'Приёмы пищи')).toBeVisible();
    const plan=(await api('bootstrap')).meal_plan;
    expect(plan.enabled).toBe(true);
    expect(plan.periods.find((period:{id:string})=>period.id==='breakfast').share).toBe(25);
});
