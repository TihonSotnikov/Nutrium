<script lang="ts">
    import {autosize} from "../../platform/autosize";
    import Icon from './Icon.svelte';
    import {onDestroy} from 'svelte';
    import VoiceRetry from '../shared/VoiceRetry.svelte';
    import VoiceCapture from './VoiceCapture.svelte';
    import {createVoiceTranscription} from '../../runtime/voice-transcription';
    export let text = '';
    export let recording = false;
    export let transcribing = false;
    export let disabled = false;
    export let voice = false;
    export let photos:{url:string}[]=[];
    export let removePhoto:(index:number)=>void=()=>{};
    export let submit:()=>void;
    export let photo: (()=>void)|undefined = undefined;
    export let placeholder = 'Например, 200 г творога и банан';
    export let label = 'Опишите еду';
    export let photoHint = '';
    export let reportError: (message:string)=>void;
    let voiceControl: VoiceCapture;
    let levels:number[]=[];let waveOffset=0;
    const transcription=createVoiceTranscription({
        append:value=>{text=[text.trimEnd(),value].filter(Boolean).join('\n');},
        setTranscribing:value=>{transcribing=value;},
        submit:()=>submit()
    });
    function sendVoice(){transcription.setSendAfterSpeech(!!voiceControl?.stop());}
    $: if (recording) transcription.startRecording();
    const dictate=transcription.dictate;
    export function stop(){transcription.setSendAfterSpeech(false);voiceControl?.stop();}
    export function cancel(){transcription.cancel();voiceControl?.cancel();recording=false;}
    onDestroy(cancel);
</script>
<div class="composer stack">
    <VoiceRetry {transcription} {disabled}/>
    {#if photos.length}<div class="thumbs">{#each photos as p,i}<div class="thumb"><img src={p.url} alt="Фото еды"/><button aria-label={'Удалить фото '+(i+1)} disabled={disabled} on:click={()=>removePhoto(i)}>×</button></div>{/each}</div>{/if}
    {#if !recording&&!transcribing}
        <label class="composer-field">
            {label}
            <textarea {placeholder} rows="2" maxlength="3000"
                value={text} {disabled} use:autosize={text} on:input={e=>text=e.currentTarget.value}></textarea>
        </label>
    {/if}
    <div class="row composer-row">
        {#if recording||transcribing}
            <button class="composer-icon quiet" aria-label="Отменить запись" on:click={cancel}><Icon name="close"/></button>
            <div class="grow" role="status">
                {#if recording&&levels.length}
                    <div class="voice-levels" aria-label="Идёт запись...">
                        <div class="voice-level-track" style:transform={'translateX('+(-100*waveOffset/levels.length)+'%)'}>
                            {#each levels as level}
                                <span style:transform={'scaleY('+(.12+level*.88)+')'}></span>
                            {/each}
                        </div>
                    </div>
                {:else}{recording?'Идёт запись...':'Распознавание...'}{/if}
            </div>
            {#if recording}
                <button class="composer-icon" aria-label="Остановить" on:click={stop}><Icon name="stop"/></button>
                <button class="composer-icon primary" type="button" aria-label="Отправить" on:pointerdown|preventDefault on:click|stopPropagation={sendVoice}><Icon name="send"/></button>
            {/if}
        {:else}
            {#if photo}<button class="composer-icon" aria-label="Добавить фото" {disabled} on:click={photo}><Icon name="camera"/></button>{/if}
            <span class="grow"></span>
        {/if}
        {#if voice}<div hidden={recording||transcribing}><VoiceCapture bind:this={voiceControl} bind:recording bind:levels bind:waveOffset disabled={disabled||transcribing} onAudio={dictate} reportError={message=>{transcription.setSendAfterSpeech(false);reportError(message);}}/></div>{/if}
        {#if !recording&&!transcribing}
            <button class="composer-send primary" type="button" aria-label="Отправить" disabled={disabled||!text.trim()&&!photos.length} on:pointerdown|preventDefault on:click|stopPropagation={submit}><Icon name="send" size={17}/> Отправить</button>
        {/if}
    </div>
    {#if photoHint&&!recording&&!transcribing}<small class="photo-hint">{photoHint}</small>{/if}
</div>
