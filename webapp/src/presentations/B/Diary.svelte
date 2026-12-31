<script lang="ts">
    import {portionText} from '../../runtime/portion';
    import DateField from '../../runtime/DateField.svelte';
    import SurveyBanner from "../../runtime/SurveyBanner.svelte";
 import DiaryCompleteness from '../../runtime/DiaryCompleteness.svelte';

 import {disclosureMotion} from '../../motion/disclosure';
    import {round,nutritionDisplay,type Entry} from '../../runtime/state';
    import {metrics} from '../../runtime/copy';
    import {dateLabel,displayProgress,mealGroup} from '../../runtime/diary-model';
    import {calorieBudgets,orderedPeriods} from '../../runtime/meal-plan';
    import Icon from './Icon.svelte';
    import type {RendererRuntime} from '../../runtime/contract';
    export let runtime:RendererRuntime;
    const {collapsedMeals, mealPlan, recoveryGroups, recoveryLocal, surveyOffer, boot, busy, currentDay}=runtime.state;
    const {ageReview, answerHeightReview, askDiscardRecovery, chooseDay, deferSurvey, editField, groupName, navigate, openCapture, openEntry, openProfile, openWeight, perform, resumeFoodRecovery, toggleMeal}=runtime.actions;
    const relativeDates=['Позавчера','Вчера','Сегодня','Завтра','Послезавтра'];
    const calendarDay=new Intl.DateTimeFormat('ru-RU',{day:'numeric',month:'long',timeZone:'UTC'});
</script>
{#if $currentDay&&$boot}
{@const dayLabel=dateLabel($currentDay.date,$boot.diary?.date||$currentDay.date)}
<div class="date-nav">
  <button class="icon-button" data-nutrium-action="diary.previous" data-nutrium-focus="diary.previous"
    aria-label="Предыдущий день" disabled={$busy} on:click={()=>chooseDay($currentDay!.previous.id)}><Icon name="left"/></button>
  <DateField class="date-picker" label="Дата дневника" value={$currentDay.date} disabled={$busy} confirmLabel="Открыть день" change={chooseDay}>
    <span class="date-caption" aria-hidden="true">
      <Icon name="calendar" size={17}/><span>{dayLabel}</span>
      {#if relativeDates.includes(dayLabel)}<small>{calendarDay.format(new Date($currentDay.date+'T12:00:00Z'))}</small>{/if}
    </span>
  </DateField>
  {#if $currentDay.id!==$currentDay.today&&$currentDay.previous.id!==$currentDay.today&&$currentDay.next?.id!==$currentDay.today}
    <button class="icon-button jump-today" aria-label="Вернуться к сегодняшнему дню" disabled={$busy} on:click={()=>chooseDay($currentDay!.today)}><Icon name="today"/></button>
  {/if}
  <button class="icon-button" data-nutrium-action="diary.next" data-nutrium-focus="diary.next"
    aria-label="Следующий день" disabled={$busy||!$currentDay.next} on:click={()=>chooseDay($currentDay!.next!.id)}><Icon name="right"/></button>
</div>

  {#if $recoveryLocal||$recoveryGroups.length}<div class="panel stack"><div class="row spread"><h2>Незавершённая запись</h2><button class="quiet" aria-label="Удалить черновик" on:click={askDiscardRecovery}>×</button></div><small>{$recoveryGroups.map(groupName).join(', ')||$recoveryLocal?.text||'Незаписанная еда'}</small><button class="primary" on:click={()=>perform(resumeFoodRecovery)}>Продолжить запись</button></div>{/if}
  {#if $boot.has_food===false&&!$currentDay.entries.some(e=>e.kind==='food')&&!$recoveryLocal&&!$recoveryGroups.length}<p class="muted first-food-hint">Нажмите «Записать», чтобы добавить первое блюдо.</p>{/if}

  {#if $boot.age_review||$boot.height_check||$surveyOffer}<div class="stack diary-actions">
  {#if $boot.age_review}<div class="panel stack"><p>Нужно пересмотреть настройки расчёта с учётом возраста.</p><button on:click={()=>perform(ageReview)}>Пересмотреть</button></div>{/if}
  {#if $boot.height_check}<div class="panel stack"><p>Ваш рост изменился? Последнее значение: {round($boot.height_check.height)} см.</p><button on:click={()=>{openProfile();editField(10);}}>Изменить</button><button on:click={()=>answerHeightReview('unchanged')}>Не изменился</button><button on:click={()=>answerHeightReview('skip')}>Пропустить</button></div>{/if}

  {#if $surveyOffer}<SurveyBanner {runtime}/>{/if}
</div>{/if}

  {#if $currentDay.total}
    {@const actual=$currentDay.total}
    {@const target=$currentDay.target}
    {@const balance=displayProgress(actual.kcal,target?.kcal)}
    <section class="nutrition-plate" aria-labelledby="daily-energy">
      <div class="energy">
        <h2 id="daily-energy">Калории</h2>
        <div class="energy-total">
          <strong>{nutritionDisplay(actual.kcal)}</strong>
          <span>{balance?'/ '+nutritionDisplay(target?.kcal)+' ккал':'ккал'}</span>
        </div>
        {#if balance}
          <div class="progress instrument-meter energy-meter" class:over-target={balance.over} aria-hidden="true"><span style:--fill={balance.fraction}></span></div>
          <p class="energy-balance" class:over-target={balance.over}>
            <span>{balance.label}</span>
            {#if balance.difference}<strong>{nutritionDisplay(balance.difference)} ккал</strong>{/if}
          </p>
        {/if}
      </div>
      <dl class="macro-ledger">
        {#each metrics.slice(1) as [key,label,unit]}
          {@const progress=displayProgress(actual[key],target?.[key])}
          <div>
            <dt>{label}</dt>
            <dd><strong>{nutritionDisplay(actual[key])}</strong> <span>{target?(progress?'из ':'Цель ')+nutritionDisplay(target[key])+' '+unit:unit}</span></dd>
            {#if progress}<div class="progress instrument-meter" class:over-target={progress.over} aria-hidden="true"><span style:--fill={progress.fraction}></span></div>{/if}
          </div>
        {/each}
      </dl>
    </section>
  {:else}
    <div class="notice">Без расчёта КБЖУ</div>
  {/if}
  {#if $boot.can_weigh}
    {@const measurement=$currentDay.entries.find(e=>e.kind==='weight')}
    <button class="weight-line" aria-label={measurement?'Изменить вес':'Записать вес'} on:click={openWeight}>
      <span class="ledger-icon"><Icon name="scale" size={20}/></span>
      <strong>Вес</strong>
      {#if measurement}<span class="weight-value">{round(measurement.data.value)} <small>кг</small></span>{:else}<small>Нет записи</small>{/if}
      <Icon name={measurement?'pencil':'plus'} size={18}/>
    </button>
  {/if}
  <DiaryCompleteness {runtime} day={$currentDay} bootstrap={$boot}/>
  {@const foods=$currentDay.entries.filter(e=>e.kind==='food').slice().reverse()}
  {#snippet foodEntry(e:Entry,gap=false)}
    <button class="entry" class:meal-gap={gap} disabled={$busy} on:click={()=>perform(()=>openEntry(e))}>
      <strong class="entry-title">{e.data.name}</strong>

        <span class="entry-energy">{round(e.data.actual?.kcal)} <small>ккал</small></span>

      <span class="entry-detail">
        <small>{portionText(e.data)}{$mealPlan?.enabled&&e.meal_period?.id==='snack'&&e.meal_period.time?' · '+e.meal_period.time:''}</small>

          <small class="entry-macros">Б {round(e.data.actual?.protein)} · Ж {round(e.data.actual?.fat)} · У {round(e.data.actual?.carbs)} г</small>

      </span>
      <span class="entry-arrow"><Icon name="right" size={16}/></span>
    </button>
  {/snippet}
  <section class="food-ledger" aria-labelledby="food-log">
    <h2 id="food-log">Записи</h2>
  {#if $mealPlan?.enabled}
    {@const budgets=$currentDay.target?calorieBudgets($mealPlan.periods,$currentDay.target.kcal):null}
    {#each orderedPeriods($mealPlan.periods,$currentDay.boundary_minute) as period (period.id)}
      {@const matching=foods.filter(e=>e.meal_period?.id===period.id)}
      {@const consumed=matching.reduce((sum,e)=>sum+(e.data.actual?.kcal||0),0)}
      {@const goal=budgets?.[period.id]??null}
      {@const expanded=!$collapsedMeals.has(period.id)}
      {#snippet mealHeader()}
        <span class="meal-diary-name">{period.name}</span>
        {#if goal&&goal>0}<span class="progress" aria-hidden="true"><span style:width={Math.min(100,consumed/goal*100)+'%'}></span></span>{/if}
        <small>{nutritionDisplay(consumed)}{goal!==null?' / '+nutritionDisplay(goal):''} ккал</small>
      {/snippet}
      <section class="meal-diary-section">
        <div class="meal-diary-title-row">
          <h2 class="meal-diary-title" aria-label={period.name}>
            {#if matching.length}
              <button type="button" class="quiet meal-diary-header" aria-expanded={expanded} aria-controls={'diary-meal-'+period.id} on:click={()=>toggleMeal(period.id)}>
                {@render mealHeader()}
                <span class="meal-diary-chevron" aria-hidden="true"></span>
              </button>
            {:else}
              <span class="meal-diary-header">{@render mealHeader()}</span>
            {/if}
          </h2>
          <button type="button" class="meal-diary-add" aria-label={'Добавить еду: '+period.name} disabled={$busy} on:click={()=>openCapture(period.id)}>
            <Icon name="plus" size={18}/>
          </button>
        </div>
        {#if matching.length}<div id={'diary-meal-'+period.id} use:disclosureMotion={expanded}>
          {#each matching as e (e.id)}{@render foodEntry(e)}{/each}
        </div>{/if}
      </section>
    {/each}
    {@const unassigned=foods.filter(e=>!$mealPlan?.periods.some(p=>p.id===e.meal_period?.id))}
    {#if unassigned.length}<section class="meal-diary-section"><h2>Без приёма пищи</h2>{#each unassigned as e (e.id)}{@render foodEntry(e)}{/each}</section>{/if}
  {:else if foods.length}
    <div class="food-entries">
      {#each foods as e,i (e.id)}
        {@render foodEntry(e,i>0&&mealGroup(e,$currentDay.boundary_minute)!==mealGroup(foods[i-1],$currentDay.boundary_minute))}
      {/each}
    </div>
  {:else}
    <p class="diary-empty"><Icon name="diary"/>{$currentDay.id===$currentDay.today?'Записей пока нет':'Записей за '+dateLabel($currentDay.date,$boot.diary?.date||$currentDay.date).toLocaleLowerCase('ru-RU')+' нет'}</p>
  {/if}
  </section>
{/if}
