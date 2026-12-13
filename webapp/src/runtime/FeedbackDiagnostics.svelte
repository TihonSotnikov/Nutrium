<script lang="ts">
    import type {RendererRuntime} from './contract';
    export let runtime:RendererRuntime;
    const {feedbackDiagnostics,includeFeedbackDiagnostics,feedbackBusy}=runtime.state;
</script>

<div class="feedback-diagnostics" data-nutrium-gesture-exclude>
    <label class="diagnostic-choice">
        <input type="checkbox" bind:checked={$includeFeedbackDiagnostics} disabled={$feedbackBusy}/>
        <span>Приложить диагностические данные</span>
    </label>
    <small>Оформление, версия приложения, сведения о Telegram и устройстве, размеры окна, экран и недавние технические события на момент открытия формы. Данные и текст из дневника, а также учётные данные не включаются.</small>
    {#if $includeFeedbackDiagnostics&&$feedbackDiagnostics}
        <details>
            <summary>Посмотреть, что будет приложено</summary>
            <pre>{JSON.stringify($feedbackDiagnostics,null,2)}</pre>
        </details>
    {/if}
</div>

<style>
    .feedback-diagnostics {display:grid;gap:6px;min-width:0;}
    label.diagnostic-choice {display:flex;flex-direction:row;align-items:center;justify-content:flex-start;text-align:left;gap:10px;min-height:44px;font-weight:600;cursor:pointer;}
    .diagnostic-choice input[type=checkbox] {width:20px;height:20px;min-height:0;flex:none;align-self:center;margin:0;padding:0;accent-color:var(--feedback-check,var(--accent,#25322d));}
    small {line-height:1.4;}
    summary {cursor:pointer;font-size:.86rem;min-height:32px;display:list-item;padding-block:6px;}
    pre {font-size:.72rem;max-height:180px;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere;user-select:text;margin:6px 0;}
</style>
