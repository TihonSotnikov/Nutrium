<script lang="ts">
    import {nutritionDisplay} from './state';

    export let settings = false;
    export let reference: number | null | undefined;
    export let observed: number | null | undefined;
    export let expanded: boolean;
    export let toggle: () => void;

    $: value = settings ? observed ?? reference : reference;
</script>

<div class={settings ? 'settings-row estimate-row' : 'panel reference-panel'}>
    <div class="reference-heading" class:settings-label={settings}>
        <span>
            {settings ? 'Расход энергии' : 'Начальная оценка расхода энергии'}
            {#if settings && value != null}
                <small>{observed != null ? 'По данным дневника' : 'По данным профиля'}</small>
            {/if}
        </span>
        <span class="info-slot">
            <button data-nutrium-info class="info-button"
                aria-label={settings ? 'Что такое оценка расхода' : 'Что такое начальная оценка расхода'}
                aria-expanded={expanded} on:click={toggle}>i</button>
        </span>
    </div>
    <div class="reference-value">
        {#if value != null}
            <strong class:metric={!settings}>{nutritionDisplay(value)}</strong>
            <small>ккал в день</small>
        {:else}
            <span>Нет данных</span>
        {/if}
    </div>
    {#if !settings && observed != null}
        <p>По данным дневника — <span class="observed-value">{nutritionDisplay(observed)} ккал в день</span></p>
    {/if}
    {#if expanded}
        <div class="expenditure-tip reference-help" data-nutrium-info role="note">
            Это оценка того, сколько энергии вам нужно в день. Nutrium рассчитывает её по анкете и уточняет по записям о питании и весе.
            Цель по калориям может отличаться от этой оценки, например при снижении или наборе веса.
        </div>
    {/if}
</div>

<style>
    .reference-panel { display:grid; gap:4px; min-width:0; }
    .settings-row.estimate-row { display:flex; flex-wrap:wrap; justify-content:space-between; }
    .estimate-row .reference-heading { flex:1 1 10rem; justify-content:flex-start; }
    .estimate-row .reference-value { display:grid; gap:0; text-align:end; }
    .reference-heading { display:flex; align-items:center; justify-content:space-between; gap:4px; min-width:0; }
    .reference-heading > span:first-child { min-width:0; line-height:1.35; overflow-wrap:normal; }
    .info-slot { display:grid; place-items:center; flex:0 0 44px; height:44px; margin-block:-6px; }
    .info-button {
        position:relative; display:inline-grid; place-items:center;
        width:20px; height:20px; min-width:20px; min-height:20px; padding:0;
        line-height:1; font-size:12px; border-radius:50%;
    }
    .info-button::after { content:''; position:absolute; inset:-12px; border-radius:50%; }
    .reference-value { display:flex; flex-wrap:wrap; align-items:baseline; gap:6px; }
    .reference-value .metric { font-size:clamp(1.35rem,6vw,1.65rem); line-height:1.15; white-space:nowrap; }
    .reference-value small, .observed-value { white-space:nowrap; }
    .reference-help { flex-basis:100%; min-width:0; max-width:100%; margin-top:4px; line-height:1.45; overflow-wrap:break-word; }
</style>
