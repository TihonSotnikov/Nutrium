<script lang="ts">
    import Composer from './Composer.svelte';
    import RecognitionStatus from './RecognitionStatus.svelte';
    import {fullDate,type Meal} from '../../runtime/state';
    import FoodRow from './FoodRow.svelte';
    import {orderedPeriods} from '../../runtime/meal-plan';
    import Icon from './Icon.svelte';
    import type {RendererRuntime} from '../../runtime/contract';
    export let runtime:RendererRuntime;
    const {cameraInput, captureDay, captureFoodTab, captureSearch, galleryInput, inputText, mealOverride, mealPlan, meals, photos, recentFoods, recording, retrySourceId, selection, templateMode, transcribing, voiceControl, activeDraft, boot, busy, currentDay}=runtime.state;
    const {addPhotos, openManualEntry, openPhotoMenu, openRecentFood, perform, recognize, removePhoto, reportError, revealSelectedMeal, createSavedMeal, editSavedMeal, openMealPortion}=runtime.actions;
</script>
{#snippet savedMealRow(meal:Meal)}
    <FoodRow {runtime} food={meal.food} edit={()=>editSavedMeal(meal)} add={()=>openMealPortion(meal)}/>
{/snippet}
{#if $boot}
        {#if $activeDraft?.processing}<div class="row recognition-progress"><div class="spinner" aria-hidden="true"></div><strong><RecognitionStatus/></strong></div>{:else}{#if $boot.recognition}<Composer bind:this={$voiceControl} bind:text={$inputText} bind:recording={$recording} bind:transcribing={$transcribing} disabled={$busy||!$boot.recognition} voice={$boot.voice} photo={openPhotoMenu} photoHint={$boot.recognition?'Можно прикрепить фото блюда, этикетки или штрихкода.':''} photos={$photos} {removePhoto} submit={()=>perform(()=>recognize())} reportError={reportError}/>{/if}
        <input aria-label="Камера" hidden type="file" accept="image/*" capture="environment" bind:this={$cameraInput} on:change={e=>{addPhotos(e.currentTarget.files);e.currentTarget.value='';}}/>
        <input aria-label="Галерея" hidden type="file" accept="image/*" multiple bind:this={$galleryInput} on:change={e=>{addPhotos(e.currentTarget.files);e.currentTarget.value='';}}/>

        {#if !$boot.recognition}<small>Автоматическое распознавание сейчас недоступно.</small>{/if}{#if !$activeDraft?.processing}<button class="secondary-action" on:click={openManualEntry} disabled={$busy||$recording||$transcribing}>Ввести вручную <Icon name="right" size={16}/></button>{/if}
        {#if !$templateMode&&$captureDay&&$captureDay!==$currentDay?.today}<small>Дата записи: {fullDate($currentDay?.date)}</small>{/if}
        {#if !$templateMode && $mealPlan?.enabled && !$recording && !$transcribing}
          <div class="period-control capture-meal-picker" role="group" aria-label="Приём пищи" use:revealSelectedMeal={$selection}>
            {#each orderedPeriods($mealPlan.periods,$currentDay?.boundary_minute??240) as period (period.id)}
              <button type="button" class:selected={$selection===period.id} aria-pressed={$selection===period.id} disabled={$busy} on:click={()=>$mealOverride=period.id}>{period.name}</button>
            {/each}
          </div>
        {/if}
        {#if !$templateMode && !$recording && !$transcribing}
          <div class="stack capture-meals">
            <div class="period-control capture-food-tabs" role="group" aria-label="Источник блюд">
              <button type="button" class:selected={$captureFoodTab==='saved'} aria-pressed={$captureFoodTab==='saved'} on:click={()=>{$captureFoodTab='saved';$captureSearch='';}}>Сохранённые блюда</button>
              <button type="button" class:selected={$captureFoodTab==='recent'} aria-pressed={$captureFoodTab==='recent'} on:click={()=>{$captureFoodTab='recent';$captureSearch='';}}>Последние блюда</button>
            </div>
            {#if ($captureFoodTab==='saved'?$meals:$recentFoods).length>=7}<input aria-label="Поиск блюда" placeholder="Поиск" bind:value={$captureSearch}/>{/if}
            {#if $captureFoodTab==='saved'}
              <button type="button" class="create-meal-button" disabled={$busy||!!$retrySourceId} on:click={createSavedMeal}><Icon name="plus" size={18}/> Создать блюдо</button>
              {#each $meals.filter(m=>m.food.name.toLowerCase().includes($captureSearch.trim().toLowerCase())) as meal (meal.id)}
                {@render savedMealRow(meal)}
              {:else}
                <small class="capture-empty">{$captureSearch.trim()?'По вашему запросу ничего не найдено.':'Нет сохранённых блюд.'}</small>
              {/each}
            {:else}
              {#each $recentFoods.filter(m=>m.food.name.toLowerCase().includes($captureSearch.trim().toLowerCase())) as food (food.id)}<FoodRow {runtime} food={food.food} edit={()=>openRecentFood(food)} add={()=>openMealPortion(food,true)}/>{:else}<small class="capture-empty">{$captureSearch.trim()?'По вашему запросу ничего не найдено.':'Последних записей пока нет.'}</small>{/each}
            {/if}
          </div>
        {/if}{/if}
{/if}
