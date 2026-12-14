import {test,expect} from '@playwright/test';
import {createHmac} from 'node:crypto';
import {execFileSync} from 'node:child_process';
import {existsSync,mkdtempSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {basename,join} from 'node:path';

const current='0'.repeat(64),next='a'.repeat(64);

test('release update preserves unfinished work, handles stale HTML and loads the current build',async({page})=>{
 const values={auth_date:String(Math.floor(Date.now()/1000)),user:JSON.stringify({id:70146})};
 const check=Object.entries(values).sort().map(([k,v])=>k+'='+v).join('\n');
 const secret=createHmac('sha256','WebAppData').update('123456:browser-fixture').digest();
 const raw=new URLSearchParams({...values,hash:createHmac('sha256',secret).update(check).digest('hex')}).toString();
 await page.route('https://telegram.org/js/telegram-web-app.js',route=>route.fulfill({contentType:'application/javascript',body:`window.Telegram={WebApp:{initData:${JSON.stringify(raw)},ready(){},expand(){},BackButton:{show(){},hide(){},onClick(){},offClick(){}},isActive:true}};`}));
 const versionResponse=await page.request.get('/release');
 expect(versionResponse.ok()).toBe(true);
 expect(versionResponse.headers()['cache-control']).toBe('no-store');
 let generation='';
 const api=async(action:string,data:Record<string,unknown>={})=>{
   const response=await page.request.post('/api',{headers:{'X-Telegram-Init-Data':raw},data:{action,data,generation,operation:crypto.randomUUID()}});
   const payload=await response.json();expect(response.status(),payload.error).toBe(200);generation=payload.generation;return payload.result;
 };
 await api('bootstrap');
 const profile=await api('profile_preview',{profile:{birth:'2000-01-01',sex:'male',height:180,weight:75,goal:'maintain',training:'none',training_duration:'none',everyday_routine:'seated_mobile',zone:'Europe/Moscow'}});
 await api('profile_confirm',{scope_version:1,id:profile.id,version:profile.version,use_target:true});
 let release=current;
 await page.route('**/release',route=>route.fulfill({json:{release},headers:{'Cache-Control':'no-store'}}));
 await page.route('**/api',async route=>{
   if(route.request().postDataJSON().action==='bootstrap'){
     const response=await route.fetch();const json=await response.json();json.result.recognition=true;json.result.show_update=false;await route.fulfill({response,json});
   }else await route.continue();
 });
 await page.goto('/?example=preserved#example-fragment');
 await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
 const button=(name:string)=>page.getByRole('button',{name,exact:true});
 await button('Записать еду').click();
 const input=page.getByLabel('Опишите еду',{exact:true});
 await input.fill('Не потерять этот текст');
 release=next;
 await page.evaluate(()=>window.dispatchEvent(new Event('pageshow')));
 await expect(page.getByText('Доступно обновление. Оно установится после завершения текущего действия.',{exact:true})).toBeVisible();
 await expect(input).toHaveValue('Не потерять этот текст');
 expect(new URL(page.url()).searchParams.get('release')).toBeNull();
 await button('Закрыть').click();
 await page.getByRole('dialog',{name:'Подтверждение'}).getByRole('button',{name:'Подтвердить',exact:true}).click();
 await expect.poll(()=>new URL(page.url()).searchParams.get('release'),{timeout:15000}).toBe(next);
 expect(new URL(page.url()).searchParams.get('example')).toBe('preserved');
 expect(new URL(page.url()).hash).toBe('#example-fragment');
 // The fixture intentionally still serves the old bundle: a second check must
 // leave the page usable instead of repeatedly navigating.
 await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
 let navigations=0;
 page.on('framenavigated',frame=>{if(frame===page.mainFrame())navigations++;});
 const requested=page.waitForResponse(r=>r.url().endsWith('/release'));
 await page.evaluate(()=>window.dispatchEvent(new Event('pageshow')));
 await requested;
 await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
 expect(navigations).toBe(0);

 // A new launch may initially receive old HTML from a WebView cache.
 // Serve a genuinely different compiled bundle after the updater navigates.
 const dist=mkdtempSync(join(tmpdir(),'nutrium-update-'));
 try{
   execFileSync(process.execPath,['node_modules/vite/bin/vite.js','build','--mode','test','--outDir',dist],{
     env:{...process.env,VITE_NUTRIUM_RELEASE:next,VITE_NUTRIUM_VERSION:'0.0.1'},stdio:'pipe',timeout:60000
   });
   const origin=new URL(page.url()).origin;
   let serveNext=false;
   await page.route(url=>url.origin===origin&&url.pathname==='/',async route=>{
     serveNext=release===next&&new URL(route.request().url()).searchParams.get('reload')===next;
     if(serveNext)await route.fulfill({path:join(dist,'index.html'),headers:{'Cache-Control':'no-store'}});
     else await route.fallback();
   });
   await page.route('**/assets/*',async route=>{
     const asset=join(dist,'assets',basename(new URL(route.request().url()).pathname));
     if(serveNext&&existsSync(asset))await route.fulfill({path:asset});
     else await route.fallback();
   });
   await page.goto('/?release='+current+'&example=preserved#example-fragment');
   await expect.poll(()=>new URL(page.url()).searchParams.get('reload')).toBe(next);
   await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
   await button('Настройки').click();
   await expect(page.getByText('Nutrium 0.0.1',{exact:true})).toBeVisible();
   await button('Назад').click();
   await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();

   release=current;
   await page.evaluate(()=>window.dispatchEvent(new Event('pageshow')));
   await expect.poll(()=>new URL(page.url()).searchParams.get('reload')).toBe(current);
   await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
   await button('Настройки').click();
   await expect(page.getByText('Nutrium 0.0.0',{exact:true})).toBeVisible();
 }finally{rmSync(dist,{recursive:true,force:true});}
});
