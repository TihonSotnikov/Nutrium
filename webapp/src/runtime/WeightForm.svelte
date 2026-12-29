<script lang="ts">
    import type {RendererRuntime} from './contract';
    import {fullDate} from './state';

    export let runtime: RendererRuntime;
    const {boot, busy, currentDay, entry, entryWeight} = runtime.state;
    const {doEntry, onBack, perform, submitWeight, submitWeightEdit} = runtime.actions;

    $: text = $entryWeight.trim();
    $: value = Number(text.replace(',', '.'));
    $: error = !text ? '' : !Number.isFinite(value) ? 'Введите число, например 74,5.'
        : value < 2 || value > 700 ? 'Укажите вес от 2 до 700 кг.' : '';
    $: canSave = text !== '' && !error && (!$entry || value !== $entry.data.value);

    function save() {
        if (!canSave || $busy || !$boot?.can_weigh) return;
        if ($entry) void submitWeightEdit();
        else void submitWeight();
    }
</script>

{#if $currentDay && $currentDay.id !== $currentDay.today}
    <small>Дата записи: {fullDate($currentDay.date)}</small>
{/if}
<form class="stack" on:submit|preventDefault={save}>
    {#if $boot?.can_weigh}
        <div class="weight-field">
            <label for="diary-weight">{$entry ? 'Новый вес, кг' : 'Вес, кг'}</label>
            <input id="diary-weight" class="weight-input" inputmode="decimal" autocomplete="off"
                enterkeyhint="done" aria-invalid={error ? 'true' : undefined}
                aria-describedby={error ? 'diary-weight-error' : undefined}
                disabled={$busy} bind:value={$entryWeight}/>
        </div>
        <small id="diary-weight-error" aria-live="polite">{error}</small>
        <button class="primary" type="submit" disabled={!canSave || $busy}>
            {$entry ? 'Изменить вес' : 'Записать'}
        </button>
    {/if}
    {#if $entry}
        <button type="button" class="danger remove-weight" disabled={$busy}
            on:click={()=>perform(()=>doEntry('entry_delete'))}>Удалить</button>
    {:else}
        <button type="button" disabled={$busy} on:click={onBack}>Отменить</button>
    {/if}
</form>

<style>
    :where(.weight-field) { display:flex; align-items:center; justify-content:space-between; gap:10px; }
    .weight-input { min-width:0; }
    #diary-weight-error { color:var(--danger); }
    #diary-weight-error:empty { display:none; }
</style>
