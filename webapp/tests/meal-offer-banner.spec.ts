import {test,expect} from '@playwright/test';
import {createHmac} from 'node:crypto';

test('saved meal offers use dismissible top banners, with distinct acceptance and decline',async({page})=>{
 const values={auth_date:String(Math.floor(Date.now()/1000)),user:JSON.stringify({id:70132})};
 const check=Object.entries(values).sort().map(([k,v])=>k+'='+v).join('\n');
 const secret=createHmac('sha256','WebAppData').update('123456:browser-fixture').digest();
 const raw=new URLSearchParams({...values,hash:createHmac('sha256',secret).update(check).digest('hex')}).toString();
 await page.route('https://telegram.org/js/telegram-web-app.js',route=>route.fulfill({contentType:'application/javascript',body:`window.Telegram={WebApp:{initData:${JSON.stringify(raw)},ready(){},expand(){},BackButton:{show(){},hide(){},onClick(){},offClick(){}},isActive:true}};`}));
 await page.goto('/');
 const request=async(action:string,data:Record<string,unknown>={})=>page.evaluate(async({raw,action,data})=>{
   const headers={'Content-Type':'application/json','X-Telegram-Init-Data':raw};
   const boot=await (await fetch('/api',{method:'POST',headers,body:JSON.stringify({action:'bootstrap',data:{}})})).json();
   const response=await fetch('/api',{method:'POST',headers,body:JSON.stringify({action,data,generation:boot.generation,operation:crypto.randomUUID()})});
   if(!response.ok)throw new Error('Fixture API '+response.status);
   return (await response.json()).result;
 },{raw,action,data});
 const profile=await request('profile_preview',{profile:{birth:'2000-01-01',sex:'male',height:180,weight:75,goal:'maintain',training:'none',training_duration:'none',everyday_routine:'seated_mobile',zone:'Europe/Moscow'}});
 await request('profile_confirm',{scope_version:1,id:profile.id,version:profile.version,use_target:true});
 const food={amount:100,unit:'g',basis_amount:100,basis_unit:'g',basis:{kcal:100,protein:3,fat:2,carbs:15}};
 for(const name of ['Чай с молоком','Каша','Сыр'])for(let i=0;i<4;i++)await request('confirm_food',{items:[{...food,name}]});
 expect(await request('offers')).toHaveLength(3);
 await page.reload();
 const banner=page.getByRole('group',{name:'Предложение сохранить блюдо'});
 await expect(banner).toContainText('Чай с молоком');
 await expect(page.locator('.diary-actions').getByText(/Сохранить «Чай с молоком»/)).toHaveCount(0);
 expect(await banner.evaluate(el=>getComputedStyle(el).position)).toBe('fixed');
 await page.emulateMedia({reducedMotion:'no-preference'});
 let failedDays=0;
 await page.route('**/api',route=>route.request().postDataJSON().action==='diary'
   ? route.fulfill({status:400,json:{error:'Ошибка дня '+(++failedDays)}}) : route.fallback());
 const surface=await banner.elementHandle();
 const previous=page.getByRole('button',{name:'Предыдущий день',exact:true});
 for(const message of ['Ошибка дня 1','Ошибка дня 2']){
   await previous.press('Enter');
   await expect(page.getByRole('alert')).toHaveText(message);
   await expect(page.locator('.app-banner')).toHaveCount(1);
   expect(await surface!.evaluate(node=>node.querySelector('[role=alert]')?.textContent)).toBe(message);
 }
 await page.getByRole('button',{name:'Скрыть уведомление'}).click();
 await expect(banner).toContainText('Чай с молоком');
 await expect(page.locator('.app-banner')).toHaveCount(1);
 await page.unroute('**/api');
 await banner.getByRole('button',{name:'Скрыть предложение'}).click();
 await expect(banner).toContainText('Каша');
 expect(await request('offers')).toHaveLength(3);
 await banner.getByRole('button',{name:'Не добавлять',exact:true}).click();
 await expect(banner).toContainText('Сыр');
 expect((await request('offers')).map((o:any)=>o.food.name)).toEqual(['Чай с молоком','Сыр']);
 await banner.getByRole('button',{name:'Добавить',exact:true}).click();
 await expect(page.getByText('Блюдо сохранено',{exact:true})).toBeVisible();
 await expect(banner).toHaveCount(0);
 expect((await request('meals')).map((m:any)=>m.food.name)).toEqual(['Сыр']);
 expect((await request('offers')).map((o:any)=>o.food.name)).toEqual(['Чай с молоком']);
 await page.reload();
 await expect(banner).toContainText('Чай с молоком');
 const dismiss=banner.getByRole('button',{name:'Скрыть предложение'});
 const box=(await dismiss.boundingBox())!;
 await page.mouse.move(box.x+box.width/2,box.y+box.height/2);
 await page.mouse.down();await page.mouse.move(box.x+box.width/2,box.y+box.height/2-45,{steps:5});await page.mouse.up();
 await expect(banner).toHaveCount(0);
 expect(await request('offers')).toHaveLength(1);
});
