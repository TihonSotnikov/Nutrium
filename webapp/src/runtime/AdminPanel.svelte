<script lang="ts">
 import {onMount,onDestroy} from 'svelte';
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
 let members:{chat:string;admin:boolean;registered:boolean}[]=[],newTester='',testerMessage='';
 let tab:'expenses'|'testers'|'feedback'|'surveys'|'system'='expenses';
 let expenses:Expenses|null=null,enabled:string[]=[],period:Period=7,rangeStart='',rangeEnd='';
 let providerStats:Record<string,Cost>|null=null,balances:Record<string,Balance>={},balanceInput:Record<string,string>={},balanceEditing='',balanceBusy=false,balanceError='';
 let balanceMode:'set'|'topup'='set';
 const balanceOperations=new Map<string,string>();
 const pnp=(value:number)=>value.toLocaleString('ru-RU',{maximumFractionDigits:6});
 let testers:Tester[]=[],feedback:Feedback[]=[],feedbackTruncated=false,survey:Survey|null=null;
 let selectedTester='',selectedFeedback:Feedback|null=null,selectedSurvey='',sort='active',filterOwner='',filterDesign='',deleteConfirm=false;
 let rangeRevision=0,rangeTimer:ReturnType<typeof setTimeout>,expiryTimer:ReturnType<typeof setInterval>;
 const tabs=[['expenses','Расходы'],['testers','Тестировщики'],['feedback','Отзывы'],['surveys','Опросы'],['system','Состояние']] as const;
 const statuses:Record<string,string>={not_enrolled:'Не начал тестирование',not_due:'Срок ещё не наступил',awaiting:'Ожидает прохождения',started:'Начат',completed:'Завершён',completed_legacy:'Завершён (предыдущая версия)',unavailable:'Временно недоступен'};
 const time=(v:string|null|undefined)=>v?new Date(v).toLocaleString('ru-RU',{dateStyle:'short',timeStyle:'short',timeZone:tab==='testers'||tab==='surveys'?'UTC':expenses?.zone||'UTC'}):'Нет данных';
 const cost=(t:Tester)=>aggregateCosts(Object.values(t.costs));
 const name=(id:string)=>{const t=(tab==='surveys'?survey?.participants:testers)?.find(t=>t.id===id);return t?'ID '+t.chat:'ID '+id;};
 $: days=expenses?expenseDays(expenses):[];
 $: visibleTesters=[...testers].sort((a,b)=>sort==='cost'?cost(b).reported-cost(a).reported:sort==='created'?b.created.localeCompare(a.created):(b.last_open||'').localeCompare(a.last_open||''));
 $: tester=testers.find(t=>t.id===selectedTester);
 $: visibleFeedback=feedback.filter(f=>(!filterOwner||f.owner===filterOwner)&&(!filterDesign||f.data.design===filterDesign));
 $: eligible=(survey?.participants||[]).filter(t=>['awaiting','started','completed'].includes(t.survey));
 $: done=eligible.filter(t=>t.survey==='completed').length;
 $: individual=(survey?.participants||[]).filter(t=>survey?.responses.some(r=>r.owner===t.id));
 $: responses=(survey?.responses||[]).filter(r=>r.answers._version===survey?.version&&eligible.some(t=>t.id===r.owner&&t.survey==='completed'));
 $: ranking=responses.filter(r=>Array.isArray(r.answers.visual_preference)&&r.answers.visual_preference.length===4);
 $: ranks=['A','B','C','D'].map(id=>({id,first:ranking.filter(r=>r.answers.visual_preference[0]===id).length,last:ranking.filter(r=>r.answers.visual_preference[3]===id).length,mean:ranking.length?ranking.reduce((sum,r)=>sum+r.answers.visual_preference.indexOf(id)+1,0)/ranking.length:null})).sort((a,b)=>(a.mean??5)-(b.mean??5));
 let system:import('./AdminSystemStatus.svelte').SystemStatus|null=null;
 function clear(){unlocked=false;expenses=null;providerStats=null;balances={};testers=[];feedback=[];feedbackTruncated=false;survey=null;system=null;selectedFeedback=null;selectedTester='';selectedSurvey='';members=[];newTester='';testerMessage='';rangeRevision++;clearTimeout(rangeTimer);}
 async function handle(fn:()=>Promise<void>){loading=true;error='';try{await fn();}catch(e){if(!alive)return;error=e instanceof Error?e.message:'Не удалось загрузить данные.';if(error==='Админ-панель недоступна.')clear();}finally{if(alive)loading=false;}}
 async function status(){const result=await api<{unlocked:boolean}>('admin_status');if(!alive)return;if(!result.unlocked)clear();else{unlocked=true;await loadTab();}}
 async function addTester(){const chat=newTester.trim();await handle(async()=>{const result=await api<{chat:string;added:boolean}>('admin_add_tester',{chat});if(!alive)return;newTester='';testerMessage=result.added?'Доступ предоставлен: '+result.chat:'Доступ уже предоставлен: '+result.chat;await loadTab();});}
 function setRange(start:string,end:string){if(rangeStart===start&&rangeEnd===end)return;rangeStart=start;rangeEnd=end;providerStats=null;rangeRevision++;clearTimeout(rangeTimer);rangeTimer=setTimeout(()=>void loadStats(),180);}
 async function loadStats(){if(!unlocked||!rangeStart||!rangeEnd)return;const rev=++rangeRevision;providerStats=null;try{const data=await api<Record<string,Cost>>('admin_provider_stats',{start:rangeStart,end:rangeEnd});if(alive&&rev===rangeRevision&&unlocked)providerStats=data;}catch(e){if(alive&&rev===rangeRevision){error=e instanceof Error?e.message:'Не удалось загрузить расходы.';if(error==='Админ-панель недоступна.')clear();}}}
 async function refreshBalances(){balanceBusy=true;balanceError='';try{const result=await api<Record<string,Balance>>('admin_balances');if(alive&&unlocked)balances=result;}catch(e){if(alive){balanceError=e instanceof Error?e.message:'Не удалось обновить баланс.';if(balanceError==='Админ-панель недоступна.')clear();}}finally{balanceBusy=false;}}
 function editBalance(id:string,mode:'set'|'topup'='set'){balanceEditing=id;balanceMode=mode;balanceInput[id]=mode==='topup'?'':id==='nodul'?(balances[id]?.amount_pnp==null?'':String(Math.max(0,balances[id].amount_pnp!))):(balances[id]?.amount==null?'':String(balances[id].amount));balanceError='';}
 async function saveBalance(id:string){const raw=(balanceInput[id]||'').trim();const amount=Number(raw.replace(',','.'));if(!raw||!Number.isFinite(amount)||amount<0||(balanceMode==='topup'&&amount===0)){balanceError=id==='nodul'?'Введите количество PnP.':'Введите сумму в рублях.';return;}await handle(async()=>{if(id==='nodul'){const action=balanceMode==='topup'?'admin_nodul_topup':'admin_nodul_set';const key=JSON.stringify([action,amount]);const operation=balanceOperations.get(key)||crypto.randomUUID();balanceOperations.set(key,operation);await api(action,{amount_pnp:amount,operation});balanceOperations.delete(key);}else await api('admin_balance_set',{provider:id,amount});balanceEditing='';await refreshBalances();});}
 async function loadTab(){
  if(tab==='expenses'){const result=await api<Expenses>('admin_expenses');if(!alive)return;const previous=expenses;expenses=result;enabled=previous?enabled.filter(id=>result.providers.includes(id)):result.providers.slice();void refreshBalances();if(rangeStart&&rangeEnd)void loadStats();}
  else if(tab==='testers'){[testers,members]=await Promise.all([api<Tester[]>('admin_testers',{start:rangeStart||undefined,end:rangeEnd||undefined}),api<typeof members>('admin_members')]);}
  else if(tab==='feedback'){const [people,result]=await Promise.all([api<Tester[]>('admin_testers'),api<{items:Feedback[];truncated:boolean}>('admin_feedback',{with_status:true})]);testers=people;feedback=result.items;feedbackTruncated=result.truncated;}
  else if(tab==='surveys'){survey=await api<Survey>('admin_surveys');}
  else if(tab==='system'){system=null;system=await api<import('./AdminSystemStatus.svelte').SystemStatus>('admin_system_status');}
 }
 function chooseTab(next:typeof tab){tab=next;selectedTester='';selectedFeedback=null;selectedSurvey='';filterOwner='';filterDesign='';deleteConfirm=false;void handle(loadTab);}
 function toggle(id:string){enabled=enabled.includes(id)?enabled.filter(p=>p!==id):(expenses?.providers||[]).filter(p=>p===id||enabled.includes(p));}
 async function openFeedback(id:string){await handle(async()=>{selectedFeedback=await api<Feedback>('admin_feedback_detail',{id});deleteConfirm=false;});}
 async function removeFeedback(){if(!selectedFeedback)return;const id=selectedFeedback.id;await handle(async()=>{await api('admin_feedback_delete',{id});feedback=feedback.filter(f=>f.id!==id);selectedFeedback=null;deleteConfirm=false;await loadTab();});}
 function openTesterFeedback(id:string){chooseTab('feedback');filterOwner=id;}
 function openTesterSurvey(id:string){chooseTab('surveys');selectedSurvey=id;}
 function responseQuestions(a:SurveyAnswers){return applicableQuestions(survey?.questions||[],a);}
 function optionLabel(q:SurveyQuestion,v:string){return [...q.options,...q.extra_options].find(o=>o.id===v)?.label||({unknown:'Затрудняюсь ответить'} as Record<string,string>)[v]||v;}
 function responseText(q:SurveyQuestion,a:SurveyAnswers){const v=a[q.id];if(v==null)return 'Нет ответа';if(q.kind==='matrix')return Object.entries(v).map(([row,value])=>(q.rows.find(r=>r.id===row)?.label||row)+': '+optionLabel(q,String(value))).join('\n');if(q.kind==='rank')return v[0]==='unknown'?'Затрудняюсь ответить':v.map((id:string,i:number)=>`${i+1}. ${optionLabel(q,id)}`).join(' · ');if(Array.isArray(v))return v.map(id=>optionLabel(q,id)).join(', ');return q.kind==='text'?v:optionLabel(q,v);}
 function summary(q:SurveyQuestion,rows:Survey['responses']){const applicable=rows.filter(r=>responseQuestions(r.answers).some(x=>x.id===q.id));const answered=applicable.filter(r=>{const v=r.answers[q.id];return typeof v==='string'?!!v.trim():Array.isArray(v)?v.length>0:v!=null&&Object.keys(v).length>0;});const counts:Record<string,number>={};for(const r of answered){const v=r.answers[q.id];if(q.kind==='matrix'){for(const [row,value] of Object.entries(v)){const label=(q.rows.find(o=>o.id===row)?.label||row)+': '+optionLabel(q,String(value));counts[label]=(counts[label]||0)+1;}}else if(q.kind==='text'||q.kind==='rank')continue;else for(const id of Array.isArray(v)?v:[v]){const label=optionLabel(q,id);counts[label]=(counts[label]||0)+1;}}return {eligible:applicable.length,answered:answered.length,counts:Object.entries(counts),comments:answered.flatMap(r=>[...(q.kind==='text'?[r.answers[q.id]]:[]),...(r.answers.details?.[q.id]?[r.answers.details[q.id]]:[])])};}
 onMount(()=>{void handle(status);expiryTimer=setInterval(async()=>{if(!unlocked)return;try{if(!(await api('admin_status')).unlocked&&alive)clear();}catch{}},60000);});
 onDestroy(()=>{alive=false;clearTimeout(rangeTimer);clearInterval(expiryTimer);});
</script>
<div class="stack admin-panel" data-admin-panel>
 {#if !unlocked}
  {#if !loading}<div class="panel stack"><p>Админ-панель недоступна.</p><button disabled={loading} on:click={()=>handle(status)}>Обновить</button></div>{/if}
 {:else}
  <div class="admin-tabs" role="group" aria-label="Разделы админ-панели">{#each tabs as [id,label]}<button type="button" class:selected={tab===id} aria-pressed={tab===id} disabled={loading} on:click={()=>chooseTab(id)}>{label}</button>{/each}</div>
  <div class="row admin-actions"><button class="quiet" disabled={loading} on:click={()=>handle(loadTab)}>Обновить</button></div>
  {#if tab==='system'&&system}
   <AdminSystemStatus status={system}/>
  {:else if tab==='expenses'&&expenses}
   <AdminExpenseChart points={days} providers={expenses.providers} {enabled} {period} onPeriod={p=>period=p} onRange={setRange} onToggle={toggle}/>
   <small>Часовой пояс: {expenses.zone}. Учитываются расходы всех попыток, включая ошибки и повторы; платежи вне Nutrium не входят в график.</small>
   <div class="row spread"><h2>Провайдеры</h2><button class="quiet" disabled={balanceBusy} on:click={refreshBalances}>Обновить баланс</button></div>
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
    <button class="quiet" on:click={()=>selectedTester=''}>К списку тестировщиков</button>
    <div class="panel stack"><h2>{name(tester.id)}</h2><p>Регистрация: {time(tester.created)}</p><p>Начало тестирования: {time(tester.enrolled)}</p><p>Последнее открытие (UTC): {time(tester.last_open)}</p><p>Оформление: {tester.design||'—'}</p><p>Сохранённых записей еды: {tester.food_count} · дней с внесением записей за 7 дней (UTC): {tester.logging_days}</p><p>Опрос: {statuses[tester.survey]}</p><h3>Подтверждённые расходы по провайдерам</h3>{#each Object.entries(tester.costs) as [id,s]}<div class="row spread"><span>{providerName(id)} · {s.calls} попыток</span><strong>{confirmedText(s)}</strong></div>{#if s.unknown}<small>{uncertainText(s)}</small>{/if}{/each}<button on:click={()=>openTesterFeedback(tester!.id)}>Отзывы тестировщика</button><button on:click={()=>openTesterSurvey(tester!.id)}>Анкета тестировщика</button></div>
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
    {#each visibleTesters as t}<button class="panel admin-list" on:click={()=>selectedTester=t.id}><strong>{name(t.id)}{members.some(m=>m.chat===t.chat&&m.admin)?' · Администратор':''} · {confirmedText(cost(t))}</strong>{#if cost(t).unknown}<small>{uncertainText(cost(t))}</small>{/if}<small>{t.design||'—'} · {t.food_count} записей · {statuses[t.survey]}</small><small>Последнее открытие (UTC): {time(t.last_open)}</small></button>{:else}<p>Тестировщиков пока нет.</p>{/each}
   {/if}
  {:else if tab==='feedback'}
   {#if selectedFeedback}
    <button class="quiet" on:click={()=>{selectedFeedback=null;deleteConfirm=false;}}>К списку отзывов</button>
    <div class="panel stack"><small>{name(selectedFeedback.owner)} · {time(selectedFeedback.created)}</small><p class="admin-long">{selectedFeedback.data.text}</p>{#each [...(selectedFeedback.data.screenshot?[selectedFeedback.data.screenshot]:[]),...(selectedFeedback.data.miniapp_images||[])] as shot}<img class="feedback-image" src={'data:image/jpeg;base64,'+shot} alt="Снимок пользователя"/>{/each}<AdminFeedbackDetails row={selectedFeedback}/>{#if deleteConfirm}<p>Удалить этот отзыв без возможности восстановления?</p><button disabled={loading} on:click={removeFeedback}>Подтвердить удаление</button><button on:click={()=>deleteConfirm=false}>Отменить</button>{:else}<button on:click={()=>deleteConfirm=true}>Удалить отзыв</button>{/if}</div>
   {:else}
    <small>Отзывы за последние 30 дней.</small>
    {#if feedbackTruncated}<p role="status">Показаны только 1000 последних отзывов. Более ранние отзывы не входят в список и фильтры.</p>{/if}
    <div class="admin-grid"><label>Тестировщик<select bind:value={filterOwner}><option value="">Все</option>{#each [...new Set(feedback.map(f=>f.owner))] as id}<option value={id}>{name(id)}</option>{/each}</select></label><label>Оформление<select bind:value={filterDesign}><option value="">Все</option>{#each ['A','B','C','D','neutral'] as id}<option value={id}>{id}</option>{/each}</select></label></div>
    {#each visibleFeedback as f}<button class="panel admin-list" on:click={()=>openFeedback(f.id)}><small>{name(f.owner)} · {time(f.created)} · {f.data.design||'—'}</small><strong class="admin-long">{f.data.text?.slice(0,200)||'Отзыв со снимками'}</strong><small>Снимков: {f.attachments}</small></button>{:else}<p>{feedbackTruncated||filterOwner||filterDesign?'В загруженном списке нет подходящих отзывов.':'Отзывов пока нет.'}</p>{/each}
   {/if}
  {:else if tab==='surveys'&&survey}
   {#if selectedSurvey}
    <button class="quiet" on:click={()=>selectedSurvey=''}>К результатам опросов</button>
    <h2>{name(selectedSurvey)}</h2>
    {#each survey.responses.filter(r=>r.owner===selectedSurvey) as r}<div class="panel stack"><small>{time(r.created)} (UTC)</small>{#if r.answers._version===survey.version}{#each responseQuestions(r.answers) as q}<strong>{q.prompt}</strong><p class="admin-long">{responseText(q,r.answers)}</p>{#if r.answers.details?.[q.id]}<small class="admin-long">{r.answers.details[q.id]}</small>{/if}{/each}{:else}<p>Ответы предыдущей версии анкеты</p><pre class="admin-long">{JSON.stringify(r.answers,null,2)}</pre>{/if}</div>{:else}<p>Анкета пока не отправлена.</p>{/each}
   {:else}
    <div class="panel stack"><h2>Опрос первой недели</h2><strong>{done} из {eligible.length} завершили</strong><progress max={Math.max(1,eligible.length)} value={done}></progress><small>Среди допущенных участников, которые завершили текущую анкету или уже могут её пройти. Начали, но не завершили: {eligible.filter(t=>t.survey==='started').length}</small>{#if survey.participants.some(t=>t.survey==='completed_legacy')}<small>Завершили предыдущую версию: {survey.participants.filter(t=>t.survey==='completed_legacy').length}</small>{/if}</div>
    <div class="panel stack"><h3>Рейтинг оформлений</h3><small>По {ranking.length} полным визуальным ранжированиям, без оценки удобства.</small>{#each ranks as r}<div class="row spread"><strong>{r.id}</strong><span>1-е: {r.first} · 4-е: {r.last}</span><strong>{r.mean==null?'—':r.mean.toLocaleString('ru-RU',{maximumFractionDigits:2})}</strong></div>{/each}</div>
    <h3>Индивидуальные анкеты</h3>{#each individual as t}<button class="panel admin-list" on:click={()=>selectedSurvey=t.id}>{name(t.id)}{t.survey==='completed_legacy'?' · Предыдущая версия':''}</button>{:else}<p>Завершённых анкет пока нет.</p>{/each}
    <h3>Ответы по вопросам</h3>{#each survey.questions as q}{@const s=summary(q,responses)}<details class="panel"><summary>{q.prompt} · {s.answered}/{s.eligible}</summary>{#each s.counts as [label,count]}<div class="row spread"><span>{label}</span><strong>{count}</strong></div>{/each}{#each s.comments as comment}<p class="admin-long">{comment}</p>{/each}{#if !s.counts.length&&!s.comments.length}<small>Нет отдельных ответов для сводки.</small>{/if}</details>{/each}
   {/if}
  {/if}
 {/if}
 {#if loading}<p role="status">Загрузка…</p>{/if}
 {#if error}<p class="error" role="alert">{error}</p>{/if}
</div>
<style>
 .admin-panel{min-width:0;gap:12px}.admin-tabs,.admin-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}.admin-grid>div{display:grid;gap:3px;min-width:0}.admin-tabs button{font-size:.9rem;min-width:0;white-space:normal}.admin-actions{justify-content:space-between}.admin-panel .panel{min-width:0}.admin-panel h2,.admin-panel h3{margin:0}.admin-panel select{min-width:0;width:100%}.admin-list{display:grid;gap:5px;text-align:left;width:100%;white-space:normal;overflow-wrap:anywhere}.admin-long{white-space:pre-wrap;overflow-wrap:anywhere;min-width:0;margin:6px 0}.feedback-image{display:block;width:100%;height:auto}.swatch{display:inline-block;width:12px;height:12px;border-radius:3px}.admin-panel progress{width:100%;accent-color:var(--accent,currentColor)}.admin-panel summary{cursor:pointer;line-height:1.45}.admin-panel details>div{margin-top:7px}.admin-panel details span{min-width:0;overflow-wrap:anywhere}
</style>
