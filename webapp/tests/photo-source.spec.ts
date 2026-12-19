import {test,expect} from '@playwright/test';
import {createHmac} from 'node:crypto';

test('photo source adapts to platform; Android camera, preview, fallback and gallery preserve input',async({page})=>{
 const values={auth_date:String(Math.floor(Date.now()/1000)),user:JSON.stringify({id:70133})};
 const check=Object.entries(values).sort().map(([k,v])=>k+'='+v).join('\n');
 const secret=createHmac('sha256','WebAppData').update('123456:browser-fixture').digest();
 const raw=new URLSearchParams({...values,hash:createHmac('sha256',secret).update(check).digest('hex')}).toString();
 await page.route('https://telegram.org/js/telegram-web-app.js',route=>route.fulfill({contentType:'application/javascript',body:`window.Telegram={WebApp:{initData:${JSON.stringify(raw)},platform:'ios',ready(){},expand(){},BackButton:{show(){},hide(){},onClick(fn){window.testBack=fn},offClick(){}},isActive:true}};`}));
 await page.route('**/api',async route=>{
   if(route.request().postDataJSON().action==='bootstrap'){
     const response=await route.fetch();const json=await response.json();json.result.recognition=true;await route.fulfill({response,json});
   }else await route.continue();
 });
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
 await page.reload();
 await page.getByRole('button',{name:'Записать еду',exact:true}).click();
 const capture=page.getByRole('dialog',{name:'Запись еды'});
 const input=capture.getByLabel('Опишите еду',{exact:true});
 await input.fill('Сыр 100 г');
 const menu=page.getByRole('dialog',{name:'Добавить фотографию'});
 const open=()=>capture.getByRole('button',{name:'Добавить фото'}).click();
 const photo={name:'fixture.png',mimeType:'image/png',buffer:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a0yQAAAAASUVORK5CYII=','base64')};
 const platform=async(value:string)=>page.evaluate(value=>(window as any).Telegram.WebApp.platform=value,value);
 for(const value of ['ios','tdesktop']){
   await platform(value);
   const promise=page.waitForEvent('filechooser');
   await open();
   const picker=await promise;
   await expect(menu).toHaveCount(0);
   expect(await picker.element().getAttribute('capture')).toBeNull();
   expect(picker.isMultiple()).toBe(true);
   await picker.setFiles([]);
   await expect(input).toHaveValue('Сыр 100 г');
 }
 await platform('android');
 await open();await expect(menu).toBeVisible();
 await page.screenshot({path:'test-results/android-photo-menu.png',animations:'disabled'});
 await menu.getByRole('button',{name:'Отмена',exact:true}).click();
 await expect(menu).toHaveCount(0);await expect(input).toHaveValue('Сыр 100 г');
 await open();await page.evaluate(()=>(window as any).testBack());
 await expect(menu).toHaveCount(0);await expect(input).toHaveValue('Сыр 100 г');
 await open();
 await expect(menu.getByRole('button',{name:'Сделать фото',exact:true})).toBeVisible();
 await expect(menu.getByRole('button',{name:'Выбрать из галереи',exact:true})).toBeVisible();
 await expect(menu.locator('.photo-source-option')).toHaveCount(2);
 await menu.getByRole('button',{name:'Сделать фото',exact:true}).click();
 const cameraScreen=page.getByRole('dialog',{name:'Камера',exact:true});
 const shutter=cameraScreen.getByRole('button',{name:'Сделать снимок',exact:true});
 await expect(shutter).toBeEnabled();
 const zoom=cameraScreen.getByRole('slider',{name:'Приближение',exact:true});
 await expect(zoom).toBeVisible();
 const originalWidth=await cameraScreen.locator('video').evaluate(video=>(video as HTMLVideoElement).videoWidth);
 await zoom.fill('2');
 await expect(cameraScreen.locator('video')).toHaveCSS('transform','matrix(2, 0, 0, 2, 0, 0)');
 await page.screenshot({path:'test-results/android-camera.png'});
 await shutter.click();
 await expect(cameraScreen.getByAltText('Сделанное фото')).toBeVisible();
 await expect.poll(()=>cameraScreen.getByAltText('Сделанное фото').evaluate(img=>(img as HTMLImageElement).naturalWidth)).toBe(Math.round(originalWidth/2));
 const video=cameraScreen.locator('video');
 const initialStream=await video.evaluateHandle(node=>(node as HTMLVideoElement).srcObject as MediaStream);
 await cameraScreen.getByRole('button',{name:'Переснять',exact:true}).click();
 await expect(shutter).toBeEnabled();
 await expect(zoom).toHaveValue('2');
 expect(await video.evaluate((node,initial)=>(node as HTMLVideoElement).srcObject===initial,initialStream)).toBe(true);
 await shutter.click();
 await cameraScreen.getByRole('button',{name:'Добавить и снять ещё',exact:true}).click();
 await expect(shutter).toBeEnabled();
 expect(await video.evaluate((node,initial)=>(node as HTMLVideoElement).srcObject===initial,initialStream)).toBe(true);
 await shutter.click();
 // Backgrounding releases the stream even while a photo preview is open.
 await expect(cameraScreen.getByAltText('Сделанное фото')).toBeVisible();
 await page.evaluate(()=>window.dispatchEvent(new Event('pagehide')));
 await expect(cameraScreen.getByAltText('Сделанное фото')).toBeVisible();
 expect(await initialStream.evaluate(stream=>stream.getTracks().map(track=>track.readyState))).toEqual(['ended']);
 await expect(cameraScreen.getByRole('button',{name:'Добавить и снять ещё',exact:true})).toHaveCount(0);
 await cameraScreen.getByRole('button',{name:'Использовать фото',exact:true}).click();
 await expect(cameraScreen).toHaveCount(0);
 await expect(capture.getByAltText('Фото еды')).toHaveCount(2);
 await open();await menu.getByRole('button',{name:'Сделать фото',exact:true}).click();
 await expect(shutter).toBeEnabled();
 await page.evaluate(()=>(window as any).testBack());
 await expect(cameraScreen).toHaveCount(0);
 await expect(capture.getByAltText('Фото еды')).toHaveCount(2);
 // Simulate an Android WebView exposing hardware zoom and two distinct cameras.
 // The underlying synthetic video remains real, so switching also tests track cleanup.
 await page.evaluate(()=>{
   const original=navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
   const tracks:MediaStreamTrack[]=[];
   (window as any).cameraTest={tracks,requested:[]};
   navigator.mediaDevices.enumerateDevices=async()=>['rear','wide'].map(id=>({deviceId:id,kind:'videoinput',label:id,groupId:'',toJSON(){return {};}} as MediaDeviceInfo));
   navigator.mediaDevices.getUserMedia=async constraints=>{
     const video=constraints?.video as MediaTrackConstraints;
     const device=(video.deviceId as ConstrainDOMStringParameters|undefined)?.exact||'rear';
     (window as any).cameraTest.requested.push(device);
     const stream=await original({video:true,audio:false});
     const track=stream.getVideoTracks()[0];tracks.push(track);
     const getSettings=track.getSettings.bind(track);let currentZoom=1;
     track.getSettings=()=>({...getSettings(),deviceId:String(device),zoom:currentZoom});
     track.getCapabilities=()=>({zoom:{min:1,max:4,step:.1}} as MediaTrackCapabilities);
     track.applyConstraints=async constraints=>{currentZoom=(constraints?.advanced?.[0] as any)?.zoom??currentZoom;};
     return stream;
   };
 });
 await open();await menu.getByRole('button',{name:'Сделать фото',exact:true}).click();
 await expect(shutter).toBeEnabled();
 await expect(zoom).toHaveAttribute('max','4');
 await zoom.fill('2');
 await expect(cameraScreen.locator('.camera-zoom span')).toHaveText('2×');
 await expect(cameraScreen.locator('video')).toHaveCSS('transform','matrix(1, 0, 0, 1, 0, 0)');
 await cameraScreen.getByRole('button',{name:'Переключить камеру',exact:true}).click();
 await expect(shutter).toBeEnabled();
 await expect.poll(()=>page.evaluate(()=>(window as any).cameraTest.requested)).toEqual(['rear','wide']);
 expect(await page.evaluate(()=>(window as any).cameraTest.tracks[0].readyState)).toBe('ended');
 await cameraScreen.getByRole('button',{name:'Закрыть камеру',exact:true}).click();
 await expect.poll(()=>page.evaluate(()=>(window as any).cameraTest.tracks[1].readyState)).toBe('ended');
 // A WebView that denies camera permission still has a gallery fallback.
 await page.evaluate(()=>{
   navigator.mediaDevices.getUserMedia=async()=>{throw new DOMException('Denied','NotAllowedError');};
 });
 await open();await menu.getByRole('button',{name:'Сделать фото',exact:true}).click();
 await expect(cameraScreen.getByText('Не удалось открыть камеру.',{exact:false})).toBeVisible();
 const cameraPromise=page.waitForEvent('filechooser');
 await cameraScreen.getByRole('button',{name:'Выбрать из галереи',exact:true}).click();
 const camera=await cameraPromise;
 expect(await camera.element().getAttribute('capture')).toBeNull();
 expect(camera.isMultiple()).toBe(true);
 await camera.setFiles(photo);
 await expect(capture.getByAltText('Фото еды')).toHaveCount(3);
 await open();
 const galleryPromise=page.waitForEvent('filechooser');
 await menu.getByRole('button',{name:'Выбрать из галереи',exact:true}).click();
 const gallery=await galleryPromise;
 expect(await gallery.element().getAttribute('capture')).toBeNull();
 expect(gallery.isMultiple()).toBe(true);
 await gallery.setFiles([photo,{...photo,name:'second.png'}]);
 await expect(capture.getByAltText('Фото еды')).toHaveCount(5);
 await open();await menu.getByRole('button',{name:'Отмена',exact:true}).click();
 await expect(capture.getByAltText('Фото еды')).toHaveCount(5);
 await expect(input).toHaveValue('Сыр 100 г');

 const submittedPhotos: string[][] = [];
 await page.route('**/api', async route => {
   const request = route.request().postDataJSON();
   if (request.action !== 'recognize') return route.fallback();
   submittedPhotos.push(request.data.photos);
   await route.fulfill({status:400,json:{error:'Тестовый ответ распознавания.'}});
 });
 await page.evaluate(() => {
   const read = FileReader.prototype.readAsDataURL;
   FileReader.prototype.readAsDataURL = function(file) {
     if (file instanceof File && file.name === 'second.png') {
       queueMicrotask(() => this.dispatchEvent(new ProgressEvent('error')));
       return;
     }
     read.call(this, file);
   };
 });
 const submit = capture.getByRole('button',{name:'Отправить'});
 await submit.click();
 await expect(page.getByText('Не удалось прочитать фото №5. Удалите его и прикрепите заново.',{exact:true})).toBeVisible();
 expect(submittedPhotos).toHaveLength(0);
 await expect(capture.getByAltText('Фото еды')).toHaveCount(5);
 await expect(input).toHaveValue('Сыр 100 г');
 await capture.getByRole('button',{name:'Удалить фото 5',exact:true}).click();
 await open();
 const replacement = page.waitForEvent('filechooser');
 await menu.getByRole('button',{name:'Выбрать из галереи',exact:true}).click();
 await (await replacement).setFiles(photo);
 await submit.click();
 await expect.poll(() => submittedPhotos.map(photos => photos.length)).toEqual([5]);
});
