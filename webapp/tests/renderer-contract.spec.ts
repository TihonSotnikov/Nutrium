import {test,expect,type Page} from '@playwright/test';
import {createHmac} from 'node:crypto';
import {get} from 'svelte/store';
import {createAppearanceHost,type RendererDefinition,type RendererId} from '../src/runtime/appearance';
import {neutralMotion} from '../src/motion/foundation';
import {telegramDeviceDetails} from '../src/runtime/diagnostics';
import type {HistoryPoint, Food} from '../src/runtime/state';
import {portionText, reviewPortion} from '../src/runtime/portion';

const definition={component:()=>null,motion:neutralMotion,chrome:{header:'#fff',background:'#fff',bottomBar:'#fff'}} as unknown as RendererDefinition;
const deferred=<T,>()=>{let resolve!:(value:T)=>void,reject!:(reason?:unknown)=>void;const promise=new Promise<T>((a,b)=>{resolve=a;reject=b});return {promise,resolve,reject};};
test('host loads before committing, handles rejection and superseded requests, and rechecks safety',async()=>{
 const a=deferred<RendererDefinition>(),b=deferred<RendererDefinition>();let safe=true;
 const committed:RendererId[]=[];
 const host=createAppearanceHost({A:()=>a.promise,B:()=>b.promise,C:async()=>{throw Error('load failed')}},()=>safe,(id,_definition,activate)=>{if(activate())committed.push(id);});
 expect(get(host.state)).toMatchObject({active:'neutral',available:['A','B','C']});
 const first=host.switchTo('A');expect(get(host.state)).toMatchObject({active:'neutral',pending:'A'});expect(committed).toEqual([]);
 const second=host.switchTo('B');a.resolve(definition);expect(await first).toBe('superseded');expect(committed).toEqual([]);
 b.resolve(definition);expect(await second).toBe('switched');expect(committed).toEqual(['B']);
 expect(await host.switchTo('C')).toBe('failed');expect(get(host.state)).toMatchObject({active:'B',failed:'C'});
 expect(await host.switchTo('D')).toBe('unavailable');expect(get(host.state).active).toBe('B');
 const blocked=host.switchTo('A');safe=false;expect(await blocked).toBe('blocked');expect(committed).toEqual(['B']);
 safe=true;const cancelled=host.switchTo('A');host.invalidate();expect(await cancelled).toBe('superseded');
 let allowed=true;const left=host.switchTo('A',()=>allowed);allowed=false;expect(await left).toBe('blocked');
});

const food={name:'Контрактная каша',amount:200,unit:'g',basis_amount:100,basis_unit:'g',basis:{kcal:100,protein:4,fat:4,carbs:12}};
async function fixtureSession(page:Page,id:number){
 await page.unroute('https://telegram.org/js/telegram-web-app.js');
 const values={auth_date:String(Math.floor(Date.now()/1000)),user:JSON.stringify({id})};
 const check=Object.entries(values).sort().map(([k,v])=>k+'='+v).join('\n');
 const secret=createHmac('sha256','WebAppData').update('123456:browser-fixture').digest();
 const raw=new URLSearchParams({...values,hash:createHmac('sha256',secret).update(check).digest('hex')}).toString();
 await page.route('https://telegram.org/js/telegram-web-app.js',route=>route.fulfill({contentType:'application/javascript',body:`window.Telegram={WebApp:{platform:'ios',initData:${JSON.stringify(raw)},ready(){window.readyCount=(window.readyCount||0)+1},expand(){},BackButton:{show(){},hide(){},onClick(fn){window.nativeBack=fn},offClick(){}},enableClosingConfirmation(){window.closingConfirmation=true},disableClosingConfirmation(){window.closingConfirmation=false},isActive:true}};`}));
 let generation='';
 const api=async(action:string,data:Record<string,unknown>={})=>{
   const response=await page.request.post('/api',{headers:{'X-Telegram-Init-Data':raw},data:{action,data,generation,operation:crypto.randomUUID()}});
   const payload=await response.json();expect(response.status(),payload.error).toBe(200);generation=payload.generation;return payload.result;
 };
 await api('bootstrap');
 return api;
}
async function fixture(page:Page,id:number,renderer='neutral',recognized=[{...food,name:'Распознанное блюдо'}]){
 const api=await fixtureSession(page,id);
 const profile=await api('profile_preview',{profile:{birth:'2000-01-01',sex:'male',height:180,weight:75,goal:'maintain',training:'none',training_duration:'none',everyday_routine:'seated_mobile',zone:'Europe/Moscow'}});
 await api('profile_confirm',{scope_version:1,id:profile.id,version:profile.version,use_target:true});
 if(renderer==='assigned')await api('appearance',{design:'A'});
 await api('meal_save',{food});
 const recent=await api('new_food',{items:[{...food,name:'Контрактный обед'}]});
 await api('confirm',{id:recent.id,version:recent.version});
 let launches=0;
 await page.route('**/api',async route=>{
  const body=route.request().postDataJSON();
  if(body.action==='bootstrap'){launches++;const response=await route.fetch();const json=await response.json();json.result.recognition=true;await route.fulfill({response,json});}
  else if(body.action==='recognize'){
   const response=await route.fetch({postData:JSON.stringify({...body,action:'new_food',data:{day:body.data.day,items:recognized}})});
   await route.fulfill({response});
  }else await route.continue();
 });
 await page.goto(renderer==='neutral'?'/':'/?renderer='+encodeURIComponent(renderer));
 await expect(page.locator('html')).toHaveAttribute('data-nutrium-renderer',renderer==='assigned'?'A':renderer);
 await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
 return {api,launches:()=>launches};
}
const button=(page:Page,name:string)=>page.getByRole('button',{name,exact:true});
const switchRenderer=(page:Page,id:string)=>page.evaluate(async id=>(window as any).__nutriumRendererTest(id),id);
const nativeBack=(page:Page)=>page.evaluate(()=>{(window as any).nativeBack()});
const active=(page:Page,id:string)=>expect(page.locator('html')).toHaveAttribute('data-nutrium-renderer',id);

test('alternative composition preserves runtime, gestures, draft state, CSS scope and writes',async({page})=>{
 const {api,launches}=await fixture(page,70142);
 const initial=await api('bootstrap');
 const top=launches();
 const neutralRadius=await button(page,'Настройки').evaluate(el=>getComputedStyle(el).borderRadius);
 await button(page,'Настройки').click();
 await expect(page.getByRole('heading',{name:'Настройки',exact:true})).toBeVisible();
 expect(await switchRenderer(page,'proof')).toBe('switched');await active(page,'proof');
 await expect(page.getByRole('heading',{name:'Настройки',exact:true})).toBeVisible();
 expect(await button(page,'Настройки').evaluate(el=>getComputedStyle(el).borderRadius)).not.toBe(neutralRadius);
 await nativeBack(page);await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
 expect(launches()).toBe(top);expect(await page.evaluate(()=>(window as any).readyCount)).toBe(1);
 expect(await switchRenderer(page,'unavailable-test')).toBe('unavailable');await active(page,'proof');
 await button(page,'Следующий день').click();await expect(page.getByText(initial.diary.next.date,{exact:true})).toBeVisible();
 // Native touch gesture, not a visual class or coordinate tied to neutral layout.
 const cdp=await page.context().newCDPSession(page);const box=(await page.locator('[data-nutrium-surface=screen]').boundingBox())!;
 const x=box.x+100,y=box.y+Math.min(box.height-20,400);
 await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x,y}]});
 for(let dx=20;dx<=140;dx+=20)await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:x+dx,y}]});
 await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});await cdp.detach();
 await expect(page.getByText(initial.diary.date,{exact:true})).toBeVisible();
 await button(page,'Записать еду').click();const capture=page.getByRole('dialog',{name:'Запись еды'});
 await capture.getByLabel('Опишите еду').fill('Незавершённое описание');
 expect(await switchRenderer(page,'neutral')).toBe('switched');await active(page,'neutral');
 await expect(capture.getByLabel('Опишите еду')).toHaveValue('Незавершённое описание');
 expect(await switchRenderer(page,'proof')).toBe('switched');await active(page,'proof');
 await expect(capture.getByLabel('Опишите еду')).toHaveValue('Незавершённое описание');
 await nativeBack(page);await expect(page.getByRole('dialog',{name:'Подтверждение'})).toBeVisible();
 await page.getByRole('dialog',{name:'Подтверждение'}).getByRole('button',{name:'Отмена'}).click();
 await expect(capture.getByLabel('Опишите еду')).toHaveValue('Незавершённое описание');
 await capture.getByLabel('Опишите еду').fill('');
 await capture.getByRole('button',{name:'Записать Контрактная каша'}).click();
 await expect(page.getByLabel('Количество',{exact:true})).toHaveValue('200');
 await page.getByLabel('Количество',{exact:true}).fill('125,5');
 expect(await switchRenderer(page,'neutral')).toBe('switched');
 await expect(page.getByLabel('Количество',{exact:true})).toHaveValue('125,5');
 await button(page,'Записать').click();await expect(capture).toBeVisible();
 const afterPortion=(await api('diary')).entries.filter((e:any)=>e.kind==='food');
 expect(afterPortion.find((e:any)=>e.data.name===food.name).data.amount).toBe(125.5);
 expect((await api('meals'))[0].food.amount).toBe(200);
 await expect(capture.getByRole('button',{name:'Записать Контрактная каша'})).toBeEnabled();
 expect(await switchRenderer(page,'proof')).toBe('switched');
 await capture.getByLabel('Опишите еду').fill('Распознайте блюдо');await capture.getByRole('button',{name:'Отправить'}).click();
 await expect(page.getByRole('heading',{name:'Проверка записи'})).toBeVisible();
 // Review is shown before the request that refreshes its drafts completes.
 await expect(button(page,'Записать')).toBeEnabled();
 await page.getByLabel('Количество: Распознанное блюдо').fill('150');
 expect(await switchRenderer(page,'neutral')).toBe('switched');
 await expect(page.getByLabel('Количество: Распознанное блюдо')).toHaveValue('150');
 await button(page,'Записать').click();await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
 const entries=(await api('diary')).entries.filter((e:any)=>e.kind==='food');
 expect(entries.filter((e:any)=>e.data.name==='Распознанное блюдо')).toHaveLength(1);
 expect(entries.find((e:any)=>e.data.name==='Распознанное блюдо').data.amount).toBe(150);
 expect(await page.evaluate(()=>(window as any).readyCount)).toBe(1);
});

test('piece rescaling respects the measurement, label dimensions and pre-existing drafts',()=>{
 const weighed:Food={...food,unit:'g',basis_unit:'g',amount:145,item_count:5};
 const group={id:'one',kind:'food',state:'open',version:1,items:[weighed],label_source:{serving_mass:120,serving_pieces:4}};
 const {key}=reviewPortion(weighed,group,0,{});
 const resize=(value:string)=>reviewPortion(weighed,group,0,{[key]:value}).shown;
 expect(resize('5').amount).toBe(145);
 expect(resize('3').amount).toBe(90);
 expect(resize('0,5')).toMatchObject({amount:15,item_count:null});
 expect(resize('')).toMatchObject({amount:NaN});
 expect(reviewPortion(weighed,group,0,{'one:0':'88'}).shown).toMatchObject({amount:88,item_count:null});
 const serving:Food={...weighed,unit:'serving',basis_unit:'serving',amount:2/3,item_count:2};
 expect(portionText(serving)).toBe('2 шт.');
 expect(portionText({...serving,serving_mass:45})).toBe('2 шт. · 30 г');
 expect(portionText({...serving,item_count:null})).toBe('≈ 0,67 порц.');
 expect(portionText({...serving,item_count:null,amount:0.25})).toBe('0,25 порц.');
});

test('piece edits and rounded quantities survive appearance changes and explicit recording',async({page})=>{
 const sticks={...food,name:'Сырные палочки',amount:30,item_count:2};
 const juice={...food,name:'Сок',amount:0.6667,unit:'serving',basis_unit:'serving',basis_amount:1};
 const {api}=await fixture(page,70180,'neutral',[sticks,juice]);
 await api('meal_save',{food:sticks});
 await button(page,'Записать еду').click();
 const capture=page.getByRole('dialog',{name:'Запись еды'});
 await capture.getByLabel('Опишите еду').fill('Сырные палочки и сок');
 await capture.getByRole('button',{name:'Отправить'}).click();
 const count=page.getByLabel('Количество: Сырные палочки');
 const amount=page.getByLabel('Количество: Сок');
 await expect(count).toHaveValue('2');
 await count.fill('3');
 for(const id of ['A','B','C','D']){
   expect(await switchRenderer(page,id)).toBe('switched');
   await expect(count).toHaveValue('3');
   await expect(page.getByText('45 г',{exact:true})).toBeVisible();
   await expect(amount).toHaveValue('0,67');
   await expect(page.getByText('≈',{exact:true})).toBeVisible();
 }
 await button(page,'Редактировать').first().click();
 const weight=page.getByLabel('Количество',{exact:true});
 await expect(weight).toHaveValue('45');
 await weight.fill('44');
 await button(page,'Готово').click();
 await expect(count).toHaveValue('3');
 await expect(page.getByText('44 г',{exact:true})).toBeVisible();
 await button(page,'Записать всё').click();
 await expect(page.getByText('≈ 0,67 порц.',{exact:true})).toBeVisible();
 const entries=(await api('diary')).entries.map((e:any)=>e.data);
 expect(entries).toContainEqual(expect.objectContaining({name:sticks.name,item_count:3,amount:44}));
 expect(entries).toContainEqual(expect.objectContaining({name:juice.name,amount:0.6667}));
 const saved=page.getByText('Запись сохранена',{exact:true});
 await expect(saved).toBeVisible();
 await button(page,'Записать еду').click();
 await button(page,'Записать Сырные палочки').click();
 await expect(saved).toBeHidden({timeout:1500});
 const repeat=page.getByLabel('Количество',{exact:true});
 await expect(repeat).toHaveValue('2');
 await repeat.fill('4');
 await expect(page.getByText('60 г',{exact:true})).toBeVisible();
 await page.locator('[data-nutrium-action="portion.confirm"]').click();
 await expect(capture).toBeVisible();
 expect((await api('recent_foods'))[0].food).toMatchObject({name:sticks.name,item_count:4,amount:60});
});

// A fresh synthetic account per isolated run; no neutral-specific class or geometry.
const requestedRenderer=process.env.NUTRIUM_TEST_RENDERER||'neutral';
test(`shared functional smoke: ${requestedRenderer}`,async({page})=>{
 const {api}=await fixture(page,70143,requestedRenderer);
 const initial=await api('bootstrap');
 const surface=page.locator('[data-nutrium-surface=screen]');
 await expect(surface).toHaveAttribute('data-nutrium-screen','diary');
 await expect(surface).toHaveAttribute('data-nutrium-day',initial.diary.id);
 const action=(id:string)=>page.locator(`[data-nutrium-action="${id}"]`);
 await action('diary.next').click();
 await expect(surface).toHaveAttribute('data-nutrium-day',initial.diary.next.id);
 await action('diary.previous').click();
 await expect(surface).toHaveAttribute('data-nutrium-day',initial.diary.id);
 await action('settings.open').click();
 await expect(surface).toHaveAttribute('data-nutrium-screen','settings');
 await nativeBack(page);
 await expect(surface).toHaveAttribute('data-nutrium-screen','diary');
 await action('capture.open').click();
 const capture=page.getByRole('dialog',{name:'Запись еды'});
 await expect(capture.getByRole('button',{name:'Сохранённые блюда',exact:true})).toHaveAttribute('aria-pressed','true');
 await capture.getByRole('button',{name:'Записать Контрактная каша',exact:true}).click();
 await action('portion.amount').fill('125,5');
 await action('portion.confirm').click();
 await expect(capture.getByRole('button',{name:'Записать Контрактная каша',exact:true})).toBeEnabled();
 const entries=(await api('diary')).entries.filter((e:any)=>e.kind==='food'&&e.data.name===food.name);
 expect(entries).toHaveLength(1);
 expect(entries[0].data.amount).toBe(125.5);
 expect((await api('meals'))[0].food.amount).toBe(200);
});

test('public settings switch persists across all four designs and feedback opt-out',async({page})=>{
 const {api,launches}=await fixture(page,70144,'assigned');
 const initial=await api('bootstrap');
 const top=launches();
 await expect(page.getByRole('group',{name:'Оформление',exact:true})).toHaveCount(0);
 await button(page,'Настройки').click();
 for(const id of ['B','C','D','A']){
   if(id==='A')await page.emulateMedia({reducedMotion:'reduce'});
   await button(page,'Оформление '+id).click();
   await active(page,id);
   await expect(button(page,'Оформление '+id)).toHaveAttribute('aria-pressed','true');
   await expect.poll(async()=> (await api('bootstrap')).design).toBe(id);
   await expect(page.getByRole('heading',{name:'Настройки',exact:true})).toBeVisible();
   await expect(page.getByText('Nutrium 0.0.0',{exact:true})).toBeVisible();
   await page.screenshot({path:'test-results/integration/settings-'+id+'.png',fullPage:true,animations:'disabled'});
 }
 expect(launches()).toBe(top);
 expect(await page.evaluate(()=>(window as any).readyCount)).toBe(1);
 await nativeBack(page);
 await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
 expect((await api('diary')).entries).toEqual(initial.diary.entries);
 await page.goto('/?renderer=assigned');
 await active(page,'A');
 await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
 await button(page,'Обратная связь').click();
 const feedback=page.getByRole('dialog',{name:'Обратная связь'});
 await expect(feedback).toBeVisible();
 const option=feedback.getByRole('checkbox',{name:'Приложить диагностические данные'});
 await expect(option).toBeChecked();
 await feedback.getByText('Посмотреть, что будет приложено').click();
 await expect(feedback.locator('pre')).toContainText('"design": "A"');
 await option.uncheck();
 await expect(feedback.locator('pre')).toHaveCount(0);
 await feedback.getByRole('textbox').fill('Отзыв без диагностики');
 const sent=page.waitForRequest(request=>request.url().endsWith('/api')&&request.postDataJSON().action==='feedback');
 await feedback.getByRole('button',{name:'Отправить'}).click();
 expect((await sent).postDataJSON().data.diagnostics).toBeNull();
 await expect(feedback).toHaveCount(0);
 await button(page,'Обратная связь').click();
 await expect(option).toBeChecked();
 await nativeBack(page);
 await expect(feedback).toHaveCount(0);
 await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
});

test('Telegram Android diagnostics use only the documented suffix',()=>{
 expect(telegramDeviceDetails('android','Mozilla/5.0 Telegram-Android/11.3.3 (Google sdk_gphone64_arm64; Android 14; SDK 34; LOW)')).toEqual({os:'Android',client_version:'11.3.3',device_model:'Google sdk_gphone64_arm64',os_version:'14',sdk_version:34,performance_class:'LOW'});
 expect(telegramDeviceDetails('android','Mozilla/5.0 (Android; Private value)')).toEqual({os:'Android'});
 expect(telegramDeviceDetails('ios','Mozilla/5.0 iPhone')).toEqual({os:'iOS'});
});

test('notification follows the finger, returns on cancellation and exits smoothly in every renderer',async({page})=>{
 await fixture(page,70149,'A');
 await page.emulateMedia({reducedMotion:'no-preference'});
 const cdp=await page.context().newCDPSession(page);
 const touch=async(type:'touchStart'|'touchMove'|'touchEnd'|'touchCancel',x=0,y=0)=>
   cdp.send('Input.dispatchTouchEvent',{type,touchPoints:type==='touchStart'||type==='touchMove'?[{x,y}]:[]});
 const banner=page.locator('.app-banner:not(.offer-banner)');
 async function notify(){
   await button(page,'Обратная связь').click();
   const feedback=page.getByRole('dialog',{name:'Обратная связь'});
   await feedback.getByRole('textbox').fill('Synthetic notification motion test');
   await feedback.getByRole('button',{name:'Отправить',exact:true}).click();
   await expect(banner).toContainText('Спасибо! Отзыв отправлен.');
   await expect.poll(()=>banner.evaluate(el=>el.getAnimations().length)).toBe(0);
 }
 for(const design of ['A','B','C','D','neutral']){
   await test.step(design,async()=>{
     await page.goto(design==='neutral'?'/':'/?renderer='+design);
     await active(page,design);
     await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
     await page.evaluate(()=>document.documentElement.style.setProperty('--tg-content-safe-area-inset-top','80px'));
     await notify();
     const original=(await banner.boundingBox())!;
     const x=original.x+original.width/2,y=original.y+original.height/2;
     await touch('touchStart',x,y);
     await touch('touchMove',x,y-18);
     await expect.poll(async()=>Math.abs((await banner.boundingBox())!.y-(original.y-18))).toBeLessThan(3);
     await touch('touchCancel');
     await expect.poll(async()=>Math.abs((await banner.boundingBox())!.y-original.y)).toBeLessThan(2);
     await expect(banner).toBeVisible();
     // A short, slow swipe must not become a click on the dismiss button.
     await touch('touchStart',x,y);
     await touch('touchMove',x,y-16);
     await page.waitForTimeout(140);
     await touch('touchEnd');
     await expect.poll(async()=>Math.abs((await banner.boundingBox())!.y-original.y)).toBeLessThan(2);
     await expect(banner).toBeVisible();
     await touch('touchStart',x,y);
     await touch('touchMove',x,y-48);
     const dragged=(await banner.boundingBox())!;
     expect(dragged.y).toBeLessThan(original.y-40);
     await touch('touchEnd');
     await expect(banner).toHaveAttribute('aria-hidden','true');
     await expect(banner).toHaveCount(0);
   });
 }
 // Automatic removal uses the same outro; reduced motion remains supported.
 await notify();
 // Observe the short outro directly: polling can miss the 280 ms attribute
 // interval on a busy machine even when the automatic animation is correct.
 expect(await banner.evaluate(node=>new Promise<boolean>(resolve=>{
   const observer=new MutationObserver(()=>{if(node.getAttribute('aria-hidden')==='true'){observer.disconnect();clearTimeout(timer);resolve(true);}});
   const timer=setTimeout(()=>{observer.disconnect();resolve(false);},8000);
   observer.observe(node,{attributes:true,attributeFilter:['aria-hidden']});
   if(node.getAttribute('aria-hidden')==='true'){observer.disconnect();clearTimeout(timer);resolve(true);}
 }))).toBe(true);
 await expect(banner).toHaveCount(0);
 await page.emulateMedia({reducedMotion:'reduce'});
 await notify();
 await button(page,'Скрыть уведомление').click();
 await expect(banner).toHaveCount(0);
});

test('keyboard keeps capture, feedback and numeric input usable across renderers',async({page})=>{
 await fixture(page,70147,'A');
 await page.emulateMedia({reducedMotion:'reduce'});
 const root=page.locator('html');
 const setViewport=async(height:number|null,top=0,scale=1)=>page.evaluate(({height,top,scale})=>{
   const v=window.visualViewport!;
   document.documentElement.style.setProperty('--tg-content-safe-area-inset-top','52px');
   for(const [key,value] of Object.entries({height,offsetTop:top,scale})){
     if(height===null)Reflect.deleteProperty(v,key);
     else Object.defineProperty(v,key,{configurable:true,value});
   }
   v.dispatchEvent(new Event('resize'));
 },{height,top,scale});
 async function fieldVisible(field:import('@playwright/test').Locator,top:number,bottom:number){
   await expect.poll(async()=>field.evaluate(node=>{
      const {top,bottom}=node.getBoundingClientRect();
      const css=getComputedStyle(node);
      return {top,bottom,font:parseFloat(css.fontSize),caret:css.caretColor,color:css.color};
   })).toMatchObject({top:expect.any(Number),bottom:expect.any(Number)});
   await expect.poll(async()=>field.evaluate((node,{top,bottom})=>{
      const rect=node.getBoundingClientRect(),css=getComputedStyle(node);
      return rect.top>=top-1&&rect.bottom<=bottom+1&&parseFloat(css.fontSize)>=16&&css.caretColor===css.color;
   },{top,bottom})).toBe(true);
 }
 for(const renderer of ['A','B','C','D','neutral']){
   await test.step(renderer,async()=>{
     await page.goto('/?renderer='+renderer);
     await expect(root).toHaveAttribute('data-nutrium-renderer',renderer);
     await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
     await setViewport(null);
     await button(page,'Записать еду').click();
     const capture=page.getByRole('dialog',{name:'Запись еды'});
     const field=capture.getByLabel('Опишите еду');
     await field.fill('Текст сохраняется');
     await setViewport(330,40);
     await expect(root).toHaveAttribute('data-nutrium-keyboard','');
     await fieldVisible(field,92,370);
     await expect.poll(()=>capture.evaluate(node=>{const r=node.getBoundingClientRect();return r.top>=91&&r.bottom<=371;})).toBe(true);
     await expect(field).toHaveValue('Текст сохраняется');
     await setViewport(null);
     await expect(root).not.toHaveAttribute('data-nutrium-keyboard','');
     await field.fill('');
     await capture.getByRole('button',{name:'Записать Контрактная каша'}).click();
     const amount=page.locator('[data-nutrium-action="portion.amount"]');
     await amount.fill('125,5');
     await setViewport(260,64);
     await fieldVisible(amount,116,324);
     // Keep the final action reachable when the layout viewport stays tall.
     // Let the viewport resize and queued focus correction finish before emulating the user scroll.
     await page.evaluate(()=>new Promise<void>(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve()))));
     await page.locator('[data-nutrium-action="portion.confirm"]').evaluate(node=>node.scrollIntoView({block:'end'}));
     await expect.poll(()=>page.locator('[data-nutrium-action="portion.confirm"]').evaluate(node=>node.getBoundingClientRect().bottom)).toBeLessThanOrEqual(325);
     await setViewport(null);
     await nativeBack(page);
     await expect(capture).toBeVisible();
     await nativeBack(page);
     await expect(capture).toHaveCount(0);
     await button(page,'Обратная связь').click();
     const feedback=page.getByRole('dialog',{name:'Обратная связь'});
     const comment=feedback.getByRole('textbox');
     await comment.fill('Проверка клавиатуры');
     await setViewport(330,40);
     await fieldVisible(comment,92,370);
     await expect.poll(()=>feedback.evaluate(node=>{const r=node.getBoundingClientRect();return r.top>=91&&r.bottom<=371;})).toBe(true);
     await setViewport(null);
     // User-controlled zoom must not be interpreted as a keyboard.
     await setViewport(330,40,2);
     await expect(root).not.toHaveAttribute('data-nutrium-keyboard','');
     await setViewport(null);
     await nativeBack(page);
     await expect(feedback).toHaveCount(0);
   });
 }
});

test('slow diary handoff and overlapping Back retain real content and one navigation',async({page})=>{
 const {api}=await fixture(page,70145,'A');
 const initial=(await api('bootstrap')).diary;
 const surface=page.locator('[data-nutrium-surface=screen]');
 const sourceX=(await surface.boundingBox())!.x;
 const hold=deferred<void>();let calls=0;
 await page.route('**/api',async route=>{
   const body=route.request().postDataJSON();
   if(body.action==='diary'&&body.data.day===initial.previous.id){
     calls++;await hold.promise;
   }
   await route.fallback();
 });
 const cdp=await page.context().newCDPSession(page);
 const swipe=async(x:number,y:number,dx:number)=>{
   await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x,y}]});
   for(let d=20;d<=dx;d+=20)await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:x+d,y}]});
   await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
 };
 try{
   await swipe(80,400,160);
   await expect.poll(()=>calls).toBe(1);
   await expect.poll(async()=>Math.abs((await surface.boundingBox())!.x-sourceX)).toBeLessThan(2);
   await expect(surface).toHaveAttribute('data-nutrium-day',initial.id);
   await page.screenshot({path:'test-results/integration/slow-diary-A.png'});
   await swipe(80,400,160);
   expect(calls).toBe(1);
 }finally{hold.resolve();}
 await expect(surface).toHaveAttribute('data-nutrium-day',initial.previous.id);
 await page.locator('[data-nutrium-action="diary.next"]').click();
 await expect(surface).toHaveAttribute('data-nutrium-day',initial.id);
 await button(page,'Настройки').click();
 await page.getByText('Начало дня',{exact:true}).click();
 await expect(page.getByRole('heading',{name:'Начало дня',exact:true})).toBeVisible();
 await swipe(4,350,160);
 await nativeBack(page);
 await expect(page.getByRole('heading',{name:'Настройки',exact:true})).toBeVisible();
 await expect.poll(()=>page.locator('.gesture-preview').count()).toBe(0);
 await expect(surface).toHaveAttribute('data-nutrium-screen','settings');
 await nativeBack(page);
 await expect(surface).toHaveAttribute('data-nutrium-screen','diary');
 await cdp.detach();
});

test('motion stays continuous and reversible during diary gestures and disclosure in all presentations',async({page})=>{
 const {api}=await fixture(page,70150,'A');
 await api('settings',{meal_grouped:true});
 await page.emulateMedia({reducedMotion:'no-preference'});
 const initial=(await api('bootstrap')).diary;
 const cdp=await page.context().newCDPSession(page);
 const touch=async(type:'touchStart'|'touchMove'|'touchEnd'|'touchCancel',x=0,y=0)=>
   cdp.send('Input.dispatchTouchEvent',{type,touchPoints:type==='touchStart'||type==='touchMove'?[{x,y}]:[]});
 const surface=page.locator('[data-nutrium-surface=screen]');
 const offset=()=>surface.evaluate(el=>parseFloat(getComputedStyle(el).translate)||0);
 for(const design of ['A','B','C','D','neutral']){
   await test.step(design,async()=>{
     await page.goto(design==='neutral'?'/':'/?renderer='+design);
     await active(page,design);
     await expect(surface).toHaveAttribute('data-nutrium-day',initial.id);
     await expect(page.locator('.nutrium-startup')).toHaveCount(0);
     if(design!=='neutral'){
       // A horizontal drag across the date is still a day gesture. Cancelling
       // it must neither open the picker nor navigate.
       const date=await page.getByRole('button',{name:/^Дата дневника/}).boundingBox();
       const y=date!.y+date!.height/2;
       await touch('touchStart',165,y);
       await touch('touchMove',285,y);
       await expect.poll(async()=>Math.abs(await offset()-120)).toBeLessThan(3);
       await touch('touchCancel');
       await expect(surface).not.toHaveClass(/gesture-moving/);
       await expect(page.getByRole('dialog')).toHaveCount(0);
       await expect(surface).toHaveAttribute('data-nutrium-day',initial.id);
     }
     // Cancel after following the finger, including a change of direction.
     await touch('touchStart',110,270);
     for(const dx of [35,95,60,30]){
       await touch('touchMove',110+dx,270);
       await expect.poll(async()=>Math.abs(await offset()-dx)).toBeLessThan(3);
     }
     await touch('touchCancel');
     await expect.poll(async()=>Math.abs(await offset())).toBeLessThan(1);
     await expect(page.locator('.gesture-preview')).toHaveCount(0);
     await expect(surface).toHaveAttribute('data-nutrium-day',initial.id);
     // Re-grab a partial return before it settles. A frozen animation
     // makes the interruption reproducible even on a slow test host.
     await touch('touchStart',110,270);
     await touch('touchMove',210,270);
     await touch('touchCancel');
     const partial=await surface.evaluate(node=>{
       const animation=node.getAnimations().find(a=>a.effect instanceof KeyframeEffect&&
         a.effect.getKeyframes().some(frame=>frame.translate!==undefined))!;
       animation.pause();
       animation.currentTime=20;
       return parseFloat(getComputedStyle(node).translate);
     });
     expect(partial).toBeGreaterThan(0);
     await touch('touchStart',160,270);
     await touch('touchMove',195,270);
     await expect.poll(async()=>Math.abs(await offset()-partial-35)).toBeLessThan(3);
     await touch('touchEnd');
     await expect(surface).not.toHaveClass(/gesture-moving/);
     await expect(surface).toHaveAttribute('data-nutrium-day',initial.id);
     // Commit in both directions. A stale copy must not remain after handoff.
     for(const [delta,day] of [[150,initial.previous.id],[-150,initial.id]] as const){
       await touch('touchStart',190,270);
       await touch('touchMove',190+delta/2,270);
       await touch('touchMove',190+delta,270);
       await touch('touchEnd');
       await expect(surface).toHaveAttribute('data-nutrium-day',day);
       await expect(page.locator('.gesture-preview')).toHaveCount(0);
       await expect.poll(async()=>Math.abs(await offset())).toBeLessThan(1);
     }
     const group=page.locator('.meal-diary-header[aria-expanded="true"]').first();
     const controls=await group.getAttribute('aria-controls');
     expect(controls).toBeTruthy();
     const toggle=page.locator('.meal-diary-header[aria-controls="'+controls+'"]');
     const content=page.locator('[id="'+controls+'"]');
     const expandedHeight=(await content.boundingBox())!.height;
     expect(expandedHeight).toBeGreaterThan(0);
     await toggle.click();
     await expect(toggle).toHaveAttribute('aria-expanded','false');
     await expect(content).toHaveJSProperty('inert',true);
     await toggle.evaluate(el=>(el as HTMLElement).click());
     await expect(toggle).toHaveAttribute('aria-expanded','true');
     await expect.poll(async()=>Math.abs((await content.boundingBox())!.height-expandedHeight)).toBeLessThan(1);
     await expect(content).toHaveJSProperty('inert',false);
     await toggle.click();
     await expect(content).toBeHidden();
     await toggle.click();
     await expect(content).toBeVisible();
     await button(page,'Настройки').click();
     await page.getByText('Начало дня',{exact:true}).click();
     await expect(page.getByRole('heading',{name:'Начало дня',exact:true})).toBeVisible();
     await touch('touchStart',4,300);await touch('touchMove',164,300);await touch('touchEnd');
     await expect(page.getByRole('heading',{name:'Настройки',exact:true})).toBeVisible();
     await expect(page.locator('.gesture-preview')).toHaveCount(0);
     await nativeBack(page);
     await expect(surface).toHaveAttribute('data-nutrium-screen','diary');
     if(design!=='neutral'){
       // The Today shortcut must never take over the Next tap target.
       const next=page.locator('[data-nutrium-action="diary.next"]');
       const right=()=>next.evaluate(el=>el.getBoundingClientRect().right);
       const originalRight=await right();
       await next.click();
       await expect(surface).toHaveAttribute('data-nutrium-day',initial.next.id);
       await next.click();
       const today=button(page,'Вернуться к сегодняшнему дню');
       await expect(today).toBeVisible();
       await expect.poll(async()=>Math.abs(await right()-originalRight)).toBeLessThan(1);
       await today.click();
       await expect(surface).toHaveAttribute('data-nutrium-day',initial.id);
       await page.locator('[data-nutrium-action="capture.open"]').click();
       const panel=page.locator('[data-nutrium-surface=capture]');
       await expect(panel).toBeVisible();
       const samples=await panel.evaluate(async node=>{
         await Promise.allSettled(node.getAnimations().map(a=>a.finished));
         const scrim=document.querySelector('[data-sheet-veil],.capture-backdrop')!;
         const frames:number[]=[];
         (window as any).nativeBack();
         const start=performance.now();
         do {
           await new Promise(requestAnimationFrame);
           frames.push(scrim.isConnected?Number(getComputedStyle(scrim).opacity):0);
         }while(performance.now()-start<350);
         return frames;
       });
       await expect(panel).toHaveCount(0);
       expect(samples.at(-1)).toBe(0);
       expect(samples.every((v,i)=>!i||v<=samples[i-1]+.01)).toBe(true);
       // Wait for the sheet to mount. Otherwise Back can race the initial
       // list requests and the absence check can pass before entry starts.
       await page.locator('[data-nutrium-action="capture.open"]').click();
       await expect(panel).toBeAttached();
       await nativeBack(page);
       await expect(panel).toHaveCount(0);
       await expect(page.locator('.capture-scrim,.modal-veil.visible')).toHaveCount(0);
       await expect(page.locator('body')).not.toHaveCSS('position','fixed');
     }
   });
 }
 await cdp.detach();
});

test('capture shrinks to recognition content across renderers and keeps recovery usable',async({page},testInfo)=>{
 const {api}=await fixture(page,70151,'A');
 let pending:any=null,release=false,fail=false;
 let retry=deferred<void>();
 await page.route('**/api',async route=>{
   const body=route.request().postDataJSON();
   if(body.action==='recognize'&&!body.data.retry){
     const response=await route.fetch({postData:JSON.stringify({...body,action:'new_food',data:{day:body.data.day,items:[{...food,name:'Проверка распознавания'}]}})});
     expect(response.ok()).toBe(true);
     const json=await response.json();pending=json.result;
     await route.fulfill({response,json:{...json,result:{...pending,version:pending.version-1,processing:true}}});
   }else if(body.action==='drafts'&&pending){
     const draft=release?(fail?{...pending,items:[],processing:false,error:'Тестовая ошибка распознавания',retry_available:true}:pending):{...pending,version:pending.version-1,processing:true};
     const waiting=body.data.waiting_for;
     const unchanged=waiting?.id===draft.id&&waiting?.version===draft.version;
     await route.fulfill({json:{generation:body.generation,result:unchanged?null:[draft]}});
     if(release&&!fail)pending=null;
   }else if(body.action==='recognize'&&body.data.retry){
     await retry.promise;
     pending=null;
     const response=await route.fetch({postData:JSON.stringify({...body,action:'draft_update',data:{id:body.data.id,version:body.data.version,items:[{...food,name:'Проверка распознавания'}]}})});
     await route.fulfill({response});
   }else await route.fallback();
 });
 const viewport=async(height:number|null)=>page.evaluate(height=>{
   const v=window.visualViewport!;
   document.documentElement.style.setProperty('--tg-content-safe-area-inset-top','52px');
   for(const [key,value] of Object.entries({height,offsetTop:40})){
     if(height===null)Reflect.deleteProperty(v,key);
     else Object.defineProperty(v,key,{configurable:true,value});
   }
   v.dispatchEvent(new Event('resize'));
 },height);
 for(const renderer of ['A','B','C','D','neutral']){
   await test.step(renderer,async()=>{
     await page.goto('/?renderer='+renderer);await active(page,renderer);
     await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
     const panel=page.getByRole('dialog',{name:'Запись еды'});
     for(const tall of [false,true]){
       release=false;fail=tall;
       await page.emulateMedia({reducedMotion:tall?'reduce':'no-preference'});
       await button(page,'Записать еду').click();
       const field=panel.getByLabel('Опишите еду');
       await field.fill(tall?Array(18).fill('Сыр, хлеб и овощи').join('\n'):'Сыр');
       await field.blur();
       await expect(panel).toBeVisible();
       const before=await panel.evaluate(el=>el.offsetHeight);
       if(tall){
         await field.focus();await viewport(330);
         await expect(page.locator('html')).toHaveAttribute('data-nutrium-keyboard','');
       }
       await panel.getByRole('button',{name:/^(Отправить|Распознать)$/}).click();
       const progress=panel.locator('.recognition-progress');
       await expect(progress).toBeVisible();
       if(!tall){
         await expect.poll(()=>panel.evaluate(el=>el.getAnimations().some(a=>(a.effect as KeyframeEffect|null)?.getKeyframes().some(k=>k.height!==undefined)))).toBe(true);
       }
       if(tall){
         await expect.poll(()=>panel.evaluate(el=>{const r=el.getBoundingClientRect();return r.top>=91&&r.bottom<=371;})).toBe(true);
         await expect(panel.locator('.recognition-progress')).toBeVisible();
         expect(await panel.evaluate(el=>el.getAnimations().some(a=>(a.effect as KeyframeEffect|null)?.getKeyframes().some(k=>k.height!==undefined)))).toBe(false);
         await viewport(null);
       }
       await expect.poll(()=>panel.evaluate(el=>el.getAnimations().some(a=>(a.effect as KeyframeEffect|null)?.getKeyframes().some(k=>k.height!==undefined)))).toBe(false);
       const geometry=await panel.evaluate(el=>{
         const p=el.getBoundingClientRect(),r=el.querySelector('.recognition-progress')!.getBoundingClientRect();
         const h=el.querySelector('h2')!.getBoundingClientRect();
         return {height:p.height,top:p.top,bottom:p.bottom,above:r.top-h.bottom,below:p.bottom-r.bottom,inlineHeight:el.style.height,min:el.style.minHeight};
       });
       console.log(renderer,tall?'tall':'short',before,geometry);
       expect(geometry.height).toBeLessThan(before-50);
       expect(geometry.above).toBeLessThan(80);
       expect(geometry.below).toBeLessThan(100);
       expect(geometry.inlineHeight).toBe('');expect(geometry.min).toBe('');
       expect(geometry.top).toBeGreaterThanOrEqual(51);
       if(!tall)await panel.screenshot({path:testInfo.outputPath('recognition-'+renderer+'.png'),animations:'disabled'});
       release=true;
       if(fail){
         await expect(button(page,'Повторить распознавание')).toBeVisible();
         retry=deferred<void>();
         await button(page,'Повторить распознавание').click();
         try{
           await expect(page.getByRole('status').filter({hasText:'Отправляем…'})).toBeVisible();
           await expect(page.locator('.app-banner.banner-error')).toHaveCount(0);
         }finally{retry.resolve();}
       }
       await expect(page.getByRole('heading',{name:'Проверка распознавания',exact:true})).toBeVisible();
       await expect(page.getByText('Отправляем…',{exact:true})).toHaveCount(0);
       await button(page,'Записать').click();
       await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
     }
   });
 }
 expect((await api('diary')).entries.filter((e:any)=>e.kind==='food'&&e.data.name==='Проверка распознавания')).toHaveLength(10);
});

test('native time controls and switch thumb geometry stay compact and aligned in all presentations',async({page},testInfo)=>{
 const {api}=await fixture(page,70152,'A');
 await page.emulateMedia({reducedMotion:'reduce'});
 await api('settings',{schedules:[['weight',{enabled:true,weekdays:[0,1,2,3,4,5,6],hour:8,minute:15}],['report',{period:7,weekday:6,hour:20,minute:30}]]});
 const measureTime=async()=>{
   const controls=page.locator('input.time-control[type=time]');
   await expect(controls).toHaveCount(2);
   for(const field of await controls.all()){
     const m=await field.evaluate(el=>{
       const b=el.getBoundingClientRect(),row=el.closest('label')!.getBoundingClientRect(),label=el.closest('label')!.querySelector('.settings-label')!.getBoundingClientRect();
       return {width:b.width,height:b.height,font:parseFloat(getComputedStyle(el).fontSize),inside:b.right<=row.right+.5&&b.left>=label.right-.5,center:Math.abs((b.top+b.bottom-row.top-row.bottom)/2)};
     });
     expect(m.width).toBeGreaterThanOrEqual(44);
     expect(m.height).toBeGreaterThanOrEqual(44);
     expect(m.font).toBeGreaterThanOrEqual(16);
     expect(m.inside).toBe(true);
     expect(m.center).toBeLessThanOrEqual(2);
   }
   await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
 };
 const geometry=async(on:boolean)=>{
   const control=page.getByRole('switch',{name:'Напоминание о взвешивании',exact:true});
   if(on)await expect(control).toBeChecked();else await expect(control).not.toBeChecked();
   const measure=()=>control.evaluate(el=>{
     const row=el.closest('label')!.getBoundingClientRect(),input=el.getBoundingClientRect();
     const trackElement=el.nextElementSibling!;
     const track=trackElement.getBoundingClientRect(),thumb=trackElement.firstElementChild!.getBoundingClientRect();
     return {vertical:Math.abs((thumb.top+thumb.bottom-track.top-track.bottom)/2),row:Math.abs((track.top+track.bottom-row.top-row.bottom)/2),top:thumb.top-track.top,bottom:track.bottom-thumb.bottom,left:thumb.left-track.left,right:track.right-thumb.right,target:input.height,animating:trackElement.getAnimations({subtree:true}).some(a=>a.pending||a.playState==='running')};
   });
   // C's spring-like transition crosses the final position before settling.
   // Evaluate all final geometry constraints together, after motion ends.
   await expect.poll(async()=>{
     const g=await measure();
     return {settled:!g.animating,vertical:g.vertical<=.6,row:g.row<=1,inset:Math.abs((on?g.right:g.left)-g.top)<=.6,target:g.target>=44};
   }).toEqual({settled:true,vertical:true,row:true,inset:true,target:true});
   return control;
 };
 for(const renderer of ['A','B','C','D','neutral']){
   await test.step(renderer,async()=>{
     await page.setViewportSize({width:390,height:844});
     await page.goto('/?renderer='+renderer);await active(page,renderer);
     await button(page,'Настройки').click();
     await button(page,'Уведомления').click();
     await measureTime();
     let toggle=await geometry(true);
     await page.emulateMedia({reducedMotion:'no-preference'});
     await toggle.click();await geometry(false);
     await toggle.locator('xpath=ancestor::label').locator('.settings-label').click();
     await geometry(true);
     await page.emulateMedia({reducedMotion:'reduce'});
     await toggle.focus();await toggle.press('Space');await geometry(false);
     await toggle.press('Space');await geometry(true);
     await page.getByLabel('Время',{exact:true}).fill('09:25');
     await expect.poll(async()=> (await api('bootstrap')).settings.weight.hour).toBe(9);
     await expect.poll(async()=> (await api('bootstrap')).settings.weight.minute).toBe(25);
     await expect(page.getByLabel('Время',{exact:true})).toBeEnabled();
     await page.getByLabel('Время отчёта').fill('21:35');
     await expect.poll(async()=> (await api('bootstrap')).settings.report.minute).toBe(35);
     await expect(page.getByLabel('Время отчёта')).toBeEnabled();
     await page.screenshot({path:testInfo.outputPath('notifications-'+renderer+'.png'),animations:'disabled'});
     await page.setViewportSize({width:320,height:700});
     await measureTime();await geometry(true);
     await nativeBack(page);
     await button(page,'Приёмы пищи').click();
     const grouped=page.getByRole('radio',{name:'По приёмам пищи'});
     if(!await grouped.isChecked())await grouped.check();
     await button(page,'Расписание').click();
     await page.locator('.meal-period-list button').first().click();
     await measureTime();
     await page.screenshot({path:testInfo.outputPath('meal-'+renderer+'.png'),animations:'disabled'});
     await nativeBack(page);await nativeBack(page);await nativeBack(page);
     await page.getByText('Начало дня',{exact:true}).click();
     await expect(page.getByRole('slider',{name:'Начало дня'})).toBeVisible();
     await nativeBack(page);
     await button(page,'Уведомления').click();
     await expect(page.getByLabel('Время',{exact:true})).toHaveValue('09:25');
     await expect(page.getByLabel('Время отчёта')).toHaveValue('21:35');
   });
 }
});

test('single experience: age gate and identical applicability notice in every presentation',async({page},testInfo)=>{
 await page.emulateMedia({reducedMotion:'reduce'});
 const profile={birth:'2000-01-01',sex:'male',height:180,weight:75,goal:'maintain',training:'none',training_duration:'none',everyday_routine:'seated_mobile',zone:'Europe/Moscow'};
 const notice='Nutrium предназначен для пользователей от 14 лет';
 let aboutCopy:string[]|undefined;
 for(const [i,design] of ['A','B','C','D','neutral'].entries()){
   await test.step(design,async()=>{
     const api=await fixtureSession(page,70167+i);
     await api('questionnaire',{profile:{...profile,birth:String(new Date().getUTCFullYear()-12)+'-01-01'},step:1});
     await page.goto('/?renderer='+design);await active(page,design);
     await button(page,'Далее').click();
     await expect(page.getByText('Nutrium доступен с 14 лет. Если вы ошиблись, проверьте дату рождения.',{exact:true})).toBeVisible();
     expect((await api('bootstrap')).profile).toBeNull();
     await api('questionnaire',{profile,step:8});
     await api('profile_preview',{profile});
     await page.reload();
     await expect(page.getByText(notice,{exact:false})).toBeVisible();
     await button(page,'Начать вести дневник').click();
     await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
     const b=await api('bootstrap');
     expect(b.profile_review_required).toBe(false);expect(b.personal_available).toBe(true);
     expect(b.diary.total).not.toBeNull();expect(b.profile).not.toHaveProperty('risk');
     await button(page,'Настройки').click();await button(page,'Профиль').click();
     await expect(button(page,'Изменить: Особые обстоятельства')).toHaveCount(0);
     await button(page,'Назад').click();await button(page,'Подробнее о Nutrium').click();
     await expect(page.getByText(notice,{exact:false})).toBeVisible();
     const copy=(await page.locator('main :is(p,summary)').allTextContents()).map(t=>t.replace(/\s+/g,' ').trim());
     if(aboutCopy)expect(copy).toEqual(aboutCopy);else aboutCopy=copy;
     await page.screenshot({path:testInfo.outputPath('about-'+design+'.png'),animations:'disabled'});
   });
 }
});

test('legacy account reviews the profile before resuming the diary',async({page})=>{
 const api=await fixtureSession(page,70128);
 const previous=await api('bootstrap');
 expect(previous.profile_review_required).toBe(true);
 const exported=await api('export');
 await page.goto('/?renderer=A');await active(page,'A');
 await expect(page.getByText('Чтобы продолжить пользоваться Nutrium, проверьте профиль. Ваши записи сохранены.',{exact:true})).toBeVisible();
 await expect(button(page,'Записать еду')).toHaveCount(0);
 await button(page,'Начать').click();
 for(let i=0;i<5;i++)await button(page,'Далее').click();
 await expect(page.getByText('Nutrium предназначен для пользователей от 14 лет',{exact:false})).toBeVisible();
 await page.reload();
 await button(page,'Начать вести дневник').click();
 await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
 const b=await api('bootstrap');
 expect(b.profile_review_required).toBe(false);expect(b.diary.target).toBeTruthy();
 expect(b.profile).not.toHaveProperty('risk');
 const facts=(data:any)=>data.diary.flatMap((day:any)=>day.entries);
 expect(facts(exported).length).toBeGreaterThan(0);
 expect(facts(await api('export'))).toEqual(facts(exported));
});

test('reports wait for statistics loading in every presentation',async({page})=>{
 const api=await fixtureSession(page,70172);
 const draft=await api('profile_preview',{profile:{birth:'2000-01-01',sex:'male',height:180,weight:75,goal:'maintain',training:'none',training_duration:'none',everyday_routine:'seated_mobile',zone:'Europe/Moscow'}});
 await api('profile_confirm',{scope_version:1,id:draft.id,version:draft.version,use_target:true});
 const b=await api('bootstrap');
 await api('weight',{day:b.diary.previous.id,value:75});
 await page.emulateMedia({reducedMotion:'reduce'});
 for(const design of ['A','B','C','D','neutral']){
   await page.goto('/?renderer='+design);await active(page,design);
   await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
   const started=deferred<void>(),release=deferred<void>();
   const slow=async(route:import('@playwright/test').Route)=>{
     if(route.request().postDataJSON().action==='history'){
       started.resolve();await release.promise;
     }
     await route.continue();
   };
   await page.route('**/api',slow);
   try{
     await button(page,'Статистика').click();
     await started.promise;
     await expect(button(page,'Отчёты')).toBeDisabled();
     release.resolve();
     await button(page,'Отчёты').click();
     await expect(button(page,'Сформировать отчёт за 7 дней')).toBeVisible();
   }finally{release.resolve();await page.unroute('**/api',slow);}
 }
});

test('daily calorie axis uses hour labels on Monday in every presentation',async({page})=>{
 await fixture(page,70176,'A');
 await page.emulateMedia({reducedMotion:'reduce'});
 const actual={kcal:320,protein:18,fat:8,carbs:44,weight:null};
 const history:HistoryPoint[]=Array.from({length:28},(_,index)=>{
   const start=new Date(Date.UTC(2026,0,5-(27-index),1)).toISOString();
   return {day:start,date:start.slice(0,10),start,actual,target:null,estimate:null,
     completeness:'complete',comparable:false,closed:true,
     intraday:{start_minute:240,hours:{8:actual},untimed:{kcal:null,protein:null,fat:null,carbs:null,weight:null}}};
 });
 await page.route('**/api',async route=>{
   if(route.request().postDataJSON().action!=='history')return route.fallback();
   const response=await route.fetch();
   const body=await response.json();
   await route.fulfill({response,json:{...body,result:history}});
 });
 await button(page,'Статистика').click();
 const periods=page.getByRole('group',{name:'Период: Калории и БЖУ'});
 const plot=page.locator('.chart-tile').filter({has:periods});
 for(const design of ['A','B','C','D','neutral']){
   await test.step(design,async()=>{
     expect(['switched','unchanged']).toContain(await switchRenderer(page,design));
     await active(page,design);
     await periods.getByRole('button',{name:'День',exact:true}).click();
     const labels=plot.locator('.history-chunk').last().locator('svg > text');
     await expect(labels).toHaveText(['04:00','10:00','16:00','22:00']);
     await periods.getByRole('button',{name:'Месяц',exact:true}).click();
     await expect(plot.locator('.history-chunk svg > text').filter({hasText:/22 дек\./})).toBeVisible();
   });
 }
});

test('day completeness is a single persistent action after the readout in every presentation',async({page},testInfo)=>{
 const yesterdayQuestion='Вы записали всё, что съели вчера?';
 const pastQuestion='Вы записали всё, что съели за этот день?';
 const block=page.locator('.day-completeness');
 const yes=block.getByRole('button',{name:'Да',exact:true});
 const no=block.getByRole('button',{name:'Нет',exact:true});
 const designs=['A','B','C','D','neutral'];
 for(const [i,design] of designs.entries()){
   await test.step(design,async()=>{
     const api=await fixtureSession(page,70159+i);
     await page.setViewportSize({width:390,height:844});
     const data=await api('bootstrap',{offer_prompt:true});
     expect(data.completeness?.id).toBe(data.diary.previous.id);
     const yesterday=data.diary.previous.id;
     await page.goto('/?renderer='+design);await active(page,design);
     await expect(block).toHaveCount(1);await expect(block).toHaveAttribute('aria-label',yesterdayQuestion);
     await expect(yes).toHaveAttribute('aria-pressed','false');
     for(const width of [320,390]){
       await page.setViewportSize({width,height:844});
       await expect(block).toBeVisible();
       const geometry=await block.evaluate(el=>{
         const r=el.getBoundingClientRect();
         const buttons=Array.from(el.querySelectorAll('button')).map(b=>b.getBoundingClientRect());
         const weight=document.querySelector('[aria-label="Изменить вес"],[aria-label="Записать вес"]')?.getBoundingClientRect();
         const food=document.querySelector('.day-entries,.food-ledger,.day-records,.meal-diary-section,.diary-empty')?.getBoundingClientRect();
         const macros=Array.from(document.querySelectorAll('.ledger-cell,.macro-tile,.macro-summary,.macro-ledger')).map(e=>e.getBoundingClientRect());
         return {width:r.width,top:r.top,bottom:r.bottom,weightBottom:weight?.bottom??0,macroBottom:Math.max(0,...macros.map(m=>m.bottom)),foodTop:food?.top??Infinity,
           buttonWidths:buttons.map(b=>b.width),buttonHeights:buttons.map(b=>b.height),overflow:el.scrollWidth>el.clientWidth,docWidth:document.documentElement.scrollWidth};
       });
       expect(geometry.top).toBeGreaterThanOrEqual(geometry.weightBottom-.5);
       expect(geometry.top).toBeGreaterThanOrEqual(geometry.macroBottom-.5);
       expect(geometry.bottom).toBeLessThanOrEqual(geometry.foodTop+.5);
       expect(Math.abs(geometry.buttonWidths[0]-geometry.buttonWidths[1])).toBeLessThan(1);
       expect(geometry.buttonHeights.every(h=>h>=44)).toBe(true);
       expect(geometry.overflow).toBe(false);expect(geometry.docWidth).toBeLessThanOrEqual(width);
     }
     await page.screenshot({path:testInfo.outputPath('completeness-today-'+design+'.png'),fullPage:true,animations:'disabled'});
     // Unanswered automatic question survives closing/relaunching.
     await page.reload();await expect(block).toHaveAttribute('aria-label',yesterdayQuestion);
     const cdp=await page.context().newCDPSession(page);
     const answer=(await yes.boundingBox())!;
     const y=answer.y+answer.height/2, x=answer.x+answer.width/2;
     await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x,y}]});
     for(const dx of [35,95,160])await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:x+dx,y}]});
     await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
     await cdp.detach();
     await expect(block).toHaveCount(1);await expect(block).toHaveAttribute('aria-label',pastQuestion);
     await expect(yes).toHaveAttribute('aria-pressed','false');
     await button(page,'Следующий день').click();await expect(block).toHaveAttribute('aria-label',yesterdayQuestion);
     const choice=i%2===0?yes:no;const status=i%2===0?'complete':'incomplete';
     await choice.click();await expect(block).toHaveCount(0);
     expect((await api('diary',{day:yesterday})).status).toBe(status);
     await page.reload();await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
     await expect(block).toHaveCount(0);
     await button(page,'Предыдущий день').click();await expect(block).toHaveAttribute('aria-label',pastQuestion);
     await expect(choice).toHaveAttribute('aria-pressed','true');
     await (i%2===0?no:yes).click();
     await expect(i%2===0?no:yes).toHaveAttribute('aria-pressed','true');
     await page.screenshot({path:testInfo.outputPath('completeness-past-'+design+'.png'),fullPage:true,animations:'disabled'});
     // Older days keep their own independent editable status.
     await button(page,'Предыдущий день').click();
     await expect(block).toHaveCount(1);await expect(yes).toHaveAttribute('aria-pressed','false');await expect(no).toHaveAttribute('aria-pressed','false');
     await yes.click();await expect(yes).toHaveAttribute('aria-pressed','true');
     await yes.click();await expect(yes).toHaveAttribute('aria-pressed','false');
     await button(page,'Следующий день').click();
     await expect(i%2===0?no:yes).toHaveAttribute('aria-pressed','true');
     await button(page,'Следующий день').click();await expect(block).toHaveCount(0);
     await button(page,'Следующий день').click();await expect(block).toHaveCount(0);
   });
 }
});

test('template creation aligns title and tools and restores suspended capture in all presentations',async({page},testInfo)=>{
 // Measure the settled layout, not fractional coordinates during navigation.
 // Animated gestures and transitions are covered by separate scenarios.
 await page.emulateMedia({reducedMotion:'reduce'});
 const {api}=await fixture(page,70164,'A');
 const title=page.getByRole('heading',{name:'Создать блюдо',exact:true});
 const header=page.locator('.meal-create-heading');
 const capture=page.getByRole('dialog',{name:'Запись еды'});
 const diary=page.getByRole('heading',{name:'Дневник',exact:true});
 for(const design of ['A','B','C','D','neutral']){
   await test.step(design,async()=>{
     expect(['switched','unchanged']).toContain(await switchRenderer(page,design));await active(page,design);
     await button(page,'Настройки').click();
     await button(page,'Сохранённые блюда').click();
     await button(page,'Создать блюдо').click();
     await expect(title).toBeVisible();
     await expect(header).toHaveCount(1);
     await expect(header.getByRole('button',{name:'Назад',exact:true})).toBeVisible();
     await expect(header.getByRole('button',{name:'Обратная связь',exact:true})).toBeVisible();
     for(const width of [320,390]){
       await page.setViewportSize({width,height:844});
       const result=await header.evaluate(el=>{
         const [back,title,feedback]=Array.from(el.children).map(e=>e.getBoundingClientRect());
         const row=el.getBoundingClientRect();
         return {width:row.width,height:row.height,
           centers:[back,title,feedback].map(b=>b.y+b.height/2),
           widths:[back.width,feedback.width],heights:[back.height,feedback.height],
           leftGap:title.left-back.right,rightGap:feedback.left-title.right,
           overflow:el.scrollWidth>el.clientWidth||document.documentElement.scrollWidth>innerWidth};
       });
       expect(Math.max(...result.centers)-Math.min(...result.centers)).toBeLessThan(1.5);
       expect(result.widths.every(w=>w>=44)).toBe(true);
       expect(result.heights.every(h=>h>=44)).toBe(true);
       expect(result.leftGap).toBeGreaterThanOrEqual(4);
       expect(result.rightGap).toBeGreaterThanOrEqual(4);
       expect(result.height).toBeLessThan(85);
       expect(result.overflow).toBe(false);
       await page.screenshot({path:testInfo.outputPath('create-'+design+'-'+width+'.png'),animations:'disabled'});
     }
     await header.getByRole('button',{name:'Обратная связь',exact:true}).click();
     await expect(page.getByRole('dialog',{name:'Обратная связь'})).toBeVisible();
     await nativeBack(page);await expect(title).toBeVisible();
     await header.getByRole('button',{name:'Назад',exact:true}).click();
     await expect(page.getByRole('heading',{name:'Сохранённые блюда',exact:true})).toBeVisible();
     await nativeBack(page);await nativeBack(page);await expect(diary).toBeVisible();
     await button(page,'Записать еду').click();
     await capture.getByLabel('Опишите еду').fill('Незавершённое описание');
     await capture.getByRole('button',{name:'Создать блюдо',exact:true}).click();
     await expect(title).toBeVisible();
     await header.getByRole('button',{name:'Назад',exact:true}).click();
     await expect(capture.getByLabel('Опишите еду')).toHaveValue('Незавершённое описание');
     await capture.getByLabel('Опишите еду').fill('');
     await nativeBack(page);await expect(capture).toHaveCount(0);await expect(diary).toBeVisible();
   });
 }
 expect((await api('meals')).map((m:any)=>m.food.name)).toEqual([food.name]);
});

test('weekly follow-up: shared multiline growth and current synthetic diary previews',async({page},info)=>{
 await fixture(page,70166,'A');
 await page.emulateMedia({reducedMotion:'reduce'});
 for(const renderer of ['A','B','C','D','neutral']){
  await test.step(renderer,async()=>{
   await page.goto('/?renderer='+renderer);
   await expect(page.locator('html')).toHaveAttribute('data-nutrium-renderer',renderer);
   await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
   if(renderer!=='neutral')await page.screenshot({path:info.outputPath(`survey-design-${renderer}.png`),animations:'disabled'});
   await button(page,'Записать еду').click();
   const capture=page.getByRole('dialog',{name:'Запись еды'});
   const field=capture.getByLabel('Опишите еду',{exact:true});
   await field.fill('Каша');
   const small=await field.evaluate(n=>n.getBoundingClientRect().height);
   await field.fill(Array.from({length:18},(_,i)=>`Продукт ${i+1}, 100 г`).join('\n'));
   await expect.poll(()=>field.evaluate(n=>n.getBoundingClientRect().height)).toBeGreaterThan(Math.max(small+80,160));
   await field.fill('Каша');
   await expect.poll(()=>field.evaluate(n=>n.getBoundingClientRect().height)).toBeLessThan(small+10);
   await field.fill('');await nativeBack(page);await expect(capture).toHaveCount(0);
   await button(page,'Обратная связь').click();
   const feedback=page.getByRole('dialog',{name:'Обратная связь'});
   const comment=feedback.getByRole('textbox');
   await comment.fill('Краткий отзыв');
   const short=await comment.evaluate(n=>n.getBoundingClientRect().height);
   await comment.fill('Строка длинного отзыва\n'.repeat(20));
   await expect.poll(()=>comment.evaluate(n=>n.getBoundingClientRect().height)).toBeGreaterThan(short+60);
   await comment.fill('Краткий отзыв');
   await expect.poll(()=>comment.evaluate(n=>n.getBoundingClientRect().height)).toBeLessThan(short+10);
   await comment.fill('');await nativeBack(page);await expect(feedback).toHaveCount(0);
  });
 }
});


test('manual nutrition basis and consumed amount stay independent in all presentations',async({page})=>{
 const {api}=await fixture(page,70165,'A');
 await api('settings',{meal_grouped:true});
 for(let i=0;i<7;i++)await api('meal_save',{food:{...food,name:'Блюдо '+i}});
 await page.emulateMedia({reducedMotion:'reduce'});
 await page.setViewportSize({width:320,height:740});
 for(const renderer of ['A','B','C','D','neutral']){
  await test.step(renderer,async()=>{
   await page.goto('/?renderer='+renderer);
   await expect(page.locator('html')).toHaveAttribute('data-nutrium-renderer',renderer);
   await button(page,'Записать еду').click();
   // A scrolling list must not collapse the horizontally scrollable meal picker.
   const picker=page.getByRole('group',{name:'Приём пищи',exact:true});
   const lunch=picker.getByRole('button',{name:'Обед',exact:true});
   await expect(lunch).toBeVisible();
   expect(await picker.evaluate(el=>el.clientHeight>=el.scrollHeight-1)).toBe(true);
   await lunch.tap();
   await expect(lunch).toHaveAttribute('aria-pressed','true');
   await button(page,'Ввести вручную').click();
   const name='Ручная порция '+renderer;
   await page.getByLabel('Название',{exact:true}).fill(name);
   await page.getByLabel('Количество для пищевой ценности',{exact:true}).fill('150');
   for(const [label,value] of [['Калории, ккал','180'],['Белки, г','12'],['Жиры, г','6'],['Углеводы, г','19,5']])await page.getByLabel(label,{exact:true}).fill(value);
   await page.getByLabel('Количество',{exact:true}).fill('250');
   await expect(page.locator('[data-manual-total=kcal]')).toHaveText('300 ккал');
   await expect(page.getByLabel('Калории, ккал',{exact:true})).toHaveValue('180');
   await page.getByLabel('Единица',{exact:true}).selectOption('ml');
   await expect(page.locator('[data-manual-total=kcal]')).toHaveText('— ккал');
   await page.getByLabel('Плотность, г/мл',{exact:true}).fill('1,2');
   await expect(page.locator('[data-manual-total=kcal]')).toHaveText('360 ккал');
   if(renderer==='A'){
    await expect.poll(()=>page.evaluate(async()=>new Promise<boolean>((resolve,reject)=>{
     const req=indexedDB.open('nutrium-food-draft',1);req.onerror=()=>reject(req.error);req.onsuccess=()=>{const db=req.result;const read=db.transaction('drafts').objectStore('drafts').getAll();read.onerror=()=>reject(read.error);read.onsuccess=()=>{resolve(read.result.some(x=>x.items?.[0]?.density===1.2&&x.items[0].basis_amount===150));db.close();};};
    }))).toBe(true);
    await page.reload();await button(page,'Продолжить запись').click();
    await expect(page.getByLabel('Название',{exact:true})).toHaveValue(name);
    await expect(page.getByLabel('Количество для пищевой ценности',{exact:true})).toHaveValue('150');
    await expect(page.getByLabel('Плотность, г/мл',{exact:true})).toHaveValue('1,2');
   }
   expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
   await button(page,'Готово').click();await button(page,'Записать').click();
   await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
   const entry=(await api('diary')).entries.find((e:any)=>e.data.name===name);
   expect(entry.meal_period.name).toBe('Обед');
   expect(entry.data.actual.kcal).toBeCloseTo(360);
   expect(entry.data.actual.protein).toBeCloseTo(24);
   await page.getByRole('button',{name:new RegExp(name)}).click();
   await page.getByText('Редактировать',{exact:true}).click();
   const amount=page.getByLabel('Количество',{exact:true});
   await amount.fill('125');
   await expect(page.getByLabel('Калории, ккал',{exact:true})).toHaveValue('180');
   await expect(page.getByLabel('Белки, г',{exact:true})).toHaveValue('12');
   await expect(amount).toBeFocused();
   expect((await api('diary')).entries.find((e:any)=>e.id===entry.id).data.amount).toBe(250);
  });
 }
});


test('admin panel filters and inspection work in A through D',async({page})=>{
 const api=await fixtureSession(page,70129);expect((await api('admin_status')).unlocked).toBe(true);
 await page.emulateMedia({reducedMotion:'reduce'});await page.setViewportSize({width:320,height:740});
 for(const renderer of ['A','B','C','D','neutral']){
  await test.step(renderer,async()=>{
   await page.goto('/?renderer='+renderer);await active(page,renderer);
   await button(page,'Настройки').click();await button(page,'Админ-панель').click();
   const panel=page.locator('[data-admin-panel]');const total=panel.locator('[data-expense-total]');
   await expect(total).toContainText('4,50');
   await panel.locator('.expense-filters').getByRole('button',{name:'Nodul',exact:true}).click();
   await expect(total).toContainText('3,25');
   const plot=panel.locator('.history-scroll');await plot.scrollIntoViewIfNeeded();const box=(await plot.boundingBox())!;
   await page.mouse.click(box.x+box.width*.93,box.y+box.height*.55);
   await expect(panel.locator('.chart-inspection')).toBeVisible();
   await expect(panel.locator('.chart-inspection')).toContainText('Polza:');
   await expect(panel.locator('.chart-inspection')).not.toContainText('Nodul:');
   expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
  });
 }
 await button(page,'Тестировщики').click();
 await page.getByLabel('Telegram ID').fill('70199');
 await button(page,'Добавить').click();
 await expect(page.getByText('Доступ предоставлен: 70199',{exact:true})).toBeVisible();
 await expect(page.getByText('ID 70199',{exact:true})).toBeVisible();
 await page.getByLabel('Telegram ID').fill('70199');
 await button(page,'Добавить').click();
 await expect(page.getByText('Доступ уже предоставлен: 70199',{exact:true})).toBeVisible();
 const member=await fixtureSession(page,70199);expect((await member('bootstrap')).admin).toBe(false);
 const draft=await member('profile_preview',{profile:{birth:'2000-01-01',sex:'male',height:180,weight:75,goal:'maintain',training:'none',training_duration:'none',everyday_routine:'seated_mobile',zone:'Europe/Moscow'}});
 await member('profile_confirm',{scope_version:1,id:draft.id,version:draft.version,use_target:true});
 await page.goto('/?renderer=A');await active(page,'A');
 await button(page,'Настройки').click();
 await expect(button(page,'Админ-панель')).toHaveCount(0);
});

for(const scenario of [
 {account:70174,where:'editor',message:'Укажите пищевую ценность шашлыка.'},
 {account:70175,where:'review',message:'Не удалось распознать шашлык.'},
]){
 test(`skip an incomplete food from its ${scenario.where} and save the remaining batch`,async({page})=>{
  const {api}=await fixture(page,scenario.account,'C');
  const readyNames=['Рис','Овощи','Салат'];
  const incomplete=scenario.where==='editor'
    ?{items:[],question:scenario.message}
    :{items:[],error:scenario.message,candidate_hint:'Шашлык'};
  let incompleteId='';
  await page.route('**/api',async route=>{
    const body=route.request().postDataJSON();
    if(body.action==='recognize'){
      for(const name of readyNames)await api('new_food',{items:[{...food,name}],day:body.data.day});
      const draft=await api('new_food',{items:[{...food,name:'Шашлык'}],day:body.data.day});
      incompleteId=draft.id;
      await route.fulfill({json:{generation:body.generation,result:{...draft,...incomplete}}});
    }else if(body.action==='drafts'&&incompleteId){
      const response=await route.fetch();
      const json=await response.json();
      json.result=json.result.map((draft:any)=>draft.id===incompleteId?{...draft,...incomplete}:draft);
      await route.fulfill({response,json});
    }else if(body.action==='draft_cancel'){
      expect(body.data.id).toBe(incompleteId);
      await route.continue();
    }else await route.fallback();
  });
  await button(page,'Записать еду').click();
  const capture=page.getByRole('dialog',{name:'Запись еды'});
  await capture.getByLabel('Опишите еду').fill('Рис, овощи, салат и шашлык');
  await capture.getByRole('button',{name:'Отправить',exact:true}).click();
  await expect(page.getByText(scenario.message,{exact:true}).first()).toBeVisible();
  for(const renderer of ['neutral','A','B','D','C']){
    await switchRenderer(page,renderer);
    await expect(button(page,'Пропустить это блюдо')).toBeVisible();
  }
  await button(page,'Пропустить это блюдо').click();
  await expect(button(page,'Пропустить это блюдо')).toHaveCount(0);
  for(const name of readyNames)await expect(page.getByRole('heading',{name,exact:true})).toBeVisible();
  const before=await api('diary');
  expect(before.entries.filter((entry:any)=>readyNames.includes(entry.data.name))).toHaveLength(0);
  await button(page,'Записать всё').click();
  await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
  const after=await api('diary');
  expect(after.entries.map((entry:any)=>entry.data.name).filter((name:string)=>readyNames.includes(name)).sort()).toEqual([...readyNames].sort());
  expect(after.entries.map((entry:any)=>entry.data.name)).not.toContain('Шашлык');
  expect(await api('drafts')).toEqual([]);
 });
}

test('admin detail Back restores the actual parent across native, header and iOS edge navigation',async({page})=>{
 const api=await fixtureSession(page,70129);
 await api('feedback',{text:'Проверка возврата к списку отзывов',images:[]});
 const panel=page.locator('[data-admin-panel]');
 const testers=panel.locator('.admin-list');
 const cdp=await page.context().newCDPSession(page);
 const edge=async(cancel=false)=>{
   await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:6,y:365}]});
   for(const x of [40,89,155])await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x,y:365}]});
   await expect(page.locator('.gesture-preview')).toBeVisible();
   await cdp.send('Input.dispatchTouchEvent',{type:cancel?'touchCancel':'touchEnd',touchPoints:[]});
   await expect(page.locator('.gesture-preview')).toHaveCount(0);
 };
 for(const design of ['A','B','C','D']){
   await test.step(design,async()=>{
     await page.goto('/?renderer='+design);await active(page,design);
     await button(page,'Настройки').click();
     await button(page,'Админ-панель').click();
     await button(page,'Тестировщики').click();
     await panel.getByLabel('Сортировка').selectOption('created');
     const row=testers.filter({hasText:'ID 70129'});
     await row.scrollIntoViewIfNeeded();
     const top=await page.evaluate(()=>window.scrollY);
     await row.click();
     await expect(button(page,'Отзывы тестировщика')).toBeVisible();
     await edge(true);
     await expect(button(page,'Отзывы тестировщика')).toBeVisible();
     await button(page,'Анкета тестировщика').click();
     await expect(button(page,'К тестировщику')).toBeVisible();
     await nativeBack(page);
     await button(page,'Отзывы тестировщика').click();
     await testers.filter({hasText:'Проверка возврата к списку отзывов'}).click();
     await button(page,'Удалить отзыв').click();
     await nativeBack(page);
     await expect(button(page,'Подтвердить удаление')).toHaveCount(0);
     await expect(button(page,'Удалить отзыв')).toBeVisible();
     await button(page,'Назад').click();
     await expect(panel.getByRole('combobox',{name:'Тестировщик',exact:true})).not.toHaveValue('');
     await edge();
     await expect(button(page,'Отзывы тестировщика')).toBeVisible();
     await edge();
     await expect(row).toBeFocused();
     await expect(panel.getByLabel('Сортировка')).toHaveValue('created');
     await expect.poll(async()=>Math.abs(await page.evaluate(()=>window.scrollY)-top)).toBeLessThan(2);
     await nativeBack(page);
     await expect(page.getByRole('heading',{name:'Настройки',exact:true})).toBeVisible();
   });
 }
 await cdp.detach();
});

test('a late cost error stays in its expense range',async({page})=>{
 await fixtureSession(page,70129);
 const started=deferred<void>(),release=deferred<void>();
 let fail=true;
 await page.route('**/api',async route=>{
   if(route.request().postDataJSON().action!=='admin_provider_stats'||!fail)return route.fallback();
   started.resolve();await release.promise;
   await route.fulfill({status:400,json:{error:'Не удалось загрузить расходы.'}});
 });
 await page.goto('/?renderer=A');await active(page,'A');
 const panel=page.locator('[data-admin-panel]');
 await button(page,'Настройки').click();
 await button(page,'Админ-панель').click();
 const reply=page.waitForResponse(r=>r.url().endsWith('/api')&&r.request().postDataJSON().action==='admin_provider_stats');
 try{
   await started.promise;
   await button(page,'Тестировщики').click();
   await expect(panel.getByLabel('Telegram ID')).toBeEnabled();
 }finally{release.resolve();}
 await (await reply).finished();
 await expect(panel.getByRole('alert')).toHaveCount(0);
 await button(page,'Расходы').click();
 await expect(panel.getByRole('alert')).toHaveText('Не удалось загрузить расходы.');
 fail=false;
 await button(page,'Месяц').click();
 await expect(panel.getByRole('alert')).toHaveCount(0);
 await expect(panel.getByText('Подтверждённые расходы за период').first().locator('..')).toContainText('₽');
});

test('empty tester feedback keeps the filter and Back cancels a late survey error',async({page})=>{
 await fixtureSession(page,70129);
 const started=deferred<void>(),release=deferred<void>();
 await page.route('**/api',async route=>{
   const {action,generation}=route.request().postDataJSON();
   if(action==='admin_feedback')return route.fulfill({json:{generation,result:{items:[],truncated:false}}});
   if(action==='admin_surveys'){
     started.resolve();await release.promise;
     return route.fulfill({status:400,json:{error:'Не удалось загрузить анкеты.'}});
   }
   await route.fallback();
 });
 await page.goto('/?renderer=D');await active(page,'D');
 const panel=page.locator('[data-admin-panel]');
 await button(page,'Настройки').click();
 await button(page,'Админ-панель').click();
 await button(page,'Тестировщики').click();
 await panel.locator('.admin-list').filter({hasText:'ID 70129'}).click();
 await button(page,'Отзывы тестировщика').click();
 await expect(panel.getByText('В загруженном списке нет подходящих отзывов.')).toBeVisible();
 const filter=panel.getByRole('combobox',{name:'Тестировщик',exact:true});
 await expect(filter.locator('option:checked')).toHaveText('ID 70129');
 await button(page,'К тестировщику').click();
 const survey=button(page,'Анкета тестировщика');
 await survey.click();
 const reply=page.waitForResponse(r=>r.url().endsWith('/api')&&r.request().postDataJSON().action==='admin_surveys');
 try{
   await started.promise;
   await expect(button(page,'К тестировщику')).toBeVisible();
   await nativeBack(page);
   await expect(survey).toBeFocused();
 }finally{release.resolve();}
 await (await reply).finished();
 await expect(panel.getByRole('alert')).toHaveCount(0);
 await expect(survey).toBeEnabled();
});

test('weight entry, editing and deletion are explicit across A–D',async({page})=>{
 const {api}=await fixture(page,70154,'A');
 await page.setViewportSize({width:320,height:568});
 await page.emulateMedia({reducedMotion:'reduce'});
 const sheet=(name:string)=>page.getByRole('dialog',{name,exact:true});
 const day=(await api('diary')).previous.id;
 const weights=async()=>(await api('diary',{day})).entries.filter((e:any)=>e.kind==='weight').map((e:any)=>e.data.value);
 await button(page,'Предыдущий день').click();
 await expect(button(page,'Записать вес')).toBeVisible();
 for(const design of ['A','B','C','D']){
   await test.step(design,async()=>{
     expect(['switched','unchanged']).toContain(await switchRenderer(page,design));
     await active(page,design);
     await button(page,'Записать вес').click();
     const add=sheet('Запись веса'),field=add.getByLabel('Вес, кг',{exact:true});
     await field.fill('701');
     await expect(field).toHaveAttribute('aria-invalid','true');
     await expect(add.getByText('Укажите вес от 2 до 700 кг.')).toBeVisible();
     await expect(add.getByRole('button',{name:'Записать',exact:true})).toBeDisabled();
     await field.fill('74,5');
     await field.press('Enter');
     await expect(add).toHaveCount(0);
     await button(page,'Изменить вес').click();
     const edit=sheet('Запись'),change=edit.getByRole('button',{name:'Изменить вес'});
     const value=edit.getByLabel('Новый вес, кг');
     await expect(value).toHaveValue('74,5');
     await expect(change).toBeDisabled();
     await value.fill('74.6');
     await change.click();
     await expect(edit).toHaveCount(0);
     for(const action of ['Отмена','Удалить']){
       await button(page,'Изменить вес').click();
       await edit.getByRole('button',{name:'Удалить',exact:true}).click();
       const confirm=sheet('Подтверждение');
       await expect(confirm.getByRole('heading')).toHaveText('Удалить запись?');
       await confirm.getByRole('button',{name:action,exact:true}).click();
       await expect(confirm).toHaveCount(0);
       await expect(button(page,action==='Отмена'?'Изменить вес':'Записать вес')).toBeEnabled();
       expect(await weights()).toEqual(action==='Отмена'?[74.6]:[]);
     }
   });
 }
});

test('statistics retry, saved weights and inspection on a compact phone across A–D',async({page})=>{
 await page.setViewportSize({width:320,height:650});
 await page.emulateMedia({reducedMotion:'reduce'});
 const {api}=await fixture(page,70153,'A');
 await api('settings',{weight_recording:false});
 await page.reload();
 await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
 const points:HistoryPoint[]=Array.from({length:60},(_,i)=>{
   const start=new Date(Date.UTC(2026,11,28-59+i,1)).toISOString();
   return {day:start,date:start.slice(0,10),start,target:null,estimate:null,
     actual:{kcal:i===58?0:2100,protein:100,fat:100,carbs:200,weight:i===0?105:i===58?null:80+i%3/10},
     closed:i<59,comparable:false,completeness:i===57?'incomplete':'complete'};
 });
 const release=deferred<void>();let first=true;
 await page.route('**/api',async route=>{
   if(route.request().postDataJSON().action!=='history')return route.fallback();
   if(first){
     first=false;await release.promise;
     return route.fulfill({status:400,json:{error:'История недоступна.'}});
   }
   const response=await route.fetch();
   await route.fulfill({response,json:{...await response.json(),result:points}});
 });
 await button(page,'Статистика').click();
 try{await expect(page.getByLabel('Загрузка статистики')).toBeVisible();}
 finally{release.resolve();}
 await expect(page.getByText('Не удалось загрузить статистику.')).toBeVisible();
 await expect(page.locator('.chart-tile')).toHaveCount(0);
 await button(page,'Попробовать снова').click();
 const weight=page.locator('[data-chart=weight]'),kcal=page.locator('[data-chart=kcal]');
 await expect(weight).toBeVisible();
 for(const design of ['A','B','C','D']){
   await test.step(design,async()=>{
     expect(['switched','unchanged']).toContain(await switchRenderer(page,design));
     await active(page,design);
     await expect(weight).toContainText('Запись веса отключена.');
     await expect(weight.getByRole('button',{name:'Включить запись веса'})).toBeVisible();
     await weight.getByRole('button',{name:'Неделя',exact:true}).click();
     const labels=await weight.locator('.history-plot text').allTextContents();
     expect(Number(labels.at(-1)!.replace(',','.'))).toBeLessThan(83);
     for(const tile of [weight,kcal]){
       await tile.getByRole('button',{name:'Неделя',exact:true}).click();
       if(tile===kcal){
         if(design!=='A'){
           await expect(tile).toContainText('Учтено дней — 7 из 7');
           await tile.getByRole('region').press('PageDown');
         }
         await expect(tile).toContainText('Учтено дней — 5 из 7');
         await page.evaluate(()=>document.documentElement.style.fontSize='20px');
       }
       const plot=tile.getByRole('region');
       await plot.evaluate(el=>el.scrollIntoView({block:'center'}));
       const reading=tile.locator('.reading-number');
       const position=()=>plot.evaluate(el=>el.getBoundingClientRect().top-el.closest('.chart-tile')!.getBoundingClientRect().top);
       const top=await position(),size=await reading.evaluate(el=>getComputedStyle(el).fontSize);
       await plot.locator('svg text').last().tap();
       const selected=tile.locator('.chart-selection');
       await expect(selected).toContainText('28.12.2026');
       await expect(reading).toHaveCSS('font-size',size);
       expect(await position()).toBeCloseTo(top,1);
       if(tile===weight)await expect(selected).toContainText('Среднее за неделю');
       else await expect(selected).toContainText('День не завершён');
       await plot.press('ArrowLeft');
       await expect(reading).toHaveText(tile===weight?'Нет измерения':'0 ккал');
       if(tile===kcal){
         await plot.press('ArrowLeft');
         await expect(selected).toContainText('Записано не всё');
       }
       await plot.press('Escape');
       await expect(selected).toHaveCount(0);
       if(tile===kcal)await page.evaluate(()=>document.documentElement.style.removeProperty('font-size'));
       await tile.getByRole('button',{name:'Месяц',exact:true}).click();
       const monday=plot.locator('svg text').filter({hasText:'28 дек.'});
       await plot.evaluate(el=>el.scrollIntoView({block:'center'}));
       await monday.tap();
       await expect(selected).toContainText('28.12.2026');
       await tile.getByRole('button',{name:'Год',exact:true}).click();
       const yearTop=await position();
       await plot.press('End');
       await expect(selected).toContainText('Среднее за декабрь');
       expect(await position()).toBeCloseTo(yearTop,1);
     }
     await kcal.getByRole('button',{name:'Неделя',exact:true}).click();
     const region=kcal.getByRole('region');
     await region.press('PageUp');
     const range=kcal.locator('.chart-range');
     await expect(range).toContainText('21.12.2026');
     await button(page,'Отчёты').click();
     await expect(region).toHaveCount(0);
     await nativeBack(page);
     await expect(range).toContainText('21.12.2026');
     await button(page,'Настройки').click();
     await expect(region).toHaveCount(0);
     await nativeBack(page);
     await expect(range).toContainText('21.12.2026');
   });
 }
});
