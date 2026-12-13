<script lang="ts">
    import SurveyBanner from "../../runtime/SurveyBanner.svelte";
 import DiaryCompleteness from '../../runtime/DiaryCompleteness.svelte';
 import RestrictedNotice from '../../runtime/RestrictedNotice.svelte';
 import {disclosureMotion} from '../../motion/disclosure';
    import type { RendererRuntime } from '../../runtime/contract';
    import { fullDate, nutritionDisplay, round, type Bootstrap, type Diary, type Entry } from '../../runtime/state';
    import { units } from '../../runtime/copy';
    import { calorieBudgets, orderedPeriods } from '../../runtime/meal-plan';
    import { dateLabel, mealGroup } from '../../runtime/diary-model';
    import Icon from './Icon.svelte';
    import DiaryReadout from './DiaryReadout.svelte';
    export let runtime: RendererRuntime;
    export let bootstrap: Bootstrap;
    export let day: Diary;
    export let launchCapture: (event: MouseEvent, mealId?: string) => void;
    export let openingCapture: string | null;

    const {
        collapsedMeals,
        dateValue,
        mealPlan,
        recoveryGroups,
        recoveryLocal,
        restrictedNotice,
        surveyOffer,
        busy,
    } = runtime.state;
    const {
        ageReview,
        answerHeightReview,
        askDiscardRecovery,
        chooseDay,
        deferSurvey,
        editField,
        groupName,
        navigate,
        openEntry,
        openProfile,
        openWeight,
        perform,
        resumeFoodRecovery,
        toggleMeal,
    } = runtime.actions;
    $: foods = day.entries.filter((entry) => entry.kind === 'food').reverse();
    $: selectedDate = dateLabel(day.date, bootstrap.diary?.date || day.date);
</script>

<div class="date-strip" aria-busy={$busy}>
    <button
        class="icon-button"
        data-nutrium-action="diary.previous"
        data-nutrium-focus="diary.previous"
        aria-label="Предыдущий день"
        on:click={() => chooseDay(day.previous.id)}><Icon name="back" size={20} /></button
    >
    <div class="date-center" data-nutrium-gesture-exclude>
        <label class="date-picker">
            <Icon name="calendar" size={19} />
            <span>
                <strong>{selectedDate}</strong>
                {#if !/\d/.test(selectedDate)}<small>{fullDate(day.date)}</small>{/if}
            </span>
            <input
                aria-label="Дата дневника"
                type="date"
                bind:value={$dateValue}
                on:change={() => chooseDay($dateValue)}
            />
        </label>
        {#if day.id !== day.today && day.previous.id !== day.today && day.next?.id !== day.today}
            <button class="date-today" aria-label="Вернуться к сегодняшнему дню" on:click={() => chooseDay(day.today)}>
                <Icon name="today" size={20} />
            </button>
        {/if}
    </div>
    <button
        class="icon-button"
        data-nutrium-action="diary.next"
        data-nutrium-focus="diary.next"
        aria-label="Следующий день"
        disabled={!day.next}
        on:click={() => chooseDay(day.next!.id)}><Icon name="next" size={20} /></button
    >
</div>

{#if $recoveryLocal || $recoveryGroups.length}<div class="panel stack">
        <div class="row spread">
            <h2>Незавершённая запись</h2>
            <button class="quiet" aria-label="Удалить черновик" on:click={askDiscardRecovery}>×</button>
        </div>
        <small
            >{$recoveryGroups.map(groupName).join(', ') || $recoveryLocal?.text || 'Незаписанная еда'}</small
        ><button class="primary" on:click={() => perform(resumeFoodRecovery)}>Продолжить запись</button>
    </div>{/if}
{#if $restrictedNotice}<RestrictedNotice dismiss={()=>($restrictedNotice=false)}/>{/if}
<DiaryReadout {day} canWeigh={bootstrap.can_weigh} {openWeight} />
<DiaryCompleteness {runtime} {day} {bootstrap} />
{#if bootstrap.age_review || bootstrap.height_check || $surveyOffer}<div
        class="stack diary-actions"
    >
        {#if bootstrap.age_review}<div class="panel stack">
                <p>Нужно пересмотреть настройки расчёта с учётом возраста.</p>
                <button on:click={() => perform(ageReview)}>Пересмотреть</button>
            </div>{/if}
        {#if bootstrap.height_check}<div class="panel stack">
                <p>
                    Ваш рост изменился? Последнее значение: {round(bootstrap.height_check.height)} см.
                </p>
                <button
                    on:click={() => {
                        openProfile();
                        editField(10);
                    }}>Изменить</button
                ><button on:click={() => answerHeightReview('unchanged')}>Не изменился</button><button
                    on:click={() => answerHeightReview('skip')}>Пропустить</button
                >
            </div>{/if}

        {#if $surveyOffer}<SurveyBanner {runtime}/>{/if}
    </div>{/if}


{#snippet foodEntry(e: Entry, gap = false)}
    <button
        class="food-line"
        class:has-nutrition={!bootstrap?.neutral_diary}
        class:meal-gap={gap}
        disabled={$busy}
        on:click={() => perform(() => openEntry(e))}
    >
        <span class="food-line-icon"><Icon name="plate" size={18} /></span>
        <span class="food-line-name"
            >{e.data.name}<small
                >{round(e.data.amount)}&nbsp;{units[e.data.unit]}{$mealPlan?.enabled && e.meal_period?.id === 'snack' && e.meal_period.time
                    ? ' · ' + e.meal_period.time
                    : ''}</small
            ></span
        >
        {#if !bootstrap.neutral_diary}
            <strong class="entry-energy">{round(e.data.actual?.kcal)}&nbsp;<small>ккал</small></strong><small
                class="entry-macros"
                >Б {round(e.data.actual?.protein)} · Ж {round(e.data.actual?.fat)} · У {round(
                    e.data.actual?.carbs,
                )} г</small
            >
        {/if}
    </button>
{/snippet}
<section class="day-entries" aria-label="Записи питания">
    <h2 class="section-rule">Записи питания</h2>
    {#if $mealPlan?.enabled}
        {@const budgets = day.target ? calorieBudgets($mealPlan.periods, day.target.kcal) : null}
        {#each orderedPeriods($mealPlan.periods, day.boundary_minute) as period (period.id)}
            {@const matching = foods.filter((e) => e.meal_period?.id === period.id)}
            {@const consumed = matching.reduce((sum, e) => sum + (e.data.actual?.kcal || 0), 0)}
            {@const goal = budgets?.[period.id] ?? null}
            {@const expanded = !$collapsedMeals.has(period.id)}
            {#snippet mealHeader()}
                <span class="meal-diary-name">{period.name}</span>
                {#if goal && goal > 0}<span class="progress" aria-hidden="true"
                        ><span style:width={Math.min(100, (consumed / goal) * 100) + '%'}></span></span
                    >{/if}
                {#if !bootstrap.neutral_diary}<small
                        >{nutritionDisplay(consumed)}{goal !== null ? ' / ' + nutritionDisplay(goal) : ''} ккал</small
                    >{/if}
            {/snippet}
            <section class="meal-diary-section">
                <div class="meal-diary-title-row">
                    <h2 class="meal-diary-title" aria-label={period.name}>
                        {#if matching.length}
                            <button
                                type="button"
                                class="quiet meal-diary-header"
                                aria-expanded={expanded}
                                aria-controls={'diary-meal-' + period.id}
                                on:click={() => toggleMeal(period.id)}
                            >
                                {@render mealHeader()}
                                <span class="meal-diary-chevron" aria-hidden="true"></span>
                            </button>
                        {:else}
                            <span class="meal-diary-header">{@render mealHeader()}</span>
                        {/if}
                    </h2>
                    <button
                        type="button"
                        class="meal-diary-add"
                        aria-label={'Добавить еду: ' + period.name}
                        aria-busy={openingCapture === period.id}
                        disabled={$busy && openingCapture !== period.id}
                        on:click={(event) => launchCapture(event, period.id)}
                    >
                        <Icon name="plus" size={19} />
                    </button>
                </div>
                {#if matching.length}<div id={'diary-meal-' + period.id} use:disclosureMotion={expanded}>
                        {#each matching as e (e.id)}{@render foodEntry(e)}{/each}
                    </div>{/if}
            </section>
        {/each}
        {@const unassigned = foods.filter((e) => !$mealPlan?.periods.some((p) => p.id === e.meal_period?.id))}
        {#if unassigned.length}<section class="meal-diary-section">
                <h2>Без приёма пищи</h2>
                {#each unassigned as e (e.id)}{@render foodEntry(e)}{/each}
            </section>{/if}
    {:else if foods.length}
        <div class="food-entries">
            {#each foods as e, i (e.id)}
                {@render foodEntry(
                    e,
                    i > 0 &&
                        mealGroup(e, day.boundary_minute) !== mealGroup(foods[i - 1], day.boundary_minute),
                )}
            {/each}
        </div>
    {:else}
        <div class="diary-empty">
            <span class="food-line-icon"><Icon name="plate" size={19} /></span>
            <p>
                {day.id === day.today
                    ? 'Записей пока нет'
                    : 'Записей за ' +
                      dateLabel(day.date, bootstrap.diary?.date || day.date).toLocaleLowerCase('ru-RU') +
                      ' нет'}
            </p>
        </div>
    {/if}
</section>
