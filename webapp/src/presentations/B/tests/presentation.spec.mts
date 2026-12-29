import {test, expect, type Page, type TestInfo} from '@playwright/test';
import {createHmac} from 'node:crypto';
import {syntheticWebKitMedia, touchInput} from '../../../../tests/mobile-input';

const button = (page:Page,name:string) => page.getByRole('button',{name,exact:true});
const heading = (page:Page,name:string) => page.getByRole('heading',{name,exact:true});
const switchTo = (page:Page,renderer:string) => page.evaluate(
    id => (window as Window & {__nutriumRendererTest?(id:string):Promise<string>}).__nutriumRendererTest?.(id),renderer
);
const app = (page:Page) => page.locator('html');
const nativeBack = (page:Page) => page.evaluate(() => (window as Window & {nativeBack?():void}).nativeBack?.());

async function fixture(page:Page,id:number,setup:false|'entries'|'history'=false) {
    const values={auth_date:String(Math.floor(Date.now()/1000)),user:JSON.stringify({id})};
    const check=Object.entries(values).map(([key,value])=>key+'='+value).join('\n');
    const secret=createHmac('sha256','WebAppData').update('123456:browser-fixture').digest();
    const raw=new URLSearchParams({...values,hash:createHmac('sha256',secret).update(check).digest('hex')}).toString();
    await page.route('https://telegram.org/js/telegram-web-app.js',route=>route.fulfill({
        contentType:'application/javascript',
        body:`window.Telegram={WebApp:{platform:'android',initData:${JSON.stringify(raw)},ready(){},expand(){},isVersionAtLeast(){return true},
            setHeaderColor(color){(window.nativeColors??={}).header=color},
            setBackgroundColor(color){(window.nativeColors??={}).background=color},
            setBottomBarColor(color){(window.nativeColors??={}).bottom=color},
            BackButton:{show(){},hide(){},onClick(fn){window.nativeBack=fn},offClick(){}},enableClosingConfirmation(){},disableClosingConfirmation(){},isActive:true}};`,
    }));
    let generation='';
    const api=async(action:string,data:Record<string,unknown>={})=>{
        const reply=await page.request.post('/api',{
            headers:{'X-Telegram-Init-Data':raw},
            data:{action,data,generation,operation:crypto.randomUUID()},
        });
        const payload=await reply.json();
        expect(reply.status(),payload.error).toBe(200);
        generation=payload.generation;
        return payload.result;
    };
    await api('bootstrap');
    if(setup){
        const preview=await api('profile_preview',{profile:{
            birth:'2000-01-01',sex:'male',height:180,weight:75,goal:'maintain',
            training:'none',training_duration:'none',everyday_routine:'seated_mobile',zone:'Europe/Moscow',
        }});
        await api('profile_confirm',{scope_version:1,id:preview.id,version:preview.version,use_target:true});
        if(setup==='history'){
            expect((await api('test_seed_history')).days).toBe(120);
            return {api};
        }
        const diary=await api('diary');
        const food={
            name:'Гречка с печёными шампиньонами, свежей зеленью и льняным маслом',
            amount:220,unit:'g',basis_amount:100,basis_unit:'g',
            basis:{kcal:192,protein:7,fat:8,carbs:23},
        };
        await api('meal_save',{food});
        for (const [index,name] of [food.name,'Омлет и ржаной тост','Кефир и груша'].entries()) {
            const draft=await api('new_food',{items:[{...food,name}],day:index===2?diary.previous.id:diary.id});
            await api('confirm',{id:draft.id,version:draft.version});
        }
        await page.route('**/api',async route=>{
            if(route.request().postDataJSON().action==='bootstrap'){
                const response=await route.fetch();
                const json=await response.json();
                json.result.recognition=true;
                await route.fulfill({response,json});
            } else if(route.request().postDataJSON().action==='recognize'){
                const body=route.request().postDataJSON();
                const items=[{...food,name:'Суп из чечевицы'},{...food,name:'Яблоко с корицей'}];
                const response=await route.fetch({postData:JSON.stringify({...body,action:'new_food',data:{day:body.data.day,items}})});
                await route.fulfill({response});
            } else await route.continue();
        });
        return {api,food};
    }
    return {api};
}

async function shot(page:Page,info:TestInfo,name:string,fullPage=false){
    await page.evaluate(()=>document.fonts.ready);
    await page.screenshot({path:info.outputPath(name+'.png'),animations:'disabled',fullPage});
}

async function fits(page:Page){
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
    await expect(page.locator('main')).toBeVisible();
}

test('ledger, capture, settings, statistics and appearance isolation',async({page},info)=>{
    await syntheticWebKitMedia(page);
    const errors:string[]=[];
    page.on('pageerror',error=>errors.push(error.message));
    const {api,food}=await fixture(page,70142,'entries');
    await page.goto('/?renderer=B');
    await expect(app(page)).toHaveAttribute('data-nutrium-renderer','B');
    await expect(heading(page,'Дневник')).toBeVisible();
    await shot(page,info,'diary-390');
    for (const width of [320,375,430,768,1024]){
        await page.setViewportSize({width,height:width===1024?600:844});
        await fits(page);
        await expect(button(page,'Записать еду')).toBeInViewport();
        if(width===320)await shot(page,info,'diary-320');
        if(width===768)await shot(page,info,'diary-tablet');
    }
    await page.setViewportSize({width:390,height:844});
    await button(page,'Следующий день').click();
    await expect(page.getByText('Завтра',{exact:true})).toBeVisible();
    await shot(page,info,'future');
    await button(page,'Предыдущий день').click();
    await expect(page.getByText('Сегодня',{exact:true})).toBeVisible();

    await button(page,'Записать еду').click();
    const capture=page.getByRole('dialog',{name:'Запись еды'});
    await expect(capture).toBeFocused();
    expect(await capture.evaluate(el=>el.getAnimations().length)).toBeGreaterThan(0);
    await shot(page,info,'capture');
    await capture.getByRole('button',{name:'Добавить фото',exact:true}).click();
    const source=page.getByRole('dialog',{name:'Добавить фотографию'});
    await expect(source).toBeFocused();
    await page.keyboard.press('Shift+Tab');
    await expect(source.getByRole('button',{name:'Выбрать из галереи'})).toBeFocused();
    await shot(page,info,'photo-source');
    await page.keyboard.press('Escape');
    await expect(source).toHaveCount(0);
    await expect(capture.getByRole('button',{name:'Добавить фото',exact:true})).toBeFocused();
    await capture.getByRole('button',{name:'Добавить фото',exact:true}).click();
    await source.getByRole('button',{name:'Сделать фото',exact:true}).click();
    const camera=page.getByRole('dialog',{name:'Камера',exact:true});
    await expect(camera.getByRole('button',{name:'Сделать снимок'})).toBeEnabled();
    await camera.getByRole('button',{name:'Сделать снимок'}).click();
    await expect(camera.getByAltText('Сделанное фото')).toBeVisible();
    await shot(page,info,'camera-review');
    await camera.getByRole('button',{name:'Закрыть камеру'}).click();
    await expect(capture.getByRole('button',{name:'Добавить фото',exact:true})).toBeFocused();

    await capture.getByRole('button',{name:'Записать '+food!.name,exact:true}).click();
    await expect(page.getByLabel('Количество',{exact:true})).toHaveValue('220');
    await shot(page,info,'portion');
    await nativeBack(page);
    await expect(capture).toBeVisible();
    await capture.getByRole('button',{name:'Ввести вручную'}).click();
    await expect(heading(page,'Проверка записи')).toBeVisible();
    await shot(page,info,'manual-entry');
    await nativeBack(page);
    await expect(heading(page,'Дневник')).toBeVisible();
    await expect(capture).toHaveCount(0);
    await button(page,'Записать еду').click();
    await capture.getByLabel('Опишите еду').fill('Суп и яблоко');
    await capture.getByRole('button',{name:'Отправить'}).click();
    await expect(heading(page,'Яблоко с корицей')).toBeVisible();
    await page.getByLabel('Количество: Суп из чечевицы').fill('160,5');
    await shot(page,info,'review');
    const card=heading(page,'Яблоко с корицей');
    await card.scrollIntoViewIfNeeded();
    const cardRect=(await card.boundingBox())!;
    const startX=cardRect.x+18;
    const startY=cardRect.y+10;
    await page.mouse.move(startX,startY);
    await page.mouse.down();
    await page.mouse.move(startX+96,startY,{steps:8});
    await expect(card.locator('xpath=ancestor::div[contains(@class,"swipe-track")]')).toHaveClass(/armed/);
    // Returning inside the original intent radius must disarm removal.
    await page.mouse.move(startX+3,startY);
    await expect(page.locator('.swipe-track.armed')).toHaveCount(0);
    await page.mouse.up();
    await expect(card).toBeVisible();
    expect(await page.evaluate(()=>String(getSelection()||''))).toBe('');
    const track=card.locator('xpath=ancestor::div[contains(@class,"swipe-track")]');
    await expect.poll(()=>track.locator('.swipe-card').evaluate(el=>el.getAnimations().length)).toBe(0);
    const settledCard=(await card.boundingBox())!;
    const nextX=settledCard.x+18,nextY=settledCard.y+10;
    await page.mouse.move(nextX,nextY);
    await page.mouse.down();
    await page.mouse.move(nextX+96,nextY,{steps:8});
    await expect(track).toHaveClass(/armed/);
    await page.mouse.up();
    await expect(card).toHaveCount(0);
    await button(page,'Записать').click();
    await expect(heading(page,'Дневник')).toBeVisible();
    const recognized=(await api('diary')).entries.filter((e:{kind:string;data:{name:string}})=>e.kind==='food'&&e.data.name==='Суп из чечевицы');
    expect(recognized).toHaveLength(1);
    expect(recognized[0].data.amount).toBe(160.5);


    await button(page,'Изменить вес').click();
    await expect(page.getByRole('dialog',{name:'Запись',exact:true})).toBeFocused();
    await shot(page,info,'weight');
    await nativeBack(page);
    await button(page,'Статистика').click();
    await expect(heading(page,'Статистика')).toBeVisible();
    await expect(heading(page,'Калории и БЖУ')).toBeVisible();
    await shot(page,info,'statistics',true);

    await button(page,'Настройки').click();
    await expect(heading(page,'Настройки')).toBeVisible();
    await shot(page,info,'settings',true);
    await button(page,'Начало дня').click();
    await expect(page.getByRole('slider',{name:'Начало дня'})).toBeVisible();
    await shot(page,info,'clock');
    await nativeBack(page);
    await button(page,'Данные и конфиденциальность').click();
    await button(page,'Очистить дневник').click();
    await expect(page.getByRole('dialog',{name:'Подтверждение'})).toBeFocused();
    await shot(page,info,'destructive');
    await page.keyboard.press('Escape');
    await nativeBack(page);
    const background=await app(page).evaluate(el=>getComputedStyle(el).backgroundColor);
    expect(await switchTo(page,'neutral')).toBe('switched');
    await expect(heading(page,'Настройки')).toBeVisible();
    expect(await app(page).evaluate(el=>getComputedStyle(el).backgroundColor)).not.toBe(background);
    expect(await switchTo(page,'B')).toBe('switched');
    await expect(heading(page,'Настройки')).toBeVisible();
    expect(await app(page).evaluate(el=>getComputedStyle(el).backgroundColor)).toBe(background);
    expect(await page.evaluate(()=>(window as Window & {nativeColors?:Record<string,string>}).nativeColors)).toEqual({
        header:'#f3f1e7',background:'#f3f1e7',bottom:'#f3f1e7',
    });
    expect(errors).toEqual([]);
});

test('welcome, onboarding and narrow reduced-motion dialog',async({page},info)=>{
    await page.emulateMedia({reducedMotion:'reduce'});
    await page.setViewportSize({width:320,height:740});
    await fixture(page,70140);
    await page.goto('/?renderer=B');
    await expect(app(page)).toHaveAttribute('data-nutrium-renderer','B');
    await expect(heading(page,'Nutrium')).toBeVisible();
    const start=button(page,'Начать');
    await expect(button(page,'Продолжить')).toBeVisible();
    await page.screenshot({path:'test-results/integration/pilot-B.png',fullPage:true,animations:'disabled'});
    await button(page,'Продолжить').click();
    await shot(page,info,'welcome',true);
    await expect(start).toBeVisible();
    await start.click();
    await expect(button(page,'Далее')).toBeVisible();
    await shot(page,info,'onboarding');
    await fits(page);
    await button(page,'Обратная связь').click();
    const feedback=page.getByRole('dialog',{name:'Обратная связь'});
    await expect(feedback).toBeFocused();
    await app(page).evaluate(node=>node.style.fontSize='125%');
    const send=feedback.getByRole('button',{name:'Отправить',exact:true});
    await send.scrollIntoViewIfNeeded();
    await expect(send).toBeInViewport();

    expect(await feedback.evaluate(el=>el.getAnimations().length)).toBe(0);
    await shot(page,info,'feedback-320');
});

test('historical chart inspection, reports and grouped meal diary',async({page},info)=>{
    await page.emulateMedia({reducedMotion:'reduce'});
    await page.setViewportSize({width:390,height:844});
    const {api}=await fixture(page,70124,'history');
    await page.goto('/?renderer=B');
    await expect(app(page)).toHaveAttribute('data-nutrium-renderer','B');
    await button(page,'Статистика').click();
    const tile=page.locator('.chart-tile').filter({has:heading(page,'Калории и БЖУ')});
    await tile.getByRole('button',{name:'Месяц',exact:true}).click();
    const plot=tile.getByRole('region',{name:/Просмотр графика/});
    await plot.focus();
    const initialPlot=await plot.boundingBox();
    await plot.press('End');
    const guide=tile.locator('[data-selected-index]');
    await expect(guide).toBeVisible();
    expect(await plot.boundingBox()).toEqual(initialPlot);
    const newest=await guide.getAttribute('data-selected-index');
    await plot.press('ArrowLeft');
    await expect(guide).toHaveAttribute('data-selected-index',String(Number(newest)-1));
    await expect(tile.locator('[aria-live=polite]')).toBeVisible();
    await plot.press('Escape');
    await expect(guide).toHaveCount(0);
    const latestRange=await tile.locator('.chart-range').textContent();
    await plot.press('PageUp');
    await expect(tile.locator('.chart-range')).not.toHaveText(latestRange!);
    await plot.scrollIntoViewIfNeeded();
    const rect=(await plot.boundingBox())!;
    await page.touchscreen.tap(rect.x+rect.width*.6,rect.y+rect.height*.5);
    await expect(guide).toBeVisible();
    await expect(tile.locator('.chart-selection')).not.toBeEmpty();
    await page.evaluate(()=>document.fonts.ready);
    await tile.screenshot({path:info.outputPath('chart-inspection.png'),animations:'disabled'});
    await plot.press('Escape');
    await expect(guide).toHaveCount(0);
    const rangeBeforePan=await tile.locator('.chart-range').textContent();
    const touchChart=await touchInput(page);
    const chartPoint=(fraction:number)=>({x:rect.x+rect.width*fraction,y:rect.y+rect.height*.5});
    await touchChart.send('touchStart',chartPoint(.45));
    await expect(guide).toBeVisible();
    const heldIndex=await guide.getAttribute('data-selected-index');
    await touchChart.send('touchMove',chartPoint(.68));
    await expect(guide).not.toHaveAttribute('data-selected-index',heldIndex!);
    await touchChart.send('touchEnd');
    if(touchChart.native){
        await touchChart.send('touchStart',chartPoint(.32));
        for(const fraction of [.45,.58,.71,.84])await touchChart.send('touchMove',chartPoint(fraction));
        await touchChart.send('touchEnd');
    }else{
        const from=chartPoint(.32),to=chartPoint(.84);
        await page.mouse.move(from.x,from.y);
        await page.mouse.down();
        await page.mouse.move(to.x,to.y,{steps:5});
        await page.mouse.up();
    }
    await expect(guide).toHaveCount(0);
    await expect(tile.locator('.chart-range')).not.toHaveText(rangeBeforePan!);
    await touchChart.detach();

    await button(page,'Отчёты').click();
    await expect(heading(page,'Отчёты')).toBeVisible();
    await button(page,'Сформировать отчёт за 7 дней').click();
    await expect(heading(page,'Вес')).toBeVisible();
    await shot(page,info,'report',true);
    await nativeBack(page);
    await nativeBack(page);
    await expect(heading(page,'Статистика')).toBeVisible();

    await button(page,'Настройки').click();
    await button(page,'Приёмы пищи').click();
    const grouped=page.getByRole('radio',{name:'По приёмам пищи'});
    await grouped.check();
    await expect(button(page,'Расписание')).toBeVisible();
    await shot(page,info,'meal-layout');
    await button(page,'Распределение калорий').click();
    await expect(heading(page,'Распределение калорий')).toBeVisible();
    await shot(page,info,'meal-distribution');
    await nativeBack(page);
    await nativeBack(page);
    await nativeBack(page);

    await button(page,'Дневник').click();
    const today=(await api('diary')).id;
    const screen=page.locator('[data-nutrium-screen=diary]');
    await expect(screen).toHaveAttribute('data-nutrium-day',today);
    const touch=await touchInput(page);
    const y=390;
    await touch.send('touchStart',{x:75,y});
    for(let x=95;x<=215;x+=20){
        await touch.send('touchMove',{x,y});
    }
    await touch.send('touchEnd');
    await touch.detach();
    await expect(screen).not.toHaveAttribute('data-nutrium-day',today);
    await expect(page.getByRole('button',{name:/^Добавить еду:/}).first()).toBeVisible();
    await shot(page,info,'grouped-diary',true);
});

test('sheet motion, safe areas and simulated keyboard height',async({page},info)=>{
    await page.setViewportSize({width:390,height:844});
    await fixture(page,70143,'entries');
    await page.goto('/?renderer=B');
    await expect(app(page)).toHaveAttribute('data-nutrium-renderer','B');
    await page.evaluate(()=>{
        const root=document.documentElement;
        root.style.setProperty('--tg-content-safe-area-inset-top','52px');
        root.style.setProperty('--tg-safe-area-inset-bottom','26px');
    });
    const main=page.locator('main');
    expect(parseFloat(await main.evaluate(node=>getComputedStyle(node).paddingTop))).toBeGreaterThanOrEqual(62);

    await button(page,'Следующий день').click();
    await expect(page.getByText('Завтра',{exact:true})).toBeVisible();
    await button(page,'Предыдущий день').click();
    await expect(page.getByText('Сегодня',{exact:true})).toBeVisible();

    await button(page,'Записать еду').click();
    const sheet=page.getByRole('dialog',{name:'Запись еды'});
    await expect(sheet).toBeFocused();
    const sheetMotion=await sheet.evaluate(node=>node.getAnimations().map(anim=>anim.effect?.getTiming().duration));
    expect(sheetMotion.some(duration=>typeof duration==='number'&&duration>0&&duration<300)).toBe(true);
    await sheet.getByLabel('Опишите еду').focus();
    await page.evaluate(()=>{
        const viewport=window.visualViewport!;
        Object.defineProperty(viewport,'height',{configurable:true,value:460});
        viewport.dispatchEvent(new Event('resize'));
    });
    await expect.poll(async()=> (await sheet.boundingBox())!.y+(await sheet.boundingBox())!.height).toBeLessThanOrEqual(461);
    await expect(sheet.getByLabel('Опишите еду')).toBeInViewport();
    await shot(page,info,'keyboard');
    await page.evaluate(()=>{
        const viewport=window.visualViewport!;
        Reflect.deleteProperty(viewport,'height');
        viewport.dispatchEvent(new Event('resize'));
    });
    await sheet.getByRole('button',{name:'Закрыть',exact:true}).click();
    await expect(sheet).toHaveCount(0);
    await expect(button(page,'Записать еду')).toBeFocused();
});

test('legacy profile requires review before diary access',async({page},info)=>{
    const {api}=await fixture(page,70128);
    await page.setViewportSize({width:320,height:740});
    await page.goto('/?renderer=B');
    await expect(app(page)).toHaveAttribute('data-nutrium-renderer','B');
    expect((await api('bootstrap')).profile_review_required).toBe(true);
    await expect(page.getByText('Чтобы продолжить пользоваться Nutrium, проверьте профиль. Ваши записи сохранены.')).toBeVisible();
    await expect(button(page,'Записать еду')).toHaveCount(0);
    await shot(page,info,'legacy-review');
    await fits(page);
});

test('expired access, export failure and retry',async({page},info)=>{
    await fixture(page,70125);
    await page.setViewportSize({width:320,height:740});
    let fail=true;
    await page.route('**/api',async route=>{
        if(route.request().postDataJSON().action==='export'&&fail){
            fail=false;
            await route.fulfill({status:400,json:{error:'Тестовая ошибка скачивания'}});
        } else await route.continue();
    });
    await page.goto('/?renderer=B');
    await expect(app(page)).toHaveAttribute('data-nutrium-renderer','B');
    await expect(page.getByText(/Доступ истёк/)).toBeVisible();
    await expect(button(page,'Очистить дневник')).toHaveCount(0);
    await shot(page,info,'expired');
    await button(page,'Скачать свои данные').click();
    await expect(page.getByRole('alert')).toHaveText('Тестовая ошибка скачивания');
    await shot(page,info,'export-error');
    const download=page.waitForEvent('download');
    await button(page,'Скачать свои данные').click();
    expect((await download).suggestedFilename()).toBe('nutrium-data.json');
});

test('pilot survey validation and draft survive Back',async({page},info)=>{
    const {api}=await fixture(page,70126);
    await page.setViewportSize({width:320,height:740});
    await page.goto('/?renderer=B');
    await expect(app(page)).toHaveAttribute('data-nutrium-renderer','B');
    await button(page,'Пройти опрос').click();
    await expect(heading(page,'Опрос')).toBeVisible();
    await button(page,'Далее').click();
    await expect(page.getByRole('alert')).toHaveText('Ответьте на обязательные вопросы.');
    const answer=page.locator('[data-question="previous_tracking"]').getByRole('button',{name:'Никогда',exact:true});
    await answer.click();await expect(answer).toHaveAttribute('aria-pressed','true');
    await expect.poll(async()=> (await api('bootstrap')).survey.draft?.previous_tracking).toBe('never');
    await button(page,'Назад').click();
    await expect(heading(page,'Дневник')).toBeVisible();
    await button(page,'Продолжить опрос').click();await expect(answer).toHaveAttribute('aria-pressed','true');
    await fits(page);await shot(page,info,'survey',true);
});

test('nested sheets follow focus order and the weight form keeps its actions in place',async({page},info)=>{
    await page.setViewportSize({width:320,height:680});
    const {api}=await fixture(page,70137,'entries');
    await page.goto('/?renderer=B');
    await expect(app(page)).toHaveAttribute('data-nutrium-renderer','B');
    const trigger=button(page,'Изменить вес');
    await trigger.click();
    const weight=page.getByRole('dialog',{name:'Запись',exact:true});
    const input=weight.getByRole('textbox',{name:'Новый вес, кг'});
    const save=weight.getByRole('button',{name:'Изменить вес',exact:true});
    await expect(save).toBeDisabled();
    await input.fill('75,4');
    await expect(save).toBeEnabled();
    await button(page,'Обратная связь').click();
    const feedback=page.getByRole('dialog',{name:'Обратная связь',exact:true});
    await expect(feedback).toBeFocused();
    const message=feedback.getByRole('textbox',{name:'Что вы хотите сообщить?'});
    await message.fill('Синтетическое замечание');
    expect(await weight.evaluate(el=>!!el.closest('[inert]'))).toBe(true);
    await shot(page,info,'nested-feedback');
    await page.keyboard.press('Escape');
    await expect(input).toHaveValue('75,4');
    await expect(input).toBeFocused();

    await shot(page,info,'weight-edit');
    await input.fill('ошибка');
    await expect(save).toBeDisabled();
    await expect(input).toHaveAttribute('aria-invalid','true');
    await expect(weight.getByText('Введите число, например 74,5.')).toBeVisible();

    await weight.getByRole('button',{name:'Удалить',exact:true}).click();
    const confirm=page.getByRole('dialog',{name:'Подтверждение'});
    await expect(confirm).toBeFocused();
    await expect(confirm.getByRole('heading',{name:'Удалить запись?'})).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(trigger).toBeFocused();
    await trigger.click();
    await expect(input).toHaveValue('75');
    await input.fill('75,4');
    await input.press('Enter');
    await expect(weight).toHaveCount(0);
    await expect(trigger).toBeFocused();
    expect((await api('diary')).entries.filter((e:{kind:string})=>e.kind==='weight').map((e:{data:{value:number}})=>e.data.value)).toEqual([75.4]);
});

test('capture scroll, interrupted drag and immediate reopen',async({page},info)=>{
    await page.setViewportSize({width:390,height:700});
    await fixture(page,70136,'entries');
    await page.goto('/?renderer=B');
    const trigger=button(page,'Записать еду');
    await trigger.click();
    const capture=page.getByRole('dialog',{name:'Запись еды'});
    const panel=page.locator('[data-nutrium-surface=capture]');
    await expect(capture).toBeFocused();
    await panel.evaluate(el=>Promise.all(el.getAnimations().map(anim=>anim.finished)));
    const resting=(await panel.boundingBox())!.y;
    const touch=await touchInput(page);
    const send=(type:'touchStart'|'touchMove'|'touchEnd'|'touchCancel',y?:number)=>touch.send(type,y===undefined?undefined:{x:110,y});
    let y=resting+34;
    await send('touchStart',y);
    await send('touchMove',y+22);
    await send('touchMove',y+42);
    await expect.poll(async()=> (await panel.boundingBox())!.y).toBeGreaterThan(resting+20);
    await send('touchCancel');
    await expect.poll(async()=>Math.abs((await panel.boundingBox())!.y-resting)).toBeLessThan(1);
    await expect(capture).toBeVisible();

    await page.setViewportSize({width:390,height:510});
    await expect.poll(()=>panel.evaluate(el=>el.scrollHeight-el.clientHeight)).toBeGreaterThan(0);
    await panel.evaluate(async el=>{
        if(el.scrollTop===el.scrollHeight-el.clientHeight)return;
        const ended=new Promise<void>(resolve=>el.addEventListener('scrollend',()=>resolve(),{once:true}));
        el.scrollTo({top:el.scrollHeight,behavior:'instant'});
        await ended;
    });
    await expect.poll(()=>panel.evaluate(el=>el.scrollTop)).toBeGreaterThan(0);
    const scrollBefore=await panel.evaluate(el=>el.scrollTop);
    // Observe the actual native scroll, including compositor momentum after
    // touchEnd. A zero scrollTop alone does not mean the touch scroll is over.
    await panel.evaluate(el=>{
        el.removeAttribute('data-test-scroll-ended');
        el.addEventListener('scrollend',()=>el.setAttribute('data-test-scroll-ended',''),{once:true});
    });
    y=(await panel.boundingBox())!.y+76;
    if(touch.native){
        await send('touchStart',y);
        for(let offset=16;offset<=112;offset+=16)await send('touchMove',y+offset);
        await expect.poll(()=>panel.evaluate(el=>el.scrollTop)).toBeLessThan(scrollBefore);
        await send('touchEnd');
    }else{
        // Mobile WebKit cannot inject a compositor swipe or wheel event.
        await page.keyboard.press('PageUp');
        await expect.poll(()=>panel.evaluate(el=>el.scrollTop)).toBeLessThan(scrollBefore);
    }
    await expect(panel).toHaveAttribute('data-test-scroll-ended','');
    await expect(capture).toBeVisible();

    // End the native scroll before starting the dismissal gesture. The
    // sticky heading supplies a non-editable hit target at the top.
    await panel.evaluate(async el=>{
        if(el.scrollTop===0)return;
        const ended=new Promise<void>(resolve=>el.addEventListener('scrollend',()=>resolve(),{once:true}));
        el.scrollTo({top:0,behavior:'instant'});
        await ended;
    });
    await expect.poll(()=>panel.evaluate(el=>el.scrollTop)).toBe(0);
    const title=capture.getByRole('heading',{name:'Запись еды',exact:true});
    const titleBox=(await title.boundingBox())!;
    y=titleBox.y+titleBox.height/2;
    await expect.poll(()=>page.evaluate(y=>document.elementFromPoint(110,y)?.closest('h2')?.textContent,y)).toBe('Запись еды');
    const top=(await panel.boundingBox())!.y;
    await send('touchStart',y);
    for(let offset=16;offset<=112;offset+=16)await send('touchMove',y+offset);
    await expect.poll(async()=> (await panel.boundingBox())!.y-top).toBeGreaterThan(80);
    await send('touchEnd');
    await expect(capture).toHaveCount(0);
    await expect(trigger).toBeFocused();
    await trigger.click();
    await expect(capture).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(trigger).toBeFocused();
    await trigger.click();
    await expect(capture).toBeFocused();
    await shot(page,info,'capture-short');
    await touch.detach();
});
