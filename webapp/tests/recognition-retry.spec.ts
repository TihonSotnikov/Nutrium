import {test,expect} from '@playwright/test';
import {createHmac} from 'node:crypto';

test('retry recognition uses retained server input after a timeout',async({page})=>{
 const values={auth_date:String(Math.floor(Date.now()/1000)),user:JSON.stringify({id:70135})};
 const check=Object.entries(values).sort().map(([k,v])=>k+'='+v).join('\n');
 const secret=createHmac('sha256','WebAppData').update('123456:browser-fixture').digest();
 const raw=new URLSearchParams({...values,hash:createHmac('sha256',secret).update(check).digest('hex')}).toString();
 await page.route('https://telegram.org/js/telegram-web-app.js',route=>route.fulfill({contentType:'application/javascript',body:`window.Telegram={WebApp:{initData:${JSON.stringify(raw)},ready(){},expand(){},BackButton:{show(){},hide(){},onClick(){},offClick(){}},isActive:true}};`}));
 let failed:any=null,completed:any=null,requests:any[]=[];
 let resultReads=0, interruptedReads=0;
 const food={name:'Сыр',amount:250,unit:'g',basis_amount:100,basis_unit:'g',basis:{kcal:320,protein:24,fat:24,carbs:2}};
 await page.route('**/api',async route=>{
   const body=route.request().postDataJSON();
   if(body.action==='bootstrap'){
     const response=await route.fetch();const json=await response.json();json.result.recognition=true;await route.fulfill({response,json});
   }else if(body.action==='recognize'){
     requests.push(body.data);
     if(body.data.retry){
       expect(body.data).toEqual({id:failed.id,version:failed.version,retry:true});
       const response=await route.fetch({postData:JSON.stringify({...body,action:'draft_update',data:{id:failed.id,version:failed.version,items:[food]}})});
       expect(response.ok()).toBe(true);const json=await response.json();completed=json.result;
       // The acknowledgement precedes the final draft revision already stored by the fixture.
       await route.fulfill({response,json:{...json,result:{...completed,version:completed.version-1,processing:true}}});
     }else{
       const response=await route.fetch({postData:JSON.stringify({...body,action:'new_food',data:{day:body.data.day,items:[food]}})});
       expect(response.ok()).toBe(true);const json=await response.json();failed={...json.result,items:[],manual_input:null,processing:false,error:'Распознавание заняло слишком много времени. Повторите попытку.',retry_available:true};
       await route.fulfill({response,json:{...json,result:{...failed,version:failed.version-1,processing:true}}});
     }
   }else if(body.action==='drafts'&&failed&&!completed){
     resultReads++;
     await route.fulfill({json:{generation:body.generation,result:[failed]}});
   }else if(body.action==='drafts'&&completed&&interruptedReads<4){
     // Exhaust the first status request's retries after the server accepted the retry.
     interruptedReads++;
     await route.abort('failed');
   }else await route.continue();
 });
 await page.goto('/');
 const request=async(action:string,data:Record<string,unknown>={})=>page.evaluate(async({raw,action,data})=>{
   const headers={'Content-Type':'application/json','X-Telegram-Init-Data':raw};
   const boot=await (await fetch('/api',{method:'POST',headers,body:JSON.stringify({action:'bootstrap',data:{}})})).json();
   const response=await fetch('/api',{method:'POST',headers,body:JSON.stringify({action,data,generation:boot.generation,operation:crypto.randomUUID()})});
   if(!response.ok)throw new Error('Fixture API '+response.status);return (await response.json()).result;
 },{raw,action,data});
 const profile=await request('profile_preview',{profile:{birth:'2000-01-01',sex:'male',height:180,weight:75,goal:'maintain',training:'none',training_duration:'none',everyday_routine:'seated_mobile',zone:'Europe/Moscow'}});
 await request('profile_confirm',{scope_version:1,id:profile.id,version:profile.version,use_target:true});
 await page.reload();
 await page.getByRole('button',{name:'Записать еду',exact:true}).click();
 await page.getByLabel('Опишите еду',{exact:true}).fill('Сыр 250 г');
 await page.getByRole('dialog',{name:'Запись еды'}).getByRole('button',{name:'Отправить',exact:true}).click();
 await expect(page.getByRole('button',{name:'Повторить распознавание'})).toBeVisible();
 await expect(page.locator('.food-warning')).toContainText('слишком много времени');
 expect(resultReads).toBe(1);
 await page.getByRole('button',{name:'Повторить распознавание'}).click();
 await expect(page.getByRole('heading',{name:'Сыр',exact:true})).toBeVisible({timeout:15000});
 expect(interruptedReads).toBe(4);
 await expect(page.getByRole('button',{name:'Повторить распознавание'})).toHaveCount(0);
 expect(requests).toHaveLength(2);
 expect((await request('diary')).entries.filter((e:any)=>e.kind==='food')).toHaveLength(0);
 await page.getByRole('button',{name:'Записать',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
 expect((await request('diary')).entries.filter((e:any)=>e.kind==='food')).toHaveLength(1);
});

test('recognition reconnects after repeated failures, pauses and safely resumes or discards',async({page})=>{
 const values={auth_date:String(Math.floor(Date.now()/1000)),user:JSON.stringify({id:70140})};
 const check=Object.entries(values).sort().map(([k,v])=>k+'='+v).join('\n');
 const secret=createHmac('sha256','WebAppData').update('123456:browser-fixture').digest();
 const raw=new URLSearchParams({...values,hash:createHmac('sha256',secret).update(check).digest('hex')}).toString();
 await page.route('https://telegram.org/js/telegram-web-app.js',route=>route.fulfill({contentType:'application/javascript',body:`window.Telegram={WebApp:{initData:${JSON.stringify(raw)},ready(){},expand(){},BackButton:{show(){},hide(){},onClick(){},offClick(){}},isActive:true}};`}));
 let mode:'recover'|'pause'|'discard'|'not-accepted'='recover';
 let calls:any[]=[];
 let allow=false;
 const food={name:'Тестовый сыр',amount:250,unit:'g',basis_amount:100,basis_unit:'g',basis:{kcal:320,protein:24,fat:24,carbs:2}};
 let pollFailures=0, polling=false;
 await page.route('**/api',async route=>{
   const body=route.request().postDataJSON();
   if(body.action==='bootstrap'){
     const response=await route.fetch();const json=await response.json();json.result.recognition=true;await route.fulfill({response,json});
   }else if(body.action==='recognize'){
     calls.push(body);
     if(mode==='not-accepted')return route.abort('failed');
     const response=await route.fetch({postData:JSON.stringify({...body,action:'new_food',data:{day:body.data.day,items:[food]}})});
     expect(response.ok()).toBe(true);
     if(mode==='recover'&&calls.length<=4||mode!=='recover'&&!allow){
       if(calls.length%2)await route.abort('failed');
       else await route.fulfill({status:503,json:{error:'Временная недоступность'}});
     }else{
       const json=await response.json();
       if(mode==='recover'){polling=true;await route.fulfill({response,json:{...json,result:{...json.result,version:json.result.version-1,processing:true}}});}
       else await route.fulfill({response,json});
     }
   }else if(body.action==='drafts'&&polling&&pollFailures<4){
     pollFailures++;
     await route.abort('failed');
   }else await route.continue();
 });
 await page.goto('/');
 const request=async(action:string,data:Record<string,unknown>={},operation?:string)=>{
   const headers={'Content-Type':'application/json','X-Telegram-Init-Data':raw};
   const boot=await (await page.request.post('/api',{headers,data:{action:'bootstrap',data:{}}})).json();
   const response=await page.request.post('/api',{headers,data:{action,data,generation:boot.generation,operation:operation||crypto.randomUUID()}});
   return {ok:response.ok(),result:(await response.json()).result};
 };
 const {result:profile}=await request('profile_preview',{profile:{birth:'2000-01-01',sex:'male',height:180,weight:75,goal:'maintain',training:'none',training_duration:'none',everyday_routine:'seated_mobile',zone:'Europe/Moscow'}});
 expect((await request('profile_confirm',{scope_version:1,id:profile.id,version:profile.version,use_target:true})).ok).toBe(true);
 await page.reload();
 const capture=page.getByRole('dialog',{name:'Запись еды'});
 const begin=async()=>{
   await page.getByRole('button',{name:'Записать еду',exact:true}).click();
   await capture.getByLabel('Опишите еду',{exact:true}).fill('Сыр 250 г');
   await capture.getByRole('button',{name:'Отправить',exact:true}).click();
   await expect(capture.getByText('Ожидаем восстановления связи.',{exact:false})).toBeVisible();
 };
 const pause=async()=>{
   await capture.getByRole('button',{name:'Остановить ожидание',exact:true}).click();
   await expect(page.getByRole('dialog',{name:'Ожидание остановлено'})).toBeVisible();
   await expect(capture.getByLabel('Опишите еду',{exact:true})).toHaveValue('Сыр 250 г');
 };
 const assertSameOperation=()=>{
   expect(calls.length).toBeGreaterThan(0);
   expect(new Set(calls.map(c=>c.operation)).size).toBe(1);
   expect(calls.every(c=>JSON.stringify(c.data)===JSON.stringify(calls[0].data))).toBe(true);
 };
 const review=page.getByRole('heading',{name:food.name,exact:true});
 await begin();
 await expect(review).toBeVisible({timeout:30000});
 expect(calls.length).toBe(5);expect(pollFailures).toBe(4);assertSameOperation();
 expect((await request('drafts')).result).toHaveLength(1);
 expect((await request('diary')).result.entries.filter((e:any)=>e.kind==='food')).toHaveLength(0);
 await page.getByRole('button',{name:'Записать',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
 expect((await request('diary')).result.entries.filter((e:any)=>e.kind==='food')).toHaveLength(1);
 polling=false;
 mode='pause';calls=[];allow=false;
 await begin();await pause();
 const attempts=calls.length;
 await page.waitForTimeout(1100);
 expect(calls.length).toBe(attempts);
 expect((await request('drafts')).result).toHaveLength(1);
 allow=true;
 await page.getByRole('button',{name:'Продолжить распознавание',exact:true}).click();
 await expect(review).toBeVisible();
 assertSameOperation();
 expect((await request('drafts')).result).toHaveLength(1);
 await page.getByRole('button',{name:'Записать',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
 for(const kind of ['discard','not-accepted'] as const){
   mode=kind;calls=[];allow=false;
   await begin();await pause();
   const original=calls[0];
   await page.getByRole('button',{name:'Отменить запись',exact:true}).click();
   await expect(page.getByRole('dialog',{name:'Ожидание остановлено'})).toHaveCount(0);
   await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
   expect((await request('drafts')).result).toHaveLength(0);
   if(kind==='not-accepted'){
     const delayed=await request('new_food',{day:original.data.day,items:[food]},original.operation);
     expect(delayed.ok).toBe(false);
     expect((await request('drafts')).result).toHaveLength(0);
   }
 }
 expect((await request('diary')).result.entries.filter((e:any)=>e.kind==='food')).toHaveLength(2);
});
