<script lang="ts">
    import {getContext} from 'svelte';
    import {fullDate} from './state';
    import {openDatePickerKey, type DateChoice} from './date-picker';

    export let label: string;
    export let value = '';
    export let initial = '';
    export let min = '1900-01-01';
    export let max = '9998-12-31';
    export let confirmLabel = 'Готово';
    export let disabled = false;
    export let change: DateChoice['change'];
    let className = '';
    export {className as class};

    const open = getContext<(choice: DateChoice) => void>(openDatePickerKey);
</script>

<button
    type="button"
    class="date-field {className}"
    aria-label={value ? label + ', ' + fullDate(value) : label}
    aria-haspopup="dialog"
    data-nutrium-gesture-exclude
    data-date={value}
    {disabled}
    on:click={event => open({label, value, initial, min, max, confirmLabel, change, trigger: event.currentTarget})}
>
    <slot>{value ? fullDate(value) : 'Выбрать дату'}</slot>
</button>

<style>
    .date-field { min-height: 44px; }
</style>
