<script lang="ts">
    import {units} from '../../runtime/copy';
    import {pieceMeasure, portionNumber} from '../../runtime/portion';
    import type {Food} from '../../runtime/state';

    export let food: Food;
    export let shown: Food | null;
    export let raw: string | undefined;
    export let changed: (raw: string) => void;
    export let disabled: boolean;
    export let repeat = false;
    export let estimated = false;
    export let pieces = !!food.item_count;

    let typing = false;
    $: valid = !!shown && Number.isFinite(shown.amount);
    $: value = pieces ? Number((raw ?? String(food.item_count)).replace(',', '.')) : shown?.amount;
    $: formatted = portionNumber(value ?? NaN);
    $: editing = (typing || !valid) && raw !== undefined;
    $: text = editing ? raw ?? '' : formatted.text;
    $: secondary = pieces ? pieceMeasure(shown, estimated) : '';
</script>

{#if !editing && (formatted.approximate || (estimated && !pieces && raw === undefined))}<span>≈</span>{/if}
<input
    data-nutrium-action={repeat ? 'portion.amount' : undefined}
    data-nutrium-focus={repeat ? 'portion.amount' : undefined}
    aria-label={repeat ? 'Количество' : 'Количество: ' + (food.name || 'Блюдо')}
    aria-invalid={!valid || undefined}
    inputmode="decimal"
    autocomplete="off"
    value={text}
    {disabled}
    style:width={Math.max(3, Math.min(9, text.length + 1)) + 'ch'}
    on:focus={e => e.currentTarget.select()}
    on:input={e => {typing = true; changed(e.currentTarget.value);}}
    on:blur={() => typing = false}
/>
<span>{pieces ? 'шт.' : units[food.unit]}{#if secondary}<small>{secondary}</small>{/if}</span>

<style>
    small {display:block; white-space:nowrap; font-variant-numeric:tabular-nums}
</style>
