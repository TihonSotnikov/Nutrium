import {test,expect,type Locator} from '@playwright/test';
import {createHmac} from 'node:crypto';

async function monochromePalette(shell:Locator){
 const colors=await shell.evaluate(el=>({background:getComputedStyle(el).backgroundColor,heading:getComputedStyle(el.querySelector('h1')!).color}));
 const luminance=(color:string)=>{
   const channels=color.match(/^rgb\((\d+), (\d+), (\d+)\)$/)?.slice(1).map(Number);
   expect(channels).toBeDefined();
   expect(new Set(channels).size).toBe(1);
   const value=channels![0]/255;
   return value<=.04045?value/12.92:((value+.055)/1.055)**2.4;
 };
 const bg=luminance(colors.background),fg=luminance(colors.heading);
 expect((Math.max(bg,fg)+.05)/(Math.min(bg,fg)+.05)).toBeGreaterThanOrEqual(4.5);
 return colors;
}

test('the first HTML paint contains the complete monochrome loading screen without JavaScript',async({browser,baseURL})=>{
 const context=await browser.newContext({javaScriptEnabled:false,viewport:{width:393,height:852}});
 try{
   const page=await context.newPage();
   await page.route('https://telegram.org/js/telegram-web-app.js',route=>route.fulfill({contentType:'application/javascript',body:''}));
   await page.goto(baseURL!);
   const shell=page.locator('#startup-shell');
   await expect(shell).toBeVisible();
   await monochromePalette(shell);
   await expect(shell.getByRole('heading',{name:'Nutrium'})).toBeVisible();
   await expect.poll(()=>shell.locator('img').evaluate((img:HTMLImageElement)=>img.complete&&img.naturalWidth>0)).toBe(true);
   await expect(shell.getByLabel('Загрузка',{exact:true})).toBeVisible();
 }finally{await context.close();}
});

test('startup hides all destination screens until initialization succeeds and allows retry',async({page})=>{
 const values={auth_date:String(Math.floor(Date.now()/1000)),user:JSON.stringify({id:70134})};
 const check=Object.entries(values).sort().map(([k,v])=>k+'='+v).join('\n');
 const secret=createHmac('sha256','WebAppData').update('123456:browser-fixture').digest();
 const raw=new URLSearchParams({...values,hash:createHmac('sha256',secret).update(check).digest('hex')}).toString();
 await page.route('https://telegram.org/js/telegram-web-app.js',route=>route.fulfill({contentType:'application/javascript',body:`window.Telegram={WebApp:{initData:${JSON.stringify(raw)},ready(){},expand(){},BackButton:{show(){},hide(){},onClick(){},offClick(){}},isActive:true}};`}));
 let delayed=false,fail=false,release:()=>void=()=>{};
 let gate=Promise.resolve();
 await page.route('**/api',async route=>{
   const action=route.request().postDataJSON().action;
   if(action==='drafts'&&delayed){await gate;delayed=false;}
   if(action==='offers'&&fail){fail=false;await route.fulfill({status:400,json:{error:'Тестовая ошибка загрузки'}});return;}
   await route.continue();
 });
 await page.goto('/');
 await expect(page.getByText('Закрытое тестирование',{exact:true})).toBeVisible();
 const request=async(action:string,data:Record<string,unknown>={})=>page.evaluate(async({raw,action,data})=>{
   const headers={'Content-Type':'application/json','X-Telegram-Init-Data':raw};
   const boot=await (await fetch('/api',{method:'POST',headers,body:JSON.stringify({action:'bootstrap',data:{}})})).json();
   const response=await fetch('/api',{method:'POST',headers,body:JSON.stringify({action,data,generation:boot.generation,operation:crypto.randomUUID()})});
   if(!response.ok)throw new Error('Fixture API '+response.status);
   return (await response.json()).result;
 },{raw,action,data});
 const profile=await request('profile_preview',{profile:{birth:'2000-01-01',sex:'male',height:180,weight:75,goal:'maintain',training:'none',training_duration:'none',everyday_routine:'seated_mobile',zone:'Europe/Moscow'}});
 await request('profile_confirm',{scope_version:1,id:profile.id,version:profile.version,use_target:true});
 delayed=true;fail=true;gate=new Promise<void>(resolve=>{release=resolve;});
 const pending=page.waitForRequest(r=>r.url().endsWith('/api')&&r.postDataJSON().action==='drafts');
 await page.reload();await pending;
 await expect(page.getByRole('heading',{name:'Nutrium',exact:true})).toBeVisible();
 await expect(page.getByLabel('Загрузка',{exact:true})).toBeVisible();

 await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toHaveCount(0);
 await expect(page.getByRole('navigation')).toHaveCount(0);
 release();
 await expect(page.getByRole('alert')).toHaveText('Тестовая ошибка загрузки');
 await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toHaveCount(0);
 await page.getByRole('button',{name:'Повторить',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
 await expect(page.getByLabel('Загрузка',{exact:true})).toHaveCount(0);
 let palette:Awaited<ReturnType<typeof monochromePalette>>|undefined;
 for(const design of ['A','B','C','D']){
   delayed=true;gate=new Promise<void>(resolve=>{release=resolve;});
   const pending=page.waitForRequest(r=>r.url().endsWith('/api')&&r.postDataJSON().action==='drafts');
   await page.goto('/?renderer='+design);await pending;
   await expect(page.locator('html')).toHaveAttribute('data-nutrium-renderer',design);
   const shell=page.locator('.nutrium-startup');
   await expect(shell).toHaveCount(1);
   const current=await monochromePalette(shell);
   if(palette)expect(current).toEqual(palette);else palette=current;
   await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toHaveCount(0);
   await expect(page.getByLabel('Загрузка',{exact:true})).toBeVisible();
   if(design==='A')await page.screenshot({path:'test-results/monochrome-startup.png'});
   release();
   await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
   await expect(shell).toHaveCount(0);
 }
});
