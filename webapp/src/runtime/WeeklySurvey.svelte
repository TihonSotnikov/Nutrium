<script lang="ts">
 import type {RendererRuntime} from './contract';
 import {applicableQuestions,optionsFor,rowsFor,answered,SURVEY_CONFLICT,type SurveyQuestion} from './weekly-survey';
 import {autosize} from '../platform/autosize';
 export let runtime:RendererRuntime;
 const {boot,surveyAnswers,surveySaveError,surveySaveTask,busy}=runtime.state;
 const {setSurvey,perform,flushSurvey,finishSurvey}=runtime.actions;
 $: schema=$boot?.survey;
 $: active=applicableQuestions(schema?.questions||[],$surveyAnswers);
 $: section=Math.max(0,Math.min((schema?.sections.length||1)-1,$surveyAnswers._section||0));
 $: current=active.filter(q=>q.section===section);
 $: required=active.filter(q=>!q.optional);
 $: done=required.filter(q=>answered(q,$surveyAnswers)).length;
 $: missing=current.filter(q=>!q.optional&&!answered(q,$surveyAnswers));
 let error='';
 function multi(q:SurveyQuestion,id:string){
  const old:string[]=$surveyAnswers[q.id]||[];
  let next=old.includes(id)?old.filter(v=>v!==id):q.exclusive.includes(id)?[id]:[...old.filter(v=>!q.exclusive.includes(v)),id];
  if(q.limit&&next.length>q.limit)return;
  setSurvey(q.id,next);error='';
 }
 function matrix(q:SurveyQuestion,id:string,value:string){
  const next={...$surveyAnswers[q.id]};
  if(value)next[id]=value;else delete next[id];
  if(q.limit&&Object.keys(next).length>q.limit)return;
  setSurvey(q.id,next);error='';
 }
 async function move(delta:number){
  if(delta>0&&missing.length){error='Ответьте на обязательные вопросы.';return;}
  error='';
  await perform(async()=>{
   if(delta>0&&section===((schema?.sections.length||1)-1)){
    const first=required.find(q=>!answered(q,$surveyAnswers));
    if(first){setSurvey('_section',first.section);error='Ответьте на обязательные вопросы.';return;}
    await finishSurvey();return;
   }
   setSurvey('_section',section+delta);await flushSurvey();window.scrollTo(0,0);
  });
 }
 const thumbs:Record<string,string>={A:new URL('./survey-previews/A.webp',import.meta.url).href,B:new URL('./survey-previews/B.webp',import.meta.url).href,C:new URL('./survey-previews/C.webp',import.meta.url).href,D:new URL('./survey-previews/D.webp',import.meta.url).href};
 const designOrder=['A','B','C','D'];
 for(let i=designOrder.length-1;i>0;i--){const j=Math.floor(Math.random()*(i+1));[designOrder[i],designOrder[j]]=[designOrder[j],designOrder[i]];}
 let enlarged='';
 function ranks(q:SurveyQuestion):string[]{const v=$surveyAnswers[q.id];return Array.isArray(v)?v.filter(id=>designOrder.includes(id)):[];}
 function rank(q:SurveyQuestion,id:string){const old=ranks(q);setSurvey(q.id,old.includes(id)?old.filter(v=>v!==id):[...old,id]);error='';}
 function moveRank(q:SurveyQuestion,id:string,delta:number){const old=ranks(q),i=old.indexOf(id),j=i+delta;if(i<0||j<0||j>=old.length)return;[old[i],old[j]]=[old[j],old[i]];setSurvey(q.id,old);}
</script>
{#if schema}
 <div class="panel stack weekly-survey">
  {#if $surveySaveError===SURVEY_CONFLICT}
   <p class="error" role="alert">{SURVEY_CONFLICT}</p>
   <small>Несохранённые ответы в этом окне нужно будет внести заново.</small>
   <button class="primary" on:click={()=>window.location.reload()}>Открыть заново</button>
  {:else}
  <div class="row spread"><small>Раздел {section+1} из {schema.sections.length}</small><small>{done} из {required.length} обязательных вопросов</small></div>
  <progress aria-label="Прогресс опроса" value={done} max={Math.max(1,required.length)}></progress>
  <h2>{schema.sections[section]}</h2>
  {#if section===0}<small>Вспомните свой опыт за первую неделю тестирования. Если вы не знаете ответа, выберите соответствующий вариант. Текстовые пояснения необязательны.</small>{/if}
  {#each current as q (q.id)}
   <fieldset class="stack survey-question" data-question={q.id}>
    <legend>{q.prompt}{#if q.optional}<small> (необязательно)</small>{/if}</legend>
    {#if q.kind==='text'}
     <textarea aria-label={q.prompt} rows="3" maxlength="4000" disabled={$busy} value={$surveyAnswers[q.id]||''} use:autosize={$surveyAnswers[q.id]} on:input={e=>setSurvey(q.id,e.currentTarget.value)}></textarea>
    {:else if q.kind==='rank'}
     <small>Нажимайте на изображения по порядку: 1 — нравится больше всего, 4 — меньше всего. Нажмите повторно, чтобы убрать выбор.</small>
     <div class="rank-grid">
      {#each designOrder as id}
       {@const position=Array.isArray($surveyAnswers[q.id])?$surveyAnswers[q.id].indexOf(id)+1:0}
       <div class="stack rank-card">
        <button type="button" class="rank-choice" class:selected={position>0} aria-pressed={position>0} aria-label={'Оформление '+id+(position?', место '+position:'')} disabled={$busy} on:click={()=>rank(q,id)}>
         <img src={thumbs[id]} alt={'Дневник, оформление '+id} loading="lazy"/>
         {#if position}<strong class="rank-number">{position}</strong>{/if}
        </button>
        <button type="button" class="quiet" on:click={()=>enlarged=enlarged===id?'':id}>{enlarged===id?'Свернуть':'Увеличить'} · {id}</button>
        {#if position}<div class="rank-actions"><button type="button" aria-label={'Поднять '+id} disabled={$busy||position===1} on:click={()=>moveRank(q,id,-1)}>↑</button><button type="button" aria-label={'Опустить '+id} disabled={$busy||position===ranks(q).length} on:click={()=>moveRank(q,id,1)}>↓</button></div>{/if}
       </div>
      {/each}
     </div>
     {#if enlarged}<img class="rank-enlarged" src={thumbs[enlarged]} alt={'Увеличенное оформление '+enlarged}/><button type="button" on:click={()=>enlarged=''}>Свернуть изображение</button>{/if}
     <button type="button" disabled={$busy} on:click={()=>setSurvey(q.id,[])}>Сбросить порядок</button>
     <button type="button" class:selected={$surveyAnswers[q.id]?.[0]==='unknown'} aria-pressed={$surveyAnswers[q.id]?.[0]==='unknown'} disabled={$busy} on:click={()=>{setSurvey(q.id,['unknown']);error='';}}>Затрудняюсь ответить</button>
    {:else if q.kind==='matrix'}
     {#if q.limit}<small>Выберите до {q.limit} функций, о которых хотите рассказать.</small>{/if}
     {#each rowsFor(q,$surveyAnswers) as row (row.id)}
      <label class="survey-matrix-row">{row.label}<select aria-label={row.label} value={$surveyAnswers[q.id]?.[row.id]||''} disabled={$busy} on:change={e=>matrix(q,row.id,e.currentTarget.value)}>
       <option value="" disabled={!q.optional}>{q.optional?'Не выбрано':'Выберите ответ'}</option>
       {#each q.options as o}<option value={o.id} disabled={!!q.limit&&!$surveyAnswers[q.id]?.[row.id]&&Object.keys($surveyAnswers[q.id]||{}).length>=q.limit}>{o.label}</option>{/each}
      </select></label>
     {/each}
    {:else}
     {#if q.limit}<small>Выберите не более {q.limit} вариантов.</small>{/if}
     {#each optionsFor(q,$surveyAnswers) as o (o.id)}
      {@const selected=q.kind==='multi'?($surveyAnswers[q.id]||[]).includes(o.id):$surveyAnswers[q.id]===o.id}
      <button type="button" class="survey-option" class:selected aria-pressed={selected} disabled={$busy||q.kind==='multi'&&!!q.limit&&!selected&&!q.exclusive.includes(o.id)&&($surveyAnswers[q.id]||[]).length>=q.limit} on:click={()=>{if(q.kind==='multi')multi(q,o.id);else {setSurvey(q.id,o.id);error='';}}}>
       {#if ['used_designs','design_usability','visual_preference'].includes(q.id)&&thumbs[o.id]}<img src={thumbs[o.id]} alt="" loading="lazy" class="survey-design"/>{/if}
       {o.label}
      </button>
     {/each}
    {/if}
    {#if q.detail&&answered(q,$surveyAnswers)}
     <details open={!!$surveyAnswers.details?.[q.id]}><summary>Добавить пояснение (необязательно)</summary><label><textarea rows="2" maxlength="1500" aria-label={'Пояснение: '+q.prompt} disabled={$busy} value={$surveyAnswers.details?.[q.id]||''} use:autosize={$surveyAnswers.details?.[q.id]} on:input={e=>setSurvey('details',{...$surveyAnswers.details,[q.id]:e.currentTarget.value})}></textarea></label></details>
    {/if}
   </fieldset>
  {/each}
  {#if error}<p class="error" role="alert">{error}</p>{/if}
  {#if $surveySaveError}<p class="error" role="alert">{$surveySaveError}</p><button disabled={$busy||!!$surveySaveTask} on:click={()=>perform(flushSurvey)}>Повторить сохранение</button>{/if}
  {#if $surveySaveTask||$busy}<small role="status">Сохраняем ответы…</small>{:else}<small>Ответы сохраняются автоматически.</small>{/if}
  <div class="row survey-nav">{#if section>0}<button disabled={$busy} on:click={()=>move(-1)}>Предыдущий раздел</button>{/if}<button class="primary grow" disabled={$busy} on:click={()=>move(1)}>{section===schema.sections.length-1?'Отправить':'Далее'}</button></div>
  <button disabled={$busy} on:click={()=>perform(()=>finishSurvey(true))}>Сохранить и выйти</button>
  {/if}
 </div>
{/if}
<style>
 .weekly-survey{min-width:0}
 progress{width:100%;height:8px;accent-color:var(--accent,currentColor)}
 .survey-question{min-width:0;border:0;border-top:1px solid var(--line,#aaa6);padding:16px 0 0;margin:6px 0 10px}
 .survey-question legend{font-weight:650;line-height:1.4;padding:0;max-width:100%}
 .survey-option{text-align:left;overflow-wrap:anywhere;white-space:normal}
 .survey-matrix-row{min-width:0;padding:6px 0}
 .survey-matrix-row select{max-width:100%}
 .survey-design{display:block;width:100%;max-width:140px;height:auto;object-fit:contain;object-position:top;margin-bottom:8px;border-radius:6px}
 .survey-nav{flex-wrap:wrap}
 .rank-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
 .rank-card{min-width:0}
 .rank-choice{position:relative;padding:4px;display:block;width:100%}
 .rank-choice img,.rank-enlarged{display:block;width:100%;height:auto;border-radius:4px}
 .rank-number{position:absolute;top:8px;left:8px;display:grid;place-items:center;min-width:30px;min-height:30px;border-radius:50%;background:#242424;color:#fff;border:2px solid #fff}
 .rank-actions{display:grid;grid-template-columns:1fr 1fr;gap:4px}
</style>
