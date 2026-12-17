<script lang="ts">
 import ApplicabilityNotice from '../../runtime/ApplicabilityNotice.svelte';
    import WeeklySurvey from "../../runtime/WeeklySurvey.svelte";
    import SurveyBanner from "../../runtime/SurveyBanner.svelte";
    import {autosize} from "../../platform/autosize";
 import DiaryCompleteness from '../../runtime/DiaryCompleteness.svelte';

 import ProfileCalculationNotice from '../../runtime/ProfileCalculationNotice.svelte';
 import {captureResize} from '../../motion/capture-resize';
 import {dialogFade} from '../../motion/dialog';
 import {disclosureMotion} from '../../motion/disclosure';
 import InitialExpenditure from '../../runtime/InitialExpenditure.svelte';
 import {motion} from './motion';
 import {bannerEnter,bannerExit,swipeBanner} from '../../motion/banner';
 import PilotWelcome from '../../runtime/PilotWelcome.svelte';
 import FeedbackDiagnostics from '../../runtime/FeedbackDiagnostics.svelte';
 import AdminPanel from "../../runtime/AdminPanel.svelte";
 import AdminFeedbackDetails from '../../runtime/AdminFeedbackDetails.svelte';
 import AppearanceChoices from '../../runtime/AppearanceChoices.svelte';
 import VersionFooter from '../../runtime/VersionFooter.svelte';

 import './styles.css';
 import {sheetFocus} from './dialog';
 import Icon from './Icon.svelte';
 import BrandLogo from '../../runtime/BrandLogo.svelte';
 import {tick} from 'svelte';
 import {get} from 'svelte/store';
 import {privacyOnly,round, nutritionDisplay, fullDate, number, total, type Draft, type Entry, type Food, type Meal} from '../../runtime/state';
 import {goals,labels,metrics,survey,units} from '../../runtime/copy';
 import {dateLabel} from '../../runtime/diary-model';
 import {calorieBudgets, clockText, orderedPeriods} from '../../runtime/meal-plan';
 import {profileRows} from '../../runtime/profile-flow';
 import MealPlanSettings from './MealPlanSettings.svelte';
 import MealLayoutChoice from '../shared/MealLayoutChoice.svelte';
 import SettingsGroup from './SettingsGroup.svelte';
 import SettingsRow from './SettingsRow.svelte';
 import SettingsSwitch from './SettingsSwitch.svelte';
 import DayBoundary from '../shared/DayBoundary.svelte';
 import FoodFields from '../shared/FoodFields.svelte';
 import ManualFoodFields from '../../runtime/ManualFoodFields.svelte';
 import FoodCamera from './FoodCamera.svelte';
 import SwipeCard from './SwipeCard.svelte';
 import Composer from './Composer.svelte';
 import RecognitionStatus from './RecognitionStatus.svelte';
 import HistoryChart from './HistoryChart.svelte';
 import About from './About.svelte';
 import ProfileQuestions from './ProfileQuestions.svelte';
 import ProfileSummary from './ProfileSummary.svelte';
 import ReportDetail from './ReportDetail.svelte';
 import type {RendererRuntime} from '../../runtime/contract';
 export let runtime:RendererRuntime;
 const {
   accountDeleted, adminRows, ageSetup, backdropPressed, boundary, boundaryRevision, cameraInput, cameraOpen,
   captureDay, captureFoodTab, capturePanel, captureSearch, collapsedMeals, confirmAction, confirmation, correction, dateValue, destinationLoading, displayScreen, duplicateMeal,
   editProfile, editingMeal, energy, entry, entryWeight, expenditureHelp, feedback, feedbackBusy,
   feedbackError, feedbackImages, feedbackText, galleryInput, hasDialog, historyLoading, initializationError,
   initializing, inputText, invalidAmounts, items, keyboardInset, manual, mealChanged, mealDay, mealEditor,
   mealOverride, mealPlan, mealSettings, mealSettingsDirty, mealSettingsTitle, meals, offerBanner,
   originalFood, pausedRecognition, photoMenu, photos, pilotIntro, pins, pinsDirty,
   portionAmount, portionDraft, portionFood, preferenceReview, preferences, preview, profile,
   profileEditTitle, readyCount, recentFoods, recentHistory, recording, recoveryGroups, recoveryLocal,
   replaceWeight, report, reportPeriod, reportPreview, reportStatus, reportTime, reportWeekday, reports, retryProposal, retrySourceId, reviewAmounts, reviewEdit, reviewFoods, reviewGroups,
   reviewLoading, reviewTotals, rootNav, search, selection, settingsPage, settingsSubpage, setupLegal,
   showUpdate, step, submittedSource, surveyAnswers, surveyOffer, surveySaveError, surveySaveTask,
   targetEditor, targetEditorValid, templateMode, toast, toastError, transcribing, valueEditor,
   valueIndex, viewedEntry, voiceControl, weightCurrent, weightDays, weightDialog, weightEnabled, weightGap,
   weightTime, zone, activeDraft, ambiguous, boot, busy, connectionWaiting, currentDay, failure,
   recognitionInterrupted, recognitionWaiting, screen, stack,
 }=runtime.state;
 const {
   acceptValue, addFeedbackImages, addPhotos, ageReview, answerHeightReview, answerOffer,
   applyTargetEditor, askCancel, askClearDiary, askCombineReview, askDeleteAccount, askDeleteEntry,
   askDeleteSavedMeal, askDiscardRecovery, askSettingsConfirm, cancelConfirmation, cancelGesture,
   cancelPendingAction, changeBoundary, changeNotification, changeNotificationTime,
   changeReviewDay, changeWeightDay, changeWeightGap, changeWeightRecording, chooseDay, choosePhoto,
   chooseSystemPhoto, clockParts, closeApp, confirmDraft, confirmFood, confirmPendingAction, createReport,
   createSavedMeal, dayEnd, dayMove, dayStart, deferSurvey, discardPausedRecognition, dismissCaptureGesture,
   dismissOffer, dismissUpdate, displayReviewFood, doEntry, editField, editMissing, editReviewAnswer,
   editSavedMeal, editValue, editableItems, entryChanged, excludeGroup, excludeValue, exportData,
   finishProfile, finishSurvey, flushSurvey, foodTotal, groupName, init, loadSettings, lockCaptureScroll,
   logMeal, makePreview, navigate, onBack, openAccess, openAdmin, openCapture, openDiary, openEntry,
   openGoalField, openManualEntry, openMealPortion, openMeals, openPhotoMenu, openProfile, openProposal,
   openRecentFood, openReport, openSettings, openSettingsPage, openStats, openTarget, openTargetEditor,
   openWeight, perform, readyGroup, recognize, removeFeedbackImage, removePhoto, replaceItem, reportError,
   reportRange, restoreFailedCapture, resumeFoodRecovery, retryRecognition, revealSelectedMeal,
   reviewAmountKey, saveEditedMeal, saveMeal, saveMealLayout, saveMealSettings, saveStep, screenMotion,
   sendFeedback, setSurvey, showFeedback, movableFeedback, showReport, startOnboarding, stopRecognitionWaiting,
   submitWeight, submitWeightEdit, targetPreview, toggleDifficulty, toggleMeal, validItems,
 }=runtime.actions;
</script>
<!-- svelte-ignore a11y_no_noninteractive_element_interactions (Diary swipes supplement the accessible date controls.) -->
{#snippet chooseMeal()}
  {#if $mealPlan?.enabled}<label class="meal-picker">Приём пищи<select aria-label="Приём пищи" value={$selection} on:change={e=>$mealOverride=e.currentTarget.value}>{#if !$selection}<option value="" disabled>Без приёма пищи</option>{/if}{#each orderedPeriods($mealPlan.periods,$currentDay?.boundary_minute??240) as period (period.id)}<option value={period.id}>{period.name}</option>{/each}</select></label>{/if}
{/snippet}
{#snippet sheetGrip()}
  <div class="sheet-grip" aria-hidden="true"></div>
{/snippet}
{#snippet createMealButton()}
  <button type="button" class="create-meal-button" disabled={$busy||!!$retrySourceId} on:click={createSavedMeal}>Создать блюдо</button>
{/snippet}
 {#snippet savedMealRow(meal:Meal)}
   {@render quickFoodRow(meal.food,()=>editSavedMeal(meal),()=>openMealPortion(meal))}
 {/snippet}
 {#snippet quickFoodRow(food:Food,edit:()=>void,add:()=>void)}
   <div class="saved-meal row">
     <button type="button" class="saved-meal-card grow" disabled={$busy||!!$retrySourceId} on:click={edit}>
       <span class="tile-icon"><Icon name="saved" size={18}/></span>
       <span class="saved-meal-name">{food.name}</span>
       <small class="saved-meal-amount">{round(food.amount)} {units[food.unit]}</small>
       <strong class="saved-meal-calories">{foodTotal(food,'kcal')} <small>ккал</small></strong>
     </button>
     <button type="button" class="primary saved-meal-add" aria-label={'Записать '+food.name} disabled={$busy||!!$retrySourceId} on:click={add}><Icon name="plus" size={20}/></button>
   </div>
 {/snippet}
{#snippet captureContent()}
  {#if $activeDraft?.processing}
    <div class="row recognition-progress">
      <div class="spinner" aria-hidden="true"></div><strong><RecognitionStatus/></strong>
    </div>
  {:else if $boot}
    <Composer bind:this={$voiceControl} bind:text={$inputText} bind:recording={$recording} bind:transcribing={$transcribing} disabled={$busy||!$boot.recognition} voice={$boot.voice} photo={openPhotoMenu} photos={$photos} {removePhoto} submit={()=>perform(()=>recognize())} reportError={reportError}/>
    <input aria-label="Камера" hidden type="file" accept="image/*" capture="environment" bind:this={$cameraInput} on:change={e=>{addPhotos(e.currentTarget.files);e.currentTarget.value='';}}/>
    <input aria-label="Галерея" hidden type="file" accept="image/*" multiple bind:this={$galleryInput} on:change={e=>{addPhotos(e.currentTarget.files);e.currentTarget.value='';}}/>

    {#if !$recording&&!$transcribing}
      <div class="capture-alternatives">
        <small>{$boot.recognition?'Фото блюда, этикетки или штрихкода':'Автоматическое распознавание сейчас недоступно.'}</small>
        <button type="button" class:quiet={$boot.recognition} class:secondary-action={!$boot.recognition} on:click={openManualEntry} disabled={$busy}><Icon name="edit" size={16}/>Ввести вручную</button>
      </div>
    {/if}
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
          {#each $meals.filter(m=>m.food.name.toLowerCase().includes($captureSearch.trim().toLowerCase())) as meal (meal.id)}{@render savedMealRow(meal)}{:else}<small class="capture-empty">{$meals.length?'По вашему запросу ничего не найдено.':'Нет сохранённых блюд.'}</small>{/each}
          <button type="button" class="quiet capture-create" disabled={$busy||!!$retrySourceId} on:click={createSavedMeal}><Icon name="plus" size={18}/>Создать блюдо</button>
        {:else}
          {#each $recentFoods.filter(m=>m.food.name.toLowerCase().includes($captureSearch.trim().toLowerCase())) as food (food.id)}{@render quickFoodRow(food.food,()=>openRecentFood(food),()=>openMealPortion(food,true))}{:else}<small class="capture-empty">{$recentFoods.length?'По вашему запросу ничего не найдено.':'Последних записей пока нет.'}</small>{/each}
        {/if}
      </div>
    {/if}
  {/if}
{/snippet}
{#if $initializing||$initializationError}
  <div class="startup-screen" aria-busy={$initializing}>
    <BrandLogo size={72}/><h1>Nutrium</h1>
    {#if $initializing}<div class="spinner" aria-label="Загрузка"></div><p role="status">Загрузка…</p>
    {:else}<p role="alert">{$initializationError}</p><button class="primary" on:click={init}>Повторить</button>{/if}
  </div>
{:else}
<main inert={$hasDialog||$screen==='capture'&&!$templateMode} data-nutrium-surface="screen" data-nutrium-screen={$displayScreen} data-nutrium-day={$displayScreen==='diary'?$currentDay?.id:undefined} use:screenMotion={$displayScreen+':'+($displayScreen==='settings'?$settingsPage:$displayScreen==='profile'||$displayScreen==='onboarding'?$step:$displayScreen==='report'?($report?'detail':'list'):$displayScreen==='review'?String($valueEditor):'')} on:pointerdown={dayStart} on:pointermove={dayMove} on:pointerup={dayEnd} on:pointercancel={e=>{if(e.pointerType!=='touch')cancelGesture();}} on:lostpointercapture={e=>{if(e.pointerType!=='touch'&&e.target===e.currentTarget)cancelGesture();}} class:diary-layout={$displayScreen==='diary'}>
 <header class="app-header" class:root-header={$rootNav} class:welcome-header={$screen==='welcome'&&!$pilotIntro} class:long-heading={$screen==='privacy'||$settingsPage==='admin'}>
   {#if $displayScreen==='capture'&&$templateMode}
     <div class="header-toolbar meal-create-heading">
       <button class="quiet icon-control back-control" aria-label="Назад" on:click={onBack}><Icon name="back"/></button>
       <h1>Создать блюдо</h1>
       <button class="quiet icon-control header-feedback" aria-label="Обратная связь" data-nutrium-focus="feedback.open" on:click={showFeedback}><Icon name="feedback" size={20}/></button>
     </div>
   {:else}
   <div class="header-toolbar">
     {#if (!$rootNav&&($stack.length||($screen!=='welcome'&&!privacyOnly($boot?.access))))||$settingsSubpage}
       <button class="quiet icon-control back-control" aria-label="Назад" on:click={onBack}><Icon name="back"/></button>
     {:else if $rootNav||$screen==='welcome'&&$pilotIntro}
       <BrandLogo size={32}/>
     {/if}
     <span class="grow"></span>
     {#if $displayScreen==='diary'||$displayScreen==='stats'}
       <button class="quiet icon-control header-icon" data-nutrium-action="settings.open" data-nutrium-focus="settings.open" aria-label="Настройки" disabled={!!$destinationLoading} on:click={openSettings}><Icon name="settings"/></button>
     {/if}
     {#if $boot?.access!=='blocked'&&$screen!=='capture'&&!$hasDialog}
       <button class="quiet icon-control header-feedback" data-nutrium-focus="feedback.open" use:movableFeedback={$screen==='review'} aria-label="Обратная связь" on:click={showFeedback}><Icon name="feedback" size={20}/></button>
     {/if}
   </div>
   {#if $screen==='welcome'&&!$pilotIntro}<BrandLogo size={72}/>{/if}
   {#if !$reviewEdit}<h1>{$displayScreen==='capture'&&$templateMode?'Создать блюдо':$displayScreen==='review'&&($viewedEntry||$editingMeal)?'Управление записью':$displayScreen==='welcome'&&!$pilotIntro?'Nutrium':$settingsSubpage?({notifications:'Уведомления',meals:$mealSettingsTitle,clock:'Начало дня',access:'Лимиты',admin:'Админ-панель'} as Record<string,string>)[$settingsPage]:$profileEditTitle?$profileEditTitle:$displayScreen==='report'&&$report?('Отчёт '+reportRange($report)):labels[$displayScreen]}</h1>{/if}
   {#if ($screen==='onboarding'||$screen==='profile')&&(!$editProfile||$ageSetup)&&!$reviewEdit}<div class="progress onboarding-progress"><span style:width={Math.max(0,Math.min(100,([0,1,2,3,4,6,7,14,15,8].indexOf($step)+1)/10*100))+'%'}></span></div>{/if}
   {#if $screen==='meal'}{@render createMealButton()}{/if}

    {/if}
 </header>

 {#if $connectionWaiting&&($screen!=='capture'||$templateMode)}
 <div class="notice stack"><span role="status">Ожидаем восстановления связи. Действие продолжится автоматически.</span>{#if $recognitionWaiting}<button on:click={stopRecognitionWaiting}>Остановить ожидание</button>{/if}</div>
 {/if}
 {#if $failure&&$screen!=='capture'&&!$hasDialog}{#if $retryProposal&&($screen==='diary'||$screen==='target')}<button class="full" disabled={$busy} on:click={()=>perform(()=>openProposal($retryProposal!))}>Повторить загрузку предложения</button>{/if}{/if}
 {#if $ambiguous.length}<div class="panel stack"><h2>Выберите день</h2>{#each $ambiguous as d}<button on:click={()=>chooseDay(d.id)}>{fullDate(d.date)} · {new Date(d.start).toLocaleTimeString('ru-RU',{hour:'2-digit',minute:'2-digit'})}</button>{/each}</div>{/if}
 {#if !$boot&&$busy}<div class="spinner" aria-label="Загрузка"></div>
 {:else if $destinationLoading}<div class="panel stack destination-loading"><div class="spinner" aria-hidden="true"></div><p role="status" class="muted">{$destinationLoading}</p></div>
 {:else if $screen==='error'||!$boot}<div class="panel stack">{#if $accountDeleted}<p>Аккаунт в Nutrium удалён.</p><button class="primary" on:click={closeApp}>Закрыть</button>{:else}{#if !$failure}<p>Откройте Nutrium через Telegram.</p>{/if}<button class="primary" on:click={init}>Повторить</button>{/if}</div>
 {:else if $screen==='welcome'}
  {#if $pilotIntro}<PilotWelcome proceed={()=>($pilotIntro=false)}/>{:else}<div class="welcome-content stack"><p class="welcome-subtitle">Дневник питания, который подстраивается под вас</p>
  <div class="welcome-features"><div class="welcome-feature"><span class="welcome-icon" aria-hidden="true"><svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"><path d="M4 6h4l2-3h4l2 3h4a2 2 0 0 1 2 2v12H2V8a2 2 0 0 1 2-2Z"/><circle cx="12" cy="13" r="4"/></svg></span><div><h2>Просто отправьте, что съели</h2><p>Фото, текст или голосовое сообщение — Nutrium распознает еду и рассчитает калории, белки, жиры и углеводы.</p></div></div>
  <div class="welcome-feature"><span class="welcome-icon" aria-hidden="true"><svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><path d="M4 6h16M4 12h16M4 18h16"/><circle cx="9" cy="6" r="2" fill="var(--accent-light)"/><circle cx="15" cy="12" r="2" fill="var(--accent-light)"/><circle cx="10" cy="18" r="2" fill="var(--accent-light)"/></svg></span><div><h2>Индивидуальный подход</h2><p>Nutrium рассчитывает и уточняет ваши дневные цели на основе записей о питании и динамики веса.</p></div></div>
  <div class="welcome-feature"><span class="welcome-icon" aria-hidden="true"><svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M3 3v18h18M6 15l4-5 4 3 6-7m-5 0h5v5"/></svg></span><div><h2>Следите за своим прогрессом</h2><p>Наглядные графики и регулярные отчёты помогут вам лучше понимать своё питание и отслеживать динамику веса.</p></div></div></div>
  {#if $boot.profile_review_required}<p class="notice">Чтобы продолжить пользоваться Nutrium, проверьте профиль. Ваши записи сохранены.</p>{/if}<ApplicabilityNotice/><div class="stack welcome-start"><button class="primary" on:click={startOnboarding}>Начать</button><small>Настройка займёт около 5 минут</small></div>
  <div class="welcome-science"><p>В основе расчётов — собственная методика, разработанная на основе научных исследований.</p><button class="quiet" on:click={()=>navigate('about')}>Подробнее о Nutrium</button></div>
<button class="quiet welcome-legal" on:click={()=>navigate('privacy')}>Условия использования и конфиденциальность</button></div>{/if}
 {:else if $screen==='onboarding'||$screen==='profile'}
  <div class="stack">
  {#if $step===-1}<ProfileSummary profile={$profile} edit={editField} settings={true} includeGoal={false}/>
  {:else if $step===14}
    <h2>Приёмы пищи</h2>
    <MealLayoutChoice bind:grouped={$preferences.meal_enabled}/>
    <button class="primary" disabled={$busy} on:click={()=>perform(saveStep)}>{$preferenceReview?'Готово':'Далее'}</button>
  {:else if $step===15}
    <h2>Напоминание о взвешивании</h2>
    <p>Nutrium напомнит взвеситься, если сегодня ещё нет записи веса.</p>
    <SettingsGroup><SettingsSwitch label="Напоминать о взвешивании" checked={$preferences.weight.enabled} disabled={$busy} change={enabled=>$preferences={...$preferences,weight:{...$preferences.weight,enabled}}}/>{#if $preferences.weight.enabled}<label class="settings-row"><span class="settings-label">Время напоминания</span><input aria-label="Время напоминания" class="time-control" type="time" required value={clockText($preferences.weight.hour*60+$preferences.weight.minute)} on:change={e=>{if(e.currentTarget.value)$preferences={...$preferences,weight:{...$preferences.weight,...clockParts(e.currentTarget.value)}};}}/></label>{/if}</SettingsGroup>
    <button class="primary" disabled={$busy} on:click={()=>perform(saveStep)}>{$preferenceReview?'Готово':'Далее'}</button>
  {:else if $step===8}
    <h2>{$editProfile&&!$ageSetup?'Изменение дневных целей':$preview?.preview?.target?'Ваши дневные цели':'Проверьте данные'}</h2>
    {#if $preview?.preview?.goal_estimate}{@const estimate=$preview.preview.goal_estimate}<div class="panel stack"><p>Выбранный срок: до {fullDate(estimate.date)}</p><p>Расчётный темп для этого срока: ≈ {round(Math.abs(estimate.pace))} кг в неделю</p><small>Это ориентир. Дневная цель учитывает допустимые границы расчёта.</small></div>{/if}

    {#if $preview?.preview?.target}<div class="panel"><h3>{$preview.preview.unchanged?'Текущие цели сохраняются':'Дневные цели'}</h3>{#if $editProfile&&!$ageSetup&&$boot.diary?.target}<table class="proposal-comparison" aria-label="Сравнение дневных целей"><thead><tr><th>Показатель</th><th>Сейчас</th><th>Предлагается</th></tr></thead><tbody>{#each metrics as [key,label,unit]}<tr><th scope="row">{label}, {unit}</th><td>{nutritionDisplay($boot.diary.target[key])}</td><td><strong>{nutritionDisplay($preview.preview.target[key])}</strong></td></tr>{/each}</tbody></table>{:else if !$boot.profile}<div class="initial-target-preview"><div class="metric calorie-value">{nutritionDisplay($preview.preview.target.kcal)} <small>ккал в день</small></div><div class="nutrition-grid initial-macros">{#each metrics.slice(1) as [key,label,unit]}<div data-metric={key}><small>{label}</small><strong>{nutritionDisplay($preview.preview.target[key])} {unit}</strong></div>{/each}</div><small>Начальные значения рассчитаны по вашей анкете. Nutrium сможет уточнить их по мере накопления данных.</small></div>{:else}{#each metrics as [key,label,unit]}<div class="row spread"><span>{label}{$preview.preview.pins[key]!=null?' (вручную)':''}</span><strong>{nutritionDisplay($preview.preview.target[key])} {unit}</strong></div>{/each}{/if}</div>
    {:else}<ProfileCalculationNotice preview={$preview?.preview}/>{#if Object.keys($preview?.preview?.pins||{}).length}<p>Ручные значения сохранены. При необходимости их можно сбросить явно.</p><button on:click={()=>perform(()=>makePreview(true))}>Пересчитать без ручных значений</button>{/if}{/if}
    {#if $preview?.preview?.initial_reference!=null}
      <InitialExpenditure reference={$preview.preview.initial_reference} observed={$preview.preview.observed} expanded={$expenditureHelp} toggle={()=>($expenditureHelp=!$expenditureHelp)}/>
    {/if}
    {#if Object.keys($preview?.preview?.removed_pins||{}).length}<p class="notice">При подтверждении ручные значения будут сброшены.</p>{/if}
    {#if !$boot.profile}<div class="panel stack">
      <div class="row spread"><span>Вид дневника</span><button class="quiet" aria-label="Изменить вид дневника" on:click={()=>{$preferenceReview=structuredClone($preferences);$step=14;}}>{$preferences.meal_enabled?'По приёмам пищи':'Одним списком'} ›</button></div>
      <div class="row spread"><span>Напоминание о взвешивании</span><button class="quiet" aria-label="Изменить напоминание о взвешивании" on:click={()=>{$preferenceReview=structuredClone($preferences);$step=15;}}>{$preferences.weight.enabled?clockText($preferences.weight.hour*60+$preferences.weight.minute):'Выключено'} ›</button></div>
    </div>{/if}
    {#if !$editProfile||$ageSetup}<details class="panel"><summary>Параметры расчёта</summary><ProfileSummary profile={$preview?.preview?.profile||$profile} initial={!$boot.profile} readonly={!!$boot.profile} edit={editReviewAnswer}/></details>{/if}
    {#if $preview?.preview?.initial_weight}{#if $preview.preview.initial_weight.entered_date!==$preview.preview.initial_weight.date}<label class="row spread">Введённый ранее вес актуален сегодня<input type="checkbox" bind:checked={$weightCurrent}/></label>{/if}{#if $preview.preview.initial_weight.existing}<label class="row spread">Заменить имеющееся измерение ({round($preview.preview.initial_weight.existing.value)} кг)<input type="checkbox" bind:checked={$replaceWeight}/></label>{/if}{/if}
    {#if !$boot.profile || $boot.profile_review_required}<ApplicabilityNotice/><p>Продолжая, вы подтверждаете, что ознакомились с ограничениями применения Nutrium.</p>{/if}{#if Object.keys($boot.legal_links).length}<div class="panel stack">{#each Object.entries($boot.legal_links) as [label,url]}<a href={url} target="_blank" rel="noreferrer">{label}</a>{/each}<label class="row spread">Я ознакомился(-ась) с документами<input type="checkbox" bind:checked={$setupLegal}/></label></div>{/if}
    <button class="primary" disabled={$busy||!!$boot.legal_version&&!$setupLegal||!$preview||(!$preview.preview?.target&&!!Object.keys($preview.preview?.removed_pins||{}).length)} on:click={()=>perform(()=>finishProfile(!!$preview?.preview?.target))}>{$editProfile&&!$ageSetup?($preview?.preview?.target?'Применить':'Сохранить профиль') :'Начать вести дневник'}</button>
    {#if $boot.profile && !$ageSetup && $preview?.preview?.target && !$preview.preview.unchanged && !Object.keys($preview.preview.removed_pins||{}).length}<button disabled={$busy} on:click={()=>perform(()=>finishProfile(false))}>Сохранить профиль без новой цели</button>{/if}

  {:else}<ProfileQuestions bind:profile={$profile} step={$step} editing={$editProfile} focused={$editProfile&&!$ageSetup&&!$reviewEdit&&$screen==='profile'}/><button class="primary" disabled={$busy||($step===0&&!$profile.goal)} on:click={()=>perform(saveStep)}>{$reviewEdit||$editProfile&&!$ageSetup?'Готово':'Далее'}</button>{/if}
  </div>
 {:else if $displayScreen==='diary'&&$currentDay}
  <div class="row date-nav">
    <div class="row date-navigation grow">
      <button class="icon-control" data-nutrium-action="diary.previous" data-nutrium-focus="diary.previous" aria-label="Предыдущий день" on:click={()=>chooseDay($currentDay!.previous.id)}><Icon name="back" size={19}/></button>
      <div data-nutrium-gesture-exclude class="date-picker grow">
        <span><Icon name="calendar" size={17}/>{dateLabel($currentDay.date,$boot.diary?.date||$currentDay.date)}</span>
        <input aria-label="Дата дневника" type="date" bind:value={$dateValue} on:change={()=>chooseDay($dateValue)}/>
      </div>
      {#if $currentDay.id!==$currentDay.today&&$currentDay.previous.id!==$currentDay.today&&$currentDay.next?.id!==$currentDay.today}
        <button class="icon-control jump-today" aria-label="Вернуться к сегодняшнему дню" on:click={()=>chooseDay($currentDay!.today)}><Icon name="today"/></button>
      {/if}
      <button class="icon-control" data-nutrium-action="diary.next" data-nutrium-focus="diary.next" aria-label="Следующий день" disabled={!$currentDay.next} on:click={()=>chooseDay($currentDay!.next!.id)}><Icon name="next" size={19}/></button>
    </div>
  </div>

  {#if $recoveryLocal||$recoveryGroups.length}<div class="panel stack"><div class="row spread"><h2>Незавершённая запись</h2><button class="quiet" aria-label="Удалить черновик" on:click={askDiscardRecovery}>×</button></div><small>{$recoveryGroups.map(groupName).join(', ')||$recoveryLocal?.text||'Незаписанная еда'}</small><button class="primary" on:click={()=>perform(resumeFoodRecovery)}>Продолжить запись</button></div>{/if}
  {#if $boot.has_food===false&&!$currentDay.entries.some(e=>e.kind==='food')&&!$recoveryLocal&&!$recoveryGroups.length}<p class="muted first-food-hint">Нажмите +, чтобы записать первое блюдо.</p>{/if}

  {#if $boot.age_review||$boot.height_check||$surveyOffer}<div class="stack diary-actions">
  {#if $boot.age_review}<div class="panel stack"><p>Нужно пересмотреть настройки расчёта с учётом возраста.</p><button on:click={()=>perform(ageReview)}>Пересмотреть</button></div>{/if}
  {#if $boot.height_check}<div class="panel stack"><p>Ваш рост изменился? Последнее значение: {round($boot.height_check.height)} см.</p><button on:click={()=>{openProfile();editField(10);}}>Изменить</button><button on:click={()=>answerHeightReview('unchanged')}>Не изменился</button><button on:click={()=>answerHeightReview('skip')}>Пропустить</button></div>{/if}

  {#if $surveyOffer}<SurveyBanner {runtime}/>{/if}
</div>{/if}

  <div class="diary-summary">
    {#if $currentDay.total}
      {@const {total, target}=$currentDay}
      {@const delta=target?target.kcal-total.kcal:0}
      {@const percent=target?.kcal?total.kcal/target.kcal*100:0}
      <section class="nutrition-summary" aria-label="Итоги питания">
        <div class="energy-overview">
          <div class="energy-content">
            <h2>Калории</h2>
            <div class="metric calorie-value">{nutritionDisplay(total.kcal)}</div>
            <small>{target?'из '+nutritionDisplay(target.kcal)+' ккал':'ккал'}</small>
          </div>
          {#if target}
            <div class="energy-status" class:over-goal={delta<0}>
              <div class="energy-dial" aria-hidden="true">
                <svg viewBox="0 0 80 80" class="energy-ring">
                  <circle class="energy-ticks" cx="40" cy="40" r="38" pathLength="100"/>
                  <circle class="energy-track" cx="40" cy="40" r="31"/>
                  <circle class="energy-fill" cx="40" cy="40" r="31" pathLength="100" stroke-dasharray="100" class:empty={percent<=0} style:stroke-dashoffset={100-Math.max(0,Math.min(100,percent))}/>
                </svg>
                <span>{percent>=1000?'≥1000':Math.round(percent)}<small>%</small></span>
              </div>
              <div class="energy-balance"><small>{delta>=0?'Осталось':'Сверх цели'}</small><strong>{nutritionDisplay(Math.abs(delta))} ккал</strong></div>
            </div>
          {/if}
        </div>
        <div class="macro-summary">
          {#each metrics.slice(1) as [key,label,unit]}
            <div class="summary-metric" data-metric={key}>
              <small class="macro-label">{label}</small>
              <div class="macro-value"><strong>{nutritionDisplay(total[key])}</strong> <small>{target?'из '+nutritionDisplay(target[key])+' '+unit:unit}</small></div>
              {#if target}<div class="progress" aria-hidden="true"><span style:width={Math.max(0,Math.min(100,total[key]/target[key]*100))+'%'}></span></div>{/if}
            </div>
          {/each}
        </div>
      </section>
    {:else}<p class="notice">Без расчёта КБЖУ</p>{/if}
    {#if $boot.can_weigh}
      {@const measurement=$currentDay.entries.find(e=>e.kind==='weight')}
      <button class="weight-summary" aria-label={measurement?'Изменить вес':'Записать вес'} data-nutrium-focus="diary.weight" on:click={openWeight}>
        <span class="tile-icon"><Icon name="weight" size={20}/></span>
        <strong class="grow">Вес</strong>
        {#if measurement}<strong class="metric">{round(measurement.data.value)} <small>кг</small></strong>{:else}<span class="weight-empty">Записать</span>{/if}
        <Icon name={measurement?'edit':'plus'} size={17}/>
      </button>
    {/if}
  </div>
  <DiaryCompleteness {runtime} day={$currentDay} bootstrap={$boot}/>
  {@const foods=$currentDay.entries.filter(e=>e.kind==='food').slice().reverse()}
  {#snippet foodEntry(e:Entry)}
    <button class="entry full" disabled={$busy} on:click={()=>perform(()=>openEntry(e))}>
      <span class="entry-name">{e.data.name}</span>
      <small class="entry-amount">{round(e.data.amount)} {units[e.data.unit]}{$mealPlan?.enabled&&e.meal_period?.id==='snack'&&e.meal_period.time?' · '+e.meal_period.time:''}</small>

        <strong class="entry-energy">{round(e.data.actual?.kcal)} <small>ккал</small></strong>
        <small class="entry-nutrition">Б {round(e.data.actual?.protein)} · Ж {round(e.data.actual?.fat)} · У {round(e.data.actual?.carbs)} г</small>

      <span class="row-chevron"><Icon name="next" size={14}/></span>
    </button>
  {/snippet}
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
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>
          </button>
        </div>
        {#if matching.length}<div class="food-entries" id={'diary-meal-'+period.id} use:disclosureMotion={expanded}>
          {#each matching as e (e.id)}{@render foodEntry(e)}{/each}
        </div>{/if}
      </section>
    {/each}
    {@const unassigned=foods.filter(e=>!$mealPlan?.periods.some(p=>p.id===e.meal_period?.id))}
    {#if unassigned.length}<section class="meal-diary-section"><h2>Без приёма пищи</h2><div class="food-entries">{#each unassigned as e (e.id)}{@render foodEntry(e)}{/each}</div></section>{/if}
  {:else}
    <section class="diary-log">
      <h2>Записи</h2>
      {#if foods.length}
        <div class="food-entries">{#each foods as e (e.id)}{@render foodEntry(e)}{/each}</div>
      {:else}
        <div class="diary-empty">
          <span class="tile-icon"><Icon name="meal" size={24}/></span>
          <p>{$currentDay.id===$currentDay.today?'Записей пока нет':'Записей за '+dateLabel($currentDay.date,$boot.diary?.date||$currentDay.date).toLocaleLowerCase('ru-RU')+' нет'}</p>
        </div>
      {/if}
    </section>
  {/if}
 {:else if $screen==='capture'&&$templateMode}
  <div class="panel stack" bind:this={$capturePanel}>{@render captureContent()}</div>
 {:else if $screen==='portion'&&$portionDraft}
  <form class="stack" on:submit|preventDefault={()=>perform(logMeal)}>{#if $portionDraft.day!==$currentDay?.today}<small>Дата записи: {fullDate($currentDay?.date)}</small>{/if}
    <div class="panel review-card portion-card">
      <h2>{$portionDraft.meal.food.name}</h2>
      <label class="quantity-row">
        <span>Количество</span>
        <span class="portion-amount">
          <input data-nutrium-action="portion.amount" aria-label="Количество" inputmode="decimal" autocomplete="off" disabled={$busy} bind:value={$portionAmount} style:width={Math.max(3,Math.min(9,$portionAmount.length+0.5))+'ch'} on:focus={e=>e.currentTarget.select()}/>
          <span>{units[$portionDraft.meal.food.unit]}</span>
        </span>
      </label>
      <div class="nutrition-grid">{#each metrics as [key,label,unit]}<div data-metric={key}><small>{key==='kcal'?'Калории':label}</small><strong>{$portionFood?foodTotal($portionFood,key):'—'} <small>{unit}</small></strong></div>{/each}</div>
    </div>
    <button class="primary" data-nutrium-action="portion.confirm" type="submit" disabled={$busy||!$portionFood}>Записать</button>
  </form>
 {:else if $screen==='review'}
  {#if $valueEditor&&$items[$valueIndex]}
    <div class="panel stack"><h2>Редактировать</h2>{#if $activeDraft?.question}<p class="food-warning">{$activeDraft.question}</p>{/if}{#each $activeDraft?.uncertainty||[] as note}<p class="food-warning">⚠ {note}</p>{/each}{#if $manual&&!$activeDraft&&!$viewedEntry&&!$editingMeal}<ManualFoodFields food={$items[$valueIndex]} changed={f=>replaceItem($valueIndex,f)}/>{:else}<FoodFields food={$items[$valueIndex]} changed={f=>replaceItem($valueIndex,f)} estimatedFields={($activeDraft?.pending?.estimated_fields||$activeDraft?.label_source?.estimated_fields||[]) as string[]}/>{/if}<button class="primary" disabled={$busy} on:click={()=>perform(acceptValue)}>Готово</button>
      {#if !$viewedEntry && $reviewGroups.length > 1 && $activeDraft && ($activeDraft.pending || $activeDraft.question || $activeDraft.manual_input)}
        {@const group = $activeDraft}
        <button disabled={$busy || $recording || $transcribing} on:click={() => perform(() => excludeGroup(group))}>Пропустить это блюдо</button>
      {/if}</div>
  {:else if $reviewLoading||$activeDraft?.processing}
    <div class="panel center"><div class="spinner"></div><h2><RecognitionStatus correction={!!$submittedSource?.correction}/></h2><button on:click={askCancel}>Отменить</button></div>
  {:else}
    <div class="stack">
      {#snippet foodCard(item:Food,index:number,group:Draft|null)}
        {@const key=reviewAmountKey(group,index)}
        {@const raw=$reviewAmounts[key]??String(item.amount).replace('.',',')}
        {@const shown=displayReviewFood(item,group,index,$reviewAmounts)}
        <SwipeCard removable={!$viewedEntry&&($reviewGroups.length>1||$items.length>1)&&!$busy&&!$recording&&!$transcribing} remove={()=>perform(()=>excludeValue(group,index))}>
          <div class="panel review-card">
            <div class="row spread food-card-heading"><h2>{item.name||'Блюдо'}</h2>
              {#if !$viewedEntry&&($reviewGroups.length>1||$items.length>1)}<button class="quiet remove-food" aria-label={'Исключить '+(item.name||'блюдо')} disabled={$busy||$recording||$transcribing} on:click={()=>perform(()=>excludeValue(group,index))}>×</button>{/if}
            </div>
            <label class="quantity-row"><span>Количество</span><span class="portion-amount"><input aria-label={'Количество: '+item.name} aria-invalid={!Number.isFinite(shown.amount)||undefined} inputmode="decimal" value={raw} disabled={$busy||$recording||$transcribing} style:width={Math.max(3,Math.min(8,raw.length+1))+'ch'} on:focus={e=>e.currentTarget.select()} on:input={e=>$reviewAmounts={...$reviewAmounts,[key]:e.currentTarget.value}}/><span>{units[item.unit]}</span></span></label>
            <div class="nutrition-grid">{#each metrics as [key,label,unit]}<div data-metric={key}><small>{key==='kcal'?'Калории':label}</small><strong>{foodTotal(shown,key)} <small>{unit}</small></strong></div>{/each}</div>
            {#each group?.uncertainty||[] as note}<p class="food-warning"><span aria-hidden="true">⚠</span> {note}</p>{/each}
            <button class="quiet row spread full edit-values" disabled={$busy||$recording||$transcribing} on:click={()=>perform(()=>editValue(group,index))}><span>Редактировать</span><span aria-hidden="true">›</span></button>
          </div>
        </SwipeCard>
      {/snippet}
      {#if $reviewGroups.length}
        {#each $reviewGroups as group (group.id)}
          {@const active=group.id===$activeDraft?.id}
          {@const values=active?$items:editableItems(group)}
          {#each values as item,i}{@render foodCard(item,i,group)}{/each}
          {#if !values.length&&(!group.error||group.question||group.pending)}
            <div class="panel stack"><h2>{groupName(group)}</h2>{#if group.question}<p class="food-warning">⚠ {group.question}</p>{/if}<button on:click={()=>perform(()=>editMissing(group))}>Редактировать <span aria-hidden="true">›</span></button>
              {#if !$viewedEntry && $reviewGroups.length > 1}
                <button disabled={$busy || $recording || $transcribing} on:click={() => perform(() => excludeGroup(group))}>Пропустить это блюдо</button>
              {/if}</div>
          {/if}
          {#if group.error}<p class="food-warning">{group.error}</p>{#if group.retry_available&&!group.error.includes('Сфотографируйте этикетку с пищевой ценностью.')&&!group.error.includes('Разделите фото или список')}<button disabled={$busy||$recording||$transcribing} on:click={()=>perform(()=>retryRecognition(group))}>Повторить распознавание</button>{/if}{#if !$viewedEntry && $reviewGroups.length > 1 && !values.length && !group.question && !group.pending && group.candidate_hint}<button disabled={$busy||$recording||$transcribing} on:click={()=>perform(()=>excludeGroup(group))}>Пропустить это блюдо</button>{/if}{#if $submittedSource?.id===group.id&&!$submittedSource.correction}<button on:click={restoreFailedCapture}>Изменить описание и фото</button>{/if}{/if}
          {#each group.issues||[] as issue}<p class="notice">{issue}</p>{/each}
          {#if group.ambiguous_days?.length}<div class="stack"><small>Выберите день записи</small>{#each group.ambiguous_days as d}<button on:click={()=>perform(()=>changeReviewDay(group,d.id))}>{fullDate(d.date)} · {new Date(d.start).toLocaleTimeString('ru-RU',{hour:'2-digit',minute:'2-digit'})}</button>{/each}</div>{:else if group.ambiguous?.length||!group.day}<label>Дата записи<input type="date" on:change={e=>perform(()=>changeReviewDay(group,e.currentTarget.value))}/></label>{:else if group.day!==$currentDay?.today}<small>День записи: {fullDate(group.day_info?.date)}</small>{/if}
        {/each}
      {:else}
        {#each $items as item,i}{@render foodCard(item,i,null)}{/each}
      {/if}
      {#if ($activeDraft||$viewedEntry||$templateMode||$manual)&&$boot.recognition}<Composer bind:this={$voiceControl} bind:text={$correction} bind:recording={$recording} bind:transcribing={$transcribing} disabled={$busy} voice={$boot.voice} label="Уточнение" placeholder="Уточните состав или добавьте ещё блюдо" submit={()=>perform(()=>recognize(true))} reportError={reportError}/>{/if}
      {#if $templateMode&&$reviewGroups.length>1&&$reviewGroups.every(g=>g.day===$reviewGroups[0].day&&readyGroup(g))}<button class="quiet" disabled={$busy||$recording||$transcribing} on:click={askCombineReview}>Объединить в одно блюдо</button>{/if}
      {#if !$templateMode&&!$reviewGroups.length&&$captureDay&&$captureDay!==$currentDay?.today}<small>Дата записи: {fullDate($currentDay?.date)}</small>{/if}
      {#if !$templateMode}{@render chooseMeal()}{/if}
      {#if !$templateMode&&!$viewedEntry&&$reviewFoods.length>1&&validItems($reviewFoods)}<div class="panel"><h3>Всего за {$reviewFoods.length} {$reviewFoods.length>=5?'блюд':'блюда'}</h3><div class="nutrition-grid">{#each metrics as [key,label,unit]}<div data-metric={key}><small>{label}</small><strong>{nutritionDisplay($reviewTotals[key])} <small>{unit}</small></strong></div>{/each}</div></div>{/if}
      {#if $editingMeal?Object.keys($reviewAmounts).length||entryChanged($items,$originalFood)||$items.length!==1||$reviewGroups.length>1:!$viewedEntry||$activeDraft?.kind==='edit'||$mealChanged||Object.keys($reviewAmounts).length||entryChanged($items,$originalFood)}<button class="primary" disabled={$busy||$recording||$transcribing||$invalidAmounts||(!$items.length&&!$readyCount)} on:click={()=>perform(()=>confirmFood())}>{$templateMode?'Сохранить блюдо':$viewedEntry?'Сохранить':$reviewFoods.length>1?'Записать всё':'Записать'}</button>{/if}
      {#if !$viewedEntry&&!$templateMode}<button disabled={$busy||$recording||$transcribing} on:click={askCancel}>Отменить</button>{/if}
      {#if $editingMeal}
        <button class="danger" disabled={$busy||$recording||$transcribing} on:click={askDeleteSavedMeal}>Удалить блюдо</button>
      {/if}
      {#if $viewedEntry}<button disabled={$busy||$recording||$transcribing} on:click={()=>perform(saveEditedMeal)}>Добавить в сохранённые блюда</button><button class="danger" disabled={$busy||$recording||$transcribing} on:click={askDeleteEntry}>Удалить запись</button>{/if}
    </div>
  {/if}
 {:else if $screen==='meal'}
  {#if !$mealEditor&&$mealDay&&$mealDay!==$currentDay?.today}<p class="notice">Запись за {fullDate($currentDay?.date)}</p>{/if}
  <div class="stack">{#if $meals.length>=7}<input aria-label="Поиск блюда" placeholder="Поиск" bind:value={$search}/>{/if}{#each $meals.filter(m=>m.food.name.toLowerCase().includes($search.trim().toLowerCase())) as meal (meal.id)}{@render savedMealRow(meal)}{:else}<p class="muted">{$meals.length?'По вашему запросу ничего не найдено.':'Нет сохранённых блюд.'}</p>{/each}</div>
 {:else if $displayScreen==='stats'}
  {#if $historyLoading}<div class="spinner" aria-label="Загрузка статистики"></div>{:else}{#if $boot.weight_recording}<HistoryChart points={$recentHistory} metric="weight"/>{:else}<div class="panel"><h2>Вес</h2><p class="muted">Запись веса отключена.</p><button class="full" on:click={()=>{openSettings();void tick().then(()=>document.getElementById("weight-recording-settings")?.scrollIntoView({block:"center"}));}}>Включить запись веса</button></div>{/if}<HistoryChart points={$recentHistory} metric="kcal"/>{/if}{#if $boot.personal_available}<button class="full" disabled={$busy} on:click={()=>perform(()=>openReport())}>Отчёты</button>{/if}
 {:else if $displayScreen==='settings'}
  {#if !$settingsPage}
    <div class="settings-root">
      <SettingsGroup title="Персонализация">
        <SettingsRow label="Профиль" icon="user" action={openProfile}/>
        {#if $boot.personal_available}<SettingsRow label="Цели питания" icon="target" detail={goals.find(([key])=>key===$boot?.profile?.goal)?.[1]||''} disabled={$busy} action={()=>perform(openTarget)}/>{/if}
      </SettingsGroup>
      <SettingsGroup title="Дневник">
        <SettingsRow label="Приёмы пищи" icon="meal" detail={$mealPlan?.enabled?'По приёмам пищи':'Одним списком'} action={()=>openSettingsPage('meals')}/>
        <SettingsRow label="Сохранённые блюда" icon="saved" disabled={$busy} action={()=>perform(openMeals)}/>
        <SettingsRow label="Начало дня" icon="clock" value={$boundary} action={()=>openSettingsPage('clock')}/>
      </SettingsGroup>
      <div id="weight-recording-settings"><SettingsGroup title="Вес и уведомления">
        <SettingsSwitch label="Запись веса" icon="weight" checked={$boot.weight_recording} disabled={$busy} change={changeWeightRecording}/>
        <SettingsRow label="Уведомления" icon="bell" detail={!$boot.weight_recording?'Приостановлены':$weightEnabled&&$boot.can_weigh?'Взвешивание в '+$weightTime:''} action={()=>{loadSettings();openSettingsPage('notifications');}}/>
      </SettingsGroup></div>
      {#if $boot.personal_available}<SettingsGroup title="Статистика"><SettingsRow label="Отчёты" icon="report" disabled={$busy} action={()=>perform(()=>openReport())}/></SettingsGroup>{/if}
      <SettingsGroup title="Оформление"><AppearanceChoices {runtime}/></SettingsGroup>
      <SettingsGroup title="Приложение">
        <SettingsRow label="Лимиты" icon="limits" value={$boot.quota.remaining+' из '+$boot.quota.limit} disabled={$busy} action={openAccess}/>
        <SettingsRow label="Данные и конфиденциальность" icon="privacy" action={()=>navigate('privacy')}/>
        <SettingsRow label="Подробнее о Nutrium" icon="about" action={()=>navigate('about')}/>
      </SettingsGroup>
      {#if $boot.admin}<SettingsGroup title="Тестирование"><SettingsRow label="Админ-панель" disabled={$busy} action={()=>perform(openAdmin)}/></SettingsGroup>{/if}
      <VersionFooter/>
    </div>
  {:else if $settingsPage==='notifications'}
    {#if $boot.can_weigh}
      <SettingsGroup title="Взвешивание">
        <SettingsSwitch label="Напоминание о взвешивании" checked={$weightEnabled} disabled={$busy} change={enabled=>changeNotification('weight',{enabled})}/>
        {#if $weightEnabled}
          <label class="settings-row"><span class="settings-label">Время</span><input aria-label="Время" class="time-control" type="time" disabled={$busy} value={$weightTime} on:change={e=>{if(!changeNotificationTime('weight',e.currentTarget.value))e.currentTarget.value=$weightTime;}}/></label>
          <div class="settings-days"><span class="settings-label">Дни недели</span><div class="settings-weekdays" role="group" aria-label="Дни напоминаний">{#each ['Пн','Вт','Ср','Чт','Пт','Сб','Вс'] as day,i}<button type="button" class:selected={$weightDays.includes(i)} aria-pressed={$weightDays.includes(i)} disabled={$busy||$weightDays.includes(i)&&$weightDays.length===1} on:click={()=>changeWeightDay(i)}>{day}</button>{/each}</div></div>
        {/if}
        {#if $boot.personal_available}<SettingsSwitch label="Напоминание после трёх дней без записи веса" checked={$weightGap} disabled={$busy} change={changeWeightGap}/>{/if}
      </SettingsGroup>
    {/if}
    {#if $boot.personal_available&&$boot.weight_recording}
      <SettingsGroup title="Отчёты">
        <label class="settings-row"><span class="settings-label">Периодичность</span><select aria-label="Периодичность отчётов" disabled={$busy} value={$reportPeriod} on:change={e=>{const period=Number(e.currentTarget.value);e.currentTarget.value=String($reportPeriod);changeNotification('report',{period});}}><option value={0}>Не отправлять</option><option value={7}>Раз в неделю</option><option value={14}>Раз в две недели</option></select></label>
        {#if $reportPeriod}
          <label class="settings-row"><span class="settings-label">День недели</span><select disabled={$busy} aria-label="День отчёта" value={$reportWeekday} on:change={e=>{const weekday=Number(e.currentTarget.value);e.currentTarget.value=String($reportWeekday);changeNotification('report',{weekday});}}>{#each ['Понедельник','Вторник','Среда','Четверг','Пятница','Суббота','Воскресенье'] as d,i}<option value={i}>{d}</option>{/each}</select></label>
          <label class="settings-row"><span class="settings-label">Время</span><input class="time-control" disabled={$busy} type="time" aria-label="Время отчёта" value={$reportTime} on:change={e=>{if(!changeNotificationTime('report',e.currentTarget.value))e.currentTarget.value=$reportTime;}}/></label>
        {/if}
      </SettingsGroup>
    {/if}
    {#if !$boot.weight_recording}<div class="panel stack"><h2>Запись веса отключена</h2><p class="settings-note">Напоминания о взвешивании и отправка отчётов приостановлены.</p><button disabled={$busy} on:click={()=>changeWeightRecording(true)}>Включить запись веса</button></div>
    {/if}
  {:else if $settingsPage==='clock'}
    {#key $boundaryRevision}<DayBoundary minute={$boot.profile?.boundary_minute??240} activeMinute={$boot.clock?.minute??240} nextBoundary={$boot.clock?.next_boundary} zone={$boot.clock?.zone||$zone} disabled={$busy} change={changeBoundary}/>{/key}
  {:else if $settingsPage==='meals'}
    {#if $mealPlan}<MealPlanSettings bind:this={$mealSettings} bind:pageTitle={$mealSettingsTitle} bind:dirty={$mealSettingsDirty} initial={$mealPlan} defaults={$boot.meal_plan_defaults||$mealPlan} boundary={$currentDay?.boundary_minute??240} busy={$busy} target={$boot.diary?.target?.kcal??null} showDistribution={$boot.personal_available} confirm={askSettingsConfirm} saveLayout={saveMealLayout} save={saveMealSettings}/>{/if}
  {:else if $settingsPage==='access'}
    <div class="panel stack"><p>{$boot.pilot?'Бесплатный доступ на время тестирования.':$boot.access==='expired'?'Доступ истёк.':'Доступ активен.'}</p><div class="row spread"><strong>Доступно распознаваний</strong><small>За {$boot.quota.hours} часов</small></div><div class="row quota-row"><div class="big metric">{$boot.quota.remaining}<small>/{$boot.quota.limit}</small></div><div class="progress grow"><span style:width={($boot.quota.limit?Math.min(100,$boot.quota.remaining/$boot.quota.limit*100):0)+'%'}></span></div></div><small>Одно распознавание включает последующие уточнения той же записи. Запись сохранённых и последних блюд, ручной ввод и редактирование не расходуют лимит.</small>{#if $boot.quota.next&&$boot.quota.remaining<$boot.quota.limit}<small>Следующее распознавание станет доступно: {new Date($boot.quota.next).toLocaleString('ru-RU',{day:'2-digit',month:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit',timeZone:$boot.clock?.zone})}</small>{/if}</div>
  {:else if $settingsPage==='admin'}
    <AdminPanel/>

  {/if}
 {:else if $screen==='target'&&$energy}
    <SettingsGroup>
      <SettingsRow label="Цель по весу" detail={profileRows($boot.profile||{}).find(row=>row.step===0)?.value||'Не указана'} action={()=>openGoalField(0)}/>
      {#if $boot.profile?.goal!=='maintain'&&!$boot.profile?.goal_months}<SettingsRow label="Темп изменения веса" value={$boot.profile?.pace?round(Math.abs($boot.profile.pace))+' кг/нед.':'Автоматически'} action={()=>openGoalField(13)}/>{/if}
      <div class="settings-row"><span class="settings-label expenditure-label">Расход энергии <button data-nutrium-info class="info-button" aria-label="Что такое оценка расхода" aria-expanded={$expenditureHelp} on:click={()=>$expenditureHelp=!$expenditureHelp}>i</button>{#if $expenditureHelp}<span class="expenditure-tip" role="note">Оценочное количество калорий, необходимое для поддержания вашего веса. Уточняется на основе записей о питании и динамики веса</span>{/if}</span><strong>{$energy.estimate!=null||$energy.initial!=null?nutritionDisplay($energy.estimate??$energy.initial)+' ккал':'—'}</strong></div>
    </SettingsGroup>
    <SettingsGroup title="Дневные цели">
      {#each metrics as [key,label,unit]}
        <SettingsRow label={label} detail={$pins[key]?'Вручную':'Автоматически'} value={$pins[key]?nutritionDisplay(Number($pins[key]))+' '+unit:$pinsDirty?'После расчёта':$energy.target?.[key]!=null?nutritionDisplay($energy.target[key])+' '+unit:'—'} action={()=>openTargetEditor(key)} disabled={$busy}/>
      {/each}
    </SettingsGroup>
    <p class="settings-note">Перед применением Nutrium покажет рассчитанные цели. Автоматические значения могут измениться при пересчёте.</p>
    <button class="primary full" disabled={$busy} on:click={()=>perform(targetPreview)}>Рассчитать</button>
 {:else if $screen==='report'}
   {#if $report}
     <ReportDetail report={$report}/>
   {:else}
   {#if $reportStatus==='available'}<div class="panel stack"><h2>Новый отчёт</h2><small>{$reportPreview?reportRange($reportPreview):'За последние 7 завершённых дней'}</small><button class="primary full" disabled={$busy} on:click={()=>perform(createReport)}>Сформировать отчёт за 7 дней</button></div>
   {:else if $reportStatus==='disabled'}<p class="muted">Формирование новых отчётов сейчас недоступно. Проверьте запись веса и настройки профиля.</p>{:else if $reportStatus==='duplicate'}<p class="notice" role="status">За эту дату уже сформирован отчёт.</p>
   {:else if $reportStatus==='insufficient'&&!$reports.length&&!$report}<div class="report-empty"><p><strong>Данных пока недостаточно</strong><br/>Записывайте питание и измерения веса. Когда появятся данные за завершённые дни, здесь будет доступен отчёт.</p></div>{:else if $reportStatus==='insufficient'}<p class="muted">Данных за текущий период пока недостаточно для нового отчёта.</p>{/if}
   {#if $reports.length}<div class="panel report-list"><h2>История</h2><div class="stack">{#each $reports as r}<button disabled={$busy||$report?.id===r.id} on:click={()=>perform(()=>showReport(r.id))}><span>{reportRange(r)}<small style="display:block">{r.period===14?'За две недели':r.period===7?'За неделю':'За период'} · {r.source==='automatic'?'Автоматический':'Создан вручную'}</small></span><span aria-hidden="true">›</span></button>{/each}</div></div>{:else if $reportStatus!=='insufficient'}<p class="muted">Нет сохранённых отчётов.</p>{/if}{/if}
 {:else if $screen==='about'}<About personal={$boot.personal_available} weight={$boot.weight_recording}/>
 {:else if $screen==='privacy'}
    {#if $boot.access==='blocked'}<p>Доступ к тестированию закрыт. Вы можете скачать свои данные или удалить аккаунт.</p>{:else if $boot.access==='expired'}<p>Доступ истёк. Вы можете скачать свои данные или удалить аккаунт.</p>{/if}
    <SettingsGroup title="Мои данные">
      <SettingsRow label="Скачать свои данные" indicator="download" disabled={$busy} action={()=>perform(exportData)}/>
      {#each Object.entries($boot.legal_links) as [label,url]}<a class="settings-row" href={url} target="_blank" rel="noreferrer">{label}<span aria-hidden="true">↗</span></a>{:else}<div class="settings-row"><small>Документы готовятся.</small></div>{/each}
    </SettingsGroup>
    <p class="settings-note">Для распознавания нужные фрагменты текста, фото и голосовые сообщения передаются поставщикам моделей. У Telegram и поставщиков могут действовать собственные сроки хранения.</p>
    <SettingsGroup title="Управление аккаунтом">
      {#if $boot.profile&&!$boot.profile_review_required&&!privacyOnly($boot.access)}<SettingsRow label="Очистить дневник" indicator="none" danger={true} action={askClearDiary}/>{/if}
      <SettingsRow label="Удалить аккаунт" indicator="none" danger={true} action={askDeleteAccount}/>
    </SettingsGroup>
 {:else if $screen==='survey'}<WeeklySurvey {runtime}/>
 {/if}
</main>
{#if $rootNav&&$boot?.profile&&!privacyOnly($boot.access)&&!$destinationLoading}
  <nav inert={$hasDialog||$screen==='capture'&&!$templateMode} class="nav" aria-label="Основная навигация">
    <button class:active={$displayScreen==='diary'} aria-current={$displayScreen==='diary'?'page':undefined} on:click={openDiary}><span class="nav-symbol"><Icon name="diary" size={21}/></span><span>Дневник</span></button>
    <button class="plus" data-nutrium-action="capture.open" data-nutrium-focus="capture.open" aria-label="Записать еду" on:click={()=>openCapture()}><Icon name="plus" size={26}/></button>
    <button class:active={$displayScreen==='stats'} aria-current={$displayScreen==='stats'?'page':undefined} on:click={()=>perform(()=>openStats())}><span class="nav-symbol"><Icon name="stats" size={21}/></span><span>Статистика</span></button>
  </nav>
{/if}
{#if $boot&&$screen==='capture'&&!$templateMode}
<div class="capture-overlay" use:lockCaptureScroll>
    <button data-nutrium-capture-backdrop type="button" tabindex="-1" class="capture-backdrop" aria-label="Закрыть запись еды" on:pointerdown={()=>$backdropPressed=true} on:pointercancel={()=>$backdropPressed=false} on:click={e=>{const intended=$backdropPressed||e.detail===0;$backdropPressed=false;if(intended)onBack();}}></button>
    <div data-nutrium-surface="capture" class="capture-panel stack" bind:this={$capturePanel} use:dismissCaptureGesture use:captureResize={String(!!$activeDraft?.processing)+":"+String($connectionWaiting)} style:bottom={$keyboardInset?$keyboardInset+"px":undefined} use:sheetFocus={{back:onBack, fallback:"capture.open"}} role="dialog" aria-modal="true" aria-label="Запись еды">
        <header class="capture-header">
          {@render sheetGrip()}
          <div class="row spread sheet-title"><h2>Запись еды</h2><button class="quiet" aria-label="Закрыть" disabled={$busy} on:click={onBack}><Icon name="close" size={19}/></button></div>
        </header>
        {#if $connectionWaiting}<div class="notice stack"><span role="status">Ожидаем восстановления связи. Действие продолжится автоматически.</span>{#if $recognitionWaiting}<button on:click={stopRecognitionWaiting}>Остановить ожидание</button>{/if}</div>{/if}
        {@render captureContent()}
    </div>
</div>
{/if}
{#if $recognitionInterrupted}
<div class="overlay" transition:dialogFade><div data-nutrium-surface="sheet" class="sheet stack" use:sheetFocus={onBack} role="dialog" aria-modal="true" aria-label="Ожидание остановлено"><h2>Ожидание остановлено</h2><p>Введённые данные сохранены. Если запрос уже принят сервером, распознавание могло продолжиться.</p>{#if $failure}<p class="error" role="alert">{$failure}</p>{/if}{#if $busy}<p role="status">Проверяем состояние записи…</p>{/if}{#if $pausedRecognition}<button class="primary" disabled={$busy} on:click={()=>perform($pausedRecognition!)}>Продолжить распознавание</button>{/if}<button disabled={$busy} on:click={()=>perform(discardPausedRecognition)}>Отменить запись</button><small>Для подтверждения отмены на сервере необходимо соединение.</small></div></div>
{/if}
{#if $boot&&$boot.access!=='blocked'&&!$feedback&&($screen==='capture'&&!$templateMode||$hasDialog)}<div data-nutrium-gesture-exclude class="feedback-fab"><button use:movableFeedback aria-label="Обратная связь" on:click={showFeedback}><Icon name="feedback" size={20}/></button>{#if $screen==='welcome'&&$pilotIntro}<span class="feedback-hint">Оставить отзыв можно здесь <span aria-hidden="true">↑</span></span>{/if}</div>{/if}
{#if $showUpdate}<div class="overlay update-overlay" transition:dialogFade><div data-nutrium-surface="sheet" class="sheet stack" use:sheetFocus={onBack} role="dialog" aria-modal="true" aria-label="Что нового в Nutrium"><h2>Что нового в Nutrium</h2><p>Обновили приложение по вашим отзывам.</p><ul class="update-changes"><li>В дневнике можно записывать блюда на будущие дни.</li><li>В окне записи еды появились последние блюда для быстрого повторения.</li><li>Удобнее выбирать даты на графиках веса и питания: касанием или удержанием пальца.</li><li>Улучшили распознавание порций, этикеток и штрихкодов, а также уточнение нескольких блюд. При временной ошибке распознавание повторяется автоматически.</li><li>Добавили выбор камеры или галереи, экран загрузки и понятные уведомления.</li></ul><ApplicabilityNotice/><button class="primary" disabled={$busy} on:click={()=>perform(dismissUpdate)}>Понятно</button></div></div>{/if}
{#if $boot&&$weightDialog}<div class="overlay weight-overlay"><button class="weight-backdrop" tabindex="-1" aria-label="Закрыть окно веса" disabled={$busy} on:click={onBack}></button><div data-nutrium-surface="sheet" class="sheet stack" use:dismissCaptureGesture={'weight'} use:sheetFocus={onBack} role="dialog" aria-modal="true" aria-label="Запись веса">{@render sheetGrip()}<h2>Вес</h2>{#if $currentDay?.id!==$currentDay?.today}<small>Дата записи: {fullDate($currentDay?.date)}</small>{/if}<input aria-label="Вес, кг" inputmode="decimal" placeholder="Вес, кг" bind:value={$entryWeight}/><button class="primary" disabled={!$entryWeight||$busy} on:click={submitWeight}>Записать</button><button on:click={onBack}>Отменить</button></div></div>{/if}
{#if $boot&&$entry}<div class="overlay weight-overlay"><button class="weight-backdrop" tabindex="-1" aria-label="Закрыть окно веса" disabled={$busy} on:click={onBack}></button><div data-nutrium-surface="sheet" class="sheet stack" use:dismissCaptureGesture={'weight'} use:sheetFocus={onBack} role="dialog" aria-modal="true" aria-label="Запись">{@render sheetGrip()}<div class="row spread"><h2>{$entry.kind==='food'?$entry.data.name:'Вес'}</h2><button class="quiet" aria-label="Закрыть" on:click={onBack}><Icon name="close" size={19}/></button></div>{#if $boot?.can_weigh}{#if $currentDay?.id!==$currentDay?.today}<small>Дата записи: {fullDate($currentDay?.date)}</small>{/if}<label class="row spread">Новый вес, кг<input class="weight-input" inputmode="decimal" bind:value={$entryWeight}/></label>{#if Number.isFinite(Number($entryWeight.replace(',','.'))) && Number($entryWeight.replace(',','.'))>0 && Number($entryWeight.replace(',','.'))!==Number($entry.data.value)}<button class="primary" disabled={$busy} on:click={submitWeightEdit}>Изменить вес</button>{/if}{/if}<button class="danger" on:click={()=>perform(()=>doEntry('entry_delete'))}>Удалить</button></div></div>{/if}
{#if $boot&&$duplicateMeal}<div class="overlay" transition:dialogFade><div data-nutrium-surface="sheet" class="sheet stack" use:sheetFocus={onBack} role="dialog" aria-modal="true" aria-label="Похожее блюдо"><h2>Похожее блюдо уже сохранено</h2><p>{$duplicateMeal.food.name} · {round($duplicateMeal.food.amount)} {units[$duplicateMeal.food.unit]}</p><button disabled={$busy} on:click={()=>perform(()=>saveMeal(false,undefined,$duplicateMeal!))}>Использовать существующее</button><button disabled={$busy} on:click={()=>perform(()=>saveMeal(false,$duplicateMeal!))}>Обновить существующее</button><button disabled={$busy} on:click={()=>perform(()=>saveMeal(true))}>Сохранить отдельно</button><button on:click={()=>$duplicateMeal=null}>Отмена</button></div></div>{/if}

{#if $boot&&$confirmation}<div class="overlay" transition:dialogFade class:settings-confirm-overlay={$confirmation.kind==='target'}><div data-nutrium-surface="sheet" class="sheet stack" use:sheetFocus={onBack} role="dialog" aria-modal="true" aria-label="Подтверждение"><h2>{$confirmation.proposal?'Обновить дневные цели?':$confirmation.kind==='target'?'Применить дневные цели?':'Подтвердить изменение?'}</h2>{#if $confirmation.kind==='delete_entry'}<p>Запись будет удалена.</p>{:else if $confirmation.kind==='measure'}<p>Измерение за этот день будет заменено.</p>{:else if $confirmation.kind==='move'}<p>{$confirmation.replacement?'Измерение в выбранном дне будет заменено.':'Запись будет перенесена.'}</p>{:else if $confirmation.target&&($confirmation.previous||$screen==='target'&&$energy?.target)}<table class="proposal-comparison" aria-label="Сравнение дневных целей"><thead><tr><th scope="col">Показатель</th><th scope="col">Сейчас</th><th scope="col">Предлагается</th></tr></thead><tbody>{#each metrics as [key,label,unit]}<tr><th scope="row">{label}, {unit}</th><td>{nutritionDisplay(($confirmation.previous||$energy.target)[key])}</td><td><strong>{nutritionDisplay($confirmation.target[key])}</strong></td></tr>{/each}</tbody></table>{:else if $confirmation.target}{#each metrics as [key,label,unit]}<div class="row spread"><span>{label}</span><strong>{nutritionDisplay($confirmation.target[key])} {unit}</strong></div>{/each}{/if}<button class="primary" disabled={$busy} on:click={()=>perform(confirmDraft)}>{$confirmation.kind==='target'?'Применить':'Подтвердить'}</button><button on:click={cancelConfirmation}>Отмена</button></div></div>{/if}
{#if $boot&&$targetEditor}
  {@const metric=metrics.find(([key])=>key===$targetEditor?.key)!}
  <div class="overlay settings-confirm-overlay" transition:dialogFade><div data-nutrium-surface="sheet" class="sheet stack" use:sheetFocus={onBack} role="dialog" aria-modal="true" aria-label={metric[1]}>
    <h2>{metric[1]}</h2>
    <SettingsGroup>
      <SettingsSwitch label="Рассчитывать автоматически" checked={$targetEditor.automatic} disabled={$busy} change={automatic=>{if($targetEditor)$targetEditor={...$targetEditor,automatic};}}/>
      {#if !$targetEditor.automatic}<label class="settings-row"><span class="settings-label">Значение</span><span class="settings-amount"><input aria-label={metric[1]+', '+metric[2]} inputmode="numeric" bind:value={$targetEditor.value} style:width={Math.max(4,Math.min(9,$targetEditor.value.length+1))+'ch'} on:focus={e=>e.currentTarget.select()}/><small>{metric[2]}</small></span></label>{/if}
    </SettingsGroup>
    <button class="primary" disabled={!$targetEditorValid||$busy} on:click={applyTargetEditor}>Готово</button>
    <button disabled={$busy} on:click={()=>$targetEditor=null}>Отмена</button>
  </div></div>
{/if}
{#if $boot&&$confirmAction}<div class="overlay" transition:dialogFade class:settings-confirm-overlay={!!$confirmAction.label}><div data-nutrium-surface="sheet" class="sheet stack" use:sheetFocus={onBack} role="dialog" aria-modal="true" aria-label="Подтверждение"><h2>{$confirmAction.title}</h2><p>{$confirmAction.description}</p><button class:primary={!$confirmAction.destructive} class:danger={$confirmAction.destructive} disabled={$busy} on:click={confirmPendingAction}>{$confirmAction.label||'Подтвердить'}</button><button disabled={$busy} on:click={cancelPendingAction}>Отмена</button></div></div>{/if}


{#if $boot&&$screen==='capture'&&$photoMenu}
<div class="overlay" transition:dialogFade><div data-nutrium-surface="sheet" class="sheet stack photo-source-sheet" use:sheetFocus={onBack} role="dialog" aria-modal="true" aria-label="Добавить фотографию">
  <div class="row spread"><h2>Добавить фотографию</h2><button class="quiet" aria-label="Отмена" on:click={()=>$photoMenu=false}><Icon name="close" size={19}/></button></div>
  <button class="photo-source-option" on:click={()=>choosePhoto(true)}><span class="photo-source-icon"><svg width="23" height="23" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"><path d="M3 7h4l2-3h6l2 3h4v13H3Z"/><circle cx="12" cy="13" r="4"/></svg></span><span class="grow">Сделать фото</span><span aria-hidden="true">›</span></button>
  <button class="photo-source-option" on:click={()=>choosePhoto(false)}><span class="photo-source-icon"><svg width="23" height="23" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="3"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="m3 17 6-6 4 4 3-3 5 5"/></svg></span><span class="grow">Выбрать из галереи</span><span aria-hidden="true">›</span></button>
                <button class="photo-source-option" on:click={()=>choosePhoto('embedded')}><span class="photo-source-icon"><svg width="23" height="23" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"><path d="M3 7h4l2-3h6l2 3h4v13H3Z"/><circle cx="12" cy="13" r="4"/></svg></span><span class="grow">Встроенная камера</span><span aria-hidden="true">›</span></button>
</div></div>
{/if}
{#if $boot&&$screen==='capture'&&$cameraOpen}
  <FoodCamera close={()=>$cameraOpen=false} captured={file=>{addPhotos([file]);$cameraOpen=false;}} nativeCamera={()=>chooseSystemPhoto(true)} gallery={()=>chooseSystemPhoto(false)}/>
{/if}
{#if $boot&&$feedback}<div class="overlay feedback-overlay" transition:dialogFade><div data-nutrium-surface="sheet" class="sheet stack" use:sheetFocus={() => {if (!$feedbackBusy) $feedback=false;}} role="dialog" aria-modal="true" aria-label="Обратная связь"><div class="row spread"><h2>Обратная связь</h2><button class="quiet" aria-label="Закрыть" disabled={$feedbackBusy} on:click={()=>$feedback=false}><Icon name="close" size={19}/></button></div><label>Что вы хотите сообщить?<textarea use:autosize={$feedbackText} bind:value={$feedbackText} disabled={$feedbackBusy} maxlength="4000"></textarea></label><div class="feedback-attachment stack"><small>Снимки экрана (необязательно)</small><label class="feedback-file-button" class:disabled={$feedbackBusy}>Прикрепить снимки<input aria-label="Снимки экрана (необязательно)" type="file" accept="image/*" multiple disabled={$feedbackBusy} on:change={addFeedbackImages}/></label></div>
{#if $feedbackImages.length}<div class="thumbs">{#each $feedbackImages as {url},i (url)}<div class="thumb"><img src={url} alt={'Снимок '+(i+1)}/><button disabled={$feedbackBusy} aria-label={'Удалить снимок '+(i+1)} on:click={()=>removeFeedbackImage(url)}>Удалить</button></div>{/each}</div><small>На снимках могут быть личные данные. Проверьте их перед отправкой.</small>{/if}
<FeedbackDiagnostics {runtime}/>{#if $feedbackError}<small class="field-hint">{$feedbackError}</small>{/if}<button class="primary" disabled={$feedbackBusy||!$feedbackText.trim()&&!$feedbackImages.length} on:click={sendFeedback}>Отправить</button></div></div>{/if}
{#each $toast ? [$toast] : [] as message (message)}
  <div class="app-banner" class:banner-error={$toastError} in:bannerEnter={{duration:motion.bannerDuration}} out:bannerExit={{duration:motion.bannerDuration}}>
    <button class="banner-message" aria-label="Скрыть уведомление" use:swipeBanner={()=>($toast='')}><span role={$toastError?'alert':'status'}>{message}</span><span aria-hidden="true">×</span></button>
  </div>
{/each}
{#each !$toast && $offerBanner ? [$offerBanner] : [] as offer (offer.id)}
    <div class="app-banner offer-banner" role="group" aria-label="Предложение сохранить блюдо" in:bannerEnter={{duration:motion.bannerDuration}} out:bannerExit={{duration:motion.bannerDuration}}>
      <button class="banner-message" aria-label="Скрыть предложение" disabled={$busy} use:swipeBanner={()=>dismissOffer(offer.id)}><span><strong>Часто записываете это блюдо?</strong><small>Сохранить «{offer.food.name}» для быстрого добавления?</small></span><span aria-hidden="true">×</span></button>
      <div class="row banner-actions"><button class="grow" disabled={$busy} on:click={()=>perform(()=>answerOffer(offer.id,false))}>Не добавлять</button><button class="grow primary" disabled={$busy} on:click={()=>perform(()=>answerOffer(offer.id,true))}>Добавить</button></div>
    </div>
{/each}
{/if}
