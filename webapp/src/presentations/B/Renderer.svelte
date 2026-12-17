<script lang="ts">
 import ApplicabilityNotice from '../../runtime/ApplicabilityNotice.svelte';
    import WeeklySurvey from "../../runtime/WeeklySurvey.svelte";
    import SurveyBanner from "../../runtime/SurveyBanner.svelte";
    import {autosize} from "../../platform/autosize";
 import ProfileCalculationNotice from '../../runtime/ProfileCalculationNotice.svelte';
 import {captureResize} from '../../motion/capture-resize';
 import {dialogFade} from '../../motion/dialog';
 import InitialExpenditure from '../../runtime/InitialExpenditure.svelte';
 import {ledgerMotion as motion} from './motion';
 import {bannerEnter,bannerExit,swipeBanner} from '../../motion/banner';
 import PilotWelcome from '../../runtime/PilotWelcome.svelte';
 import BrandLogo from '../../runtime/BrandLogo.svelte';
 import FeedbackDiagnostics from '../../runtime/FeedbackDiagnostics.svelte';
 import AdminPanel from "../../runtime/AdminPanel.svelte";
 import AdminFeedbackDetails from '../../runtime/AdminFeedbackDetails.svelte';
 import AppearanceChoices from '../../runtime/AppearanceChoices.svelte';
 import VersionFooter from '../../runtime/VersionFooter.svelte';

 import './styles.css';
 import Icon from './Icon.svelte';
 import NutritionGrid from './NutritionGrid.svelte';
 import {createDialogFocus} from './dialog-focus';
 import Diary from './Diary.svelte';
 import Capture from './Capture.svelte';
 import FoodRow from './FoodRow.svelte';
 import {tick} from 'svelte';
 import {privacyOnly,round,nutritionDisplay,fullDate,number,total,canonicalBasis,blankFood,type Draft,type Food} from '../../runtime/state';
 import {goals,labels,metrics,survey,units} from '../../runtime/copy';
 import {clockText,orderedPeriods,type MealPlan} from '../../runtime/meal-plan';
 import {age,validZone,profileRows} from '../../runtime/profile-flow';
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
 const {accountDeleted, adminRows, ageSetup, backdropPressed, boundary, boundaryRevision, cameraOpen, captureDay, capturePanel, confirmAction, confirmation, correction, destinationLoading, displayScreen, duplicateMeal, editProfile, editingMeal, energy, entry, entryWeight, expenditureHelp, feedback, feedbackBusy, feedbackError, feedbackImages, feedbackPosition, feedbackText, hasDialog, historyLoading, initializationError, initializing, invalidAmounts, items, keyboardInset, manual, mealChanged, mealDay, mealEditor, mealOverride, mealPlan, mealSettings, mealSettingsDirty, mealSettingsTitle, meals, offerBanner, originalFood, pausedRecognition, photoMenu, pilotIntro, pins, pinsDirty, portionAmount, portionDraft, portionFood, preferenceReview, preferences, preview, profile, profileEditTitle, readyCount, recentHistory, recording, replaceWeight, report, reportPeriod, reportPreview, reportStatus, reportTime, reportWeekday, reports, retryProposal, retrySourceId, reviewAmounts, reviewEdit, reviewFoods, reviewGroups, reviewLoading, reviewTotals, rootNav, search, selection, settingsPage, settingsSubpage, setupLegal, showUpdate, step, submittedSource, surveyAnswers, surveySaveError, surveySaveTask, targetEditor, targetEditorValid, templateMode, toast, toastError, transcribing, valueEditor, valueIndex, viewedEntry, visibleBottom, voiceControl, weightCurrent, weightDays, weightDialog, weightEnabled, weightGap, weightTime, zone, activeDraft, ambiguous, boot, busy, connectionWaiting, currentDay, failure, recognitionInterrupted, recognitionWaiting, screen, stack}=runtime.state;
 const {acceptValue, addFeedbackImages, addPhotos, answerOffer, applyTargetEditor, askCancel, askClearDiary, askCombineReview, askDeleteAccount, askDeleteEntry, askDeleteSavedMeal, askSettingsConfirm, cancelConfirmation, cancelGesture, cancelPendingAction, changeBoundary, changeNotification, changeNotificationTime, changeReviewDay, changeWeightDay, changeWeightGap, changeWeightRecording, chooseDay, choosePhoto, chooseSystemPhoto, clockParts, closeApp, confirmDraft, confirmFood, confirmPendingAction, createReport, createSavedMeal, dayEnd, dayMove, dayStart, discardPausedRecognition, dismissCaptureGesture, dismissOffer, dismissUpdate, displayReviewFood, doEntry, editField, editMissing, editReviewAnswer, editValue, editableItems, entryChanged, excludeGroup, excludeValue, exportData, finishProfile, finishSurvey, flushSurvey, foodTotal, groupName, init, loadSettings, lockCaptureScroll, logMeal, makePreview, navigate, onBack, openAccess, openAdmin, openCapture, openDiary, openGoalField, openMeals, openMealPortion, editSavedMeal, openProfile, openProposal, openReport, openSettings, openSettingsPage, openStats, openTarget, openTargetEditor, perform, readyGroup, recognize, removeFeedbackImage, replaceItem, reportError, reportRange, restoreFailedCapture, retryRecognition, reviewAmountKey, saveEditedMeal, saveMeal, saveMealLayout, saveMealSettings, saveStep, screenMotion, sendFeedback, setSurvey, showFeedback, movableFeedback, showReport, startOnboarding, stopRecognitionWaiting, submitWeight, submitWeightEdit, targetPreview, toggleDifficulty, validItems}=runtime.actions;
 const {dialogFocus,rememberTrigger}=createDialogFocus(onBack);
 let feedbackPicker:HTMLInputElement;
 $: captureOverlayOpen=$screen==='capture'&&!$templateMode;
 $: backgroundRoot=captureOverlayOpen&&($displayScreen==='diary'||$displayScreen==='stats');
</script>
<svelte:document on:focusin={rememberTrigger} on:click|capture={rememberTrigger}/>
<!-- svelte-ignore a11y_no_noninteractive_element_interactions (Diary swipes supplement the accessible date controls.) -->
{#snippet chooseMeal()}
  {#if $mealPlan?.enabled}<label class="meal-picker">Приём пищи<select aria-label="Приём пищи" value={$selection} on:change={e=>$mealOverride=e.currentTarget.value}>{#if !$selection}<option value="" disabled>Без приёма пищи</option>{/if}{#each orderedPeriods($mealPlan.periods,$currentDay?.boundary_minute??240) as period (period.id)}<option value={period.id}>{period.name}</option>{/each}</select></label>{/if}
{/snippet}
{#snippet createMealButton()}
  <button type="button" class="create-meal-button" disabled={$busy||!!$retrySourceId} on:click={createSavedMeal}>Создать блюдо</button>
{/snippet}
{#if $initializing||$initializationError}
  <div class="startup-screen" aria-busy={$initializing}>
    <BrandLogo/>
    <h1>Nutrium</h1>
    {#if $initializing}<div class="spinner" aria-label="Загрузка"></div><p role="status">Загрузка…</p>
    {:else}<p role="alert">{$initializationError}</p><button class="primary" on:click={init}>Повторить</button>{/if}
  </div>
{:else}
<main data-nutrium-surface="screen" data-nutrium-screen={$displayScreen} data-nutrium-day={$displayScreen==='diary'?$currentDay?.id:undefined} use:screenMotion={$displayScreen+':'+($displayScreen==='settings'?$settingsPage:$displayScreen==='profile'||$displayScreen==='onboarding'?$step:$displayScreen==='report'?($report?'detail':'list'):$displayScreen==='review'?String($valueEditor):'')} on:pointerdown={dayStart} on:pointermove={dayMove} on:pointerup={dayEnd} on:pointercancel={e=>{if(e.pointerType!=='touch')cancelGesture();}} on:lostpointercapture={e=>{if(e.pointerType!=='touch'&&e.target===e.currentTarget)cancelGesture();}} class:welcome-layout={$screen==='welcome'} class:diary-layout={$displayScreen==='diary'} class:with-nav={$rootNav&&$boot?.profile&&!privacyOnly($boot.access)&&!$destinationLoading} class:report-empty-layout={$displayScreen==='report'&&$reportStatus==='insufficient'&&!$reports.length&&!$report} inert={!!($hasDialog||captureOverlayOpen)}>
 <header class="masthead">
    {#if $displayScreen==='capture'&&$templateMode}
      <div class="masthead-top meal-create-heading">
        <button class="icon-button" aria-label="Назад" on:click={onBack}><Icon name="back"/></button>
        <h1>Создать блюдо</h1>
        <button class="icon-button" aria-label="Обратная связь" on:click={showFeedback}><Icon name="feedback"/></button>
      </div>
    {:else}
    <div class="masthead-top">
      {#if !backgroundRoot&&($stack.length||!$rootNav&&$screen!=='welcome'&&!privacyOnly($boot?.access)||$settingsSubpage)}
        <button class="icon-button" aria-label="Назад" on:click={onBack}><Icon name="back"/></button>
      {/if}
      <span class="wordmark"><BrandLogo size={25}/><span>Nutrium</span></span>
      <div class="masthead-tools">
        {#if $displayScreen==='diary'||$displayScreen==='stats'}
          <button class="icon-button" data-nutrium-action="settings.open" data-nutrium-focus="settings.open" aria-label="Настройки" disabled={!!$destinationLoading} on:click={openSettings}><Icon name="settings"/></button>
        {/if}
        {#if $boot?.access!=='blocked'&&($screen!=='capture'||backgroundRoot)&&!$hasDialog}
          <button class="icon-button" use:movableFeedback={$screen==='review'} aria-label="Обратная связь" on:click={showFeedback}><Icon name="feedback"/></button>
        {/if}
      </div>
    </div>
    {#if !$reviewEdit}
      <h1 class:welcome-title={$screen==='welcome'&&!$pilotIntro}>{$displayScreen==='capture'&&$templateMode?'Создать блюдо':$displayScreen==='review'&&($viewedEntry||$editingMeal)?'Управление записью':$displayScreen==='welcome'&&!$pilotIntro?'Nutrium':$settingsSubpage?({notifications:'Уведомления',meals:$mealSettingsTitle,clock:'Начало дня',access:'Лимиты',admin:'Админ-панель'} as Record<string,string>)[$settingsPage]:$profileEditTitle?$profileEditTitle:$displayScreen==='report'&&$report?('Отчёт '+reportRange($report)):labels[$displayScreen]}</h1>
    {/if}
    {#if ($screen==='onboarding'||$screen==='profile')&&(!$editProfile||$ageSetup)&&!$reviewEdit}
      <div class="progress onboarding-progress" aria-hidden="true"><span style:width={Math.max(0,Math.min(100,([0,1,2,3,4,6,7,14,15,8].indexOf($step)+1)/10*100))+'%'}></span></div>
    {/if}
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
  {#if $boot.profile_review_required}<p class="notice">Чтобы продолжить пользоваться Nutrium, проверьте профиль. Ваши записи сохранены.</p>{/if}<ApplicabilityNotice/><div class="stack welcome-start"><button class="primary" on:click={startOnboarding}>Начать</button><small>Настройка займёт около 5 минут</small></div>
  <div class="welcome-feature"><span class="welcome-icon" aria-hidden="true"><svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"><path d="M4 6h4l2-3h4l2 3h4a2 2 0 0 1 2 2v12H2V8a2 2 0 0 1 2-2Z"/><circle cx="12" cy="13" r="4"/></svg></span><div><h2>Просто отправьте, что съели</h2><p>Фото, текст или голосовое сообщение — Nutrium распознает еду и рассчитает калории, белки, жиры и углеводы.</p></div></div>
  <div class="welcome-feature"><span class="welcome-icon" aria-hidden="true"><svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><path d="M4 6h16M4 12h16M4 18h16"/><circle cx="9" cy="6" r="2" fill="var(--accent-light)"/><circle cx="15" cy="12" r="2" fill="var(--accent-light)"/><circle cx="10" cy="18" r="2" fill="var(--accent-light)"/></svg></span><div><h2>Индивидуальный подход</h2><p>Nutrium рассчитывает и уточняет ваши дневные цели на основе записей о питании и динамики веса.</p></div></div>
  <div class="welcome-feature"><span class="welcome-icon" aria-hidden="true"><svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M3 3v18h18M6 15l4-5 4 3 6-7m-5 0h5v5"/></svg></span><div><h2>Следите за своим прогрессом</h2><p>Наглядные графики и регулярные отчёты помогут вам лучше понимать своё питание и отслеживать динамику веса.</p></div></div>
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

    {#if $preview?.preview?.target}<div class="panel"><h3>{$preview.preview.unchanged?'Текущие цели сохраняются':'Дневные цели'}</h3>{#if $editProfile&&!$ageSetup&&$boot.diary?.target}<table class="proposal-comparison" aria-label="Сравнение дневных целей"><thead><tr><th>Показатель</th><th>Сейчас</th><th>Предлагается</th></tr></thead><tbody>{#each metrics as [key,label,unit]}<tr><th scope="row">{label}, {unit}</th><td>{nutritionDisplay($boot.diary.target[key])}</td><td><strong>{nutritionDisplay($preview.preview.target[key])}</strong></td></tr>{/each}</tbody></table>{:else if !$boot.profile}<div class="initial-target-preview"><div class="metric calorie-value">{nutritionDisplay($preview.preview.target.kcal)} <small>ккал в день</small></div><div class="nutrition-grid initial-macros">{#each metrics.slice(1) as [key,label,unit]}<div><small>{label}</small><strong>{nutritionDisplay($preview.preview.target[key])} {unit}</strong></div>{/each}</div><small>Начальные значения рассчитаны по вашей анкете. Nutrium сможет уточнить их по мере накопления данных.</small></div>{:else}{#each metrics as [key,label,unit]}<div class="row spread"><span>{label}{$preview.preview.pins[key]!=null?' (вручную)':''}</span><strong>{nutritionDisplay($preview.preview.target[key])} {unit}</strong></div>{/each}{/if}</div>
    {:else}<ProfileCalculationNotice preview={$preview?.preview}/>{#if Object.keys($preview?.preview?.pins||{}).length}<p>Ручные значения сохранены. При необходимости их можно сбросить явно.</p><button on:click={()=>perform(()=>makePreview(true))}>Пересчитать без ручных значений</button>{/if}{/if}
    {#if $preview?.preview?.initial_reference!=null}
      <InitialExpenditure reference={$preview.preview.initial_reference} observed={$preview.preview.observed} expanded={$expenditureHelp} toggle={()=>($expenditureHelp=!$expenditureHelp)}/>
    {/if}
    {#if Object.keys($preview?.preview?.removed_pins||{}).length}<p class="notice">При подтверждении ручные значения будут сброшены.</p>{/if}
    {#if !$boot.profile}<div class="panel stack review-preferences">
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
  <Diary {runtime}/>
 {:else if $screen==='capture'&&$templateMode}
  <div class="panel stack" bind:this={$capturePanel}><Capture {runtime}/></div>
 {:else if $screen==='portion'&&$portionDraft}
  <form class="stack" on:submit|preventDefault={()=>perform(logMeal)}>{#if $portionDraft.day!==$currentDay?.today}<small>Дата записи: {fullDate($currentDay?.date)}</small>{/if}
    <div class="panel review-card portion-card">
      <div class="row spread food-card-heading">
        <h2>{$portionDraft.meal.food.name}</h2>
        <label class="portion-amount">
          <input data-nutrium-action="portion.amount" data-nutrium-focus="portion.amount" aria-label="Количество" inputmode="decimal" autocomplete="off" disabled={$busy} bind:value={$portionAmount} on:focus={e=>e.currentTarget.select()}/>
          <span>{units[$portionDraft.meal.food.unit]}</span>
        </label>
      </div>
      <NutritionGrid value={key=>$portionFood?foodTotal($portionFood,key):'—'}/>
    </div>
    <button class="primary" data-nutrium-action="portion.confirm" data-nutrium-focus="portion.confirm" type="submit" disabled={$busy||!$portionFood}>Записать</button>
  </form>
 {:else if $screen==='review'}
  {#if $valueEditor&&$items[$valueIndex]}
    <div class="panel stack"><h2>Редактировать</h2>{#if $activeDraft?.question}<p class="food-warning">{$activeDraft.question}</p>{/if}{#each $activeDraft?.uncertainty||[] as note}<p class="food-warning">⚠ {note}</p>{/each}{#if $manual&&!$activeDraft&&!$viewedEntry&&!$editingMeal}<ManualFoodFields food={$items[$valueIndex]} changed={f=>replaceItem($valueIndex,f)}/>{:else}<FoodFields food={$items[$valueIndex]} changed={f=>replaceItem($valueIndex,f)} estimatedFields={($activeDraft?.pending?.estimated_fields||$activeDraft?.label_source?.estimated_fields||[]) as string[]}/>{/if}<button class="primary" disabled={$busy} on:click={()=>perform(acceptValue)}>Готово</button>
      {#if !$viewedEntry && $reviewGroups.length > 1 && $activeDraft && ($activeDraft.pending || $activeDraft.question || $activeDraft.manual_input)}
        {@const group = $activeDraft}
        <button disabled={$busy || $recording || $transcribing} on:click={() => perform(() => excludeGroup(group))}>Пропустить это блюдо</button>
      {/if}</div>
  {:else if $reviewLoading||$activeDraft?.processing}
    <div class="panel center"><div class="spinner" aria-hidden="true"></div><h2><RecognitionStatus correction={!!$submittedSource?.correction}/></h2><button on:click={askCancel}>Отменить</button></div>
  {:else}
    <div class="stack">
      {#snippet foodCard(item:Food,index:number,group:Draft|null)}
        {@const key=reviewAmountKey(group,index)}
        {@const raw=$reviewAmounts[key]??String(item.amount).replace('.',',')}
        {@const shown=displayReviewFood(item,group,index,$reviewAmounts)}
        <SwipeCard removable={!$viewedEntry&&($reviewGroups.length>1||$items.length>1)&&!$busy&&!$recording&&!$transcribing} remove={()=>perform(()=>excludeValue(group,index))}>
          <div class="panel review-card">
            <div class="row spread food-card-heading"><h2>{item.name||'Блюдо'}</h2><label class="portion-amount"><input aria-label={'Количество: '+(item.name||'Блюдо')} aria-invalid={!Number.isFinite(shown.amount)||undefined} inputmode="decimal" value={raw} disabled={$busy||$recording||$transcribing} on:focus={e=>e.currentTarget.select()} on:input={e=>$reviewAmounts={...$reviewAmounts,[key]:e.currentTarget.value}}/><span>{units[item.unit]}</span></label>
            </div>
            <NutritionGrid value={key=>foodTotal(shown,key)}/>
            {#each group?.uncertainty||[] as note}<p class="food-warning"><span aria-hidden="true">⚠</span> {note}</p>{/each}
            <div class="row review-actions">
              <button class="quiet row grow edit-values" disabled={$busy||$recording||$transcribing} on:click={()=>perform(()=>editValue(group,index))}><Icon name="pencil" size={16}/>Редактировать</button>
              {#if !$viewedEntry&&($reviewGroups.length>1||$items.length>1)}<button class="quiet remove-food" aria-label={'Исключить '+(item.name||'блюдо')} disabled={$busy||$recording||$transcribing} on:click={()=>perform(()=>excludeValue(group,index))}><Icon name="close" size={18}/></button>{/if}
            </div>
          </div>
        </SwipeCard>
      {/snippet}
      {#if $reviewGroups.length}
        {#each $reviewGroups as group (group.id)}
          {@const active=group.id===$activeDraft?.id}
          {@const values=active?$items:editableItems(group)}
          {#each values as item,i (item)}{@render foodCard(item,i,group)}{/each}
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
      {#if !$templateMode&&!$viewedEntry&&$reviewFoods.length>1&&validItems($reviewFoods)}<div class="panel"><h3>Всего за {$reviewFoods.length} {$reviewFoods.length>=5?'блюд':'блюда'}</h3><NutritionGrid value={key=>nutritionDisplay($reviewTotals[key])}/></div>{/if}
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
  <div class="stack">{#if $meals.length>=7}<input aria-label="Поиск блюда" placeholder="Поиск" bind:value={$search}/>{/if}{#each $meals.filter(m=>m.food.name.toLowerCase().includes($search.trim().toLowerCase())) as meal (meal.id)}<FoodRow {runtime} food={meal.food} edit={()=>editSavedMeal(meal)} add={()=>openMealPortion(meal)}/>{:else}<p class="muted">{$meals.length?'По вашему запросу ничего не найдено.':'Нет сохранённых блюд.'}</p>{/each}</div>
 {:else if $displayScreen==='stats'}
  <div class="statistics-ledger">
  {#if $historyLoading}<div class="spinner" aria-label="Загрузка статистики"></div>{:else}{#if $boot.weight_recording}<HistoryChart points={$recentHistory} metric="weight"/>{:else}<div class="panel"><h2>Вес</h2><p class="muted">Запись веса отключена.</p><button class="full" on:click={()=>{openSettings();void tick().then(()=>document.getElementById("weight-recording-settings")?.scrollIntoView({block:"center"}));}}>Включить запись веса</button></div>{/if}<HistoryChart points={$recentHistory} metric="kcal"/>{/if}{#if $boot.personal_available}<button class="full" disabled={$busy} on:click={()=>perform(()=>openReport())}>Отчёты</button>{/if}
  </div>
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
  <nav class="nav" inert={!!($hasDialog||$screen==='capture')} aria-label="Основная навигация">
    <button aria-current={$displayScreen==='diary'?'page':undefined} disabled={$busy} on:click={openDiary}><Icon name="diary" size={20}/>Дневник</button>
    <button class="primary nav-add" data-nutrium-action="capture.open" data-nutrium-focus="capture.open" aria-label="Записать еду" disabled={$busy} on:click={()=>openCapture()}><Icon name="plus" size={20}/><span>Записать</span></button>
    <button aria-current={$displayScreen==='stats'?'page':undefined} disabled={$busy} on:click={()=>perform(()=>openStats())}><Icon name="stats" size={20}/>Статистика</button>
  </nav>
{/if}
{#if $boot&&$screen==='capture'&&!$templateMode}
<div class="capture-overlay" class:keyboard-open={$keyboardInset>0} use:lockCaptureScroll>
    <button data-nutrium-capture-backdrop type="button" class="capture-backdrop" tabindex="-1" aria-label="Закрыть запись еды" on:pointerdown={()=>$backdropPressed=true} on:pointercancel={()=>$backdropPressed=false} on:click={e=>{const intended=$backdropPressed||e.detail===0;$backdropPressed=false;if(intended)onBack();}}></button>
    <div data-nutrium-surface="capture" class="capture-panel stack" bind:this={$capturePanel} use:dismissCaptureGesture use:captureResize={String(!!$activeDraft?.processing)+":"+String($connectionWaiting)} use:dialogFocus role="dialog" aria-modal="true" aria-label="Запись еды">
        <div class="sheet-heading row spread">
            <h2>Запись еды</h2>
            <div class="row"><button class="icon-button" aria-label="Обратная связь" on:click={showFeedback}><Icon name="feedback"/></button>
            <button class="icon-button" aria-label="Закрыть" disabled={$busy} on:click={onBack}><Icon name="close"/></button></div>
        </div>
        {#if $connectionWaiting}<div class="notice stack"><span role="status">Ожидаем восстановления связи. Действие продолжится автоматически.</span>{#if $recognitionWaiting}<button on:click={stopRecognitionWaiting}>Остановить ожидание</button>{/if}</div>{/if}
        <Capture {runtime}/>
    </div>
</div>
{/if}
{#if $recognitionInterrupted}
<div class="overlay" transition:dialogFade><div data-nutrium-surface="sheet" class="sheet stack" use:dialogFocus role="dialog" aria-modal="true" aria-label="Ожидание остановлено"><h2>Ожидание остановлено</h2><p>Введённые данные сохранены. Если запрос уже принят сервером, распознавание могло продолжиться.</p>{#if $failure}<p class="error" role="alert">{$failure}</p>{/if}{#if $busy}<p role="status">Проверяем состояние записи…</p>{/if}{#if $pausedRecognition}<button class="primary" disabled={$busy} on:click={()=>perform($pausedRecognition!)}>Продолжить распознавание</button>{/if}<button disabled={$busy} on:click={()=>perform(discardPausedRecognition)}>Отменить запись</button><small>Для подтверждения отмены на сервере необходимо соединение.</small></div></div>
{/if}
{#if $boot&&$boot.access!=='blocked'&&!$feedback&&($hasDialog&&!$showUpdate&&$screen!=='capture')}<div data-nutrium-gesture-exclude class="feedback-fab" class:welcome-hint={$screen==='welcome'&&$pilotIntro} class:hint-left={$feedbackPosition&&$feedbackPosition.x<65} class:hint-above={$feedbackPosition&&$feedbackPosition.y>$visibleBottom-105} style:--feedback-x={$feedbackPosition?$feedbackPosition.x+'px':undefined} style:--feedback-y={$feedbackPosition?$feedbackPosition.y+'px':undefined}><button use:movableFeedback aria-label="Обратная связь" on:click={showFeedback}><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M20 5H4v12h5l4 4v-4h7zM7 9h10M7 13h7"/></svg></button>{#if $screen==='welcome'&&$pilotIntro}<span class="feedback-hint">Оставить отзыв можно здесь <span aria-hidden="true">{$feedbackPosition&&$feedbackPosition.y>$visibleBottom-105?'↓':'↑'}</span></span>{/if}</div>{/if}
{#if $boot&&$feedback}<div class="overlay" transition:dialogFade><div data-nutrium-surface="sheet" class="sheet stack" use:dialogFocus role="dialog" aria-modal="true" aria-label="Обратная связь"><div class="row spread"><h2>Обратная связь</h2><button class="icon-button" aria-label="Закрыть" disabled={$feedbackBusy} on:click={()=>$feedback=false}><Icon name="close"/></button></div><label>Что вы хотите сообщить?<textarea use:autosize={$feedbackText} bind:value={$feedbackText} disabled={$feedbackBusy} maxlength="4000"></textarea></label><div class="feedback-attachment">
    <small>Снимки экрана (необязательно)</small>
    <input type="file" accept="image/*" multiple hidden bind:this={feedbackPicker} on:change={addFeedbackImages}/>
    <button class="secondary-action" disabled={$feedbackBusy} on:click={()=>feedbackPicker.click()}><Icon name="gallery" size={18}/> Прикрепить снимки</button>
</div>
{#if $feedbackImages.length}<div class="thumbs">{#each $feedbackImages as {url},i (url)}<div class="thumb"><img src={url} alt={'Снимок '+(i+1)}/><button disabled={$feedbackBusy} aria-label={'Удалить снимок '+(i+1)} on:click={()=>removeFeedbackImage(url)}>Удалить</button></div>{/each}</div><small>На снимках могут быть личные данные. Проверьте их перед отправкой.</small>{/if}
<FeedbackDiagnostics {runtime}/>{#if $feedbackError}<small class="field-hint">{$feedbackError}</small>{/if}<button class="primary" disabled={$feedbackBusy||!$feedbackText.trim()&&!$feedbackImages.length} on:click={sendFeedback}>Отправить</button></div></div>{/if}
{#if $showUpdate}<div class="overlay update-overlay" transition:dialogFade><div data-nutrium-surface="sheet" class="sheet stack" use:dialogFocus role="dialog" aria-modal="true" aria-label="Что нового в Nutrium"><h2>Что нового в Nutrium</h2><p>Обновили приложение по вашим отзывам.</p><ul class="update-changes"><li>В дневнике можно записывать блюда на будущие дни.</li><li>В окне записи еды появились последние блюда для быстрого повторения.</li><li>Удобнее выбирать даты на графиках веса и питания: касанием или удержанием пальца.</li><li>Улучшили распознавание порций, этикеток и штрихкодов, а также уточнение нескольких блюд. При временной ошибке распознавание повторяется автоматически.</li><li>Добавили выбор камеры или галереи, экран загрузки и понятные уведомления.</li></ul><ApplicabilityNotice/><button class="primary" disabled={$busy} on:click={()=>perform(dismissUpdate)}>Понятно</button></div></div>{/if}
{#if $boot&&($weightDialog||$entry)}
  {@const editing=!!$entry}
  {@const value=Number($entryWeight.replace(',','.'))}
  {@const invalid=!!$entryWeight.trim()&&(!Number.isFinite(value)||value<=0)}
  {@const valid=!!$entryWeight.trim()&&!invalid&&(!editing||value!==Number($entry?.data.value))}
  <div class="overlay weight-overlay" class:keyboard-open={$keyboardInset>0}>
    <button class="weight-backdrop" tabindex="-1" aria-hidden="true" aria-label="Закрыть окно веса" disabled={$busy} on:click={onBack}></button>
    <div data-nutrium-surface="sheet" class="sheet stack" use:dismissCaptureGesture={'weight'} use:dialogFocus role="dialog" aria-modal="true" aria-label={editing?'Запись':'Запись веса'}>
      <div class="row spread sheet-heading"><h2>Вес</h2><button class="icon-button" aria-label="Закрыть" disabled={$busy} on:click={onBack}><Icon name="close"/></button></div>
      {#if $currentDay?.id!==$currentDay?.today}<small>Дата записи: {fullDate($currentDay?.date)}</small>{/if}
      <form class="stack" on:submit|preventDefault={()=>{if(valid&&!$busy){if(editing)submitWeightEdit();else submitWeight();}}}>
        {#if !editing||$boot.can_weigh}
          <div class="row spread weight-field">
            <div><label for="ledger-weight">{editing?'Новый вес, кг':'Вес, кг'}</label><small class="field-hint" id="ledger-weight-error" aria-live="polite">{invalid?'Введите положительное число.':''}</small></div>
            <input id="ledger-weight" class="weight-input" inputmode="decimal" autocomplete="off" aria-invalid={invalid||undefined} aria-describedby={invalid?'ledger-weight-error':undefined} disabled={$busy} bind:value={$entryWeight}/>
          </div>
          <button class="primary" type="submit" disabled={!valid||$busy}>{editing?'Изменить вес':'Записать'}</button>
        {/if}
        {#if editing}<button type="button" class="quiet remove-weight" disabled={$busy} on:click={()=>perform(()=>doEntry('entry_delete'))}>Удалить</button>
        {:else}<button type="button" class="quiet" disabled={$busy} on:click={onBack}>Отменить</button>{/if}
      </form>
    </div>
  </div>
{/if}
{#if $boot&&$duplicateMeal}<div class="overlay" transition:dialogFade><div data-nutrium-surface="sheet" class="sheet stack" use:dialogFocus role="dialog" aria-modal="true" aria-label="Похожее блюдо"><h2>Похожее блюдо уже сохранено</h2><p>{$duplicateMeal.food.name} · {round($duplicateMeal.food.amount)} {units[$duplicateMeal.food.unit]}</p><button disabled={$busy} on:click={()=>perform(()=>saveMeal(false,undefined,$duplicateMeal!))}>Использовать существующее</button><button disabled={$busy} on:click={()=>perform(()=>saveMeal(false,$duplicateMeal!))}>Обновить существующее</button><button disabled={$busy} on:click={()=>perform(()=>saveMeal(true))}>Сохранить отдельно</button><button on:click={()=>$duplicateMeal=null}>Отмена</button></div></div>{/if}

{#if $boot&&$confirmation}<div class="overlay" transition:dialogFade class:settings-confirm-overlay={$confirmation.kind==='target'}><div data-nutrium-surface="sheet" class="sheet stack" use:dialogFocus role="dialog" aria-modal="true" aria-label="Подтверждение"><h2>{$confirmation.proposal?'Обновить дневные цели?':$confirmation.kind==='target'?'Применить дневные цели?':$confirmation.kind==='delete_entry'?'Удалить запись?':'Подтвердить изменение?'}</h2>{#if $confirmation.kind==='delete_entry'}<p>Запись будет удалена.</p>{:else if $confirmation.kind==='measure'}<p>Измерение за этот день будет заменено.</p>{:else if $confirmation.kind==='move'}<p>{$confirmation.replacement?'Измерение в выбранном дне будет заменено.':'Запись будет перенесена.'}</p>{:else if $confirmation.target&&($confirmation.previous||$screen==='target'&&$energy?.target)}<table class="proposal-comparison" aria-label="Сравнение дневных целей"><thead><tr><th scope="col">Показатель</th><th scope="col">Сейчас</th><th scope="col">Предлагается</th></tr></thead><tbody>{#each metrics as [key,label,unit]}<tr><th scope="row">{label}, {unit}</th><td>{nutritionDisplay(($confirmation.previous||$energy.target)[key])}</td><td><strong>{nutritionDisplay($confirmation.target[key])}</strong></td></tr>{/each}</tbody></table>{:else if $confirmation.target}{#each metrics as [key,label,unit]}<div class="row spread"><span>{label}</span><strong>{nutritionDisplay($confirmation.target[key])} {unit}</strong></div>{/each}{/if}<button class:primary={$confirmation.kind!=='delete_entry'} class:danger={$confirmation.kind==='delete_entry'} disabled={$busy} on:click={()=>perform(confirmDraft)}>{$confirmation.kind==='target'?'Применить':$confirmation.kind==='delete_entry'?'Удалить':'Подтвердить'}</button><button on:click={cancelConfirmation}>Отмена</button></div></div>{/if}
{#if $boot&&$targetEditor}
  {@const metric=metrics.find(([key])=>key===$targetEditor?.key)!}
  <div class="overlay settings-confirm-overlay" transition:dialogFade><div data-nutrium-surface="sheet" class="sheet stack" use:dialogFocus role="dialog" aria-modal="true" aria-label={metric[1]}>
    <h2>{metric[1]}</h2>
    <SettingsGroup>
      <SettingsSwitch label="Рассчитывать автоматически" checked={$targetEditor.automatic} disabled={$busy} change={automatic=>{if($targetEditor)$targetEditor={...$targetEditor,automatic};}}/>
      {#if !$targetEditor.automatic}<label class="settings-row"><span class="settings-label">Значение</span><span class="settings-amount"><input aria-label={metric[1]+', '+metric[2]} inputmode="numeric" bind:value={$targetEditor.value} style:width={Math.max(4,Math.min(9,$targetEditor.value.length+1))+'ch'} on:focus={e=>e.currentTarget.select()}/><small>{metric[2]}</small></span></label>{/if}
    </SettingsGroup>
    <button class="primary" disabled={!$targetEditorValid||$busy} on:click={applyTargetEditor}>Готово</button>
    <button disabled={$busy} on:click={()=>$targetEditor=null}>Отмена</button>
  </div></div>
{/if}
{#if $boot&&$confirmAction}<div class="overlay" transition:dialogFade class:settings-confirm-overlay={!!$confirmAction.label}><div data-nutrium-surface="sheet" class="sheet stack" use:dialogFocus role="dialog" aria-modal="true" aria-label="Подтверждение"><h2>{$confirmAction.title}</h2><p>{$confirmAction.description}</p><button class:primary={!$confirmAction.destructive} class:danger={$confirmAction.destructive} disabled={$busy} on:click={confirmPendingAction}>{$confirmAction.label||'Подтвердить'}</button><button disabled={$busy} on:click={cancelPendingAction}>Отмена</button></div></div>{/if}


{#if $boot&&$screen==='capture'&&$photoMenu}
<div class="overlay" transition:dialogFade><div data-nutrium-surface="sheet" class="sheet stack photo-source-sheet" use:dialogFocus role="dialog" aria-modal="true" aria-label="Добавить фотографию">
  <div class="row spread"><h2>Добавить фотографию</h2><button class="quiet" aria-label="Отмена" on:click={()=>$photoMenu=false}><Icon name="close"/></button></div>
  <button class="photo-source-option" on:click={()=>choosePhoto(true)}><span class="photo-source-icon"><svg width="23" height="23" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"><path d="M3 7h4l2-3h6l2 3h4v13H3Z"/><circle cx="12" cy="13" r="4"/></svg></span><span class="grow">Сделать фото</span><span aria-hidden="true">›</span></button>
  <button class="photo-source-option" on:click={()=>choosePhoto(false)}><span class="photo-source-icon"><svg width="23" height="23" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="3"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="m3 17 6-6 4 4 3-3 5 5"/></svg></span><span class="grow">Выбрать из галереи</span><span aria-hidden="true">›</span></button>
                <button class="photo-source-option" on:click={()=>choosePhoto('embedded')}><span class="photo-source-icon"><svg width="23" height="23" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"><path d="M3 7h4l2-3h6l2 3h4v13H3Z"/><circle cx="12" cy="13" r="4"/></svg></span><span class="grow">Встроенная камера</span><span aria-hidden="true">›</span></button>
</div></div>
{/if}
{#if $boot&&$screen==='capture'&&$cameraOpen}
  <FoodCamera {dialogFocus} close={()=>$cameraOpen=false} captured={file=>{addPhotos([file]);$cameraOpen=false;}} nativeCamera={()=>chooseSystemPhoto(true)} gallery={()=>chooseSystemPhoto(false)}/>
{/if}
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
