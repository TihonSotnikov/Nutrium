import {test,expect} from '@playwright/test';
import {createHmac} from 'node:crypto';

test('unsent text and photo, reviewed portions, and lost response survive safely',async({page})=>{
 const values={auth_date:String(Math.floor(Date.now()/1000)),user:JSON.stringify({id:70139})};
 const check=Object.entries(values).sort().map(([k,v])=>k+'='+v).join('\n');
 const secret=createHmac('sha256','WebAppData').update('123456:browser-fixture').digest();
 const raw=new URLSearchParams({...values,hash:createHmac('sha256',secret).update(check).digest('hex')}).toString();
 await page.route('https://telegram.org/js/telegram-web-app.js',route=>route.fulfill({contentType:'application/javascript',body:`window.Telegram={WebApp:{initData:${JSON.stringify(raw)},ready(){},expand(){},BackButton:{show(){},hide(){},onClick(){},offClick(){}},isActive:true}};`}));
 let operations:string[]=[];
 await page.route('**/api',async route=>{
  const body=route.request().postDataJSON();
  if(body.action==='bootstrap'){
   const response=await route.fetch();const json=await response.json();json.result.recognition=true;await route.fulfill({response,json});
  }else if(body.action==='food_review_save'){
   operations.push(body.operation);
   if(operations.length===1){const response=await route.fetch();expect(response.ok()).toBe(true);await route.abort();}else await route.continue();
  }else await route.continue();
 });
 let generation='';
 const api=async(action:string,data:Record<string,unknown>={})=>{
   const response=await page.request.post('/api',{headers:{'X-Telegram-Init-Data':raw},data:{action,data,generation,operation:crypto.randomUUID()}});
   const payload=await response.json();expect(response.status(),payload.error).toBe(200);generation=payload.generation;return payload.result;
 };
 await api('bootstrap');
 const profile=await api('profile_preview',{profile:{birth:'2000-01-01',sex:'male',height:180,weight:75,goal:'maintain',training:'none',training_duration:'none',everyday_routine:'seated_mobile',zone:'Europe/Moscow'}});
 await api('profile_confirm',{scope_version:1,id:profile.id,version:profile.version,use_target:true});
 await page.goto('/');
 const button=(name:string)=>page.getByRole('button',{name,exact:true});
 await button('Записать еду').click();
 await page.getByLabel('Опишите еду',{exact:true}).fill('Незавершённый обед');
 const photo=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a0yQAAAAASUVORK5CYII=','base64');
 await page.getByLabel('Галерея',{exact:true}).setInputFiles({name:'food.png',mimeType:'image/png',buffer:photo});
 await expect(page.getByAltText('Фото еды')).toBeVisible();
 // Wait for the actual IndexedDB transaction, not an arbitrary sleep.
 async function stored(){return page.evaluate(()=>new Promise((resolve,reject)=>{
   const req=indexedDB.open('nutrium-food-draft',1);
   req.onerror=()=>reject(req.error);
   req.onsuccess=()=>{
     const db=req.result;
     const read=db.transaction('drafts').objectStore('drafts').getAll();
     read.onsuccess=()=>resolve(read.result.map(x=>({text:x.text,photos:x.photoBytes?.length??x.photos.length,amounts:x.amounts})));
     read.onerror=()=>reject(read.error);
     db.close();
   };
 }));}
 await expect.poll(async()=>await stored()).toEqual([expect.objectContaining({text:'Незавершённый обед',photos:1})]);
 const food={name:'Рис',amount:100,unit:'g',basis_amount:100,basis_unit:'g',basis:{kcal:100,protein:4,fat:4,carbs:12}};
 await api('confirm_food',{items:[{...food,name:'Завтрак'}]});
 await page.reload();
 // Working with a confirmed entry must leave the separate unsent capture intact.
 const breakfast=page.getByRole('button',{name:/Завтрак/});
 await breakfast.click();
 await button('Назад').click();
 await expect(button('Продолжить запись')).toBeVisible();
 await breakfast.click();
 await page.getByText('Редактировать',{exact:true}).click();
 await page.getByLabel('Количество',{exact:true}).fill('120');
 await button('Готово').click();
 await button('Сохранить').click();
 await expect(button('Продолжить запись')).toBeVisible();
 await breakfast.click();
 await button('Удалить запись').click();
 await page.getByRole('dialog',{name:'Подтверждение'}).getByRole('button',{name:'Удалить',exact:true}).click();
 await expect(breakfast).toHaveCount(0);
 await page.reload();
 await button('Продолжить запись').click();
 await expect(page.getByLabel('Опишите еду',{exact:true})).toHaveValue('Незавершённый обед');
 await expect(page.getByAltText('Фото еды')).toBeVisible();
 // Simulate a WebView that accepts IndexedDB writes except for binary File objects.
 await page.evaluate(()=>{
   const put=IDBObjectStore.prototype.put;
   IDBObjectStore.prototype.put=function(value,key){
     if(value.photos?.[0] instanceof File)throw new DOMException('File rejected','DataCloneError');
     return put.call(this,value,key);
   };
 });
 await page.getByLabel('Опишите еду',{exact:true}).fill('Обед с фото');
 await expect.poll(stored).toEqual([expect.objectContaining({text:'Обед с фото',photos:1})]);
 await page.reload();
 await button('Продолжить запись').click();
 await expect(page.getByLabel('Опишите еду',{exact:true})).toHaveValue('Обед с фото');
 const restored=await page.getByAltText('Фото еды').evaluate(async image=>{
   const blob=await (await fetch((image as HTMLImageElement).src)).blob();
   return {type:blob.type,bytes:Array.from(new Uint8Array(await blob.arrayBuffer()))};
 });
 expect(restored).toEqual({type:'image/png',bytes:Array.from(photo)});
 await button('Закрыть').click();
 await page.getByRole('dialog',{name:'Подтверждение'}).getByRole('button',{name:'Подтвердить',exact:true}).click();
 await expect.poll(async()=>await stored()).toEqual([]);
 await api('manual_prepare',{items:[food,{...food,name:'Овощи'}]});
 await page.reload();
 await button('Продолжить запись').click();
 await expect(page.getByLabel('Количество: Рис')).toHaveValue('100');
 await page.getByLabel('Количество: Рис').fill('150');
 await page.getByLabel('Количество: Овощи').fill('50');
 await expect(page.locator('.review-card').filter({hasText:'Рис'})).toContainText('150');
 await expect.poll(async()=>JSON.stringify(await stored())).toContain('150');
 await page.reload();
 await button('Продолжить запись').click();
 await expect(page.getByLabel('Количество: Рис')).toHaveValue('150');
 await expect(page.getByLabel('Количество: Овощи')).toHaveValue('50');
 await button('Записать всё').click();
 await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
 expect(operations.length).toBe(2);expect(operations[0]).toBe(operations[1]);
 const entries=(await api('diary')).entries.filter((e:any)=>e.kind==='food');
 expect(entries).toHaveLength(2);expect(entries.find((e:any)=>e.data.name==='Рис').data.amount).toBe(150);
 expect(entries.find((e:any)=>e.data.name==='Овощи').data.amount).toBe(50);
 await page.reload();
 await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
 await expect(button('Продолжить запись')).toHaveCount(0);
 // Local edits from an older review must not override a server edit made
 // after the recovery banner appeared (e.g. in a second window).
 const [draft]=await api('manual_prepare',{items:[{...food,name:'Гречка'}]});
 await page.reload();
 await page.getByRole('button',{name:/Рис/}).click();
 await page.getByLabel('Уточнение',{exact:true}).fill('Без масла');
 await button('Отправить').click();
 // The fixture rejects recognition after the entry edit has been created.
 await expect(page.getByText('Распознавание сейчас недоступно. Запишите вручную.')).toBeVisible();
 await button('Назад').click();
 await page.getByRole('dialog',{name:'Подтверждение'}).getByRole('button',{name:'Подтвердить',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
 expect(await api('drafts')).toEqual([draft]);
 await page.reload();await button('Продолжить запись').click();
 await page.getByLabel('Количество: Гречка').fill('180');
 await expect.poll(async()=>JSON.stringify(await stored())).toContain('180');
 await page.reload();await expect(button('Продолжить запись')).toBeVisible();
 await api('draft_update',{id:draft.id,version:draft.version,items:[{...food,name:'Гречка',amount:220}]});
 await button('Продолжить запись').click();
 await expect(page.getByLabel('Количество: Гречка')).toHaveValue('220');
 await button('Записать').click();
 await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
 expect((await api('diary')).entries.find((e:any)=>e.data.name==='Гречка').data.amount).toBe(220);
 // When local storage is unavailable, the server draft remains usable.
 await api('manual_prepare',{items:[{...food,name:'Фасоль'}]});
 await page.addInitScript(()=>{
   for(const name of ['indexedDB','localStorage'])Object.defineProperty(window,name,{get(){throw new DOMException('Storage disabled','SecurityError');}});
 });
 await page.reload();await button('Продолжить запись').click();
 await expect(page.getByLabel('Количество: Фасоль')).toHaveValue('100');
 await button('Записать').click();
 await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
 expect((await api('diary')).entries.find((e:any)=>e.data.name==='Фасоль').data.amount).toBe(100);
});
