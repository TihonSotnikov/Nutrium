import {test,expect} from '@playwright/test';
import {createHmac} from 'node:crypto';

test('existing user acknowledges the feedback release notice once',async({page})=>{
 const values={auth_date:String(Math.floor(Date.now()/1000)),user:JSON.stringify({id:70138})};
 const check=Object.entries(values).sort().map(([k,v])=>k+'='+v).join('\n');
 const secret=createHmac('sha256','WebAppData').update('123456:browser-fixture').digest();
 const raw=new URLSearchParams({...values,hash:createHmac('sha256',secret).update(check).digest('hex')}).toString();
 await page.route('https://telegram.org/js/telegram-web-app.js',route=>route.fulfill({contentType:'application/javascript',body:`window.Telegram={WebApp:{initData:${JSON.stringify(raw)},ready(){},expand(){},BackButton:{show(){},hide(){},onClick(){},offClick(){}},isActive:true}};`}));
 await page.goto('/');
 const notice=page.getByRole('dialog',{name:'Что нового в Nutrium'});
 await expect(notice).toBeVisible();
 await expect(notice).toContainText('Обновили недельный отчёт');
 await page.reload();
 await expect(notice).toBeVisible();
 await notice.getByRole('button',{name:'Посмотреть новый отчёт',exact:true}).click();
 await expect(notice).toHaveCount(0);
 await expect(page.getByRole('heading',{name:'Пример отчёта',exact:true})).toBeVisible();
 await expect(page.getByRole('heading',{name:'Любопытный факт',exact:true})).toBeVisible();
 await page.reload();
 await expect(page.getByRole('heading',{name:'Дневник',exact:true})).toBeVisible();
 await expect(notice).toHaveCount(0);
 await page.goto('/?destination=report_'+'0'.repeat(32));
 await expect(page.getByRole('heading',{name:'Пример отчёта',exact:true})).toBeVisible();
});
