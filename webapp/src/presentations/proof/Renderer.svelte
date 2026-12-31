<script lang="ts">
    import PortionAmount from '../shared/PortionAmount.svelte';
 import type {RendererRuntime} from '../../runtime/contract';
 import './styles.css';
 export let runtime:RendererRuntime;
 const {screen,currentDay,inputText,busy,portionDraft,portionAmount,portionFood,meals,recentFoods,captureFoodTab,reviewGroups,reviewTotals,items,reviewAmounts,confirmAction,confirmation,weightDialog,entryWeight,entry,settingsPage,initializing}=runtime.state;
 const {chooseDay,openCapture,onBack,openMealPortion,recognize,perform,logMeal,confirmFood,openSettings,openDiary,screenMotion,dismissCaptureGesture,confirmPendingAction,cancelPendingAction,confirmDraft,cancelConfirmation,openWeight,submitWeight,openRecentFood,reviewPortion}=runtime.actions;
</script>
<!-- Architectural proof only. No production appearance or visual requirements. -->
<main data-nutrium-surface="screen" data-nutrium-screen={$screen} data-nutrium-day={$screen==='diary'?$currentDay?.id:undefined} use:screenMotion={$screen}>
 {#if $initializing}<p role="status">Загрузка</p>
 {:else}
 <header><button on:click={onBack} aria-label="Назад">Назад</button><button data-nutrium-action="settings.open" on:click={openSettings}>Настройки</button></header>
 {#if $screen==='diary'&&$currentDay}
  <h1>Дневник</h1><p>{$currentDay.date}</p>
  <button data-nutrium-action="diary.previous" on:click={()=>chooseDay($currentDay!.previous.id)}>Предыдущий день</button>
  <button data-nutrium-action="diary.next" disabled={!$currentDay.next} on:click={()=>chooseDay($currentDay!.next!.id)}>Следующий день</button>
  {#each $currentDay.entries as e}<p>{e.data.name||e.data.value}</p>{/each}
  <button on:click={openWeight}>Записать вес</button><button data-nutrium-action="capture.open" on:click={()=>openCapture()}>Записать еду</button>
 {:else if $screen==='capture'}
  <div data-nutrium-surface="capture" role="dialog" aria-modal="true" aria-label="Запись еды" use:dismissCaptureGesture>
   <h1>Запись еды</h1><textarea aria-label="Опишите еду" bind:value={$inputText}></textarea>
   <button disabled={$busy||!$inputText.trim()} on:click={()=>perform(()=>recognize())}>Отправить</button>
   <button aria-pressed={$captureFoodTab==='saved'} on:click={()=> $captureFoodTab='saved'}>Сохранённые блюда</button><button aria-pressed={$captureFoodTab==='recent'} on:click={()=> $captureFoodTab='recent'}>Последние блюда</button>
   {#each $captureFoodTab==='saved'?$meals:$recentFoods as food}<p>{food.food.name}<button on:click={()=>openMealPortion(food,$captureFoodTab==='recent')} aria-label={'Записать '+food.food.name}>+</button></p>{/each}
   <button on:click={onBack}>Закрыть</button>
  </div>
 {:else if $screen==='portion'&&$portionDraft}
  <h1>{$portionDraft.meal.food.name}</h1><label>Количество<PortionAmount repeat food={$portionDraft.meal.food} shown={$portionFood} raw={$portionAmount} disabled={$busy} changed={value => $portionAmount = value} /></label>
  <button data-nutrium-action="portion.confirm" disabled={$busy||!$portionFood} on:click={()=>perform(logMeal)}>Записать</button>
 {:else if $screen==='review'}
  <h1>Проверка записи</h1>
  {#each $reviewGroups as group}{#each group.items||[] as food,i}{@const {key, raw, pieces, shown} = reviewPortion(food, group, i, $reviewAmounts)}<p>{food.name}<PortionAmount {food} {shown} {raw} {pieces} estimated={group?.portion_estimated} disabled={$busy} changed={value => $reviewAmounts={...$reviewAmounts,[key]:value}} /></p>{/each}{/each}
  {#if !$reviewGroups.length}{#each $items as food}<p>{food.name}</p>{/each}{/if}
  <p>{$reviewTotals.kcal} ккал</p><button disabled={$busy} on:click={()=>perform(confirmFood)}>Записать</button>
 {:else if $screen==='settings'}<h1>Настройки</h1><p>Оформление</p>
 {:else}<h1>Nutrium</h1><button on:click={openDiary}>Дневник</button>{/if}
 {/if}
</main>
{#if $confirmAction}<div role="dialog" aria-label="Подтверждение" aria-modal="true" data-nutrium-surface="sheet"><h2>{$confirmAction.title}</h2><p>{$confirmAction.description}</p><button on:click={confirmPendingAction}>{$confirmAction.label||'Подтвердить'}</button><button on:click={cancelPendingAction}>Отмена</button></div>{/if}
{#if $confirmation}<div role="dialog" aria-label="Подтверждение" aria-modal="true" data-nutrium-surface="sheet"><button on:click={()=>perform(confirmDraft)}>Подтвердить</button><button on:click={cancelConfirmation}>Отмена</button></div>{/if}
{#if $weightDialog}<div role="dialog" aria-label="Запись веса" aria-modal="true" data-nutrium-surface="sheet" use:dismissCaptureGesture={'weight'}><input aria-label="Вес, кг" bind:value={$entryWeight}/><button on:click={submitWeight}>Записать</button><button on:click={onBack}>Отменить</button></div>{/if}
