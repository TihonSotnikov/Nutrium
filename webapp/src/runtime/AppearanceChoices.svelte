<script lang="ts">
    import type {RendererRuntime} from './contract';
    export let runtime:RendererRuntime;
    const appearance=runtime.appearance;
    const state=appearance.state;
    const {busy,boot}=runtime.state;
</script>

<div class="appearance-choices" data-nutrium-appearance data-nutrium-gesture-exclude>
    <div class="choices" role="group" aria-label="Оформление">
        {#each $state.available as id}
            <button type="button" class:primary={$state.active===id} aria-pressed={$state.active===id}
                aria-label={'Оформление '+id} data-nutrium-focus={'appearance.'+id}
                aria-disabled={$busy||$state.pending!==null||undefined}
                on:click={()=>{if(!$busy&&!$state.pending)void appearance.select(id);}}>
                {id}{#if $state.active===id}<span class="check" aria-hidden="true">✓</span>{/if}
            </button>
        {/each}
    </div>
    {#if $state.pending}<small role="status">Загружаем оформление…</small>
    {:else if $state.failed}<small role="status">Не удалось загрузить оформление {$state.failed}. Повторите выбор.</small>
    {:else if $boot&&$boot.design!==$state.active}<small>Выбранное оформление ещё не сохранено.</small>{/if}
</div>

<style>
    .appearance-choices {padding:12px;min-width:0;}
    .choices {display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:7px;}
    button {position:relative;min-width:0;min-height:48px;padding:8px 4px;font-size:1.04rem;font-weight:700;}
    .check {position:absolute;font-size:.7rem;right:5px;top:3px;}
    small {display:block;margin-top:8px;}
    @media (max-width:320px) {.choices{gap:4px}.appearance-choices{padding:9px}}
</style>
