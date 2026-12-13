<script lang="ts">
    import MealLayoutChoice from './MealLayoutChoice.svelte';
    import SettingsGroup from './SettingsGroup.svelte';
    import SettingsRow from './SettingsRow.svelte';
    import { clockText, calorieBudgets, type MealPlan } from '../../runtime/meal-plan';
    import {
        createMealSettingsEditor,
        mealEditorTitle,
        matchingMealPeriods,
    } from '../../runtime/meal-editor';
    import { nutritionDisplay } from '../../runtime/state';
    export let initial: MealPlan;
    export let defaults: MealPlan;
    export let boundary = 240;
    export let busy = false;
    export let save: (value: MealPlan) => Promise<void>;
    export let saveLayout: (enabled: boolean) => Promise<unknown>;
    export let target: number | null = null;
    export let showDistribution = true;
    export let pageTitle = 'Приёмы пищи';
    export let dirty = false;
    export let confirm: (
        title: string,
        description: string,
        label: string,
        run: () => void | Promise<void>,
    ) => void;

    let editorTop = 0,
        rootTop = 0;
    const controller = createMealSettingsEditor({
        initial: () => initial,
        defaults: () => defaults,
        boundary: () => boundary,
        busy: () => busy,
        save: (value) => save(value),
        saveLayout: (enabled) => saveLayout(enabled),
        confirm: (title, description, label, run) => confirm(title, description, label, run),
        navigate: (event) => {
            if (event === 'root-open') {
                rootTop = window.scrollY;
                window.scrollTo(0, 0);
            } else if (event === 'editor-open') {
                editorTop = window.scrollY;
                window.scrollTo(0, 0);
            } else
                requestAnimationFrame(() =>
                    window.scrollTo(0, event === 'root-return' ? rootTop : editorTop),
                );
        },
    });
    const {
        page,
        pendingLayout,
        periods,
        editor,
        error,
        openPage,
        setLayout,
        open,
        apply,
        remove,
        equal,
        resetDefaults,
        resetShares,
        share,
        saveCurrent,
    } = controller;
    export const back = controller.back;
    export const saved = controller.saved;
    $: pageTitle = mealEditorTitle($page, $editor);
    $: sum = $periods.reduce((value, period) => value + period.share, 0);
    $: periodsChanged = controller.changed($periods, initial, boundary);
    $: budgets = target !== null && sum === 100 ? calorieBudgets($periods, target) : null;
    $: dirty = controller.dirty($periods, $editor, initial, boundary);
</script>

{#if $editor}
    <form class="stack" on:submit|preventDefault={apply}>
        <SettingsGroup>
            <label class="settings-row"
                ><span class="settings-label">Название</span><input
                    aria-label="Название"
                    placeholder="Название"
                    required
                    maxlength="30"
                    bind:value={$editor.name}
                /></label
            >
            <label class="settings-row"
                ><span class="settings-label">Начало</span><input
                    class="time-control"
                    type="time"
                    required
                    bind:value={$editor.start}
                /></label
            >
            <label class="settings-row"
                ><span class="settings-label">Конец</span><input
                    class="time-control"
                    type="time"
                    required
                    bind:value={$editor.end}
                /></label
            >
        </SettingsGroup>
        {#if $periods.length > 1 || !$editor.id}<p class="settings-note">
                Соседние интервалы будут скорректированы: предыдущий приём закончится в {$editor.start},
                следующий начнётся в {$editor.end}.
            </p>{:else}<p class="settings-note">Один приём пищи занимает весь день.</p>{/if}
        {#if $error}<p class="error" role="alert">{$error}</p>{/if}
        <button class="primary" type="submit">Готово</button>
        {#if $editor.id && $periods.length > 1}<button type="button" class="danger" on:click={remove}
                >Удалить приём пищи</button
            >{/if}
    </form>
{:else if $page === 'root'}
    <div class="panel stack">
        <h2>Вид дневника</h2>
        <MealLayoutChoice
            grouped={$pendingLayout ?? initial.enabled}
            disabled={busy || $pendingLayout !== null}
            choose={setLayout}
            settings={true}
        />
    </div>
    {#if initial.enabled}
        <SettingsGroup>
            <SettingsRow
                label="Расписание"
                value={$periods.length + ' приёмов'}
                action={() => openPage('schedule')}
            />
            {#if showDistribution}<SettingsRow
                    label="Распределение калорий"
                    action={() => openPage('distribution')}
                />{/if}
        </SettingsGroup>
        <button class="quiet full" disabled={busy} on:click={resetDefaults}
            >Восстановить настройки по умолчанию</button
        >
    {:else}<p class="settings-note">
            Расписание и распределение калорий сохраняются при отключении группировки.
        </p>{/if}
{:else if $page === 'schedule'}
    <SettingsGroup>
        <div class="meal-period-list">
            {#each $periods as period, i (period.id)}
                <SettingsRow
                    label={period.name}
                    value={$periods.length === 1
                        ? 'Весь день'
                        : clockText(period.start) +
                          '–' +
                          clockText($periods[(i + 1) % $periods.length].start)}
                    action={() => open(i)}
                />
            {/each}
        </div>
    </SettingsGroup>
    <p class="settings-note">Время окончания одного приёма пищи совпадает с началом следующего.</p>
    <div class="settings-actions">
        <button on:click={() => open(-1)} disabled={$periods.length >= 24 || busy}
            >＋ Добавить приём пищи</button
        >
        <button class="primary" disabled={busy || !periodsChanged || sum !== 100} on:click={saveCurrent}
            >Сохранить</button
        >
    </div>
{:else}
    <SettingsGroup>
        {#each $periods as period (period.id)}
            <div class="settings-row">
                <span class="settings-label"
                    >{period.name}{#if target !== null}<small
                            >{nutritionDisplay(
                                budgets?.[period.id] ?? Math.round((target * period.share) / 100),
                            )} ккал</small
                        >{/if}</span
                ><label class="settings-amount"
                    ><input
                        type="number"
                        min="0"
                        max="100"
                        step="1"
                        inputmode="numeric"
                        aria-label={'Доля: ' + period.name}
                        value={period.share}
                        on:input={(e) => share(period, Number(e.currentTarget.value))}
                    /><small>%</small></label
                >
            </div>
        {/each}
        <div class="settings-row spread" aria-live="polite">
            <strong>Итого</strong><strong class:invalid-total={sum !== 100}>{sum}%</strong>
        </div>
        {#if sum !== 100}<p class="distribution-error" role="status">
                {sum < 100
                    ? 'Осталось распределить ' + (100 - sum) + '%'
                    : 'Превышение на ' + (sum - 100) + '%'}
            </p>{/if}
    </SettingsGroup>
    <div class="settings-actions">
        <button type="button" disabled={busy} on:click={equal}>Распределить поровну</button>
        {#if matchingMealPeriods($periods, defaults.periods)}<button
                class="quiet"
                type="button"
                disabled={busy}
                on:click={resetShares}>Восстановить по умолчанию</button
            >{/if}
        <button
            class="primary"
            disabled={busy ||
                !periodsChanged ||
                sum !== 100 ||
                $periods.some((p) => !Number.isInteger(p.share))}
            on:click={saveCurrent}>Сохранить</button
        >
    </div>
{/if}
