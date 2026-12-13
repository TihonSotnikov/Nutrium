<script lang="ts">
    import Icon from './Icon.svelte';
    import { onDestroy } from 'svelte';
    import { createVoiceRecorder } from '../../platform/voice-recorder';
    export let onAudio: (audio: Blob) => void;
    export let recording = false;
    export let levels: number[] = [];
    export let waveOffset = 0;
    export let disabled = false;
    export let label = 'Записать голос';
    export let reportError: (message: string) => void;
    const recorder = createVoiceRecorder({
        disabled: () => disabled,
        onAudio: (audio) => onAudio(audio),
        reportError: (message) => reportError(message),
    });
    const state = recorder.state;
    $: ({ recording, levels, waveOffset } = $state);
    export const stop = recorder.stop;
    export const cancel = recorder.cancel;
    onDestroy(recorder.destroy);
</script>

{#if !recording}
    <button class="composer-icon" {disabled} aria-label={label} on:click={() => void recorder.start()}>
        <Icon name="voice" size={21} />
    </button>
{/if}
