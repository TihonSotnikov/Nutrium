<script lang="ts">
    import {tick} from 'svelte';
    import type {RendererRuntime} from './contract';
    import HistoryChart from './HistoryChart.svelte';

    export let runtime: RendererRuntime;
    export let compact = false;
    const {boot, busy, historyLoading, historyFailed, historyOffsets, recentHistory} = runtime.state;
    const {openSettings, openStats, perform} = runtime.actions;

    async function weightSettings() {
        openSettings();
        await tick();
        document.getElementById('weight-recording-settings')?.scrollIntoView({block: 'center'});
    }
</script>

{#if $historyLoading}
    <div role="status" class="spinner" aria-label="Загрузка статистики"></div>
{:else if $historyFailed}
    <div class="panel stack">
        <p role="alert">Не удалось загрузить статистику.</p>
        <button class="full" disabled={$busy} on:click={() => perform(openStats)}>Попробовать снова</button>
    </div>
{:else}
    <HistoryChart points={$recentHistory} metric="weight" {compact} bind:offset={$historyOffsets.weight}
        settings={$boot?.weight_recording ? undefined : weightSettings}/>
    <HistoryChart points={$recentHistory} metric="kcal" {compact} bind:offset={$historyOffsets.kcal}/>
{/if}
