<script lang="ts">
    import {slide} from 'svelte/transition';
    import {cubicOut} from 'svelte/easing';
    import {reducedMotion} from '../motion/foundation';
    import type {RendererRuntime} from './contract';
    import type {Bootstrap, Diary} from './state';

    export let runtime: RendererRuntime;
    export let day: Diary;
    export let bootstrap: Bootstrap;

    const {busy, completeness}=runtime.state;
    const {answerCompleteness,changeDayStatus}=runtime.actions;
    const options=[{value:'complete',label:'Да'},{value:'incomplete',label:'Нет'}] as const;
    $: past=day.closed&&day.id!==day.today;
    $: yesterday=day.id===day.today&&$completeness?.id===day.previous.id&&day.previous.status===null;
    $: visible=bootstrap.personal_available&&(past||yesterday);
    let selected:string|null=null;
    let question='';
    let kind:'yesterday'|'past'='past';
    let hint='Ответ помогает уточнять расчёты.';
    let surface:HTMLElement|undefined;
    // Keep the text and selection stable during the outgoing height transition.
    $: if(visible){
        selected=past?day.status:null;
        question=yesterday?'Вы записали всё, что съели вчера?':'Вы записали всё, что съели за этот день?';
        kind=yesterday?'yesterday':'past';
        hint=past&&selected?'Повторное нажатие снимает ответ.':'Ответ помогает уточнять расчёты.';
        if(surface)surface.inert=false;
    }

    function answer(status:'complete'|'incomplete'){
        if($busy||!visible)return;
        if(yesterday)void answerCompleteness(status);
        else if(past)void changeDayStatus(selected===status?null:status);
    }
</script>

{#if visible}
    <section class="day-completeness" bind:this={surface} data-nutrium-gesture-exclude
        data-completeness-kind={kind}
        aria-label={question}
        out:slide={{duration:reducedMotion()?0:230,easing:cubicOut}}
        on:outrostart={e=>{(e.currentTarget as HTMLElement).inert=true;}}>
        <div class="completeness-question">
            <span class="completeness-symbol" aria-hidden="true">
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
                    <rect x="5" y="4" width="14" height="17" rx="2"/>
                    <path d="M9 4V3h6v1M8.5 11l2 2 4.5-5M9 17h6"/>
                </svg>
            </span>
            <p>{question}</p>
        </div>
        <div class="completeness-choices" role="group" aria-label="Ответ">
            {#each options as option (option.value)}
                <button type="button" class="completeness-choice" aria-pressed={selected===option.value}
                    aria-disabled={$busy||undefined}
                    on:click={()=>answer(option.value)}>
                    <svg class="completeness-check" viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                        <path d="m3.3 8 3.1 3.1 6.3-6.3"/>
                    </svg>
                    <span>{option.label}</span>
                </button>
            {/each}
        </div>
        <small class="completeness-hint">{hint}</small>
    </section>
{/if}
