import type {MealAssignment,MealPlan,SetupPreferences} from './meal-plan';
/** Shared navigation, transport and presentation-independent application state. */
import { writable, get } from 'svelte/store';
import {technicalEvent,clearTechnicalEvents} from './diagnostics';
export type Screen = 'welcome'|'onboarding'|'diary'|'capture'|'review'|'meal'|'portion'|'stats'|'settings'|'profile'|'target'|'report'|'about'|'privacy'|'survey'|'error';
export type Nutrition = {kcal:number;protein:number;fat:number;carbs:number};
export type Food = {name:string;amount:number;unit:'g'|'ml'|'serving';basis_amount:number;basis_unit:'g'|'ml'|'serving';basis:Nutrition;actual?:Nutrition;serving_mass?:number|null;density?:number|null;item_count?:number|null};
export type ProfilePreview = {profile:Record<string,any>;target:Nutrition|null;reason?:string;reason_code?:string;pins:Record<string,number>;removed_pins:Record<string,number>;initial_reference?:number;observed?:number;unchanged?:boolean;goal_estimate?:{date:string;pace:number;weight:number}|null;initial_weight?:{date:string;entered_date:string;existing:{value:number;version:number}|null}};
export type CandidateRef = {id:string;version:number};
export type Draft = {id:string;version:number;kind:string;state:string;template?:boolean;items?:Food[];manual_input?:Food|null;candidate_hint?:string;day?:string;origin_day?:string;meal_suggestion?:string;day_info?:Day;processing?:boolean;retry_available?:boolean;pending?:Record<string,unknown>;label_source?:Record<string,unknown>;question?:string;error?:string;portion_estimated?:boolean;uncertainty?:string[];issues?:string[];model_answer?:string;target?:Nutrition;proposal?:string;goal_profile?:{goal:string}|null;previous?:Nutrition|null;preview?:ProfilePreview;ambiguous?:string[];ambiguous_days?:Day[];replacement?:unknown;entry?:string;base?:number};
export type Day = {id:string;date:string;start:string;closed:boolean;status:string|null};
export type Entry = {id:string;version:number;kind:string;confirmed:string;local_time:string;within_day:boolean;meal_period?:MealAssignment;data:Food & {value:number}};
export type Diary = Day & {today:string;boundary_minute:number;previous:Day;next:Day|null;entries:Entry[];total:Nutrition|null;target:Nutrition|null};
export type Bootstrap = {design:import("./appearance").DesignId;access:string;profile:Record<string,any>|null;profile_review_required:boolean;scope_version:number;personal_available:boolean;can_weigh:boolean;weight_recording:boolean;settings:Record<string,any>;meal_plan:MealPlan;meal_plan_defaults?:MealPlan;show_meal_update?:boolean;show_update?:boolean;pilot:boolean;questionnaire:{profile:Record<string,any>;step:number;review?:boolean;base?:number;scope_version?:number;preferences?:SetupPreferences}|null;legal_links:Record<string,string>;legal_version:string;recognition:boolean;voice:boolean;has_food?:boolean;survey:import('./weekly-survey').SurveyState|null;survey_due?:string|null;admin:boolean;diary?:Diary;drafts?:Draft[];completeness?:Day;profile_version:number;age_review:string|null;height_check:{height:number}|null;quota:{limit:number;remaining:number;hours:number;next:string|null};next_report?:string|null;clock?:{zone:string;minute:number;next_boundary:string}};
export const privacyOnly=(access?:string)=>access==='expired'||access==='blocked';
export type HistoryActual = {[K in keyof Nutrition]:number|null} & {weight:number|null};
export type HistoryPoint = {day:string;date:string;start:string;actual:HistoryActual;target:Nutrition|null;estimate:number|null;completeness:string;comparable:boolean;closed:boolean;intraday?:{start_minute:number;hours:Record<string,HistoryActual>;untimed:HistoryActual}};
export type RecentFood = {id:string;version:number;food:Food};
export type Meal = RecentFood & {uses:number};
export type Telegram = {initData:string;initDataUnsafe?:{start_param?:string};ready():void;expand():void;requestFullscreen?():void;isVersionAtLeast?(version:string):boolean;isFullscreen?:boolean;disableVerticalSwipes?():void;safeAreaInset?:{top:number;bottom:number;left:number;right:number};contentSafeAreaInset?:{top:number;bottom:number;left:number;right:number};setHeaderColor?(color:string):void;setBackgroundColor?(color:string):void;setBottomBarColor?(color:string):void;SettingsButton?:{hide():void};MainButton?:{hide():void};SecondaryButton?:{hide():void};hideKeyboard?():void;close():void;BackButton:{show():void;hide():void;onClick(fn:()=>void):void;offClick(fn:()=>void):void};enableClosingConfirmation?():void;disableClosingConfirmation?():void;isActive?:boolean;onEvent?(event:string,fn:()=>void):void;offEvent?(event:string,fn:()=>void):void;openLink?(url:string):void;platform?:string;version?:string};
export const telegram = (typeof window==='undefined'?undefined:(window as unknown as {Telegram?:{WebApp?:Telegram}}).Telegram?.WebApp);
export const boot = writable<Bootstrap|null>(null);
export const currentDay = writable<Diary|null>(null);
export const screen = writable<Screen>('welcome');
export const stack = writable<Screen[]>([]);
export const failure = writable('');
export const busy = writable(false);
export const connectionWaiting = writable(false);
export const recognitionWaiting = writable(false);
export const recognitionInterrupted = writable(false);
let recognitionController:AbortController|null=null;
const waitingRequests=new Set<symbol>();
function waiting(key:symbol,value:boolean){
 if(value)waitingRequests.add(key);else waitingRequests.delete(key);
 connectionWaiting.set(waitingRequests.size>0);
}
export function stopRecognitionWaiting(){recognitionController?.abort();}
class RecognitionWaitStopped extends Error {}
export const ambiguous = writable<Day[]>([]);
export const activeDraft = writable<Draft|null>(null);
let generation = '';
let authEpoch = 0;
export const sessionEpoch = writable(0);
export function sessionVersion(){return authEpoch;}
export function draftStorageKey(){return generation;}
export function checkSession(epoch:number){if(epoch!==authEpoch)throw new Error('Сессия изменилась.');}
const pendingKey='nutrium.pendingOperation';
const recognitionPendingKey='nutrium.pendingRecognition';
type PendingMarker={id:string;generation:string;action?:string};
function marker(key:string):PendingMarker|null{
 try{const value=JSON.parse(localStorage.getItem(key)||'null');return value&&typeof value.id==='string'&&typeof value.generation==='string'?value:null;}catch{return null;}
}
function mark(id:string,action:string){try{localStorage.setItem(action==='recognize'?recognitionPendingKey:pendingKey,JSON.stringify({id,generation,action}));}catch{}}
function unmark(id?:string){try{for(const key of [pendingKey,recognitionPendingKey])if(!id||marker(key)?.id===id)localStorage.removeItem(key);}catch{}}
export async function recoverOperation(recognitionOnly=false):Promise<{committed:boolean;action?:string}|null>{
 let recovered:{committed:boolean;action?:string}|null=null;
 for(const key of [pendingKey,recognitionPendingKey]){
   const saved=marker(key);
   if(!saved||recognitionOnly&&saved.action!=='recognize')continue;
   if(saved.generation!==generation){unmark(saved.id);continue;}
   const result=await api<{committed:boolean}>('receipt_resolve',{id:saved.id});
   unmark(saved.id);
   for(const [request,id] of uncertain)if(id===saved.id)uncertain.delete(request);
   recovered={committed:result.committed,action:saved.action};
 }
 return recovered;
}
function invalidate(nextGeneration=''){
 clearTechnicalEvents();authEpoch++;generation=nextGeneration;recognitionController?.abort();recognitionInterrupted.set(false);uncertain.clear();unmark();
 boot.set(null);currentDay.set(null);activeDraft.set(null);stack.set([]);ambiguous.set([]);
 screen.set('error');sessionEpoch.set(authEpoch);
}
export class UncertainOperationError extends Error {}
const backgroundActions=new Set(['event','active_time','survey_save','voice_cancel','receipt_resolve']);
async function retryDelay(epoch:number,attempt:number,signal?:AbortSignal,persistent=false){
  if(signal?.aborted)throw new RecognitionWaitStopped();
  await new Promise<void>(resolve=>{
    const offline=!navigator.onLine;
    const finish=()=>{clearTimeout(timer);clearInterval(interval);window.removeEventListener('online',finish);signal?.removeEventListener('abort',finish);resolve();};
    const interval=window.setInterval(()=>{if(epoch!==authEpoch||signal?.aborted||offline&&navigator.onLine)finish();},1000);
    const timer=offline?undefined:window.setTimeout(finish,Math.min(persistent?15000:4000,500*2**Math.min(attempt,5)));
    window.addEventListener('online',finish,{once:true});
    signal?.addEventListener('abort',finish,{once:true});
  });
  checkSession(epoch);
  if(signal?.aborted)throw new RecognitionWaitStopped();
}
// Recover the base64 overhead of large media uploads without re-encoding images or audio.
async function mediaBody(json:string):Promise<string|Blob>{
 if(json.length<256*1024||typeof CompressionStream==='undefined')return json;
 try{
   const stream=new Blob([json]).stream().pipeThrough(new CompressionStream('gzip'));
   return await new Response(stream).blob();
 }catch{return json;}
}
/** Use a portable AbortController rather than AbortSignal.timeout (older WebViews). */
async function fetchApi(body:string|Blob,signal?:AbortSignal,timeout=60000){
 const controller=new AbortController();
 const cancel=()=>controller.abort();
 const timer=window.setTimeout(cancel,timeout);
 signal?.addEventListener('abort',cancel,{once:true});
 if(signal?.aborted)cancel();
 try{
   const headers:Record<string,string>={'Content-Type':'application/json','X-Telegram-Init-Data':telegram!.initData};
   if(typeof body!=='string')headers['Content-Encoding']='gzip';
   const response=await fetch('/api',{method:'POST',headers,body,signal:controller.signal});
   if(response.status===415&&typeof body!=='string')return {response,payload:null};
   return {response,payload:await response.json()};
 }finally{clearTimeout(timer);signal?.removeEventListener('abort',cancel);}
}
const uncertain = new Map<string,string>();
const readActions = new Set(['bootstrap','diary','drafts','meals','recent_foods','offers','history','energy','report_get','report_status','reports','proposal_get','export','admin_feedback','voice_status','goal_estimate']);
export async function api<T=any>(action:string,data:Record<string,unknown>={},operation?:string,retrySignal?:AbortSignal):Promise<T> {
 if (!telegram?.initData || (!generation&&action!=='bootstrap')) throw new Error('Откройте Nutrium через Telegram.');
 const epoch = authEpoch;
 const sentGeneration = generation;
 // Never retain audio in the uncertain-request map. The composer owns the retry ID.
 const key = action==='voice_start'&&operation ? operation : JSON.stringify([action,data]);
 const op = operation ?? (readActions.has(action)||action.startsWith('admin_')||action==='pilot_open' ? undefined : uncertain.get(key) ?? crypto.randomUUID());
 const track=!!op&&!['event','active_time','survey_save','receipt_resolve','voice_cancel'].includes(action);
 if(track)mark(op!,action);
 let response!:Response;
 let payload:any;
 const automatic=!action.startsWith('admin_')&&action!=='pilot_open'&&!backgroundActions.has(action)&&!['delete_account','clear','appearance'].includes(action);
 const json=JSON.stringify({action,data,operation:op,generation:sentGeneration});
 const persistent=action==='recognize';
 const controller=persistent?new AbortController():null;
 if(controller)recognitionController=controller;
 const waitKey=Symbol(action);
 const mayRetry=(attempt:number)=>automatic&&!retrySignal?.aborted&&(persistent||attempt<3||!navigator.onLine);
 const wait=async(attempt:number)=>{
   technicalEvent('network',get(screen));
   waiting(waitKey,true);
   if(persistent)recognitionWaiting.set(true);
   await retryDelay(epoch,attempt,controller?.signal??retrySignal,persistent);
 };
 try{
   let body=(persistent||action==='voice_start')?await mediaBody(json):json;
   checkSession(epoch);
   for(let attempt=0;;attempt++){
     if(retrySignal?.aborted)throw new Error('Запись отменена.');
     if(controller?.signal.aborted)throw new RecognitionWaitStopped();
     try{
       ({response,payload}=await fetchApi(body,controller?.signal,action==='appearance'?8000:60000));
       checkSession(epoch);
       if(response.status===415&&typeof body!=='string'){body=json;continue;}
     }catch(e){
       checkSession(epoch);
       body=json;
       if(op)uncertain.set(key,op);
       if(controller?.signal.aborted)throw new RecognitionWaitStopped();
       if(mayRetry(attempt)){await wait(attempt);continue;}
       technicalEvent('network',get(screen));
       throw new UncertainOperationError('Не удалось получить ответ сервера. Повторите действие с теми же данными.');
     }
     if((response.status>=500||persistent&&response.status===408)&&mayRetry(attempt)){
       if(op)uncertain.set(key,op);
       await wait(attempt);continue;
     }
     break;
   }
 }catch(e){
   if(persistent&&e instanceof RecognitionWaitStopped&&epoch===authEpoch){
     if(op)uncertain.set(key,op);
     recognitionInterrupted.set(true);
   }
   throw e;
 }finally{
   waiting(waitKey,false);
   if(controller&&recognitionController===controller){recognitionController=null;recognitionWaiting.set(false);}
 }
 if(epoch!==authEpoch||(sentGeneration!==generation&&payload.generation!==generation))throw new Error('Сессия изменилась.');
 if(!response.ok){
  technicalEvent(response.status>=500?'api_server':response.status===401||response.status===403?'auth':'api_client',get(screen));
  if(action==='recognize'||action.startsWith('voice_'))technicalEvent('recognition',get(screen));
  if(response.status===401 || response.status===403 || (response.status===409&&!payload.days)) invalidate();
  if(payload.days) ambiguous.set(payload.days);
  if(response.status<500){uncertain.delete(key);if(track)unmark(op);}else if(op)uncertain.set(key,op);
  if(response.status>=500)throw new UncertainOperationError(payload.error || 'Повторите действие с теми же данными.');
  throw new Error(payload.error || 'Не удалось выполнить действие.');
 }
 uncertain.delete(key);if(track)unmark(op);
 if(action==='delete_account'){invalidate();return payload.result as T;}
 if(generation&&generation!==payload.generation){
  if(action!=='bootstrap'&&action!=='clear'){invalidate();throw new Error('Данные аккаунта изменились.');}
  invalidate(payload.generation);
 }
 generation=payload.generation;
 return payload.result as T;
}
const positions:number[]=[];
export function navigate(next:Screen,root=false){
 if(root){stack.set([]);positions.length=0;} else {positions.push(window.scrollY);stack.update(s=>[...s,get(screen)]);}
 failure.set(''); screen.set(next); if(next!=='capture')window.scrollTo(0,0);
 technicalEvent('open',next);
}
export function back(){
 technicalEvent('back',get(screen));
 const s=get(stack);
 const top=s.length ? positions.pop() ?? 0 : 0;
 if(s.length){
   const previous=s[s.length-1];
   screen.set(previous);
   stack.set(s.slice(0,-1));
   requestAnimationFrame(()=>{if(get(screen)===previous)window.scrollTo(0,top);});
 }else if(get(boot)?.diary){screen.set('diary');}else if(!privacyOnly(get(boot)?.access)){screen.set('welcome');}
 failure.set('');
 return top;
}
export async function refresh(day?:string,ordinary=false){
 const before=authEpoch;const result=await api<Bootstrap>('bootstrap',{offer_prompt:ordinary});
 const epoch=authEpoch;if(before!==epoch)day=undefined;
 const diary=result.diary?(day&&day!==result.diary.id?await api<Diary>('diary',{day}):result.diary):null;
 checkSession(epoch);boot.set(result);currentDay.set(diary);
 return result;
}
export async function selectDay(day:string){const epoch=authEpoch;const data=await api<Diary>('diary',{day});checkSession(epoch);currentDay.set(data);}
export async function perform<T>(fn:()=>Promise<T>):Promise<T|undefined>{
 if(get(busy))return;
 busy.set(true);failure.set('');ambiguous.set([]);
 const epoch=authEpoch;
 try{return await fn();}catch(e){if(!(e instanceof RecognitionWaitStopped)&&(epoch===authEpoch||get(screen)==='error'))failure.set(e instanceof Error?e.message:'Не удалось выполнить действие.');}finally{busy.set(false);}
}
export function number(text:string|number){const v=String(text).trim().replace(',','.'); if(!v||!Number.isFinite(Number(v)))throw new Error('Введите корректное число.');return Number(v);}
export function quantityInBasis(food:Food):number {
 if(food.unit===food.basis_unit)return food.amount;
 const factors={g:1,ml:food.density,serving:food.serving_mass};
 const source=factors[food.unit],destination=factors[food.basis_unit];
 if(!source||!destination||source<=0||destination<=0)throw new Error('Укажите перевод между единицами.');
 return food.amount*source/destination;
}
export function total(food:Food):Nutrition {
 const f=quantityInBasis(food)/food.basis_amount;
 return {kcal:food.basis.kcal*f,protein:food.basis.protein*f,fat:food.basis.fat*f,carbs:food.basis.carbs*f};
}
/** Without a conversion, retain the entered portion totals on an explicitly new basis. */
export function changeFoodUnit(food:Food,unit:Food['unit']):{food:Food;rebased:boolean} {
 const next={...food,unit};
 try{quantityInBasis(next);return {food:canonicalBasis(next),rebased:false};}catch(e){
  if(unit!=='ml'&&food.unit!=='ml')return {food:next,rebased:false};
  if(!Number.isFinite(food.amount)||food.amount<=0){return {food:{...next,basis_unit:unit,basis_amount:unit==='serving'?1:100},rebased:true};}
  const values=total(food);
  return {food:canonicalBasis({...next,basis_unit:unit,basis_amount:food.amount,basis:values}),rebased:true};
 }
}
export function canonicalBasis(food:Food):Food {
 let unit=food.basis_unit,amount=food.basis_amount;
 if(unit==='serving'&&food.serving_mass&&food.serving_mass>0){unit='g';amount*=food.serving_mass;}
 else if(unit==='ml'&&food.unit!=='ml'&&food.density&&food.density>0){unit='g';amount*=food.density;}
 if(unit==='serving'||!Number.isFinite(amount)||amount<=0||(unit===food.basis_unit&&amount===100))return food;
 return {...food,basis_unit:unit,basis_amount:100,basis:{kcal:food.basis.kcal*100/amount,protein:food.basis.protein*100/amount,fat:food.basis.fat*100/amount,carbs:food.basis.carbs*100/amount}};
}
const decimalFormatter=new Intl.NumberFormat('ru-RU',{maximumFractionDigits:1});
export function round(v:number|null|undefined){return v==null||!Number.isFinite(v)?'—':decimalFormatter.format(v);}
const integerFormatter=new Intl.NumberFormat('ru-RU',{maximumFractionDigits:0});
export function nutritionDisplay(v:number|null|undefined){return v==null||!Number.isFinite(v)?'—':integerFormatter.format(v);}
export function fullDate(date:string|null|undefined){return date&&/^\d{4}-\d{2}-\d{2}/.test(date)?date.slice(0,10).split('-').reverse().join('.'):'—';}
export function blankFood():Food{const n=NaN;return {name:'',amount:NaN,unit:'g',basis_amount:100,basis_unit:'g',basis:{kcal:n,protein:n,fat:n,carbs:n}};}
export function fileBase64(file:Blob):Promise<string>{return new Promise((resolve,reject)=>{const reader=new FileReader();reader.onerror=reject;reader.onload=()=>resolve(String(reader.result).split(',')[1]);reader.readAsDataURL(file);});}
