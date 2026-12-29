import {test, expect, type Page} from '@playwright/test';
import {createHmac} from 'node:crypto';
import {readFile} from 'node:fs/promises';

test.use({timezoneId:'Europe/Moscow'});
const token='123456:browser-fixture';
const proposal='a'.repeat(32), stale='b'.repeat(32), cancelProposal='c'.repeat(32);
const sleep=(ms:number)=>new Promise(resolve=>setTimeout(resolve,ms));
function signed(id:number,start?:string){
 const fields:Record<string,string>={auth_date:String(Math.floor(Date.now()/1000)),user:JSON.stringify({id})};
 if(start)fields.start_param=start;
 const secret=createHmac('sha256','WebAppData').update(token).digest();
 const check=Object.entries(fields).sort().map(([k,v])=>k+'='+v).join('\n');
 return new URLSearchParams({...fields,hash:createHmac('sha256',secret).update(check).digest('hex')}).toString();
}
async function launch(page:Page,id:number,start?:string,platform?:string){
 const raw=signed(id,start);
 await page.route('https://telegram.org/js/telegram-web-app.js',route=>route.fulfill({contentType:'application/javascript',body:`window.Telegram={WebApp:{platform:${JSON.stringify(platform)},initData:${JSON.stringify(raw)},initDataUnsafe:${JSON.stringify({start_param:start})},ready(){},expand(){},BackButton:{show(){},hide(){},onClick(fn){window.nativeBack=fn},offClick(){}},enableClosingConfirmation(){window.closingConfirmation=true},disableClosingConfirmation(){window.closingConfirmation=false},isActive:true}};`}));
 let generation='';
 const request=async(action:string,data:Record<string,unknown>={})=>{
   const response=await page.request.post('/api',{headers:{'X-Telegram-Init-Data':raw},data:{action,data,generation,operation:crypto.randomUUID()}});
   const payload=await response.json();
   if(response.ok())generation=payload.generation;
   return {status:response.status(),result:payload.result,error:payload.error};
 };
 const api=async(action:string,data:Record<string,unknown>={})=>{
   const response=await request(action,data);
   expect(response.status,response.error).toBe(200);
   return response.result;
 };
 return {api,request};
}
const button=(page:Page,name:string)=>page.getByRole('button',{name,exact:true});
const heading=(page:Page,name:string)=>page.getByRole('heading',{name,exact:true});
const dialog=(page:Page)=>page.getByRole('dialog',{name:'Подтверждение'});
test('weight reminder opens only once; manual entry remains available',async({page})=>{
 const {api}=await launch(page,70141,'weight');
 const sheet=page.getByRole('dialog',{name:'Запись веса',exact:true});
 await page.goto('/');
 await expect(sheet).toBeVisible();
 await sheet.getByRole('button',{name:'Отменить'}).click();
 await expect(sheet).toHaveCount(0);
 await page.reload();
 await expect(heading(page,'Дневник')).toBeVisible();
 await expect(sheet).toHaveCount(0);
 await button(page,'Записать вес').click();
 await expect(sheet).toBeVisible();
 await sheet.getByLabel('Вес, кг').fill('74,5');
 await sheet.getByRole('button',{name:'Записать',exact:true}).click();
 await expect(sheet).toHaveCount(0);
 await api('bootstrap');
 expect((await api('diary')).entries.find((e:any)=>e.kind==='weight').data.value).toBe(74.5);
 await page.reload();
 await expect(heading(page,'Дневник')).toBeVisible();
 await expect(page.getByRole('dialog',{name:'Запись',exact:true})).toHaveCount(0);
 await expect(sheet).toHaveCount(0);
 await button(page,'Изменить вес').click();
 await expect(page.getByRole('dialog',{name:'Запись',exact:true})).toBeVisible();
});
async function survey(page:Page){
 await page.getByRole('button',{name:/^(Пройти|Продолжить) опрос$/}).click();
 await expect(heading(page,'Опрос')).toBeVisible();
}
async function narrow(page:Page){
 await page.setViewportSize({width:320,height:844});
 expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
}
async function screenshot(page:Page,name:string){await page.screenshot({path:'test-results/r04-'+name+'.png',fullPage:true});}

test('admin panel: Telegram identity, provider filters, feedback and authorization',async({page})=>{
 const {api,request}=await launch(page,70129,undefined,'android');
 await page.goto('/');await expect(heading(page,'Дневник')).toBeVisible();await api('bootstrap');
 expect((await request('admin_status')).result.unlocked).toBe(true);
 await button(page,'Настройки').click();await button(page,'Админ-панель').click();
 const panel=page.locator('[data-admin-panel]');
 await expect(panel.getByLabel('Пароль')).toHaveCount(0);
 await expect(panel.getByRole('heading',{name:'Расходы на API'})).toBeVisible();
 await panel.getByRole('button',{name:'Указать текущий баланс',exact:true}).click();
 await panel.getByLabel('Текущий баланс, PnP').fill('11');
 await panel.getByRole('button',{name:'Сохранить баланс',exact:true}).click();
 await expect(panel.getByText('Последний подтверждённый вручную баланс: 11 PnP',{exact:false})).toBeVisible();
 await panel.getByRole('button',{name:'Добавить пополнение',exact:true}).click();
 await panel.getByLabel('Пополнение, PnP').fill('1,5');
 await panel.getByRole('button',{name:'Учесть пополнение',exact:true}).click();
 await expect(panel.getByText('12,5 PnP',{exact:true})).toBeVisible();
 await expect(panel.getByText('Пополнения после сверки: 1,5 PnP',{exact:false})).toBeVisible();
 const total=panel.locator('[data-expense-total]');
 await expect(total).toContainText('4,50');
 const filters=panel.locator('.expense-filters');
 await filters.getByRole('button',{name:'Nodul',exact:true}).click();await expect(total).toContainText('3,25');
 await filters.getByRole('button',{name:'Polza',exact:true}).click();await expect(total).toContainText('0,75');
 await filters.getByRole('button',{name:'RouterAI',exact:true}).click();await expect(total).toContainText('0,00');
 await filters.getByRole('button',{name:'Nodul',exact:true}).click();await expect(total).toContainText('1,25');
 await panel.getByRole('button',{name:'День',exact:true}).click();await expect(total).toContainText('1,25');
 await panel.getByRole('button',{name:'Месяц',exact:true}).click();await expect(total).toContainText('1,25');
 await narrow(page);await screenshot(page,'admin-expenses');
 // Exercise unknown, estimated-only and genuinely zero costs without live providers.
 await page.route('**/api',async route=>{
   const action=route.request().postDataJSON().action;
   if(!['admin_expenses','admin_provider_stats'].includes(action)){await route.fallback();return;}
   const response=await route.fetch();const json=await response.json();
   const unknown={reported:0,estimated:0,unknown:1,estimated_count:0,calls:1,failed:1,pending:0,median_ms:null};
   const estimated={...unknown,estimated:0.3,estimated_count:1};
   const zero={...unknown,unknown:0,failed:0};
   if(action==='admin_expenses'){
     const sample=json.result.buckets.find((b:any)=>b.date===json.result.today)||json.result.buckets[0];
     json.result.buckets=[{...sample,provider:'nodul',...unknown},{...sample,provider:'polza',...estimated},{...sample,provider:'routerai',...zero}];
   }else json.result={nodul:unknown,polza:estimated,routerai:zero};
   await route.fulfill({response,json});
 });
 await panel.getByRole('button',{name:'Обновить',exact:true}).click();
 await expect(total).toHaveText('Нет данных');
 await expect(panel.getByText('Без подтверждённой стоимости: 1 · без оценки: 1',{exact:true}).first()).toBeVisible();
 const providerCard=(name:string)=>panel.locator('.panel.stack').filter({has:page.getByRole('heading',{name,exact:true})});
 await expect(providerCard('Polza')).toContainText('оценка 0,30 ₽');
 await expect(providerCard('RouterAI')).toContainText('0,00 ₽');
 await filters.getByRole('button',{name:'RouterAI',exact:true}).click();
 await expect(total).toContainText('0,00');
 await panel.getByRole('button',{name:'Состояние',exact:true}).click();
 await expect(panel.getByRole('heading',{name:'Состояние системы'})).toBeVisible();
 await expect(panel.getByText('Нет свежих данных сервера. Состояние компонентов неизвестно.')).toBeVisible();
 await narrow(page);
 await page.route('**/api',async route=>{
   if(route.request().postDataJSON().action!=='admin_system_status'){await route.fallback();return;}
   const response=await route.fetch();const json=await response.json();const now=new Date().toISOString();
   json.result.oldest_expired_lease_seconds=190;
   json.result.host={observed_at:now,services:{miniapp:'healthy',bot:'healthy',database:'healthy',worker:'unhealthy'},memory:{total:1024**3,available:256*1024**2},disk:{total:10*1024**3,available:1024**3},backup_at:now};
   await route.fulfill({response,json});
 });
 await panel.getByRole('button',{name:'Обновить',exact:true}).click();
 await expect(panel.getByText('Не пройдена',{exact:true})).toBeVisible();
 await expect(panel.getByText('190 сек.',{exact:true})).toHaveClass(/\bwarning\b/);
 await expect(panel.getByRole('heading',{name:'Ресурсы сервера'})).toBeVisible();
 await narrow(page);await screenshot(page,'admin-system-status');
 await panel.getByRole('button',{name:'Тестировщики',exact:true}).click();await expect(panel.getByText('Начали тестирование',{exact:true})).toBeVisible();
 await expect(panel.getByText(/7 календарных дней, включая сегодня \(UTC\)/)).toBeVisible();
 // Keep the real API schema but exercise the mixed-version presentation.
 await page.route('**/api',async route=>{
   if(route.request().postDataJSON().action!=='admin_surveys'){await route.fallback();return;}
   const response=await route.fetch();const json=await response.json();const created=new Date().toISOString();
   json.result.participants=[{id:'current',chat:'70200',survey:'completed'},{id:'started',chat:'70201',survey:'started'},{id:'legacy',chat:'70202',survey:'completed_legacy'},{id:'early',chat:'70203',survey:'not_due'}];
   const answers={_version:2,previous_tracking:'never',visual_preference:['A','B','C','D'],feature_awareness:{stats:'known'},unused_reason:{}};
   json.result.responses=[{owner:'current',created,answers},{owner:'legacy',created,answers:{...answers,_version:1}}];
   await route.fulfill({response,json});
 });
 await panel.getByRole('button',{name:'Опросы',exact:true}).click();await expect(panel.getByText('Рейтинг оформлений',{exact:true})).toBeVisible();
 await expect(panel.getByText('1 из 2 завершили',{exact:true})).toBeVisible();
 await expect(panel.getByText('Завершили предыдущую версию: 1',{exact:true})).toBeVisible();
 await expect(panel.getByText('Полных рейтингов — 1. Учитывается только внешний вид, без оценки удобства.',{exact:true})).toBeVisible();
 await expect(panel.getByText('Вели ли вы дневник питания до Nutrium? · 1/1',{exact:true})).toBeVisible();
 await expect(panel.getByText('Почему вы не пользовались известными вам функциями? · 0/1',{exact:true})).toBeVisible();
 await panel.getByRole('button',{name:'ID 70202 · Предыдущая версия',exact:true}).click();
 await expect(panel.getByText('Ответы предыдущей версии анкеты',{exact:true})).toBeVisible();
 await panel.getByRole('button',{name:'Отзывы',exact:true}).click();await expect(panel.getByText('Отзывов пока нет.')).toBeVisible();
 const long='Длинный синтетический отзыв. '.repeat(60)+'Конец отзыва.';
 await button(page,'Обратная связь').click();
 const form=page.getByRole('dialog',{name:'Обратная связь'});
 await form.getByRole('textbox').fill(long);
 await form.locator('input[type=file]').setInputFiles({name:'synthetic.png',mimeType:'image/png',buffer:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a0yQAAAAASUVORK5CYII=','base64')});
 await form.getByRole('checkbox',{name:'Приложить диагностические данные'}).uncheck();
 const optedOut=page.waitForRequest(r=>r.url().endsWith('/api')&&r.postDataJSON().action==='feedback');
 await form.getByRole('button',{name:'Отправить',exact:true}).click();
 expect((await optedOut).postDataJSON().data).toMatchObject({text:long,diagnostics:null,images:[expect.any(String)]});
 await expect(form).toHaveCount(0);
 let truncated=true;
 await page.route('**/api',async route=>{
   const body=route.request().postDataJSON();
   if(body.action!=='admin_feedback'||!body.data?.with_status){await route.fallback();return;}
   const response=await route.fetch();const json=await response.json();
   if(truncated)json.result.truncated=true;
   await route.fulfill({response,json});
 });
 await panel.getByRole('button',{name:'Обновить',exact:true}).click();
 const warning=panel.getByText('Показаны только 1000 последних отзывов. Более ранние отзывы не входят в список и фильтры.');
 await expect(warning).toBeVisible();
 await panel.getByRole('combobox',{name:'Оформление',exact:true}).selectOption('A');
 await expect(panel.getByText('В загруженном списке нет подходящих отзывов.')).toBeVisible();
 await panel.getByRole('combobox',{name:'Оформление',exact:true}).selectOption('');
 await expect(panel.getByAltText('Снимок пользователя')).toHaveCount(0);
 truncated=false;
 await panel.getByRole('button',{name:'Обновить',exact:true}).click();
 await expect(warning).toHaveCount(0);
 await panel.locator('.admin-list').filter({hasText:'Длинный синтетический отзыв'}).click();
 await expect(panel.getByText(long,{exact:true})).toBeVisible();await expect(panel.getByAltText('Снимок пользователя')).toBeVisible();
 await panel.getByText('Диагностика',{exact:true}).click();await expect(panel.getByText('Диагностические данные не приложены.')).toBeVisible();
 const rows=await api('admin_feedback');expect(rows).toHaveLength(1);
 expect((await api('admin_feedback_detail',{id:rows[0].id})).data.text).toBe(long);
 await panel.getByRole('button',{name:'Удалить отзыв',exact:true}).click();await panel.getByRole('button',{name:'Подтвердить удаление'}).click();await expect(panel.getByText('Отзывов пока нет.')).toBeVisible();
 await button(page,'Обратная связь').click();
 await expect(form.getByRole('checkbox',{name:'Приложить диагностические данные'})).toBeChecked();
 await form.getByText('Посмотреть, что будет приложено').click();
 const preview=JSON.parse(await form.locator('pre').innerText());
 expect(preview).toMatchObject({schema:1,telegram:{platform:'android',os:'Android'}});
 await form.getByRole('textbox').fill('Отзыв с диагностикой');
 const optedIn=page.waitForRequest(r=>r.url().endsWith('/api')&&r.postDataJSON().action==='feedback');
 await form.getByRole('button',{name:'Отправить',exact:true}).click();
 expect((await optedIn).postDataJSON().data.diagnostics).toEqual(preview);
 await expect(form).toHaveCount(0);
 await panel.getByRole('button',{name:'Обновить',exact:true}).click();
 await panel.locator('.admin-list').filter({hasText:'Отзыв с диагностикой'}).click();
 const [attached]=await api('admin_feedback');
 const detail=await api('admin_feedback_detail',{id:attached.id});
 expect(detail.data.context).toEqual(preview);
 await panel.getByText('Диагностика',{exact:true}).click();
 expect(JSON.parse(await panel.locator('pre').innerText())).toEqual(preview);
 await page.evaluate(()=>Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async(text:string)=>{(window as any).copiedFeedback=text;}}}));
 await panel.getByRole('button',{name:'Скопировать отчёт'}).click();
 await expect(panel.getByText('Отчёт скопирован.')).toBeVisible();
 const copied=await page.evaluate(()=>JSON.parse((window as any).copiedFeedback));
 expect(copied).toMatchObject({id:attached.id,text:'Отзыв с диагностикой',context:preview,attachments:0});
 expect(copied).not.toHaveProperty('miniapp_images');
 await panel.getByRole('button',{name:'Удалить отзыв',exact:true}).click();await panel.getByRole('button',{name:'Подтвердить удаление'}).click();await expect(panel.getByText('Отзывов пока нет.')).toBeVisible();
 await page.unroute('https://telegram.org/js/telegram-web-app.js');const other=await launch(page,70130);await page.goto('/');await expect(heading(page,'Дневник')).toBeVisible();await other.api('bootstrap');
 await button(page,'Настройки').click();await expect(button(page,'Админ-панель')).toHaveCount(0);
 expect((await other.request('admin_feedback')).status).toBe(400);
 expect((await other.request('admin_expenses')).status).toBe(400);
 expect((await other.request('admin_system_status')).status).toBe(400);
});

test('expired access: loading, export retry, cancellation and deletion',async({page})=>{
 const {api,request}=await launch(page,70125);
 let first=true,fail=true;
 const actions:string[]=[];
 await page.route('**/api',async route=>{
   const action=route.request().postDataJSON().action;actions.push(action);
   if(action==='bootstrap'&&first){first=false;await sleep(600);}
   if(action==='export'&&fail){fail=false;await route.fulfill({status:400,json:{error:'Тестовая ошибка скачивания'}});}
   else await route.continue();
 });
 await page.goto('/');
 await expect(page.getByLabel('Загрузка',{exact:true})).toBeVisible();
 await expect(page.getByText(/Доступ истёк/)).toBeVisible();
 await page.evaluate(async()=>{
   const response=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json','X-Telegram-Init-Data':(window as any).Telegram.WebApp.initData},body:JSON.stringify({action:'bootstrap',data:{}})});
   const {generation}=await response.json();
   await new Promise<void>((resolve,reject)=>{
     const req=indexedDB.open('nutrium-food-draft',1);
     req.onupgradeneeded=()=>req.result.createObjectStore('drafts');
     req.onerror=()=>reject(req.error);
     req.onsuccess=()=>{const db=req.result;const tx=db.transaction('drafts','readwrite');tx.objectStore('drafts').put({savedAt:Date.now(),text:'Synthetic unfinished input'},generation);tx.oncomplete=()=>{db.close();resolve();};tx.onerror=()=>reject(tx.error);};
   });
 });
 const localDraftCount=()=>page.evaluate(()=>new Promise<number>((resolve,reject)=>{const req=indexedDB.open('nutrium-food-draft',1);req.onerror=()=>reject(req.error);req.onsuccess=()=>{const db=req.result;const count=db.transaction('drafts').objectStore('drafts').count();count.onsuccess=()=>{resolve(count.result);db.close();};count.onerror=()=>reject(count.error);};}));
 await page.reload();
 await expect(page.getByText(/Доступ истёк/)).toBeVisible();
 expect(await localDraftCount()).toBe(1);
 await narrow(page);
 await expect(button(page,'Очистить дневник')).toHaveCount(0);
 await expect(button(page,'Назад')).toHaveCount(0);
 expect(actions).not.toContain('abandon_food');
 await screenshot(page,'expired');
 await button(page,'Скачать свои данные').click();
 await expect(page.getByRole('alert')).toHaveText('Тестовая ошибка скачивания');
 const download=page.waitForEvent('download');
 await button(page,'Скачать свои данные').click();
 const file=await download;
 expect(file.suggestedFilename()).toBe('nutrium-data.json');
 expect(JSON.parse(await readFile((await file.path())!,'utf8')).profile).not.toBeNull();
 await api('bootstrap');
 expect((await request('diary')).status).toBe(400);
 await button(page,'Удалить аккаунт').click();
 await dialog(page).getByRole('button',{name:'Отмена',exact:true}).click();
 expect((await api('bootstrap')).access).toBe('expired');
 await button(page,'Удалить аккаунт').click();
 await dialog(page).getByRole('button',{name:'Удалить',exact:true}).click();
 await expect(page.getByText('Аккаунт в Nutrium удалён.')).toBeVisible();
 await expect.poll(localDraftCount).toBe(0);
 expect((await api('bootstrap')).profile).toBeNull();
});

test('former tester: privacy only, export and deletion after admission revocation',async({page})=>{
 const {api,request}=await launch(page,70173,'food');
 const actions:string[]=[];
 await page.route('**/api',async route=>{actions.push(route.request().postDataJSON().action);await route.continue();});
 // Cover the shared neutral renderer and a production assigned appearance.
 for(const path of ['/','/?renderer=assigned']){
   await page.goto(path);
   await expect(page.getByText(/Доступ к тестированию закрыт/)).toBeVisible();
   await expect(button(page,'Скачать свои данные')).toBeVisible();
   await expect(button(page,'Удалить аккаунт')).toBeVisible();
   for(const name of ['Назад','Очистить дневник','Настройки','Записать еду','Обратная связь'])await expect(button(page,name)).toHaveCount(0);
   expect(actions.every(a=>a==='bootstrap')).toBe(true);
 }
 await api('bootstrap');
 expect((await request('diary')).status).toBe(403);
 expect((await request('admin_members')).status).toBe(403);
 const download=page.waitForEvent('download');
 await button(page,'Скачать свои данные').click();
 expect(JSON.parse(await readFile((await (await download).path())!,'utf8')).profile).not.toBeNull();
 await button(page,'Удалить аккаунт').click();
 await expect(page.getByRole('button',{name:'Обратная связь'})).toHaveCount(0);
 await dialog(page).getByRole('button',{name:'Отмена',exact:true}).click();
 expect((await api('bootstrap')).access).toBe('blocked');
 await button(page,'Удалить аккаунт').click();
 await dialog(page).getByRole('button',{name:'Удалить',exact:true}).click();
 await expect(page.getByText('Аккаунт в Nutrium удалён.')).toBeVisible();
 expect((await request('bootstrap')).status).toBe(403);
});

test('weekly survey: conditional branches, ordered autosave, retry, resume and completion',async({page})=>{
 const {api}=await launch(page,70126,undefined,'android');
 await page.goto('/');
 await expect(heading(page,'Дневник')).toBeVisible();
 await api('bootstrap');
 await survey(page);
 const q=(id:string)=>page.locator(`[data-question="${id}"]`);
 const choose=(id:string,label:string)=>q(id).getByRole('button',{name:label,exact:true}).click();
 await button(page,'Далее').click();
 await expect(page.getByRole('alert')).toHaveText('Ответьте на обязательные вопросы.');
 let saves=0;
 await page.route('**/api',async route=>{
   if(route.request().postDataJSON().action==='survey_save'){
     if(++saves===1)await sleep(700);
     await route.fetch().then(response=>route.fulfill({response}));
   }else await route.continue();
 });
 await choose('previous_tracking','Регулярно');
 await expect.poll(()=>saves).toBe(1);
 await choose('previous_tracking','Никогда');
 await expect.poll(async()=> (await api('bootstrap')).survey.draft.previous_tracking).toBe('never');
 await choose('intended_value','Помочь с тестированием');
 await choose('use_pattern','Каждый или почти каждый день');
 await expect(q('onboarding_friction')).toHaveCount(0);
 await choose('onboarding_ease','Скорее трудно');
 await expect(q('onboarding_friction')).toBeVisible();
 await choose('onboarding_friction','Слишком много шагов');
 await choose('onboarding_ease','Скорее легко');
 await expect(q('onboarding_friction')).toHaveCount(0);
 await button(page,'Далее').click();
 await expect(q('methods')).toBeVisible();
 await choose('methods','Фото блюда');
 await expect(q('correction_frequency')).toBeVisible();
 await choose('methods','Не пробовал(-а)');
 await expect(q('correction_frequency')).toHaveCount(0);
 await choose('missed_logging','Никогда');
 await button(page,'Сохранить и выйти').click();
 await expect(heading(page,'Дневник')).toBeVisible();
 await expect(button(page,'Продолжить опрос')).toBeVisible();
 await page.reload();await survey(page);
 await expect(q('methods').getByRole('button',{name:'Не пробовал(-а)',exact:true})).toHaveAttribute('aria-pressed','true');
 let lost=false;const operations:string[]=[];
 await page.route('**/api',async route=>{
   const body=route.request().postDataJSON();
   if(body.action==='survey_save'){
     operations.push(body.operation);
     if(!lost){lost=true;const response=await route.fetch();expect(response.ok()).toBe(true);await route.abort();}
     else await route.continue();
   }else await route.fallback();
 });
 await choose('missed_logging','Редко');
 await expect(button(page,'Повторить сохранение')).toBeVisible();
 await button(page,'Повторить сохранение').click();
 await expect.poll(()=>operations.length).toBe(2);
 expect(operations[0]).toBe(operations[1]);
 await expect.poll(async()=> (await api('bootstrap')).survey.draft.missed_logging).toBe('rarely');
 await choose('missed_reasons','Забывал(-а)');
 await choose('missed_logging','Никогда');
 await button(page,'Далее').click();
 await expect(q('feature_awareness')).toBeVisible();
 for(const row of await q('feature_awareness').locator('select').all())await row.selectOption('unknown_feature');
 await choose('findability','Нет');
 await button(page,'Далее').click();
 await choose('incidents','Камера или фото');
 await expect(q('android_camera')).toBeVisible();
 await q('android_camera').getByLabel('Системная камера телефона').selectOption('failed');
 await q('android_camera').getByLabel('Встроенная камера Nutrium').selectOption('success');
 await choose('incident_impact','Пришлось искать обходной путь');
 await choose('used_designs','Оформление A');
 const ranking=q('visual_preference');
 await expect(ranking).toBeVisible();
 await ranking.getByRole('button',{name:'Оформление D',exact:true}).click();
 await ranking.getByRole('button',{name:'Оформление A',exact:true}).click();
 await ranking.getByRole('button',{name:'Оформление C',exact:true}).click();
 await ranking.getByRole('button',{name:'Оформление B',exact:true}).click();
 await ranking.getByRole('button',{name:'Поднять A',exact:true}).click();
 await expect.poll(async()=> (await api('bootstrap')).survey.draft.visual_preference).toEqual(['A','D','C','B']);
 await choose('visual_friction','Ничего');
 await choose('telegram_entry','Скорее легко');
 await button(page,'Далее').click();
 await choose('useful','Пока ничего');
 await choose('pressure','Предпочитаю не отвечать');
 await choose('continued_use','Скорее да');
 await choose('retention_barrier','Ничего');
 await button(page,'Далее').click();
 const comment=q('improve_first').locator('textarea');
 await comment.fill('Незавершённый комментарий');
 await expect.poll(async()=> (await api('bootstrap')).survey.draft.improve_first).toBe('Незавершённый комментарий');
 await page.evaluate(()=> (window as any).nativeBack());
 await expect(heading(page,'Дневник')).toBeVisible();
 await survey(page);
 await expect(comment).toHaveValue('Незавершённый комментарий');
 await narrow(page);await screenshot(page,'survey');
 await button(page,'Отправить').click();
 await expect(heading(page,'Дневник')).toBeVisible();
 await expect(page.getByText('Спасибо за ответы!')).toBeVisible();
 expect((await api('bootstrap')).survey).toBeNull();
 await page.reload();await expect(heading(page,'Дневник')).toBeVisible();
 await expect(page.locator('[data-weekly-survey-banner]')).toHaveCount(0);
});

test('weekly survey save and exit never suppresses the banner',async({page})=>{
 const {api}=await launch(page,70130);
 await page.goto('/');await expect(heading(page,'Дневник')).toBeVisible();
 await api('bootstrap');await survey(page);
 await page.locator('[data-question="previous_tracking"]').getByRole('button',{name:'Никогда',exact:true}).click();
 await button(page,'Сохранить и выйти').click();
 await expect(heading(page,'Дневник')).toBeVisible();
 const b=await api('bootstrap');expect(b.survey.offer).toBe(true);expect(b.survey.draft.previous_tracking).toBe('never');
 await page.reload();await expect(button(page,'Продолжить опрос')).toBeVisible();
 await survey(page);
 // Another editor saves while this window still holds the previous revision.
 await api('survey_save',{answers:{...b.survey.draft,previous_tracking:'regular'},revision:b.survey.revision});
 await page.locator('[data-question="previous_tracking"]').getByRole('button',{name:'Время от времени',exact:true}).click();
 await expect(page.getByText('Опрос изменён в другом окне. Откройте его заново.',{exact:true})).toBeVisible();
 expect((await api('bootstrap')).survey.draft.previous_tracking).toBe('regular');
 await button(page,'Открыть заново').click();
 await survey(page);
 await expect(page.locator('[data-question="previous_tracking"]').getByRole('button',{name:'Регулярно',exact:true})).toHaveAttribute('aria-pressed','true');
 await page.locator('[data-question="previous_tracking"]').getByRole('button',{name:'Никогда',exact:true}).click();
 await button(page,'Сохранить и выйти').click();
 await expect(heading(page,'Дневник')).toBeVisible();
 expect((await api('bootstrap')).survey.draft.previous_tracking).toBe('never');
});

test('signed proposal link: stale, valid, Back, confirmation and legacy profile review',async({page})=>{
 let client=await launch(page,70127,'proposal_'+stale);
 await page.goto('/');
 await expect(page.getByRole('alert')).toHaveText('Предложение устарело.');
 await expect(dialog(page)).toHaveCount(0);
 await expect(button(page,'Повторить загрузку предложения')).toHaveCount(0);
 await button(page,'Назад').click();
 await expect(heading(page,'Дневник')).toBeVisible();
 await page.unroute('https://telegram.org/js/telegram-web-app.js');
 client=await launch(page,70127,'proposal_'+proposal);
 await client.api('bootstrap');
 const old=await client.api('export');
 const proposed=await client.api('proposal_get',{id:proposal});
 expect((await client.request('proposal_get',{id:'d'.repeat(32)})).status).toBe(400);
 let fail=true;
 await page.route('**/api',async route=>{
   const action=route.request().postDataJSON().action;
   if(action==='energy'||action==='proposal_get')await sleep(450);
   if(action==='proposal_get'&&fail){fail=false;await route.fulfill({status:503,json:{error:'Временная ошибка предложения'}});}
   else await route.continue();
 });
 await page.goto('/');
 // Startup may still be fading out while the destination is loading.
 await expect(page.locator('main').getByRole('status')).toHaveText('Загружаем предложение…');
 await screenshot(page,'proposal-loading');
 await expect(button(page,'Повторить загрузку предложения')).toHaveCount(0);
 await expect(dialog(page)).toBeVisible();
 await narrow(page);
 await expect(dialog(page).getByRole('heading',{name:'Обновить цели питания?'})).toBeVisible();
 await expect(dialog(page)).toContainText('новой оценки расхода энергии');
 const comparison=dialog(page).getByRole('table',{name:'Сравнение целей питания'});
 await expect(comparison.getByRole('columnheader',{name:'Сейчас'})).toBeVisible();
 await expect(comparison.getByRole('columnheader',{name:'Будет'})).toBeVisible();
 const kcal=comparison.getByRole('row').filter({hasText:'Калории'});
 await expect(kcal.getByRole('cell')).toHaveText([proposed.previous.kcal.toLocaleString('ru-RU'),proposed.target.kcal.toLocaleString('ru-RU')]);
 await screenshot(page,'proposal');
 await page.evaluate(()=> (window as any).nativeBack());
 await expect(dialog(page)).toHaveCount(0);
 await page.reload();
 await expect(dialog(page)).toBeVisible();
 await dialog(page).getByRole('button',{name:'Применить',exact:true}).click();
 await expect(page.getByText('Изменения сохранены')).toBeVisible();
 const updated=await client.api('export');
 expect(updated.targets.length).toBe(old.targets.length+1);
 expect(updated.targets.at(-1).kcal).toBe(proposed.target.kcal);
 await page.reload();
 await expect(page.getByRole('alert')).toHaveText('Предложение устарело.');
 expect((await client.api('export')).targets.length).toBe(updated.targets.length);
 await page.unroute('https://telegram.org/js/telegram-web-app.js');
 const other=await launch(page,70128,'proposal_'+proposal);
 await page.goto('/');
 await expect(page.getByText('Чтобы продолжить пользоваться Nutrium, проверьте профиль. Ваши записи сохранены.',{exact:true})).toBeVisible();
 await expect(dialog(page)).toHaveCount(0);
 expect((await other.api('bootstrap')).profile_review_required).toBe(true);
 await screenshot(page,'proposal-legacy-review');
});

test('explicit proposal cancellation leaves the old target and weight goal active',async({page})=>{
 const {api,request}=await launch(page,70131,'proposal_'+cancelProposal);
 expect((await api('bootstrap')).profile.goal).toBe('lose');
 const before=await api('export');
 await page.setViewportSize({width:320,height:650});
 for(const design of ['A','B','C','D']){
   await page.goto('/?renderer='+design);
   await expect(dialog(page).getByRole('heading',{name:'Перейти к поддержанию веса?'})).toBeVisible();
   await expect(dialog(page)).toContainText('«Поддерживать вес»');
   await expect(dialog(page)).not.toContainText('новой оценки расхода энергии');
   const comparison=dialog(page).getByRole('table',{name:'Сравнение целей питания'});
   await expect(comparison).toBeVisible();
   await page.evaluate(()=>document.documentElement.style.fontSize='125%');
   await expect(comparison.getByRole('columnheader')).toHaveText(['Цель','Сейчас','Будет']);
   const lines=await comparison.getByRole('columnheader').evaluateAll(headers=>headers.map(cell=>{
     const range=document.createRange();range.selectNodeContents(cell);
     return range.getClientRects().length;
   }));
   expect(lines).toEqual([1,1,1]);
   await narrow(page);
 }
 await dialog(page).getByRole('button',{name:'Отмена',exact:true}).click();
 await expect(dialog(page)).toHaveCount(0);
 expect((await api('export')).targets).toEqual(before.targets);
 expect((await api('bootstrap')).profile.goal).toBe('lose');
 expect((await request('proposal_get',{id:cancelProposal})).status).toBe(400);
 await page.reload();
 await expect(page.getByRole('alert')).toHaveText('Предложение устарело.');
});

test('touch diary navigation and iOS edge back stay distinct',async({page})=>{
 await launch(page,70129,undefined,'ios');
 await page.goto('/');
 await expect(heading(page,'Дневник')).toBeVisible();
 const date=page.locator('.date-picker span');
 const cdp=await page.context().newCDPSession(page);
 async function swipe(x:number,y:number,dx:number,dy=0){
   await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x,y}]});
   for(let i=1;i<=8;i++)await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:x+dx*i/8,y:y+dy*i/8}]});
   if(Math.abs(dx)>65&&Math.abs(dx)>Math.abs(dy)&&(x===8&&await page.evaluate(()=>(window as any).Telegram.WebApp.platform==='ios')||await heading(page,'Дневник').isVisible())){
     await expect.poll(()=>page.locator('main').evaluate(el=>parseFloat(getComputedStyle(el).translate)||0)).toBeCloseTo(dx,0);
   }
   await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
 }
 const summary=(await page.locator('.diary-summary').boundingBox())!;
 const x=summary.x+summary.width/2,y=summary.y+summary.height/2;
 await expect(date).toHaveText('Сегодня');
 await swipe(x,y,105);
 await expect(date).toHaveText('Вчера');
 await swipe(x,y,-105);
 await expect(date).toHaveText('Сегодня');
 await swipe(x,y,5,85);
 await expect(date).toHaveText('Сегодня');
 await button(page,'Настройки').click();
 await button(page,'Приёмы пищи').click();
 await expect(heading(page,'Приёмы пищи')).toBeVisible();
 await swipe(150,160,100);
 await expect(heading(page,'Приёмы пищи')).toBeVisible();
 await swipe(8,160,110);
 await expect(heading(page,'Настройки')).toBeVisible();
 await button(page,'Приёмы пищи').click();
 await page.evaluate(()=>{(window as any).Telegram.WebApp.platform='android';});
 await swipe(8,160,110);
 await expect(heading(page,'Приёмы пищи')).toBeVisible();
 await page.evaluate(()=>{(window as any).Telegram.WebApp.platform='ios';});
 await swipe(8,160,110);
 await expect(heading(page,'Настройки')).toBeVisible();
});

test('meal settings use independent schedule and calorie distribution editors',async({page})=>{
 const {api}=await launch(page,70129);
 await page.route('**/api',async route=>{
   if(route.request().postDataJSON().action!=='bootstrap')return route.continue();
   const response=await route.fetch();
   const payload=await response.json();
   payload.result.recognition=true;
   await route.fulfill({response,json:payload});
 });
 await page.goto('/');
 await expect(heading(page,'Дневник')).toBeVisible();
 expect((await api('bootstrap')).meal_plan.enabled).toBe(false);
 await button(page,'Настройки').click();
 await button(page,'Приёмы пищи').click();
 await expect(heading(page,'Приёмы пищи')).toBeVisible();
 await expect(button(page,'Расписание')).toHaveCount(0);
 await expect(button(page,'Распределение калорий')).toHaveCount(0);
 const grouped=page.getByRole('radio',{name:'По приёмам пищи'});
 const flatList=page.getByRole('radio',{name:'Одним списком'});
 await grouped.click();
 await expect(grouped).toBeChecked();
 await expect(grouped).toBeEnabled();
 expect((await api('bootstrap')).meal_plan.enabled).toBe(true);
 await button(page,'Распределение калорий').click();
 await expect(heading(page,'Распределение калорий')).toBeVisible();
 const breakfastShare=page.getByRole('spinbutton',{name:'Доля: Завтрак'});
 await breakfastShare.fill('26');
 await expect(button(page,'Сохранить')).toBeDisabled();
 await expect(page.getByText('Превышение на 1%')).toBeVisible();
 await button(page,'Назад').click();
 await expect(dialog(page)).toBeVisible();
 await dialog(page).getByRole('button',{name:'Отмена',exact:true}).click();
 await expect(breakfastShare).toHaveValue('26');
 await button(page,'Назад').click();
 await dialog(page).getByRole('button',{name:'Выйти',exact:true}).click();
 await expect(heading(page,'Приёмы пищи')).toBeVisible();
 expect((await api('bootstrap')).meal_plan.periods.find((p:{id:string})=>p.id==='breakfast').share).toBe(25);
 await button(page,'Распределение калорий').click();
 await expect(breakfastShare).toHaveValue('25');
 await button(page,'Распределить поровну').click();
 await expect(page.getByRole('spinbutton',{name:'Доля: Обед'})).toHaveValue('25');
 await expect(button(page,'Сохранить')).toBeEnabled();
 await page.screenshot({path:'test-results/settings-distribution.png',fullPage:true});
 await button(page,'Сохранить').click();
 await expect(heading(page,'Приёмы пищи')).toBeVisible();
 await button(page,'Расписание').click();
 await expect(heading(page,'Расписание')).toBeVisible();
 await page.locator('.meal-period-list').getByRole('button',{name:'Завтрак',exact:true}).click();
 await expect(heading(page,'Редактирование приёма пищи')).toBeVisible();
 await page.getByLabel('Название',{exact:true}).fill('Утренний приём');
 await page.getByLabel('Начало',{exact:true}).fill('05:00');
 await button(page,'Готово').click();
 await expect(page.locator('.meal-period-list')).toContainText('Утренний приём');
 await expect(page.locator('.meal-period-list')).toContainText('05:00');
 await button(page,'Сохранить').click();
 await expect(heading(page,'Приёмы пищи')).toBeVisible();
 expect((await api('bootstrap')).meal_plan.periods.find((p:{id:string})=>p.id==='breakfast')).toMatchObject({name:'Утренний приём',start:300,share:25});
 await flatList.click();
 await expect(flatList).toBeChecked();
 await expect(flatList).toBeEnabled();
 await expect(button(page,'Расписание')).toHaveCount(0);
 expect((await api('bootstrap')).meal_plan.periods.find((p:{id:string})=>p.id==='breakfast').name).toBe('Утренний приём');
 await grouped.click();
 await expect(grouped).toBeChecked();
 await expect(grouped).toBeEnabled();
 await button(page,'Восстановить настройки по умолчанию').click();
 await dialog(page).getByRole('button',{name:'Восстановить',exact:true}).click();
 await expect(button(page,'Расписание')).toBeEnabled();
 const resetPlan=(await api('bootstrap')).meal_plan;
 expect(resetPlan.enabled).toBe(true);
 expect(resetPlan.periods).toEqual((await api('bootstrap')).meal_plan_defaults.periods);
 await button(page,'Расписание').click();
 await expect(page.locator('.meal-period-list')).toContainText('Завтрак');
 await expect(page.locator('.meal-period-list')).toContainText('04:00');
 await button(page,'Назад').click();
 await expect(heading(page,'Приёмы пищи')).toBeVisible();
 await button(page,'Назад').click();
 await expect(heading(page,'Настройки')).toBeVisible();
 await button(page,'Назад').click();
 await expect(heading(page,'Дневник')).toBeVisible();
 await expect(page.locator('.meal-diary-section')).toHaveCount(4);
 await expect(page.locator('.meal-diary-section').getByRole('heading',{name:'Перекус',exact:true})).toHaveCount(1);
 await expect(page.locator('.meal-diary-add')).toHaveCount(4);
 await button(page,'Добавить еду: Обед').click();
 const capture=page.getByRole('dialog',{name:'Запись еды'});
 const picker=capture.getByRole('group',{name:'Приём пищи'});
 await expect(picker.getByRole('button',{pressed:true})).toHaveText('Обед');
 const savedTab=capture.getByRole('button',{name:'Сохранённые блюда',exact:true});
 await savedTab.click();
 await expect(savedTab).toHaveAttribute('aria-pressed','true');
 const entryText=capture.getByRole('textbox').first();
 await entryText.fill('Черновик записи');
 await picker.getByRole('button',{name:'Обед',exact:true}).click();
 await capture.getByRole('button',{name:'Создать блюдо',exact:true}).click();
 await expect(heading(page,'Создать блюдо')).toBeVisible();
 expect(await page.evaluate(()=>(window as Window & {closingConfirmation?:boolean}).closingConfirmation)).toBe(true);
 await button(page,'Назад').click();
 await expect(entryText).toHaveValue('Черновик записи');
 await expect(picker.getByRole('button',{name:'Обед',exact:true})).toHaveAttribute('aria-pressed','true');
 await capture.getByRole('button',{name:'Создать блюдо',exact:true}).click();
 await button(page,'Ввести вручную').click();
 await page.getByLabel('Название',{exact:true}).fill('Каша для обеда');
 await page.getByLabel('Количество',{exact:true}).fill('100');
 for(const [field,value] of [['Калории, ккал','100'],['Белки, г','3'],['Жиры, г','2'],['Углеводы, г','15']]){
   await page.getByLabel(field,{exact:true}).fill(value);
 }
 await button(page,'Готово').click();
 await button(page,'Сохранить блюдо').click();
 await expect(entryText).toHaveValue('Черновик записи');
 await entryText.fill('');
 const savedHeading=savedTab;
 await expect(savedHeading).toBeVisible();
 expect((await picker.boundingBox())!.y).toBeLessThan((await savedHeading.boundingBox())!.y);
 const lunchChoice=picker.getByRole('button',{name:'Обед',exact:true});
 await lunchChoice.click();
 await expect(lunchChoice).toHaveAttribute('aria-pressed','true');
 const row=capture.locator('.saved-meal').filter({hasText:'Каша для обеда'});
 await expect(row.locator('.saved-meal-calories')).toContainText('100');
 await row.locator('.saved-meal-card').click();
 await expect(button(page,'Сохранить блюдо')).toHaveCount(0);
 await expect(button(page,'Удалить блюдо')).toBeVisible();
 await button(page,'Назад').click();
 await expect(entryText).toHaveValue('');
 await expect(lunchChoice).toHaveAttribute('aria-pressed','true');
 await row.getByRole('button',{name:'Записать Каша для обеда',exact:true}).click();
 await button(page,'Записать').click();
 await capture.getByRole('button',{name:'Закрыть',exact:true}).click();

 const lunch=page.locator('.meal-diary-section').filter({has:page.getByRole('heading',{name:/^Обед/})});
 const toggle=lunch.getByRole('button',{name:/^Обед/});
 const food=lunch.getByRole('button',{name:/Каша для обеда/});
 const progress=toggle.locator('.progress');
 await expect(food).toBeVisible();
 const nameBounds=(await toggle.locator('.meal-diary-name').boundingBox())!;
 const barBounds=(await progress.boundingBox())!;
 expect(Math.abs(nameBounds.y+nameBounds.height/2-barBounds.y-barBounds.height/2)).toBeLessThan(1);
 await toggle.click();
 await expect(toggle).toHaveAttribute('aria-expanded','false');
 await expect(progress).toBeVisible();
 await expect(food).toBeHidden();
 await toggle.click();
 await expect(food).toBeVisible();
 await toggle.click();
 await button(page,'Добавить еду: Обед').click();
 await expect(picker.getByRole('button',{pressed:true})).toHaveText('Обед');
 await capture.getByRole('button',{name:'Закрыть',exact:true}).click();
 await expect(toggle).toHaveAttribute('aria-expanded','false');
 await expect(food).toBeHidden();
 await toggle.click();
 await expect(food).toBeVisible();
 await narrow(page);
 const plusBounds=(await button(page,'Добавить еду: Обед').boundingBox())!;
 expect(plusBounds.width).toBeGreaterThanOrEqual(44);
 expect(plusBounds.height).toBeGreaterThanOrEqual(44);
 await button(page,'Предыдущий день').click();
 const previous=(await api('bootstrap')).diary.previous.id;
 await button(page,'Добавить еду: Завтрак').click();
 await expect(picker.getByRole('button',{pressed:true})).toHaveText('Завтрак');
 await capture.getByRole('button',{name:'Ввести вручную',exact:true}).click();
 await page.getByLabel('Название',{exact:true}).fill('Исторический завтрак');
 await page.getByLabel('Количество',{exact:true}).fill('100');
 for(const [field,value] of [['Калории, ккал','100'],['Белки, г','3'],['Жиры, г','2'],['Углеводы, г','15']]){
   await page.getByLabel(field,{exact:true}).fill(value);
 }
 await button(page,'Готово').click();
 await expect(page.getByLabel('Приём пищи',{exact:true})).toHaveValue('breakfast');
 await button(page,'Записать').click();
 await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
 const historical=await api('diary',{day:previous});
 expect(historical.entries.find((e:any)=>e.data.name==='Исторический завтрак')?.meal_period?.id).toBe('breakfast');
 await button(page,'Добавить еду: Ужин').click();
 await expect(picker.getByRole('button',{pressed:true})).toHaveText('Ужин');
 await capture.getByRole('button',{name:'Последние блюда',exact:true}).click();
 await capture.getByRole('button',{name:'Записать Исторический завтрак',exact:true}).click();
 await button(page,'Записать').click();
 await expect.poll(async()=> (await api('diary',{day:previous})).entries.filter((e:any)=>e.data.name==='Исторический завтрак').map((e:any)=>e.meal_period?.id).sort()).toEqual(['breakfast','dinner']);
 await capture.getByRole('button',{name:'Закрыть',exact:true}).click();
 await button(page,'Добавить еду: Перекус').click();
 await expect(picker.getByRole('button',{pressed:true})).toHaveText('Перекус');
 // Deterministic recognition result backed by a real server draft.
 const recognized=await api('new_food',{items:[{name:'Распознанный перекус',amount:100,unit:'g',basis_amount:100,basis_unit:'g',basis:{kcal:100,protein:3,fat:2,carbs:15}}],day:previous});
 await page.route('**/api',async route=>{
   if(route.request().postDataJSON().action==='recognize'){
     const body=route.request().postDataJSON();
     expect(body.data.day).toBe(previous);
     await route.fulfill({json:{generation:body.generation,result:recognized}});
   }else await route.fallback();
 });
 await capture.getByLabel('Опишите еду',{exact:true}).fill('Распознанный перекус');
 await capture.getByRole('button',{name:'Отправить',exact:true}).click();
 await expect(page.getByRole('combobox',{name:'Приём пищи',exact:true})).toHaveValue('snack');
 await button(page,'Записать').click();
 await expect.poll(async()=> (await api('diary',{day:previous})).entries.find((e:any)=>e.data.name==='Распознанный перекус')?.meal_period?.id).toBe('snack');
 await button(page,'Настройки').click();
 await button(page,'Сохранённые блюда').click();
 const titleBounds=(await heading(page,'Сохранённые блюда').boundingBox())!;
 const createBounds=(await button(page,'Создать блюдо').boundingBox())!;
 expect(createBounds.x).toBeGreaterThanOrEqual(titleBounds.x+titleBounds.width);
 expect(createBounds.y).toBeLessThan(titleBounds.y+titleBounds.height);
});


test('empty manual recording exits silently and both weight sheets dismiss by tap or downward drag',async({page})=>{
 await launch(page,70129,undefined,'ios');
 await page.goto('/');
 await expect(heading(page,'Дневник')).toBeVisible();
 for(const label of ['Предыдущий день','Следующий день']){
   const bounds=(await button(page,label).boundingBox())!;
   expect(bounds.width).toBeGreaterThanOrEqual(48);
   expect(bounds.height).toBeGreaterThanOrEqual(44);
 }
 const openManual=async()=>{
   await button(page,'Записать еду').click();
   await button(page,'Ввести вручную').click();
   await expect(page.getByLabel('Название',{exact:true})).toBeVisible();
 };
 await openManual();
 await expect.poll(()=>page.evaluate(()=>Boolean((window as any).closingConfirmation))).toBe(false);
 await button(page,'Назад').click();
 await expect(heading(page,'Дневник')).toBeVisible();
 await expect(dialog(page)).toHaveCount(0);
 await openManual();
 await page.getByLabel('Название',{exact:true}).fill('Несохранённое блюдо');
 await button(page,'Назад').click();
 await expect(dialog(page)).toBeVisible();
 await dialog(page).getByRole('button',{name:'Отмена',exact:true}).click();
 await expect(page.getByLabel('Название',{exact:true})).toHaveValue('Несохранённое блюдо');
 await page.getByLabel('Название',{exact:true}).fill('');
 await button(page,'Назад').click();
 await expect(heading(page,'Дневник')).toBeVisible();
 const cdp=await page.context().newCDPSession(page);
 const weight=page.locator('.weight-summary');
 async function dismissWeight(label:string){
   await weight.click();
   const sheet=page.getByRole('dialog',{name:label,exact:true});
   await expect(sheet).toBeVisible();
   await page.getByRole('button',{name:'Закрыть окно веса'}).click({position:{x:50,y:50}});
   await expect(sheet).toHaveCount(0);
   await weight.click();
   await expect(sheet).toBeVisible();
   const box=(await sheet.getByRole('heading',{name:'Вес',exact:true}).boundingBox())!;
   const x=box.x+box.width/2,y=box.y+box.height/2;
   await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x,y}]});
   for(let dy=10;dy<=110;dy+=10)await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x,y:y+dy}]});
   await expect.poll(()=>sheet.evaluate(el=>parseFloat(getComputedStyle(el).translate.split(' ')[1])||0)).toBeGreaterThan(50);
   await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
   await expect(sheet).toHaveCount(0);
 }
 await dismissWeight('Запись');
 await button(page,'Предыдущий день').click();
 await expect(page.locator('.date-picker span')).toHaveText('Вчера');
 await dismissWeight('Запись веса');
 await cdp.detach();
});
