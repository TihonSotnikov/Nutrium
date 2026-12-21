<script lang="ts">
    import {onMount} from 'svelte';
    import DateWheel from './DateWheel.svelte';
    import {fullDate} from './state';
    import type {DateChoice} from './date-picker';

    export let choice: DateChoice;
    export let dismiss: () => void;

    const months = ['январь', 'февраль', 'март', 'апрель', 'май', 'июнь',
        'июль', 'август', 'сентябрь', 'октябрь', 'ноябрь', 'декабрь'];
    const parts = (date: string) => date.split('-').map(Number);
    const digits = (value: number) => String(value).padStart(2, '0');
    const limit = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value));
    const [minYear, firstMonth, firstDay] = parts(choice.min);
    const [maxYear, lastMonth, lastDay] = parts(choice.max);
    const initial = choice.value || choice.initial || choice.min;
    let [year, month, day] = parts(initial >= choice.min && initial <= choice.max ? initial
        : initial < choice.min ? choice.min : choice.max);
    let dialog: HTMLDialogElement;
    let backdropPressed = false;

    function monthLimits(value: number) {
        return [value === minYear ? firstMonth : 1, value === maxYear ? lastMonth : 12];
    }

    function dayLimits(y: number, m: number) {
        return [
            y === minYear && m === firstMonth ? firstDay : 1,
            y === maxYear && m === lastMonth ? lastDay : new Date(Date.UTC(y, m, 0)).getUTCDate(),
        ];
    }

    $: [minMonth, maxMonth] = monthLimits(year);
    $: [minDay, maxDay] = dayLimits(year, month);
    $: selected = `${year}-${digits(month)}-${digits(day)}`;

    function selectMonth(value: number) {
        month = value;
        const [earliest, latest] = dayLimits(year, month);
        day = limit(day, earliest, latest);
    }

    function selectYear(value: number) {
        year = value;
        const [earliest, latest] = monthLimits(year);
        selectMonth(limit(month, earliest, latest));
    }

    function apply() {
        const change = choice.change;
        dismiss();
        change(selected);
    }

    onMount(() => {
        const element = dialog;
        element.showModal();
        element.querySelector<HTMLElement>('[role="spinbutton"]')?.focus({preventScroll: true});
        return () => element.close();
    });
</script>

<dialog
    bind:this={dialog}
    class="date-sheet"
    aria-labelledby="date-sheet-title"
    data-nutrium-gesture-exclude
    on:cancel|preventDefault={dismiss}
    on:pointerdown={event => backdropPressed = event.target === dialog}
    on:click={event => { if (backdropPressed && event.target === dialog) dismiss(); }}
>
    <div class="date-sheet-body">
        <div class="date-sheet-heading">
            <h2 id="date-sheet-title">{choice.label}</h2>
            <button type="button" aria-label="Закрыть" on:click={dismiss}>×</button>
        </div>
        <p class="date-summary">{fullDate(selected)}</p>
        <div class="date-wheels">
            <DateWheel label="День" value={day} min={minDay} max={maxDay} change={value => day = value}/>
            <DateWheel label="Месяц" value={month} min={minMonth} max={maxMonth} format={value => months[value - 1]} change={selectMonth}/>
            <DateWheel label="Год" value={year} min={minYear} max={maxYear} change={selectYear}/>
        </div>
        <button type="button" class="primary date-confirm" on:click={apply}>{choice.confirmLabel}</button>
    </div>
</dialog>

<style>
    .date-sheet {
        position: fixed; inset: auto 0 0; width: min(100%, 30rem); max-width: none;
        max-height: calc(100dvh - var(--safe-top, 0px)); margin: 0 auto; padding: 0;
        overflow: auto; overscroll-behavior: contain; color: var(--ink);
        background: var(--panel, var(--surface, white)); border: 0;
        border-radius: var(--date-sheet-radius, 24px) var(--date-sheet-radius, 24px) 0 0;
    }
    .date-sheet::backdrop { background: rgb(20 16 26 / 40%); }
    .date-sheet-body { padding: 10px 16px calc(14px + var(--safe-bottom, 0px)); }
    .date-sheet-heading { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
    .date-sheet-heading h2 { margin: 0; font-size: 1.2rem; }
    .date-sheet-heading button { min-width: 44px; min-height: 44px; padding: 0; font-size: 1.4rem; }
    .date-summary { margin: 0; text-align: center; font-variant-numeric: tabular-nums; }
    .date-wheels {
        position: relative; display: grid; grid-template-columns: 1fr 1.85fr 1.23fr; gap: 4px;
        margin: 4px auto; isolation: isolate; font-variant-numeric: tabular-nums;
    }
    .date-wheels::before {
        content: ''; position: absolute; inset: 50% 0 auto; height: 44px;
        transform: translateY(-50%); z-index: -1;
        background: var(--accent-soft, var(--accent-light, var(--soft, #edf0f6)));
        border-radius: var(--radius, 10px);
    }
    .date-confirm { min-height: 46px; width: 100%; }
</style>
