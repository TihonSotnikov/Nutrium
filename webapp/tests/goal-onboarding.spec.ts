import {test,expect} from '@playwright/test';
import {createHmac} from 'node:crypto';
import {setDateWheel,setDateWheels} from './date-wheel';

test('combined goal question works in every presentation and resumes legacy questionnaires',async({page})=>{
 const values={auth_date:String(Math.floor(Date.now()/1000)),user:JSON.stringify({id:70148})};
 const check=Object.entries(values).sort().map(([k,v])=>k+'='+v).join('\n');
 const secret=createHmac('sha256','WebAppData').update('123456:browser-fixture').digest();
 const raw=new URLSearchParams({...values,hash:createHmac('sha256',secret).update(check).digest('hex')}).toString();
 await page.route('https://telegram.org/js/telegram-web-app.js',route=>route.fulfill({contentType:'application/javascript',body:`window.Telegram={WebApp:{platform:/Android/.test(navigator.userAgent)?'android':'ios',initData:${JSON.stringify(raw)},ready(){},expand(){},BackButton:{show(){},hide(){},onClick(){},offClick(){}},isActive:true}};`}));
 let generation='';
 const api=async(action:string,data:Record<string,unknown>={})=>{
   const response=await page.request.post('/api',{headers:{'X-Telegram-Init-Data':raw},data:{action,data,generation,operation:crypto.randomUUID()}});
   const payload=await response.json();expect(response.status(),payload.error).toBe(200);generation=payload.generation;return payload.result;
 };
 await api('bootstrap');
 await page.emulateMedia({reducedMotion:'reduce'});
 const target=page.getByLabel('Желаемый вес (необязательно), кг',{exact:true});
 const duration=page.getByRole('slider',{name:'Срок, месяцев'});
 const next=page.getByRole('button',{name:'Далее',exact:true});
 const progress=page.getByRole('progressbar',{name:'Заполнение анкеты'});
 const goal=page.getByRole('heading',{name:'Какая у вас цель по весу?'});
 for(const design of ['A','B','C','D','neutral']){
   await test.step(design,async()=>{
     await api('questionnaire',{profile:{zone:'Europe/Moscow'},step:0});
     await page.goto(design==='neutral'?'/':'/?renderer='+design);
     await expect(goal).toBeVisible();
     await expect(progress).toHaveAttribute('aria-valuenow','1');
     await expect(page.locator('html')).toHaveAttribute('data-nutrium-renderer',design);
     await page.getByRole('radio',{name:'Снизить вес',exact:true}).check();
     await expect(target).toBeVisible();
     await expect(duration).toHaveCount(0);
     await target.fill('70,5');
     await expect(duration).toHaveValue('6');
     await duration.press('ArrowRight');
     await expect(duration).toHaveValue('7');
     await page.getByRole('radio',{name:'Поддерживать вес',exact:true}).check();
     await expect(target).toHaveCount(0);
     await expect(duration).toHaveCount(0);
     await page.getByRole('radio',{name:'Набрать вес',exact:true}).check();
     await expect(target).toBeVisible();
     await target.fill('80');
     await page.getByRole('radio',{name:'Снизить вес',exact:true}).check();
     await target.fill('70,5');
     await expect(duration).toHaveValue('7');
     await target.blur();
     await page.evaluate(()=>window.scrollTo(0,0));
     expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
     await page.screenshot({path:'test-results/combined-goal-'+design+'.png',fullPage:true});
     await next.click();
     await expect(page.getByRole('heading',{name:'Укажите дату рождения'})).toBeVisible();
     const saved=(await api('bootstrap')).questionnaire;
     expect(saved.profile).toMatchObject({goal:'lose',goal_weight:70.5,goal_months:7});
     await page.reload();
     await expect(page.getByRole('heading',{name:'Укажите дату рождения'})).toBeVisible();
     const birth=page.getByRole('button',{name:/^Дата рождения/});
     const birthPicker=page.getByRole('dialog',{name:'Дата рождения',exact:true});
     await birth.tap();
     await expect(birthPicker.getByRole('spinbutton')).toHaveCount(3);
     for(const [i,name] of ['День','Месяц','Год'].entries()){
       await expect(birthPicker.getByRole('spinbutton').nth(i)).toHaveAccessibleName(name);
     }
     if(design==='A'){
       await setDateWheels(birthPicker,'2000-02-29');
       await setDateWheel(birthPicker,'Год',2001);
       await expect(birthPicker.getByRole('spinbutton',{name:'День'})).toHaveAttribute('aria-valuenow','28');
       await page.keyboard.press('Escape');
       await expect(birthPicker).toHaveCount(0);
       await expect(birth).toHaveAttribute('data-date','');
       await expect(birth).toBeFocused();
       await birth.tap();
     }
     await setDateWheels(birthPicker,'2000-01-01');
     await birthPicker.getByRole('button',{name:'Готово',exact:true}).tap();
     await expect(birth).toHaveAttribute('data-date','2000-01-01');
     await next.click();
     await page.getByRole('radio',{name:'Мужской',exact:true}).check();
     await page.getByLabel('Рост, см').fill('180');
     await page.getByLabel('Текущий вес, кг').fill('65');
     await next.click();
     await expect(page.getByText('Желаемый вес не соответствует выбранной цели. Вернитесь к выбору цели или проверьте текущий вес.',{exact:true})).toBeVisible();
     await page.getByLabel('Текущий вес, кг').fill('70,7');
     await expect(page.getByText('Расчётный темп — менее 0,1 кг в неделю')).toBeVisible();
     await page.getByLabel('Текущий вес, кг').fill('75');
     await next.click();
     await expect(page.getByRole('heading',{name:'Какими тренировками вы занимаетесь?'})).toBeVisible();
     expect((await api('bootstrap')).questionnaire.step).toBe(3);
     expect((await api('bootstrap')).questionnaire.profile.birth).toBe('2000-01-01');
   });
 }
 // A saved pre-update questionnaire at the removed step must retain its data.
 await api('questionnaire',{profile:{goal:'gain',goal_weight:80,goal_months:9,birth:'2000-01-01',sex:'male',height:180,weight:75,zone:'Europe/Moscow'},step:16});
 await page.goto('/?renderer=C');
 await expect(goal).toBeVisible();
 await expect(target).toHaveValue('80');
 await expect(duration).toHaveValue('9');
 await page.getByRole('radio',{name:'Поддерживать вес',exact:true}).check();
 await next.click();
 await expect(page.getByRole('heading',{name:'Укажите дату рождения'})).toBeVisible();
 const maintained=(await api('bootstrap')).questionnaire.profile;
 expect(maintained).toMatchObject({goal:'maintain',goal_weight:null,goal_months:null,pace:null,weight:75,height:180});
 // Finish a directional questionnaire through the authoritative preview.
 await api('questionnaire',{profile:{goal:'lose',goal_weight:70.5,goal_months:7,birth:'2000-01-01',sex:'male',height:180,weight:75,zone:'Europe/Moscow'},step:3});
 await page.goto('/?renderer=C');
 await page.getByRole('radio',{name:'Не тренируюсь',exact:true}).check();
 await next.click();
 await page.getByRole('radio',{name:/Большую часть дня сижу/}).check();
 await next.click();
 await expect(page.getByRole('heading',{name:'Приёмы пищи',exact:true})).toBeVisible();
 await expect(progress).toHaveAttribute('aria-valuetext','Шаг 6 из 8');
 await next.click();
 await expect(page.getByRole('heading',{name:'Напоминание о взвешивании',exact:true})).toBeVisible();
 await expect(progress).toHaveAttribute('aria-valuetext','Шаг 7 из 8');
 await next.click();
 await expect(page.getByRole('heading',{name:'Ваши цели питания',exact:true})).toBeVisible();
 const draft=(await api('bootstrap')).drafts.find((d:any)=>d.kind==='mini_profile');
 expect(draft.preview.profile).toMatchObject({goal:'lose',goal_weight:70.5,goal_months:7});
 expect(draft.preview.profile.pace).toBeLessThan(0);
 expect(draft.preview.target).toBeTruthy();
 for(const design of ['A','B','C','D','neutral']){
   await test.step('results layout '+design,async()=>{
     await page.goto(design==='neutral'?'/':'/?renderer='+design);
     await expect(page.getByRole('heading',{name:'Ваши цели питания',exact:true})).toBeVisible();
     await expect(progress).toHaveAttribute('aria-valuetext','Шаг 8 из 8');
     const panel=page.locator('.reference-panel');
     const info=panel.getByRole('button',{name:'Что такое начальная оценка расхода'});
     const value=panel.locator('.reference-value');
     for(const width of [320,390]){
       await page.setViewportSize({width,height:844});
       await expect(info).toBeVisible();
       expect(await info.evaluate(el=>({width:el.getBoundingClientRect().width,height:el.getBoundingClientRect().height}))).toEqual({width:20,height:20});
       expect(await value.evaluate(el=>{
         const children=Array.from(el.children).map(c=>c.getBoundingClientRect());
         return Math.abs(children[0].bottom-children[1].bottom)<20&&el.scrollWidth<=el.clientWidth;
       })).toBe(true);
       expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
       await info.click();
       await expect(panel.getByRole('note')).toBeVisible();
       await expect(panel.getByRole('note')).toContainText('Цель по калориям может отличаться');
       expect(await panel.evaluate(el=>el.scrollWidth<=el.clientWidth)).toBe(true);
       await info.click();
       await expect(panel.getByRole('note')).toHaveCount(0);
     }
     await page.evaluate(()=>window.scrollTo(0,0));
     await page.screenshot({path:'test-results/onboarding-result-'+design+'.png',fullPage:true});
   });
 }
});
