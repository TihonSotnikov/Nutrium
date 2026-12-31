<script lang="ts">
    import type {createVoiceTranscription} from '../../runtime/voice-transcription';
    export let transcription: ReturnType<typeof createVoiceTranscription>;
    export let disabled: boolean;
    const {failure} = transcription;
</script>

{#if $failure}
    <div class="voice-retry">
        <span role="status">{$failure}</span>
        <button type="button" class="quiet" {disabled} on:click={transcription.retry}>Повторить</button>
        <button type="button" class="quiet" aria-label="Удалить аудиозапись" on:click={transcription.cancel}>×</button>
    </div>
{/if}

<style>
    .voice-retry {display:flex;align-items:center;gap:6px;flex-wrap:wrap}
    span {flex:1 1 10rem;overflow-wrap:anywhere;font-size:.9em}
    button {min-width:44px;min-height:44px}
</style>
