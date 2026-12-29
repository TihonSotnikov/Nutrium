<script lang="ts">
 import {onMount,onDestroy,tick} from 'svelte';
 import {captureScreen,type ScreenPreview} from '../motion/foundation';
 import {api} from './state';
 import AdminExpenseChart from './AdminExpenseChart.svelte';
 import AdminFeedbackDetails from './AdminFeedbackDetails.svelte';
 import AdminSystemStatus from './AdminSystemStatus.svelte';
 import {expenseDays,aggregateCosts,providerName,providerColor,rub,confirmedText,uncertainText,type Expenses,type Cost} from './expense-model';
 import {applicableQuestions,rowsFor,type SurveyQuestion,type SurveyAnswers} from './weekly-survey';
 import type {Period} from './history-model';
 type Tester={id:string;chat:string;created:string;enrolled:string|null;last_open:string|null;opened_today:boolean;active_days:number;design:string|null;food_count:number;logging_days:number;survey:string;costs:Record<string,Cost>};
 type Feedback={id:string;owner:string;created:string;data:Record<string,any>;attachments:number};
 type Survey={version:number;participants:{id:string;chat:string;survey:string}[];sections:string[];questions:SurveyQuestion[];responses:{owner:string;created:string;answers:SurveyAnswers}[]};
 type Balance={amount?:number;available?:number;source:string;at?:string;error?:boolean;amount_pnp?:number;confirmed_pnp?:number;confirmed_at?:string;topups_pnp?:number;spent_pnp?:number;method?:'key'|'local';unknown?:number;reconcile?:boolean};
 let unlocked=false,loading=true,error='',alive=true;
 let requestId=0,reading=false;
 let members:{chat:string;admin:boolean;registered:boolean}[]=[],newTester='',testerMessage='';
 type Tab='expenses'|'testers'|'feedback'|'surveys'|'system';
 let tab:Tab='expenses';
 let expenses:Expenses|null=null,enabled:string[]=[],period:Period=7,rangeStart='',rangeEnd='';
 let providerStats:Record<string,Cost>|null=null,balances:Record<string,Balance>={},balanceInput:Record<string,string>={},balanceEditing='',balanceBusy=false,balanceError='';
 let balanceMode:'set'|'topup'='set';
 const balanceOperations=new Map<string,string>();
 const pnp=(value:number)=>value.toLocaleString('ru-RU',{maximumFractionDigits:6});
 let testers:Tester[]=[],feedback:Feedback[]=[],feedbackTruncated=false,survey:Survey|null=null;
 let selectedTester='',selectedFeedback:Feedback|null=null,selectedSurvey='',sort='active',filterOwner='',filterDesign='',deleteConfirm=false;
 // Tabs are peers. Details and links from a tester have a parent inside
 // the panel, including the filtered feedback list reached from a tester.
 type Parent={
   tab:Tab; tester:string; owner:string; design:string;
   top:number; focus:string; preview:ScreenPreview|undefined;
 };
 let parents:Parent[]=[];
 let pendingDetail:Parent|null=null;
 let authors:Tester[]=[];
 let rangeRevision=0,rangeError='',rangeTimer:ReturnType<typeof setTimeout>,expiryTimer:ReturnType<typeof setInterval>;
 const tabs=[['expenses','Расходы'],['testers','Тестировщики'],['feedback','Отзывы'],['surveys','Опросы'],['system','Состояние']] as const;
 const statuses:Record<string,string>={not_enrolled:'Не начал тестирование',not_due:'Срок ещё не наступил',awaiting:'Ожидает прохождения',started:'Начат',completed:'Завершён',completed_legacy:'Завершён (предыдущая версия)',unavailable:'Временно недоступен'};
 const time=(v:string|null|undefined)=>v?new Date(v).toLocaleString('ru-RU',{dateStyle:'short',timeStyle:'short',timeZone:tab==='testers'||tab==='surveys'?'UTC':expenses?.zone||'UTC'}):'Нет данных';
 const cost=(t:Tester)=>aggregateCosts(Object.values(t.costs));
 const name=(id:string)=>{
   const people=tab==='surveys'?survey?.participants:tab==='feedback'?authors:testers;
   const person=people?.find(t=>t.id===id)??testers.find(t=>t.id===id);
   return 'ID '+(person?.chat??id);
 };
 $: days=expenses?expenseDays(expenses):[];
 $: visibleTesters=[...testers].sort((a,b)=>sort==='cost'?cost(b).reported-cost(a).reported:sort==='created'?b.created.localeCompare(a.created):(b.last_open||'').localeCompare(a.last_open||''));
 $: tester=testers.find(t=>t.id===selectedTester);
 $: visibleFeedback=feedback.filter(f=>(!filterOwner||f.owner===filterOwner)&&(!filterDesign||f.data.design===filterDesign));
 // A tester link also works when they have no feedback in the current window.
 $: feedbackOwners=[...new Set([...feedback.map(f=>f.owner),...(filterOwner?[filterOwner]:[])])];
 $: eligible=(survey?.participants||[]).filter(t=>['awaiting','started','completed'].includes(t.survey));
 $: done=eligible.filter(t=>t.survey==='completed').length;
 $: individual=(survey?.participants||[]).filter(t=>survey?.responses.some(r=>r.owner===t.id));
 $: responses=(survey?.responses||[]).filter(r=>r.answers._version===survey?.version&&eligible.some(t=>t.id===r.owner&&t.survey==='completed'));
 $: ranking=responses.filter(r=>Array.isArray(r.answers.visual_preference)&&r.answers.visual_preference.length===4);
 $: ranks=['A','B','C','D'].map(id=>({id,first:ranking.filter(r=>r.answers.visual_preference[0]===id).length,last:ranking.filter(r=>r.answers.visual_preference[3]===id).length,mean:ranking.length?ranking.reduce((sum,r)=>sum+r.answers.visual_preference.indexOf(id)+1,0)/ranking.length:null})).sort((a,b)=>(a.mean??5)-(b.mean??5));
 let system:import('./AdminSystemStatus.svelte').SystemStatus|null=null;
 function clear(){unlocked=false;parents=[];pendingDetail=null;authors=[];balanceEditing='';deleteConfirm=false;expenses=null;cancelRange();balances={};testers=[];feedback=[];feedbackTruncated=false;survey=null;system=null;selectedFeedback=null;selectedTester='';selectedSurvey='';members=[];newTester='';testerMessage='';}
 async function handle(fn:()=>Promise<void>,readOnly=false){
   const id=++requestId;
   reading=readOnly;loading=true;error='';
   try{await fn();}
   catch(e){
     if(!alive)return;
     const message=e instanceof Error?e.message:'Не удалось загрузить данные.';
     if(message==='Админ-панель недоступна.')clear();
     if(id===requestId)error=message;
   }finally{
     if(alive&&id===requestId)reading=loading=false;
   }
 }
 function cancelRead(){
   if(!reading)return;
   ++requestId;
   reading=loading=false;
 }
 async function status(){const result=await api<{unlocked:boolean}>('admin_status');if(!alive)return;if(!result.unlocked)clear();else{unlocked=true;await loadTab();}}
 async function addTester(){const chat=newTester.trim();await handle(async()=>{const result=await api<{chat:string;added:boolean}>('admin_add_tester',{chat});if(!alive)return;newTester='';testerMessage=result.added?'Доступ предоставлен: '+result.chat:'Доступ уже предоставлен: '+result.chat;await loadTab();});}
 function cancelRange(){
   rangeRevision++;clearTimeout(rangeTimer);
   rangeError='';providerStats=null;
 }
 function setRange(start:string,end:string){
   if(rangeStart===start&&rangeEnd===end)return;
   rangeStart=start;rangeEnd=end;
   cancelRange();
   rangeTimer=setTimeout(()=>void loadStats(),180);
 }
 async function loadStats(){
   if(!unlocked||!rangeStart||!rangeEnd)return;
   cancelRange();
   const rev=rangeRevision;
   try{
     const data=await api<Record<string,Cost>>('admin_provider_stats',{start:rangeStart,end:rangeEnd});
     if(alive&&rev===rangeRevision&&unlocked)providerStats=data;
   }catch(e){
     if(!alive)return;
     const message=e instanceof Error?e.message:'Не удалось загрузить расходы.';
     if(message==='Админ-панель недоступна.')clear();
     else if(rev===rangeRevision)rangeError=message;
   }
 }
 async function refreshBalances(){balanceBusy=true;balanceError='';try{const result=await api<Record<string,Balance>>('admin_balances');if(alive&&unlocked)balances=result;}catch(e){if(alive){balanceError=e instanceof Error?e.message:'Не удалось обновить баланс.';if(balanceError==='Админ-панель недоступна.')clear();}}finally{balanceBusy=false;}}
 function editBalance(id:string,mode:'set'|'topup'='set'){balanceEditing=id;balanceMode=mode;balanceInput[id]=mode==='topup'?'':id==='nodul'?(balances[id]?.amount_pnp==null?'':String(Math.max(0,balances[id].amount_pnp!))):(balances[id]?.amount==null?'':String(balances[id].amount));balanceError='';}
 async function saveBalance(id:string){const raw=(balanceInput[id]||'').trim();const amount=Number(raw.replace(',','.'));if(!raw||!Number.isFinite(amount)||amount<0||(balanceMode==='topup'&&amount===0)){balanceError=id==='nodul'?'Введите количество PnP.':'Введите сумму в рублях.';return;}await handle(async()=>{if(id==='nodul'){const action=balanceMode==='topup'?'admin_nodul_topup':'admin_nodul_set';const key=JSON.stringify([action,amount]);const operation=balanceOperations.get(key)||crypto.randomUUID();balanceOperations.set(key,operation);await api(action,{amount_pnp:amount,operation});balanceOperations.delete(key);}else await api('admin_balance_set',{provider:id,amount});balanceEditing='';await refreshBalances();});}
 async function loadTab(){
   const id=requestId;
   const current=()=>alive&&unlocked&&id===requestId;
   if(tab==='expenses'){
     const result=await api<Expenses>('admin_expenses');
     if(!current())return;
     enabled=expenses?enabled.filter(id=>result.providers.includes(id)):result.providers.slice();
     expenses=result;
     void refreshBalances();
     if(rangeStart&&rangeEnd)void loadStats();
   }else if(tab==='testers'){
     const result=await Promise.all([
       api<Tester[]>('admin_testers',{start:rangeStart||undefined,end:rangeEnd||undefined}),
       api<typeof members>('admin_members')
     ]);
     if(current())[testers,members]=result;
   }else if(tab==='feedback'){
     const [people,result]=await Promise.all([
       api<Tester[]>('admin_testers'),
       api<{items:Feedback[];truncated:boolean}>('admin_feedback',{with_status:true})
     ]);
     if(!current())return;
     authors=people;feedback=result.items;feedbackTruncated=result.truncated;
   }else if(tab==='surveys'){
     const result=await api<Survey>('admin_surveys');
     if(current())survey=result;
   }else if(tab==='system'){
     system=null;
     const result=await api<import('./AdminSystemStatus.svelte').SystemStatus>('admin_system_status');
     if(current())system=result;
   }
 }
 function parentView(focus:string):Parent{
   return {tab,tester:selectedTester,owner:filterOwner,design:filterDesign,top:window.scrollY,focus,preview:captureScreen()};
 }
 async function position(parent?:Parent){
   await tick();
   if(!alive)return;
   window.scrollTo(0,parent?.top??0);
   const target=parent?'[data-admin-focus="'+CSS.escape(parent.focus)+'"]':'[data-admin-back]';
   document.querySelector<HTMLElement>('[data-admin-panel] '+target)?.focus({preventScroll:true});
 }
 function enter(parent:Parent){
   parents=[...parents,parent];
   error='';deleteConfirm=false;
   void position();
 }
 export function backPreview(){
   // null means the next Back stays here, without a page to reveal.
   if(deleteConfirm||pendingDetail||balanceEditing)return null;
   return parents.length?parents.at(-1)?.preview??null:undefined;
 }
 export function back(){
   if(deleteConfirm){deleteConfirm=false;return true;}
   if(pendingDetail){
     const parent=pendingDetail;
     pendingDetail=null;cancelRead();
     void position(parent);
     return true;
   }
   if(balanceEditing){balanceEditing='';balanceError='';return true;}
   const parent=parents.at(-1);
   if(!parent)return false;
   cancelRead();
   parents=parents.slice(0,-1);
   tab=parent.tab;selectedTester=parent.tester;selectedFeedback=null;selectedSurvey='';
   filterOwner=parent.owner;filterDesign=parent.design;error='';
   void position(parent);
   return true;
 }
 function chooseTab(next:Tab,parent?:Parent){
   if(tab==='expenses')cancelRange();
   if(parent)enter(parent);
   else parents=[];
   tab=next;selectedTester='';selectedFeedback=null;selectedSurvey='';
   filterOwner='';filterDesign='';deleteConfirm=false;balanceEditing='';
   void handle(loadTab,true);
 }
 function toggle(id:string){enabled=enabled.includes(id)?enabled.filter(p=>p!==id):(expenses?.providers||[]).filter(p=>p===id||enabled.includes(p));}
 function openTester(id:string){enter(parentView(id));selectedTester=id;}
 function openSurvey(id:string){enter(parentView(id));selectedSurvey=id;}
 async function openFeedback(id:string){
   if(loading)return;
   const parent=parentView(id);
   pendingDetail=parent;
   await handle(async()=>{
     const detail=await api<Feedback>('admin_feedback_detail',{id});
     if(!alive||pendingDetail!==parent)return;
     enter(parent);selectedFeedback=detail;
   },true);
   if(pendingDetail===parent)pendingDetail=null;
 }
 async function removeFeedback(){
   if(!selectedFeedback||loading)return;
   const id=selectedFeedback.id;
   await handle(async()=>{
     await api('admin_feedback_delete',{id});
     if(!alive)return;
     feedback=feedback.filter(f=>f.id!==id);
     if(selectedFeedback?.id===id){deleteConfirm=false;back();}
     await loadTab();
   });
 }
 function openTesterFeedback(id:string){chooseTab('feedback',parentView('feedback'));filterOwner=id;}
 function openTesterSurvey(id:string){chooseTab('surveys',parentView('survey'));selectedSurvey=id;}
 function responseQuestions(a:SurveyAnswers){return applicableQuestions(survey?.questions||[],a);}
 function optionLabel(q:SurveyQuestion,v:string){return [...q.options,...q.extra_options].find(o=>o.id===v)?.label||({unknown:'Затрудняюсь ответить'} as Record<string,string>)[v]||v;}
 function responseText(q:SurveyQuestion,a:SurveyAnswers){const v=a[q.id];if(v==null)return 'Нет ответа';if(q.kind==='matrix')return Object.entries(v).map(([row,value])=>(q.rows.find(r=>r.id===row)?.label||row)+': '+optionLabel(q,String(value))).join('\n');if(q.kind==='rank')return v[0]==='unknown'?'Затрудняюсь ответить':v.map((id:string,i:number)=>`${i+1}. ${optionLabel(q,id)}`).join(' · ');if(Array.isArray(v))return v.map(id=>optionLabel(q,id)).join(', ');return q.kind==='text'?v:optionLabel(q,v);}
 function summary(q:SurveyQuestion,rows:Survey['responses']){const applicable=rows.filter(r=>responseQuestions(r.answers).some(x=>x.id===q.id));const answered=applicable.filter(r=>{const v=r.answers[q.id];return typeof v==='string'?!!v.trim():Array.isArray(v)?v.length>0:v!=null&&Object.keys(v).length>0;});const counts:Record<string,number>={};for(const r of answered){const v=r.answers[q.id];if(q.kind==='matrix'){for(const [row,value] of Object.entries(v)){const label=(q.rows.find(o=>o.id===row)?.label||row)+': '+optionLabel(q,String(value));counts[label]=(counts[label]||0)+1;}}else if(q.kind==='text'||q.kind==='rank')continue;else for(const id of Array.isArray(v)?v:[v]){const label=optionLabel(q,id);counts[label]=(counts[label]||0)+1;}}return {eligible:applicable.length,answered:answered.length,counts:Object.entries(counts),comments:answered.flatMap(r=>[...(q.kind==='text'?[r.answers[q.id]]:[]),...(r.answers.details?.[q.id]?[r.answers.details[q.id]]:[])])};}
 onMount(()=>{void handle(status);expiryTimer=setInterval(async()=>{if(!unlocked)return;try{if(!(await api('admin_status')).unlocked&&alive)clear();}catch{}},60000);});
 onDestroy(()=>{alive=false;clearTimeout(rangeTimer);clearInterval(expiryTimer);});
</script>
<div class="stack admin-panel" data-admin-panel>
 {#if !unlocked}
  {#if !loading}<div class="panel stack">{#if !error}<p>Админ-панель недоступна.</p>{/if}<button disabled={loading} on:click={()=>handle(status)}>Обновить</button></div>{/if}
 {:else}
  <div class="admin-tabs" role="group" aria-label="Разделы админ-панели">
   {#each tabs as [id,label]}
    <button type="button" class:selected={tab===id} aria-pressed={tab===id} disabled={loading} on:click={()=>chooseTab(id)}>{label}</button>
   {/each}
   <button type="button" class="quiet" disabled={loading} on:click={()=>handle(loadTab,true)}>Обновить</button>
  </div>
 {/if}
 {#if loading}<p role="status">Загрузка…</p>{/if}
 {#if error}<p class="error" role="alert">{error}</p>{/if}
 {#if unlocked}
  {#if tab==='system'&&system}
   <AdminSystemStatus status={system}/>
  {:else if tab==='expenses'&&expenses}
   <AdminExpenseChart points={days} providers={expenses.providers} {enabled} {period} onPeriod={p=>period=p} onRange={setRange} onToggle={toggle}/>
   <small>Часовой пояс: {expenses.zone}. Учитываются расходы всех попыток, включая ошибки и повторы; платежи вне Nutrium не входят в график.</small>
   <div class="row spread wrap"><h2>Провайдеры</h2><button class="quiet" disabled={balanceBusy} on:click={refreshBalances}>Обновить баланс</button></div>
   {#if rangeError}<p class="error" role="alert">{rangeError}</p>{/if}
   {#if balanceError}<p class="error" role="alert">{balanceError}</p>{/if}
   {#each expenses.providers as id (id)}
    {@const s=providerStats?.[id]}
    {@const b=balances[id]}
    <div class="panel stack">
     <h3><span class="swatch" style:background={providerColor(id)}></span> {providerName(id)}</h3>
     <div class="admin-grid"><div><small>Баланс</small><strong>{b?.amount!=null?rub(b.amount)+' ₽':balanceBusy?'Загрузка…':'Недоступен'}</strong></div><div><small>Подтверждённые расходы за период</small><strong>{s?confirmedText(s):providerStats?'0,00 ₽':'—'}</strong></div><div><small>Попытки</small><strong>{providerStats?s?.calls||0:'—'}</strong></div><div><small>Ошибки</small><strong>{providerStats?s?.failed||0:'—'}{s?.calls?' · '+Math.round(s.failed/s.calls*100)+'%':''}</strong></div></div>
     {#if s?.pending}<small>Не завершены: {s.pending}</small>{/if}
     {#if s?.median_ms!=null}<small>Медианное время ответа: {(s.median_ms/1000).toLocaleString('ru-RU',{maximumFractionDigits:2})} с</small>{/if}
     {#if s?.unknown}<small>{uncertainText(s)}</small>{/if}
     {#if b?.amount!=null}<small>{b.source==='live'?'Из API':b.source==='stale'?'Последний успешный ответ API':b.source==='calculated'?'Расчёт по расходам ключа':b.source==='estimated'?'Приблизительный расчёт по журналу Nutrium':'Указан вручную'} · {time(b.at)}</small>{/if}
     {#if b?.available!=null}<small>Доступно к трате: {rub(b.available)} ₽</small>{/if}
     {#if id==='nodul'}
      {#if b?.amount_pnp!=null}<strong>{pnp(b.amount_pnp)} PnP</strong>{/if}
      {#if b?.confirmed_pnp!=null}<small>Последний подтверждённый вручную баланс: {pnp(b.confirmed_pnp)} PnP · {time(b.confirmed_at)}</small><small>Пополнения после сверки: {pnp(b.topups_pnp||0)} PnP{b.spent_pnp!=null?' · Расход: '+pnp(b.spent_pnp)+' PnP':''}</small>{/if}
      <small>1 PnP = 100 ₽ в номинальном эквиваленте, без НДС. API не показывает кошелёк; расход по другим ключам и бонусы могут влиять на остаток.</small>
      {#if b?.reconcile}<small>Нужна сверка с личным кабинетом: счётчик недоступен или его период изменился.{b.unknown?' Попыток без подтверждённой стоимости: '+b.unknown+'.':''}</small>{/if}
      {#if balanceEditing===id}<label>{balanceMode==='topup'?'Пополнение, PnP':'Текущий баланс, PnP'}<input inputmode="decimal" bind:value={balanceInput[id]}/></label><button disabled={loading} on:click={()=>saveBalance(id)}>{balanceMode==='topup'?'Учесть пополнение':'Сохранить баланс'}</button><button disabled={loading} on:click={()=>balanceEditing=''}>Отменить</button>{:else}<button disabled={loading} on:click={()=>editBalance(id)}>Указать текущий баланс</button><button disabled={loading||b?.confirmed_pnp==null} on:click={()=>editBalance(id,'topup')}>Добавить пополнение</button>{/if}
     {:else if ['polza','routerai'].includes(id)&&b?.source!=='live'}{#if balanceEditing===id}<label>Баланс, ₽<input inputmode="decimal" bind:value={balanceInput[id]}/></label><button disabled={loading} on:click={()=>saveBalance(id)}>Сохранить баланс</button><button on:click={()=>balanceEditing=''}>Отменить</button>{:else}<button on:click={()=>editBalance(id)}>Указать баланс вручную</button>{/if}{/if}
    </div>
   {/each}
  {:else if tab==='testers'}
   {#if tester}
    <button class="quiet" data-admin-back on:click={back}>К списку тестировщиков</button>
    <div class="panel stack"><h2>{name(tester.id)}</h2><p>Регистрация: {time(tester.created)}</p><p>Начало тестирования: {time(tester.enrolled)}</p><p>Последнее открытие (UTC): {time(tester.last_open)}</p><p>Оформление: {tester.design||'—'}</p><p>Сохранённых записей еды: {tester.food_count} · дней с внесением записей за 7 дней (UTC): {tester.logging_days}</p><p>Опрос: {statuses[tester.survey]}</p><h3>Подтверждённые расходы по провайдерам</h3>{#each Object.entries(tester.costs) as [id,s]}<div class="row spread"><span>{providerName(id)} · попыток — {s.calls}</span><strong>{confirmedText(s)}</strong></div>{#if s.unknown}<small>{uncertainText(s)}</small>{/if}{/each}<button data-admin-focus="feedback" disabled={loading} on:click={()=>openTesterFeedback(tester!.id)}>Отзывы тестировщика</button><button data-admin-focus="survey" disabled={loading} on:click={()=>openTesterSurvey(tester!.id)}>Анкета тестировщика</button></div>
   {:else}
    <form class="panel stack" on:submit|preventDefault={addTester}>
     <h2>Добавить тестировщика</h2><label>Telegram ID<input type="text" inputmode="numeric" autocomplete="off" bind:value={newTester} disabled={loading}/></label><button class="primary" disabled={loading||!newTester.trim()}>Добавить</button>
     {#if testerMessage}<p role="status">{testerMessage}</p>{/if}
    </form>
    <p>Допущены: {members.length} · Администраторы: {members.filter(m=>m.admin).length}</p>
    {#if members.some(m=>!m.registered)}<div class="panel stack"><h3>Ещё не зарегистрированы</h3>{#each members.filter(m=>!m.registered) as m}<div>ID {m.chat}{m.admin?' · Администратор':''}</div>{/each}</div>{/if}
    <div class="panel admin-grid"><div><small>Начали тестирование</small><strong>{testers.filter(t=>t.enrolled).length}</strong></div><div><small>Открывали сегодня</small><strong>{testers.filter(t=>t.opened_today).length}</strong></div><div><small>За 7 дней</small><strong>{testers.filter(t=>t.active_days>0).length}</strong></div></div>
    <small>Активность — открытие приложения за 7 календарных дней, включая сегодня (UTC). Сведения до обновления отсутствуют. Подтверждённые расходы: {rangeStart||'доступная история'} — {rangeEnd||'сегодня'}.</small>
    <label>Сортировка<select bind:value={sort}><option value="active">Последняя активность</option><option value="cost">Подтверждённые расходы</option><option value="created">Регистрация</option></select></label>
    {#each visibleTesters as t}<button class="panel admin-list" disabled={loading} data-admin-focus={t.id} on:click={()=>openTester(t.id)}><strong>{name(t.id)}{members.some(m=>m.chat===t.chat&&m.admin)?' · Администратор':''} · {confirmedText(cost(t))}</strong>{#if cost(t).unknown}<small>{uncertainText(cost(t))}</small>{/if}<small>{t.design||'—'} · записей еды — {t.food_count} · {statuses[t.survey]}</small><small>Последнее открытие (UTC): {time(t.last_open)}</small></button>{:else}{#if !loading&&!error}<p>Тестировщиков пока нет.</p>{/if}{/each}
   {/if}
  {:else if tab==='feedback'}
   {#if selectedFeedback}
    <button class="quiet" data-admin-back on:click={back}>{deleteConfirm?'Отменить удаление':'К списку отзывов'}</button>
    <div class="panel stack"><small>{name(selectedFeedback.owner)} · {time(selectedFeedback.created)}</small><p class="admin-long">{selectedFeedback.data.text}</p>{#each [...(selectedFeedback.data.screenshot?[selectedFeedback.data.screenshot]:[]),...(selectedFeedback.data.miniapp_images||[])] as shot}<img class="feedback-image" src={'data:image/jpeg;base64,'+shot} alt="Снимок пользователя"/>{/each}<AdminFeedbackDetails row={selectedFeedback}/>{#if deleteConfirm}<p>Удалить этот отзыв без возможности восстановления?</p><button disabled={loading} on:click={removeFeedback}>Подтвердить удаление</button><button on:click={()=>deleteConfirm=false}>Отменить</button>{:else}<button on:click={()=>deleteConfirm=true}>Удалить отзыв</button>{/if}</div>
   {:else}
    {#if pendingDetail||parents.length}<button class="quiet" data-admin-back on:click={back}>{pendingDetail?'Отменить загрузку':'К тестировщику'}</button>{/if}
    <small>Отзывы за последние 30 дней.</small>
    {#if feedbackTruncated}<p role="status">Показаны только 1000 последних отзывов. Более ранние отзывы не входят в список и фильтры.</p>{/if}
    <div class="admin-grid"><label>Тестировщик<select bind:value={filterOwner}><option value="">Все</option>{#each feedbackOwners as id}<option value={id}>{name(id)}</option>{/each}</select></label><label>Оформление<select bind:value={filterDesign}><option value="">Все</option>{#each ['A','B','C','D','neutral'] as id}<option value={id}>{id}</option>{/each}</select></label></div>
    {#each visibleFeedback as f}<button class="panel admin-list" disabled={loading} data-admin-focus={f.id} on:click={()=>openFeedback(f.id)}><small>{name(f.owner)} · {time(f.created)} · {f.data.design||'—'}</small><strong class="admin-long">{f.data.text?.slice(0,200)||'Отзыв со снимками'}</strong><small>Снимков: {f.attachments}</small></button>{:else}{#if !loading&&!error}<p>{feedbackTruncated||filterOwner||filterDesign?'В загруженном списке нет подходящих отзывов.':'Отзывов пока нет.'}</p>{/if}{/each}
   {/if}
  {:else if tab==='surveys'}
   {#if selectedSurvey}
    <button class="quiet" data-admin-back on:click={back}>{parents.at(-1)?.tester?'К тестировщику':'К результатам опросов'}</button>
    <h2>{name(selectedSurvey)}</h2>
   {/if}
   {#if survey&&selectedSurvey}
    {#each survey.responses.filter(r=>r.owner===selectedSurvey) as r}<div class="panel stack"><small>{time(r.created)} (UTC)</small>{#if r.answers._version===survey.version}{#each responseQuestions(r.answers) as q}<strong>{q.prompt}</strong><p class="admin-long">{responseText(q,r.answers)}</p>{#if r.answers.details?.[q.id]}<small class="admin-long">{r.answers.details[q.id]}</small>{/if}{/each}{:else}<p>Ответы предыдущей версии анкеты</p><pre class="admin-long">{JSON.stringify(r.answers,null,2)}</pre>{/if}</div>{:else}<p>Анкета пока не отправлена.</p>{/each}
   {:else if survey}
    <div class="panel stack"><h2>Опрос первой недели</h2><strong>{done} из {eligible.length} завершили</strong><progress max={Math.max(1,eligible.length)} value={done}></progress><small>Среди допущенных участников, которые завершили текущую анкету или уже могут её пройти. Начали, но не завершили: {eligible.filter(t=>t.survey==='started').length}</small>{#if survey.participants.some(t=>t.survey==='completed_legacy')}<small>Завершили предыдущую версию: {survey.participants.filter(t=>t.survey==='completed_legacy').length}</small>{/if}</div>
    <div class="panel stack"><h3>Рейтинг оформлений</h3><small>Полных рейтингов — {ranking.length}. Учитывается только внешний вид, без оценки удобства.</small>{#each ranks as r}<div class="row spread"><strong>{r.id}</strong><span>1-е: {r.first} · 4-е: {r.last}</span><strong>{r.mean==null?'—':r.mean.toLocaleString('ru-RU',{maximumFractionDigits:2})}</strong></div>{/each}</div>
    <h3>Индивидуальные анкеты</h3>{#each individual as t}<button class="panel admin-list" disabled={loading} data-admin-focus={t.id} on:click={()=>openSurvey(t.id)}>{name(t.id)}{t.survey==='completed_legacy'?' · Предыдущая версия':''}</button>{:else}<p>Завершённых анкет пока нет.</p>{/each}
    <h3>Ответы по вопросам</h3>{#each survey.questions as q}{@const s=summary(q,responses)}<details class="panel"><summary>{q.prompt} · {s.answered}/{s.eligible}</summary>{#each s.counts as [label,count]}<div class="row spread"><span>{label}</span><strong>{count}</strong></div>{/each}{#each s.comments as comment}<p class="admin-long">{comment}</p>{/each}{#if !s.counts.length&&!s.comments.length}<small>Нет отдельных ответов для сводки.</small>{/if}</details>{/each}
   {/if}
  {/if}
 {/if}
</div>
<style>
 .admin-panel{min-width:0;gap:12px}.admin-tabs,.admin-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}.admin-grid>div{display:grid;gap:3px;min-width:0}.admin-tabs button{font-size:.9rem;min-width:0;white-space:normal}.admin-panel .panel{min-width:0}.admin-panel h2,.admin-panel h3{margin:0}.admin-panel select{min-width:0;width:100%}.admin-list{display:grid;gap:5px;text-align:left;width:100%;white-space:normal;overflow-wrap:anywhere}.admin-long{white-space:pre-wrap;overflow-wrap:anywhere;min-width:0;margin:6px 0}.feedback-image{display:block;width:100%;height:auto}.swatch{display:inline-block;width:12px;height:12px;border-radius:3px}.admin-panel progress{width:100%;accent-color:var(--accent,currentColor)}.admin-panel summary{cursor:pointer;line-height:1.45}.admin-panel details>div{margin-top:7px}.admin-panel details span{min-width:0;overflow-wrap:anywhere}
</style>
