<script lang="ts">
    export let row:{id?:string;created:string;data:Record<string,any>};
    let status='';
    $: attachmentCount=(row.data.miniapp_images?.length||0)+(row.data.screenshot?1:0)+(row.data.photos?.length||0);
    $: report={id:row.id,created:row.created,text:row.data.text,design:row.data.design,screen:row.data.screen,audience:row.data.audience,context:row.data.context,attachments:attachmentCount};
    async function copy(){
        const text=JSON.stringify(report,null,2);
        try{
            await navigator.clipboard.writeText(text);
            status='Отчёт скопирован.';
        }catch{
            const field=document.createElement('textarea');
            field.value=text;field.style.cssText='position:fixed;left:0;top:0;opacity:0;pointer-events:none';
            const focused=document.activeElement;
            document.body.append(field);field.select();
            try{status=document.execCommand('copy')?'Отчёт скопирован.':'Не удалось скопировать отчёт.';}
            catch{status='Не удалось скопировать отчёт.';}
            finally{field.remove();if(focused instanceof HTMLElement)focused.focus({preventScroll:true});}
        }
    }
</script>

<div class="feedback-report">
    {#if row.data.design}<small>Оформление: {row.data.design}</small>{/if}
    <details>
        <summary>Диагностика</summary>
        {#if row.data.context}<pre>{JSON.stringify(row.data.context,null,2)}</pre>{:else}<p>Диагностические данные не приложены.</p>{/if}
    </details>
    <button type="button" class="full" on:click={copy}>Скопировать отчёт</button>
    {#if attachmentCount}<small>Снимки доступны отдельно; в копии отчёта указано их количество.</small>{/if}
    {#if status}<small role="status">{status}</small>{/if}
</div>

<style>
    .feedback-report {display:grid;gap:8px;min-width:0;}
    summary {cursor:pointer;min-height:36px;padding:8px 0;}
    pre {font-size:.75rem;max-height:420px;white-space:pre-wrap;overflow:auto;overflow-wrap:anywhere;user-select:text;}
</style>
