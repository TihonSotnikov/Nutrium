<script lang="ts">
    import {onDestroy} from 'svelte';
    import {createVoiceRecorder} from '../../platform/voice-recorder';
    export let onAudio:(audio:Blob)=>void;
    export let recording=false;
    export let levels:number[]=[];
    export let waveOffset=0;
    export let disabled=false;
    export let label='Записать голос';
    export let reportError:(message:string)=>void;
    const recorder=createVoiceRecorder({disabled:()=>disabled,onAudio:audio=>onAudio(audio),reportError:message=>reportError(message)});
    const state=recorder.state;
    $: ({recording,levels,waveOffset}=$state);
    export const stop=recorder.stop;
    export const cancel=recorder.cancel;
    onDestroy(recorder.destroy);
</script>
{#if !recording}
<button class="composer-icon" {disabled} aria-label={label} on:click={()=>void recorder.start()}>
    <svg aria-hidden="true" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><rect x="9" y="2" width="6" height="13" rx="3"/><path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3M9 22h6"/></svg>
</button>
{/if}
