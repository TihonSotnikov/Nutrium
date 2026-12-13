<script lang="ts">
    import {nutritionDisplay} from './state';
    export let reference:number;
    export let observed:number|null|undefined;
    export let expanded:boolean;
    export let toggle:()=>void;
</script>

<div class="panel reference-panel">
    <div class="reference-heading">
        <span>Начальная оценка расхода энергии</span>
        <span class="info-slot">
            <button data-nutrium-info class="info-button" aria-label="Что такое начальная оценка расхода"
                aria-expanded={expanded} on:click={toggle}>i</button>
        </span>
    </div>
    <div class="reference-value"><strong class="metric">{nutritionDisplay(reference)}</strong> <small>ккал</small></div>
    {#if expanded}
        <div class="expenditure-tip reference-help" role="note">Количество калорий, необходимое для поддержания текущего веса. На основе этой оценки рассчитывается ваша дневная цель</div>
    {/if}
    {#if observed!=null}
        <p>Уточнённая оценка: <span class="observed-value">{nutritionDisplay(observed)} ккал</span></p>
    {/if}
</div>

<style>
    .reference-panel { display:grid; gap:4px; min-width:0; }
    .reference-heading { display:flex; align-items:center; justify-content:space-between; gap:4px; min-width:0; }
    .reference-heading > span:first-child { min-width:0; line-height:1.35; }
    .info-slot { display:grid; place-items:center; flex:0 0 44px; height:44px; margin-block:-6px; }
    .info-button {
        position:relative; display:inline-grid; place-items:center;
        width:20px; height:20px; min-width:20px; min-height:20px; padding:0;
        line-height:1; font-size:12px; border-radius:50%;
    }
    .info-button::after { content:''; position:absolute; inset:-12px; border-radius:50%; }
    .reference-value { display:flex; flex-wrap:wrap; align-items:baseline; gap:6px; }
    .reference-value .metric { font-size:clamp(1.35rem,6vw,1.65rem); line-height:1.15; white-space:nowrap; }
    .reference-value small { white-space:nowrap; }
    .reference-help { position:static; width:auto; max-width:100%; margin-top:4px; overflow-wrap:break-word; }
    .observed-value { white-space:nowrap; }
</style>
